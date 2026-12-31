"""Task storage and sequential delivery. The UI never supplies raw message text to a job."""
from collections import Counter
from datetime import date, datetime, timedelta
import re
import sqlite3
import time
from uuid import uuid4

import batch_edit
from adapters import MissingSticker
from embedded import BeforeSendError
from main import connect, resolve, options
import presets
from sticker_catalog import send_sticker

DONE = ('已发出','已执行','已提醒')
ATTENTION = ('待核实','未发出','已错过','部分发出','已取消','预设异常')
BUSY = ('排队中','执行中')
MODES = ('提醒','自动发送','暂停')


def initialize(path):
    import logbook
    db = connect(path)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS states(id TEXT,day TEXT,s TEXT,PRIMARY KEY(id,day));
        CREATE TABLE IF NOT EXISTS texts(body TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS prefs(app TEXT PRIMARY KEY,first TEXT,alt TEXT,policy TEXT);
        CREATE TABLE IF NOT EXISTS remembered(platform TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS desktop_settings(key TEXT PRIMARY KEY,value TEXT);
    """)
    presets.init(db)
    logbook.init(db)
    db.commit()
    return db


def message_label(item):
    return item['text'] if item['type']=='text' else '[表情] '+item['name']


def content(job, prefs, today):
    """Existing tasks keep legacy daily rotation and pre-submit fallback semantics."""
    p = presets.decode(job[4])
    if p:
        return p, ''
    resolved, fallback = resolve(job, prefs, today)
    text = resolved[4]
    item = ({'type':'sticker','id':presets.FIRE_ID,'name':'续火花','group':''}
            if text=='[续火花]' else {'type':'text','text':text})
    return {'id':'','title':'只发火花' if text=='[续火花]' else text, 'version':0, 'items':[item]}, fallback


def schedule(db, now=None):
    now = now or datetime.now()
    states = dict(db.execute('SELECT id,s FROM states WHERE day=?',(now.date().isoformat(),)))
    # A manual send does not overwrite the reminder or cancel a future schedule.
    manual = {row[0] for row in db.execute("""SELECT DISTINCT task FROM log_events
        WHERE at>=? AND at<? AND kind='任务执行' AND step='任务结果' AND status='已发出'
        AND json_extract(details,'$.trigger')='手动'""",
        (now.date().isoformat(),(now.date()+timedelta(days=1)).isoformat()))}
    jobs, pref = [], options(db)
    for job in db.execute("SELECT * FROM jobs WHERE app='抖音' ORDER BY hm,name"):
        key,app,name,hm,raw,mode = job
        status = '已暂停' if mode=='暂停' else states.get(key, '已错过' if hm<now.strftime('%H:%M') else '等待')
        try:
            p,_ = content(job,pref,now.date())
        except ValueError:
            p = {'id':'','title':'预设损坏，请重新选择','items':[],'version':0}
            status = '预设异常'
        category = ('已暂停' if mode=='暂停' else '已完成' if status in DONE
                    else '需关注' if status in ATTENTION else '待执行')
        jobs.append(dict(id=key,name=name,hm=hm,mode=mode,status=status,category=category,manualSent=key in manual,
                         preset=p['id'],title=p['title'],version=p['version'],items=p['items']))
    return jobs


def trend(db, today=None):
    today=today or date.today()
    start=today-timedelta(days=6)
    counts=dict(db.execute('SELECT day,count(*) FROM history WHERE day BETWEEN ? AND ? GROUP BY day',
                           (start.isoformat(),today.isoformat())))
    return [{'day':(start+timedelta(days=i)).strftime('%m/%d'),
             'count':counts.get((start+timedelta(days=i)).isoformat(),0)} for i in range(7)]


def lookup(db,ids):
    if not isinstance(ids,list) or not ids or len(ids)!=len(set(ids)):
        raise ValueError('请选择任务')
    jobs=[]
    for key in ids:
        row=db.execute("SELECT * FROM jobs WHERE id=? AND app='抖音'",(key,)).fetchone()
        if not row:raise ValueError('任务已变更，请重新选择')
        jobs.append(row)
    return jobs


def check_busy(db, jobs):
    busy={k for k,s in db.execute('SELECT id,s FROM states WHERE day=?',(date.today().isoformat(),)) if s in BUSY}
    if any(j[0] in busy for j in jobs):
        raise ValueError('任务正在排队或执行，完成后再试')


def preset_for(db, key, catalog, version=None):
    p=next((v for v in presets.list_all(db) if v['id']==key),None)
    if not p:raise ValueError('请先选择已保存的消息预设')
    if version is not None and p['version']!=version:raise ValueError('预设版本已变化，请重新选择')
    for item in p['items']:
        if item['type']=='sticker':
            candidates=[v for v in catalog.get('items',[]) if v.get('id')==item['id'] or
                        (item['id']==presets.FIRE_ID and v.get('name')=='续火花')]
            if ((candidates and all(x.get('available') is False for x in candidates)) or
                    (not candidates and catalog.get('complete') and item['id']!=presets.FIRE_ID)):
                raise ValueError('表情「'+item['name']+'」不可用，请更换预设')
    return p


def _reminders_to_reschedule(db,changes,now):
    """Only today's confirmed reminders can become a new, future send."""
    day=now.date().isoformat()
    result=[]
    for before,after in changes:
        uid,_,_,when,_,mode=after
        if (mode!='自动发送' or when<=now.strftime('%H:%M') or
                (before[3],before[5])==(when,mode)):
            continue
        if not db.execute("""SELECT 1 FROM states JOIN history USING(id,day)
              WHERE id=? AND day=? AND s='已提醒'""",(uid,day)).fetchone():
            continue
        # Manual attempts are journaled separately from the scheduled state.
        if db.execute("""SELECT 1 FROM log_events WHERE task=? AND kind='任务执行'
              AND at>=? AND status IN ('已发出','已提交','待核实','部分发出','已执行') LIMIT 1""",
              (uid,day)).fetchone():
            continue
        result.append((uid,when))
    return result


def save_jobs(db,payload,roster,recent,catalog,*,confirm_today=None):
    ids=payload.get('ids',[])
    hm,mode=payload.get('hm'),payload.get('mode')
    if hm is not None and (not isinstance(hm,str) or not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]',hm)):
        raise ValueError('请使用 24 小时制，例如 19:24')
    if mode is not None and mode not in MODES:raise ValueError('请选择执行方式')
    key=payload.get('preset')
    p=preset_for(db,key,catalog,payload.get('version')) if key is not None else None
    msg=presets.encode(p) if p is not None else None
    if ids:
        jobs=lookup(db,ids)
        check_busy(db,jobs)
        if p and any(j[2]=='续火花' for j in jobs) and any(i['type']=='sticker' for i in p['items']):
            raise ValueError('好友与表情重名，请先设置唯一备注。')
        approved=[]
        if confirm_today:
            preview=batch_edit.preview_batch(db,jobs,hm=hm,mode=mode,msg=msg)
            stamp=datetime.now()
            eligible=_reminders_to_reschedule(db,preview,stamp)
            if eligible and confirm_today(eligible):approved=eligible
        with batch_edit._snapshot(db):
            changed=batch_edit.apply_batch(db,jobs,hm=hm,mode=mode,msg=msg)
            if approved:
                import logbook
                now=datetime.now()
                if now.date()!=stamp.date() or _reminders_to_reschedule(db,changed,now)!=approved:
                    raise ValueError('任务状态或时间已变化，请重新选择发送时间')
                for uid,when in approved:
                    args=(uid,now.date().isoformat())
                    db.execute("DELETE FROM states WHERE id=? AND day=? AND s='已提醒'",args)
                    db.execute("DELETE FROM history WHERE id=? AND day=?",args)
                    logbook.record(db,'任务管理','已确认今天按新时间自动发送',task=uid,
                                   planned=when,status='已保存',step='调整今日计划')
        return [x[0][0] for x in changed]
    if not msg or not hm or not mode:raise ValueError('需要对象、时间、方式和已保存的消息预设')
    names=payload.get('names')
    if not isinstance(names,list) or not names:raise ValueError('请选择好友')
    directory,inbox=Counter(roster),Counter(recent)
    added=[]
    try:
        with db:
            for name in dict.fromkeys(names):
                if not isinstance(name,str) or not name.strip() or max(directory[name],inbox[name])!=1:
                    raise ValueError('名单已变化或有重名，请重新选择好友')
                if name=='续火花' and any(i['type']=='sticker' for i in p['items']):
                    raise ValueError('好友与表情重名，请先设置唯一备注。')
                uid=uuid4().hex
                db.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?)',(uid,'抖音',name,hm,msg,mode))
                added.append(uid)
    except sqlite3.IntegrityError:
        raise ValueError('该时间已有同一好友的任务，本次未保存，请调整时间') from None
    return added


def deliver(dy, job, preset, backup, test, record):
    """Guard every submit separately. Stop the group whenever a result is uncertain."""
    name=job[2]
    items=preset['items']
    if not items:raise ValueError('消息组不能为空')
    messages=[{'text':message_label(item),'status':'等待','time':''} for item in items]
    submitted=0
    for index,item in enumerate(items):
        label=messages[index]['text']
        start=time.monotonic()
        try:
            if item['type']=='text':
                dy.run(name,item['text'],test)
            elif item['id']==presets.FIRE_ID:
                try:
                    dy.run(name,'[续火花]',test)
                except MissingSticker:
                    if not backup:raise
                    dy.run(name,backup,test)
                    label=messages[index]['text']=backup
                    record('表情不可用，改用旧任务备选文字',step='备选消息',status='记录')
            else:
                send_sticker(dy,name,item,test=test)
        except Exception as exc:
            pre=isinstance(exc,(BeforeSendError,MissingSticker))
            status='定位失败' if test else ('未发出' if pre else '待核实')
            desc=(str(exc).splitlines() or ['操作失败'])[0][:180]
            messages[index].update(status=status,time=datetime.now().strftime('%H:%M:%S'))
            for rest in messages[index+1:]:rest['status']='已跳过'
            code=('TEST_FAILED' if test else 'BEFORE_SEND' if pre else 'RECEIPT_UNCONFIRMED')
            record(f'第 {index+1} 条 · {desc}',status=status,index=index+1,step='发送前检查' if pre else '发送核验',
                   message=label,code=code,duration_ms=round((time.monotonic()-start)*1000),messages=[dict(m) for m in messages])
            for n in range(index+1,len(items)):
                record(f'第 {n+1} 条已跳过，上一条未确认',status='已跳过',index=n+1,step=f'第 {n+1} 条',message=messages[n]['text'])
            if submitted and pre and not test:status='部分发出'
            return status,desc,messages
        status='定位通过' if test else '已发出'
        submitted+=int(not test)
        messages[index].update(status=status,time=datetime.now().strftime('%H:%M:%S'))
        record(f'第 {index+1} 条 · {label}',status=status,index=index+1,step=f'第 {index+1} 条',
               message=label,duration_ms=round((time.monotonic()-start)*1000))
    return ('定位通过','已检查全部消息，没有发送',messages) if test else (
        '已发出',f'{submitted} 条消息已在抖音会话中显示，送达情况请在会话中核对',messages)
