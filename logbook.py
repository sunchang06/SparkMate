"""Local event journal with an append-only bridge to SparkMate's old logs."""
from collections import Counter
from contextlib import contextmanager
import csv
from datetime import datetime, timedelta
import json
import re


_KINDS = ('任务执行', '任务管理', '消息预设', '好友同步', '表情同步', '登录检测', '系统运行', '设置')
_STATUSES = ('正常', '已保存', '已完成', '已发出', '已提醒', '待核实', '未发出',
             '已提交', '已跳过', '需关注', '失败', '记录')
_FIELDS = 'id,at,kind,summary,status,batch,task,name,step,details'
_SENSITIVE = re.compile(r'cookie|token|password|secret|authorization|base64|avatar|image_url|登录凭证|口令', re.I)


@contextmanager
def _write(db):
    # Do not commit a transaction owned by a task or preset editor.
    db.execute('SAVEPOINT sparkmate_journal')
    try:
        yield
    except BaseException:
        db.execute('ROLLBACK TO sparkmate_journal')
        raise
    finally:
        db.execute('RELEASE sparkmate_journal')


def _date(value):
    if isinstance(value, datetime):
        stamp = value
    elif isinstance(value, (int,float)):
        stamp = datetime.fromtimestamp(value)
    else:
        stamp = datetime.fromisoformat(str(value))
    if stamp.tzinfo:
        stamp = stamp.astimezone().replace(tzinfo=None)
    return stamp


def _stamp(dt):
    return dt.isoformat(' ', timespec='milliseconds')


def _legacy_date(value, today):
    try:
        return _stamp(_date(value)), False
    except (ValueError, TypeError, OverflowError, OSError):
        pass
    for year in range(today.year, today.year-5, -1):
        try:
            guess = _date(f'{year}-{value}')
            if guess.date() <= today:
                return _stamp(guess), True
        except ValueError:
            continue
    # Keep unknown dates accessible in the all-time view. Do not invent a time.
    return '', False


def _legacy_labels(text):
    if '登录' in text:
        kind = '登录检测'
    elif '最近会话' in text or '同步好友' in text:
        kind = '好友同步'
    elif '预设' in text:
        kind = '消息预设'
    elif any(s in text for s in ('定时 ·', '手动 ·', '到时', '已发出', '未发出', '待核实')):
        kind = '任务执行'
    elif '任务' in text:
        kind = '任务管理'
    else:
        kind = '系统运行'
    status = next((s for s in ('待核实','未发出','已跳过','已发出','已提醒','失败')
                   if s in text), '记录')
    return kind, status


def init(db):
    """Create journal tables and import each legacy row at most once."""
    with _write(db):
        db.execute('CREATE TABLE IF NOT EXISTS logs(t text,event text)')
        db.execute("""CREATE TABLE IF NOT EXISTS log_events(
          id INTEGER PRIMARY KEY, legacy_id INTEGER UNIQUE, at TEXT NOT NULL,
          kind TEXT NOT NULL, summary TEXT NOT NULL, status TEXT NOT NULL,
          batch TEXT NOT NULL, task TEXT NOT NULL, name TEXT NOT NULL,
          step TEXT NOT NULL, details TEXT NOT NULL)""")
        db.execute('CREATE INDEX IF NOT EXISTS log_by_time ON log_events(at,id)')
        db.execute('CREATE INDEX IF NOT EXISTS log_by_batch ON log_events(batch,task,name,at)')
        today = datetime.now().date()
        for rowid, stamp, event in db.execute(
            'SELECT rowid,t,event FROM logs WHERE NOT EXISTS '
            '(SELECT 1 FROM log_events WHERE legacy_id=logs.rowid) ORDER BY rowid'
        ):
            when, guessed = _legacy_date(stamp,today)
            text = str(event or '')
            kind, status = _legacy_labels(text)
            meta = {'旧版时间': str(stamp or '—')}
            if guessed:
                meta['年份说明'] = '旧版未记录年份，按最近一次匹配日期推算'
            _insert(db,rowid,when,kind,text,status,'','','','旧版记录',meta)


def _clean(value, depth=0):
    """Store human-readable fields only. Never pass raw image payloads to the UI."""
    if depth > 6:
        return '…'
    if isinstance(value, dict):
        return {str(k): _clean(v,depth+1) for k,v in value.items()
                if not _SENSITIVE.search(str(k)) and not isinstance(v,(bytes,bytearray))}
    if isinstance(value, (list,tuple)):
        return [_clean(v,depth+1) for v in value[:300]]
    if isinstance(value, datetime):
        return _stamp(_date(value))
    if isinstance(value, (int,float,bool)) or value is None:
        return value
    if isinstance(value,(bytes,bytearray)) or str(value).startswith('data:image/'):
        return '[图片]'
    return str(value)[:12000]


def _insert(db, old_id, at, kind, summary, status, batch, task, name, step, details):
    extra = json.dumps(_clean(details), ensure_ascii=False, separators=(',',':'), allow_nan=False)
    values = [str(v or '') for v in (kind,summary,status,batch,task,name,step)]
    return db.execute("""INSERT INTO log_events
        (legacy_id,at,kind,summary,status,batch,task,name,step,details)
        VALUES(?,?,?,?,?,?,?,?,?,?)""", (old_id,at,*values,extra)).lastrowid


def record(db,kind,summary,*,status='',batch='',task='',name='',step='',details=None,**kw):
    """Append one event, returning its stable record number."""
    value = kw.pop('at',None)
    at = _date(value) if value is not None else datetime.now()
    meta = dict(details) if isinstance(details,dict) else ({'description':details} if details else {})
    meta.update(kw)
    with _write(db):
        old_id = db.execute('INSERT INTO logs(t,event) VALUES(?,?)',
                            (at.strftime('%m-%d %H:%M:%S'),str(summary))).lastrowid
        return _insert(db,old_id,_stamp(at),kind or '系统运行',summary,status or '记录',
                       batch,task,name,step,meta)


def _params(params):
    p = params or {}
    today = datetime.now().date()
    period = p.get('range','custom' if p.get('start') or p.get('end') else 'today')
    if period not in ('all','today','yesterday','week','custom'):
        period = 'today'
    first = today - timedelta(days={'week':6,'yesterday':1}.get(period,0))
    last = first if period=='yesterday' else today
    start, end = f'{first} 00:00:00', f'{last} 23:59:59'
    if period=='custom':
        try:
            start = _date(p.get('start') or start).isoformat(' ',timespec='seconds')
            raw = str(p.get('end') or end)
            end = _date(raw + (' 23:59:59' if len(raw)==10 else '')).isoformat(' ',timespec='seconds')
        except ValueError:
            raise ValueError('请选择有效的起止时间') from None
        if end < start:
            raise ValueError('结束时间不能早于开始时间')
    if period=='all':
        start=end=''
    size = int(p.get('size') or 20)
    return dict(range=period,start=start,end=end,kind=str(p.get('kind') or ''),
                status=str(p.get('status') or ''),q=str(p.get('q') or '').strip()[:240],
                group=bool(p.get('group',True)),merge=bool(p.get('merge',True)),
                asc=bool(p.get('asc',False)),page=max(1,int(p.get('page') or 1)),
                size=size if size in (10,20,50,100) else 20)


def _rows(db,p):
    clauses, args = [], []
    if p['start']:
        clauses += ['at>=?', 'at<=?']
        args += [p['start'],p['end']+'.999']
    for field in ('kind','status'):
        if p[field]:
            clauses.append(field+'=?')
            args.append(p[field])
    if p['q']:
        fields = ('name','summary','task','batch','step','details','kind','status','id')
        clauses.append('('+' OR '.join('instr(lower('+f+'), lower(?))>0' for f in fields)+')')
        args += [p['q']]*len(fields)
    condition = ' WHERE '+' AND '.join(clauses) if clauses else ''
    direction = 'ASC' if p['asc'] else 'DESC'
    sql = f'SELECT {_FIELDS} FROM log_events{condition} ORDER BY at {direction}, id {direction}'
    for data in db.execute(sql,args):
        yield _unpack(data)


def _unpack(row):
    event = dict(zip(_FIELDS.split(','),row))
    event['details'] = json.loads(event['details'])
    return event


def _group(rows,p):
    groups, batches = [], {}
    previous = None
    for r in rows:
        if p['group'] and r['batch']:
            key = (r['batch'],r['kind'])
            if key not in batches:
                batches[key] = []
                groups.append(batches[key])
            batches[key].append(r)
            previous = None
            continue
        key = tuple(r[k] for k in ('kind','status','summary','task','batch','name','step'))
        if p['merge'] and previous==key and r['kind']!='任务执行':
            groups[-1].append(r)
        else:
            groups.append([r])
        previous = key
    return groups


def _status(rows):
    statuses = {r['status'] for r in rows}
    for state in ('待核实','部分发出','未发出','发送失败','失败','定位失败','需关注','已错过','已跳过'):
        if state in statuses:
            return state
    return rows[-1]['status']


def _index(r):
    index = r['details'].get('index')
    if index is None:
        hit = re.fullmatch(r'第\s*(\d+)\s*条',r['step'])
        if hit:
            index = hit.group(1)
    return str(index) if index is not None else None


def _brief(rows):
    # Each piece can have both a submit and a verification event. Count the
    # terminal outcome once; a task-level summary must not count as a message.
    outcomes = {}
    for r in rows:
        index = _index(r)
        if index is not None and r['status'] in ('已发出','待核实','未发出','已跳过','已提交','失败'):
            outcomes[(r['name'],r['task'],str(index))] = r['status']
    if outcomes:
        return '，'.join(f'{count} 条{state}' for state,count in Counter(outcomes.values()).items())
    return rows[-1]['summary']


def _compact(r):
    return {**{k:v for k,v in r.items() if k!='details'},
            'duration':r['details'].get('duration_ms'),
            'description':str(r['details'].get('description') or '')}


def _summarize(group,p,limits):
    rows = group if p['asc'] else group[::-1]
    first,last = rows[0],rows[-1]
    uid = str(first['id'])
    item = dict(_compact(first),key=uid,first=first['at'],last=last['at'],count=len(rows),
                status=_status(rows),mode='single')
    if len(rows)==1:
        return item
    limit = max(6,min(len(group),int(limits.get(uid,6))))
    if not (p['group'] and first['batch']):
        times = [r['details'].get('duration_ms') for r in rows]
        times = [t for t in times if isinstance(t,(int,float)) and t>=0]
        elapsed = (_date(last['at'])-_date(first['at'])).total_seconds() if first['at'] else 0
        return dict(item,mode='repeat',events=[_compact(r) for r in group[:limit]],
                    interval=round(elapsed/(len(rows)-1),2),
                    avg=round(sum(times)/len(times),1) if times else None)
    people = {}
    for row in rows:
        people.setdefault(row['name'],[]).append(row)
    item.update(mode='batch' if first['kind']=='任务执行' else 'set',
                description=_brief(rows),branches=[])
    for i,(name,events) in enumerate(people.items()):
        key = f'{uid}-{i}'
        take = max(12,min(len(events),int(limits.get(key,12))))
        item['branches'].append(dict(key=key,name=name,summary=_brief(events),status=_status(events),
                                     count=len(events),events=[_compact(e) for e in events[:take]]))
    if first['kind']=='任务执行':
        item['summary'] = first['details'].get('batch_title') or (
            ' · '.join(str(v) for v in (first['details'].get('planned'), first['details'].get('trigger'),
                                       first['details'].get('preset')) if v) or '任务执行批次')
        item['name'] = ''
    return item


def _detail(db,record_id):
    row = db.execute(f'SELECT {_FIELDS} FROM log_events WHERE id=?',(record_id,)).fetchone()
    if not row:
        return None
    event = _unpack(row)
    trace = [event]
    if event['batch']:
        trace = [_unpack(r) for r in db.execute(
            f'SELECT {_FIELDS} FROM log_events WHERE batch=? AND task=? AND name=? AND kind=? ORDER BY at,id',
            tuple(event[k] for k in ('batch','task','name','kind')))]
    result = dict(event,trace=[_compact(r) for r in trace])
    merged, messages = {}, {}
    for r in trace:
        d = r['details']
        merged.update({k:v for k,v in d.items() if k in ('trigger','planned','preset','version') and v})
        if isinstance(d.get('messages'),list):
            for i,msg in enumerate(d['messages'],1):
                fields = msg if isinstance(msg,dict) else {'text':str(msg)}
                messages.setdefault(str(i),{}).update(fields)
        idx = _index(r)
        if idx is not None:
            line = messages.setdefault(idx,{})
            if d.get('message'):
                line['text'] = d['message']
            line.update(status=r['status'],time=r['at'][11:19] if r['status']!='已跳过' else '')
    result['details'] = {**merged,**event['details']}
    result['messages'] = [dict(m,index=k) for k,m in sorted(messages.items(),
                          key=lambda it: int(it[0]) if it[0].isdecimal() else 0)]
    if len(trace)>1 and trace[0]['at'] and trace[-1]['at']:
        result['elapsed'] = round((_date(trace[-1]['at'])-_date(trace[0]['at'])).total_seconds()*1000)
    return result


def query(db,params=None):
    raw = params or {}
    p = _params(raw)
    groups = _group(_rows(db,p),p)
    count = len(groups)
    pages = max(1, (count+p['size']-1)//p['size'])
    p['page'] = min(pages,p['page'])
    offset = (p['page']-1)*p['size']
    limits = raw.get('limits') or {}
    def choices(column, predefined):
        return list(dict.fromkeys([*predefined,*(r[0] for r in db.execute(
            f'SELECT DISTINCT {column} FROM log_events ORDER BY {column}'))]))
    return dict(params=p,updated=datetime.now().strftime('%H:%M:%S'),total=sum(map(len,groups)),
                groups=count,pages=pages,kinds=choices('kind',_KINDS),statuses=choices('status',_STATUSES),
                rows=[_summarize(g,p,limits) for g in groups[offset:offset+p['size']]],
                detail=_detail(db,int(raw['detail'])) if raw.get('detail') else None)


def _csv_cell(value):
    # CSV readers may execute formulas even when a text field was quoted.
    text = str(value)
    return "'"+text if text.lstrip().startswith(('=','+','-','@')) or text.startswith(('\t','\r','\n')) else text


def export(db,params,path):
    """Write every matching original event, irrespective of page and folding."""
    p = _params(params)
    count = 0
    with open(path,'w',encoding='utf-8-sig',newline='') as out:
        writer = csv.writer(out)
        writer.writerow(['记录编号','发生时间','日志种类','日志内容','执行结果','批次编号','任务编号','发送对象','执行步骤','详情'])
        for r in _rows(db,p):
            r['details'] = json.dumps(r['details'],ensure_ascii=False)
            writer.writerow([_csv_cell(r[k]) for k in _FIELDS.split(',')])
            count += 1
    return count
