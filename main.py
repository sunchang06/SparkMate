from accounts import probe, login_label, batch_add
from contextlib import nullcontext
from login_view import LoginWindow, login_step, release_login
from messages_ui import Inbox,InlineChat
from streak_status import read_streak
from native_chat import NativeSession
from runtime_core import RuntimeCore
from collections import deque
from browser import Browser
from embedded import Embedded,BeforeSendError
from collections import Counter
import sqlite3,os,threading,queue,datetime as dt,time
from pathlib import Path
from adapters import MissingSticker

DRAFT_WAIT_SECONDS=60
def connect(path):
    db=sqlite3.connect(path)
    db.executescript("""
    create table if not exists jobs(id text primary key,app text,name text,hm text,msg text,mode text,unique(app,name,hm));
    create table if not exists history(id text,day text,primary key(id,day));
    create table if not exists logs(t text,event text);
    """)
    return db
def due(db,now):
    for job in db.execute("select * from jobs where app='抖音' and hm=? and mode in ('提醒','自动发送')",(now.strftime('%H:%M'),)).fetchall():
        with db:
            added=db.execute('insert or ignore into history values(?,?)',(job[0],now.date().isoformat())).rowcount
        if added:yield job

def options(db, app='抖音'):
    return db.execute("select first,alt,policy from prefs where app='抖音'").fetchone() or ('[续火花]','','仅主消息')

def resolve(job,pref,date):
    first,alt,policy=pref
    msg=job[4]
    if msg==first and alt and policy=='每日轮换':
        choices=[first]+alt.split('|')
        msg=choices[date.toordinal()%len(choices)]
    backup=alt.split('|')[0] if policy=='表情不可用时备选' and msg=='[续火花]' else ''
    return (*job[:4],msg,job[5]),backup

def dy_outcome(action,job,error=None):
    """Only the embedded sender knows whether an unsuccessful submit was attempted."""
    if not job or job[1]!='抖音':return None
    if action=='test':return '定位失败' if error is not None else '定位通过'
    if action!='send':return None
    if error is None:return '已发出'
    return '未发出' if isinstance(error,(BeforeSendError,MissingSticker)) else '待核实'

def worker(tasks,results,home,host=None,gate=None,session=None):
    dy=Embedded(host)
    if session is None:session=NativeSession()
    while True:
        action,job,backup=tasks.get()
        if action=='exit':
            dy.close()
            return
        if action=='release':
            try:
                with gate if gate is not None else nullcontext():session.release(dy)
            except BeforeSendError:
                # The next probe or dispatch must successfully release it first.
                pass
            continue
        try:
            if not job or job[1]!='抖音' or action not in ('view','test','send'):
                raise BeforeSendError('不支持该任务')
            _,_,name,_,msg,_=job
            with gate if gate is not None else nullcontext():
                dy.open(home)
                if action=='view':
                    dy.cancel_search=backup.is_set if isinstance(backup,threading.Event) else None
                    try:status=session.open(dy,name)
                    finally:dy.cancel_search=None
                else:
                    session.release(dy)
                    prefix=''
                    try:
                        dy.run(name,msg,action=='test')
                    except MissingSticker:
                        if not backup:raise
                        dy.run(name,backup,action=='test')
                        prefix='表情不可用，改用备选文字 · '
                    status=prefix+('仅测试定位，未发送消息' if action=='test' else '私信页已显示新消息，送达情况请在抖音核实')
            results.put((job,status,False,dy_outcome(action,job)))
            del status
        except Exception as exc:
            detail=next((line.strip() for line in str(exc).splitlines() if line.strip()),type(exc).__name__)
            results.put((job,detail[:145],True,dy_outcome(action,job,exc)))

def main(home):
    import tkinter as tk
    from tkinter import ttk,messagebox as mb
    from task_ui import BG,INK,MUTED,ACCENT,NAV,PAPER,FONT,setup,button,brand,nav_entry,Portraits,TaskTable
    from batch_dialog import open_batch_dialog
    root=tk.Tk()
    root.title('SparkMate   ·   抖音火花助手')
    root.geometry(f'{min(1260,root.winfo_screenwidth()-32)}x{min(838,root.winfo_screenheight()-90)}')
    root.minsize(1090,650)
    setup(root)
    portraits=Portraits(root)
    db=connect(home/'tasks.db')
    # Only production databases start the native timer. Tests use :memory:.
    core=root.spark_core=RuntimeCore(enabled=bool(db.execute('pragma database_list').fetchone()[2])
                                     and os.getenv('SPARKMATE_SMOKE')!='1')
    class Results(queue.Queue):
        def put(self,item,*args,**kwargs):
            super().put(item,*args,**kwargs)
            try:root.after(0,drain_results)
            except (tk.TclError,RuntimeError):pass
    tasks,results=queue.Queue(),Results()


    active=set()
    db.executescript("create table if not exists states(id text,day text,s text, primary key(id,day));create table if not exists texts(body text primary key);")
    db.execute('create table if not exists prefs(app text primary key,first text,alt text,policy text)')
    side=tk.Frame(root,bg=NAV,width=185)
    side.pack(side='left',fill='y')
    side.pack_propagate(False)
    brand(side)
    body=tk.Frame(root,bg=BG)
    body.pack(side='left',expand=True,fill='both')
    gate=threading.Lock()
    session=NativeSession()
    login=LoginWindow(root,lambda:check_now())
    host=Browser(login.frame,home/'WebView2',os.getenv('SPARKMATE_WEB_TEST')=='1')
    th=threading.Thread(target=worker,args=(tasks,results,home,host,gate,session),daemon=True)
    th.start()
    page=tk.StringVar(value='首页')
    def row(bg=BG):
        f=tk.Frame(body,bg=bg)
        f.pack(fill='x',padx=20,pady=5)
        return f
    def label(f,t,size=10):
        tk.Label(f,text=t,bg=f['bg'],fg=INK,font=(FONT,size)).pack(side='left',padx=5)
    def btn(f,t,cmd,primary=False):
        return button(f,t,cmd,primary)
    top=row()
    title=tk.Label(top,font=(FONT,19,'bold'),bg=BG,fg=INK)
    title.pack(side='left',pady=(10,5))
    daylabel=tk.Label(top,bg=BG,fg=MUTED,font=(FONT,10))
    daylabel.pack(side='left',padx=14,pady=(13,4))
    new_button=button(top,'＋ 新建任务',lambda:new_job(),True,side='right',padx=19)
    view_tabs=tk.Frame(top,bg=BG)
    tab_controls={}
    for key,caption in (('续火花','定时任务'),('消息会话','消息会话')):
        control=tk.Button(view_tabs,text=caption,padx=16,pady=7,bd=0,relief='flat',cursor='hand2',
                          activebackground='#CBECE6',activeforeground=ACCENT,command=lambda k=key:show(k))
        control.pack(side='left',padx=(0,2))
        tab_controls[key]=control
    clock=tk.StringVar()
    tk.Label(side,textvariable=clock,bg=NAV,fg='#A4D5CE',font=('Segoe UI',11)).pack(side='bottom',pady=24)
    stats=row(PAPER)
    numbers=[]
    for i,(key,col) in enumerate(zip(['今日任务','已完成','待执行','需关注'],[INK,ACCENT,'#365E88','#B4542D'])):
        if i:tk.Frame(stats,bg='#E0EAED',width=1).pack(side='left',fill='y',pady=17)
        c=tk.Frame(stats,bg=PAPER)
        c.pack(side='left',expand=True,fill='x',padx=20,pady=10)
        tk.Label(c,text=key,bg=PAPER,fg=MUTED,font=(FONT,10)).pack(side='left',padx=6)
        v=tk.StringVar(value='0')
        numbers.append(v)
        tk.Label(c,textvariable=v,bg=PAPER,fg=col,font=('Segoe UI',21,'bold')).pack(side='right',padx=7)
    accounts=row(PAPER)
    dytext=tk.StringVar(value='抖音 · 正在检查')
    badge=tk.Label(accounts,textvariable=dytext,bg=PAPER,fg=INK,font=(FONT,10,'bold'))
    badge.pack(side='left',padx=(15,10),pady=11)
    syncinfo=tk.StringVar(value='正在后台恢复抖音会话')
    tk.Label(accounts,textvariable=syncinfo,bg=PAPER,fg=MUTED,anchor='w',width=1).pack(side='left',padx=6,fill='x',expand=True)
    login_button=button(accounts,'登录抖音',lambda:start_login(),True,side='right')
    button(accounts,'刷新好友和会话',lambda:check_now(),side='right')
    section=row()
    list_title=tk.StringVar(value='任务列表')
    tk.Label(section,textvariable=list_title,font=(FONT,13,'bold'),bg=BG,fg=INK).pack(side='left',padx=(0,12))
    search_text=tk.StringVar()
    filter_mode=tk.StringVar(value='全部方式')
    filters=ttk.Combobox(section,textvariable=filter_mode,width=9,state='readonly',values=('全部方式','自动发送','提醒','暂停'))
    filters.pack(side='right',padx=(7,0))
    search_input=ttk.Entry(section,width=18,textvariable=search_text)
    search_input.pack(side='right')
    tk.Label(section,text='搜索',bg=BG,fg=MUTED).pack(side='right',padx=6)
    note=row()
    default_hint='勾选头像左侧的方框可批量编辑，双击任务可单独修改。'
    hint=tk.Label(note,text=default_hint,width=1,anchor='w',bg=BG,fg=MUTED)
    hint.pack(side='left',fill='x',expand=True,padx=1)
    manual_result=[default_hint,MUTED]
    manual_pending=False
    last_receipt=None
    conversation=None
    pending_view=None
    cancel_search=threading.Event()
    receipt_button=button(note,'查看这次会话',lambda:open_messages(last_receipt),side='right',padx=10)
    receipt_button.pack_forget()
    def update_hint():
        hint.configure(text=manual_result[0],fg=manual_result[1])
        if last_receipt and not manual_pending:
            receipt_button.pack(side='right',padx=4)
        else:receipt_button.pack_forget()
    editor=row(PAPER)
    edit1=f=tk.Frame(editor,bg=PAPER)
    f.pack(fill='x',padx=11,pady=(10,2))
    app,name,hm,msg,mode=[tk.StringVar(value=x) for x in ('抖音','', '20:00','[续火花]','提醒')]
    label(f,'对象')
    recipients=[]
    portrait_label=tk.Label(f,bg=PAPER,image=portraits.fallback)
    portrait_label.pack(side='left',padx=(2,5))
    targetbox=ttk.Entry(f,textvariable=name,width=15)
    targetbox.pack(side='left',ipady=4)
    def update_portrait(*args):
        photo=portraits.group(app.get(),recipients or [name.get().strip()])
        portrait_label.configure(image=photo)
        portrait_label.photo=photo
    def reset_targets(*args):
        recipients.clear()
        targetbox.configure(state='normal')
        update_portrait()
    name.trace_add('write',reset_targets)
    app.trace_add('write',update_portrait)
    def set_targets(values):
        name.set(values[0] if len(values)==1 else f'已选 {len(values)} 个对象')
        if len(values)>1:
            recipients.extend(values)
            targetbox.configure(state='readonly')
            update_portrait()

    btn(f,'选择对象',lambda:picker(),True)
    label(f,'时间')
    ttk.Entry(f,textvariable=hm,width=7).pack(side='left',ipady=4)
    label(f,'方式')
    ttk.Combobox(f,textvariable=mode,values=['提醒','自动发送','暂停'],state='readonly',width=10).pack(side='left',ipady=4)
    cache={}
    recent_details={}
    pending_friends=[None]
    def friend_label():
        data=cache.get(('抖音','通讯录'))
        return data.summary() if data is not None else '暂未识别好友通讯录'
    contact_window=None
    def picker():
        nonlocal contact_window
        if contact_window and contact_window.winfo_exists():
            contact_window.destroy()
        dest=app.get()
        win=contact_window=tk.Toplevel(root)
        win.title('选择抖音好友')
        win.geometry(f'650x{min(690,max(520,root.winfo_screenheight()-140))}')
        win.minsize(605,430)
        win.configure(bg='#eff3f7')
        win.transient(root)
        win.grab_set()
        query=tk.StringVar()
        info=tk.StringVar()
        source=tk.StringVar(value='通讯录')
        def strip():
            box=tk.Frame(win,bg='#eff3f7')
            box.pack(fill='x',padx=16,pady=6)
            return box
        bar=strip()
        label(bar,dest,13)
        def read(src):
            sync_selection()
            source.set(src)
            fill()
            if (dest,src) in cache:
                info.set(friend_label() if src=='通讯录' else f'最近会话 {len(cache[dest,src])} 项，可能包含群聊')
            elif src=='最近会话' and recent_issue:
                info.set(recent_issue)
            elif checking:
                info.set('正在同步好友和最近会话…')
            elif state=='out':
                info.set('请先返回首页登录抖音，登录后将自动同步')
            else:
                info.set('正在同步好友和最近会话…')
                check_now()
        btn(bar,'好友列表',lambda:read('通讯录'),True)
        btn(bar,'最近会话',lambda:read('最近会话'))
        def refresh_dy():
            check_now()
            info.set('正在重新同步好友和最近会话…')
        btn(bar,'重新同步',refresh_dy)
        bar=strip()
        label(bar,'搜索')
        search=ttk.Entry(bar,textvariable=query)
        search.pack(side='left',fill='x',expand=True,ipady=5)
        tk.Label(win,textvariable=info,wraplength=545,bg='#eff3f7',fg='#176c70',justify='left').pack(anchor='w',padx=20)
        bottom=strip()
        from avatar_list import AvatarList
        items=AvatarList(win)
        scroll=ttk.Scrollbar(win,command=items.yview)
        scroll.pack(side='right',fill='y',padx=(0,16),pady=10)
        items.configure(yscrollcommand=scroll.set)
        items.pack(fill='both',expand=True,padx=(18,0),pady=10)
        shown=[]
        chosen=set(recipients or ([name.get()] if name.get().strip() else []))
        total=tk.StringVar()
        def count():
            total.set(f'已选 {len(chosen)} 项')
        def sync_selection(event=None):
            current=set(items.curselection())
            for i,(value,n) in enumerate(shown):
                if i in current and n==1:chosen.add(value)
                else:
                    chosen.discard(value)
                    if i in current and n!=1:
                        items.selection_clear(i)
                        info.set('重名对象不能勾选，请设置唯一备注')
            count()
        def clear():
            chosen.clear();items.selection_clear(0,'end');count()
        def all_visible():
            for i,(v,n) in enumerate(shown):
                if n==1:items.selection_set(i)
            sync_selection()
        btn(bar,'全选结果',all_visible)
        btn(bar,'清空',clear)
        tk.Label(bottom,textvariable=total,bg=bottom['bg'],fg='#11766e').pack(side='right',padx=5)
        count()

        def fill(*args):
            shown.clear()
            items.delete(0,'end')
            values=cache.get((dest,source.get()))
            if source.get()=='通讯录' and values is None:
                values=pending_friends[0]
            counts=Counter(values or [])
            avatars=getattr(values,'avatars',{})
            needle=query.get().strip().casefold()
            for value in sorted(counts,key=str.casefold):
                if needle in value.casefold():
                    shown.append((value,counts[value]))
                    caption=value+('    · 重名，请改备注' if counts[value]>1 else '')
                    items.insert('end',caption,avatar=avatars.get(value) if counts[value]==1 else None)
                    if value in chosen and counts[value]==1:items.selection_set('end')
            count()
        def choose(event=None):
            if active:return info.set('正在读取，请稍后选择')
            if pending_friends[0] is not None and source.get()=='通讯录':
                return info.set('正在检查剩余好友和重名项，同步结束后即可确认')
            sync_selection()
            if not chosen:return info.set('请至少选择一个对象')
            for key in ('通讯录','最近会话'):
                if any(n>1 and v in chosen for v,n in Counter(cache.get((dest,key),[])).items()):
                    return info.set('选中对象存在同名，请先清空后重新选择')
            set_targets(sorted(chosen,key=str.casefold))
            win.destroy()
        def show_sync(message):
            sync_selection()
            position=items.yview()[0]
            fill()
            items.yview_moveto(position)
            if source.get()=='通讯录':info.set(message)
            else:info.set(recent_issue or f'最近会话 {len(cache.get((dest,"最近会话"),[]))} 项，可能包含群聊')
        win.sync_dy=show_sync
        btn(bottom,'使用选中对象',choose,True)
        btn(bottom,'取消',win.destroy)
        label(bottom,'单击多选，搜索后保留已选项')
        query.trace_add('write',fill)
        items.bind('<<ListboxSelect>>',sync_selection)
        items.bind('<Return>',choose)
        win.bind('<Escape>',lambda e:win.destroy())
        read('通讯录')
    edit2=f=tk.Frame(editor,bg=PAPER)
    f.pack(fill='x',padx=11,pady=(3,10))
    label(f,'消息')
    ttk.Entry(f,textvariable=msg,width=37).pack(side='left',ipady=5,padx=4)
    task_frame=row(PAPER)
    tree=TaskTable(task_frame,portraits,lambda:edit_selected())
    table_scroll=ttk.Scrollbar(task_frame,command=tree.yview)
    table_scroll.pack(side='right',fill='y')
    tree.configure(yscrollcommand=table_scroll.set)
    tree.pack(fill='both',expand=True)
    empty=tk.Label(task_frame,bg=PAPER,fg=MUTED,font=(FONT,11))
    selection_text=tk.StringVar(value='已选 0 项')
    select_btn=button(section,'全选',tree.toggle_all,padx=8)
    tk.Label(section,textvariable=selection_text,bg=BG,fg=ACCENT,font=(FONT,10,'bold')).pack(side='left',padx=6)
    edit_id=[None]
    displayed={}
    batch_window=None
    def refresh_photos(roster):
        portraits.update(roster)
        tree.redraw_icons()
        update_portrait()
        if batch_window and batch_window.winfo_exists():
            batch_window.refresh_photos()
    def selection_changed(event=None):
        count=len(tree.selection())
        selection_text.set(f'已选 {count} 项')
        select_btn.configure(text='取消全选' if count and count==len(tree.targets) else '全选')
        tree.redraw_icons()
        batch_button.configure(state='normal' if count else 'disabled',
                               bg=ACCENT if count else '#DDE8EB',disabledforeground='#607A85',
                               cursor='hand2' if count else 'arrow')
        for item in single_actions:
            item.configure(state='normal' if count==1 else 'disabled')
        view_button.configure(bg=ACCENT if count==1 else '#DDE8EB',disabledforeground='#607A85',
                              cursor='hand2' if count==1 else 'arrow')
        save_button.configure(state='normal' if count==1 and tree.selection()[0]==edit_id[0] else 'disabled')
    def batch_saved(changes):
        nonlocal last_receipt
        last_receipt=None
        if any(before[0]==edit_id[0] for before,after in changes):
            edit_id[0]=None
            name.set('')
        text=f'已更新 {len(changes)} 项任务'
        log(text)
        manual_result[:]=[text,ACCENT]
        update_hint()
        refresh()
    def edit_batch():
        nonlocal batch_window
        if active:return mb.showinfo('批量编辑','正在执行其他操作，请稍后再试。')
        ids=tree.selection()
        if not ids:return mb.showinfo('批量编辑','请先勾选需要修改的任务。')
        batch_window=open_batch_dialog(root,db,[displayed[i] for i in ids],lambda:bool(active),batch_saved,portraits.get)
    batch_button=button(section,'批量编辑',edit_batch,True,padx=13)
    single_actions=[]
    def mark(j,status):
        with db:db.execute('insert or replace into states values(?,?,?)',(j[0],dt.date.today().isoformat(),status))
        refresh()
    def refresh():
        today=dt.date.today().isoformat()
        states=dict(db.execute('select id,s from states where day=?',(today,)))
        counts=[0,0,0,0]
        rows=[]
        displayed.clear()
        plans=[]
        pref=options(db)
        today_date=dt.date.today()
        needle=search_text.get().strip().casefold()
        method=filter_mode.get()
        for i,a,n,h,m,k in db.execute("select * from jobs where app='抖音' order by hm,name"):
            st='已暂停' if k=='暂停' else states.get(i,'已错过' if h<time.strftime('%H:%M') else '等待')
            if k!='暂停':
                plans.append((i,h))
                counts[0]+=1
                counts[1]+=st in ('已提醒','已执行','已发出')
                counts[2]+=st=='等待'
                counts[3]+=st in ('待核实','未发出','已错过')
            if method!='全部方式' and method!=k:continue
            actual,_=resolve((i,a,n,h,m,k),pref,today_date)
            if needle and needle not in ' '.join((n,a,h,m,actual[4],k,st)).casefold():continue
            displayed[i]=(i,a,n,h,m,k)
            rows.append((i,a,n,h,actual[4],k,st))
        core.load_schedule(plans)
        tree.replace(rows)
        list_title.set(f'任务列表  {len(rows)}')
        if rows:empty.place_forget()
        else:
            empty.configure(text='没有符合条件的任务，试试其他关键词或执行方式。' if needle or method!='全部方式' else '还没有任务，点击右上角「新建任务」开始。')
            empty.place(relx=.5,rely=.57,anchor='center')
        selection_changed()
        for v,x in zip(numbers,counts):v.set(x)
        if conversation:inbox.update_header()
    def selected():
        if len(tree.selection())!=1:return
        return db.execute("select * from jobs where id=? and app='抖音'", tree.selection()).fetchone()
    def load(event):
        job=selected()
        if job:
            for v,x in zip((app,name,hm,msg,mode),job[1:]):v.set(x)
    tree.bind('<<TreeviewSelect>>',selection_changed)
    def filter_changed(*args):
        refresh()
        tree.yview_moveto(0)
    search_text.trace_add('write',filter_changed)
    filter_mode.trace_add('write',filter_changed)
    def save(edit):
        old=selected() if edit else None
        if edit and (not old or old[0]!=edit_id[0]):return mb.showinfo('修改','请双击要修改的任务，或勾选后使用批量编辑。')
        vals=[x.get().strip() for x in (app,name,hm,msg,mode)]
        import re
        if not all(vals) or not re.fullmatch('([01][0-9]|2[0-3]):[0-5][0-9]',vals[2]) or any(ord(c)<32 for c in vals[3]):
            return mb.showerror('检查输入','请填写完整，使用单行消息，时间如 08:05')
        targets=list(recipients) or [vals[1]]
        if edit and len(targets)>1:return mb.showinfo('多选对象','点击“添加任务”将每个对象保存为独立任务。修改单条任务时请选择一个对象。')
        if '续火花' in targets and vals[3]=='[续火花]':return mb.showerror('名称冲突','请为好友设置唯一备注')
        display='、'.join(targets)
        if mode.get()=='自动发送' and not mb.askyesno('启用每日发送',f'每天 {vals[2]} 向 {vals[0]} 的 {len(targets)} 个对象发送：{display}\n以下消息？\n{vals[3]}\n\n同名会话可能误发，平台可能限制账号。当前分钟的任务会立即触发。'):return
        try:
            with db:
                if old:db.execute("update jobs set app=?,name=?,hm=?,msg=?,mode=? where id=? and app='抖音'", (*vals,old[0]))
                else:added=batch_add(db,vals[0],targets,*vals[2:])
        except sqlite3.IntegrityError:return mb.showerror('重复','同一目标同一分钟已有任务')
        if not edit:
            search_text.set('')
            filter_mode.set('全部方式')
        refresh()
        if not edit:
            if added:tree.selection_set(added[0]);tree.see(added[0])
            info=f'已添加 {len(added)} 项任务，跳过 {len(targets)-len(added)} 项重复任务'
            log(info)
            if len(targets)>1 or not added:mb.showinfo('添加任务',info)
            if added:name.set('')
    btn(f,'添加任务',lambda:save(False),True)
    save_button=btn(f,'保存修改',lambda:save(True))
    btn(f,'续火花表情',lambda:msg.set('[续火花]'))
    actions=f=row()
    def remove():
        j=selected()
        if j and mb.askyesno('删除',f'删除 {j[2]} 的 {j[3]} 任务？'):
            with db:db.execute("delete from jobs where id=? and app='抖音'", (j[0],))
            refresh()
    def log(t):
        stamp=time.strftime('%m-%d %H:%M:%S')
        with db:db.execute('insert into logs values(?,?)',(stamp,t))
        lines.insert(0,stamp+'   '+t)
    def submit(action,j,manual=False):
        nonlocal manual_pending
        if active:
            log((j[2] if j else '登录')+'  正在执行其他操作，本次跳过')
            return
        if conversation:conversation.close()
        manual_pending=manual and j[1]=='抖音'
        if manual_pending:
            manual_result[:]=['正在测试定位…' if action=='test' else '正在发送，请勿重复操作…','#176c70']
            update_hint()
        active.add(action)
        if j:j,backup=resolve(j,options(db,j[1]),dt.date.today())
        else:backup=''
        tasks.put((action,j,backup))
    def start_login():
        if active:return mb.showinfo('登录抖音','请等待当前操作结束。')
        if conversation:conversation.close()
        login.show()
    def finish_view():
        nonlocal conversation,pending_view
        cancel_search.set()
        conversation=None
        pending_view=None
        tasks.put(('release',None,''))
    def open_messages(job):
        nonlocal conversation,pending_view
        if not job:return
        if state=='out' or login.visible:
            start_login()
            return
        def ambiguous():
            return any(cache.get(('抖音',src),[]).count(job[2])>1 for src in ('通讯录','最近会话'))
        if ambiguous():
            return mb.showwarning('查看消息','会话有重名，请先在抖音设置唯一备注。')
        if 'view' in active and page.get()=='消息会话' and conversation:
            pending_view=job
            if job[2]!=conversation.name:cancel_search.set()
            inbox.message('正在切换会话',job[2])
            return
        if active:
            return mb.showinfo('查看消息','正在执行其他操作，请完成后再查看。')
        if page.get()!='消息会话':show('消息会话')
        if conversation and conversation.name==job[2] and conversation.showing:return
        def reload_chat(initial=False):
            if active or not conversation:return
            if ambiguous():
                conversation.show_error('会话有重名，请先在抖音设置唯一备注。')
                return
            if not initial:conversation.loading()
            active.add('view')
            cancel_search.clear()
            tasks.put(('view',job,cancel_search))
        conversation=InlineChat(inbox,login,host,job[2],reload_chat,finish_view,previous=conversation)
        reload_chat(initial=True)
    def manual(test):
        j=selected()
        if not j:return mb.showinfo('选择任务','请先在表格中选择已保存的任务')
        if test:return submit('test',j,manual=True)
        actual,alt=resolve(j,options(db,j[1]),dt.date.today())
        preview=actual[4]+('（表情不可用时改发：'+alt+'）' if alt else '')
        if mb.askyesno('立即发送',f'向 {j[1]} · {j[2]} 发送？\n{preview}\n此操作独立于定时任务，不取消今天的计划。'):submit('send',j,manual=True)
    single_actions.append(btn(f,'编辑',lambda:edit_selected()))
    view_button=btn(f,'查看消息',lambda:open_messages(selected()),True)
    single_actions.extend([
        view_button,
        btn(f,'测试定位（不发送）',lambda:manual(True)),
        btn(f,'立即发送一次',lambda:manual(False)),
        button(f,'删除任务',remove,danger=True)])
    def pause():
        if not mb.askyesno('全部暂停','暂停所有后续任务，并取消排队中的任务？正在执行的操作不受影响。'):return
        with db:
            db.execute("update jobs set mode='暂停' where app='抖音'")
            db.execute("update states set s='已取消' where s='排队中' and id in (select id from jobs where app='抖音')")
        waiting.clear()
        refresh()
        log('已暂停后续计划，执行中的操作不受影响')
    button(f,'全部暂停',pause,side='right')
    lines=tk.Listbox(body,height=6,bg='white',fg='#223854',highlightthickness=0,bd=6,relief='flat')
    library=row()
    template=tk.StringVar()
    ttk.Entry(library,textvariable=template,width=40).pack(side='left',ipady=5)
    texts=tk.Listbox(body,bg='white',fg='#243954',bd=0,exportselection=False)
    def templates(action):
        val=template.get().strip()
        if action=='add' and val:
            with db:db.execute('insert or ignore into texts values(?)',(val,))
        if action in ('del','use') and texts.curselection():
            val=texts.get(texts.curselection()[0])
            if action=='use':
                new_job()
                msg.set(val)
                return
            with db:db.execute('delete from texts where body=?',(val,))
        texts.delete(0,'end')
        for x, in db.execute('select body from texts'):texts.insert('end',x)
    btn(library,'收藏文案',lambda:templates('add'),True)
    btn(library,'用于新任务',lambda:templates('use'))
    btn(library,'删除选中',lambda:templates('del'))
    templates('')
    settings=row()
    fields={}
    for platform in ('抖音',):
        card=tk.Frame(settings,bg='white')
        card.pack(fill='x',pady=5)
        label(card,platform,12)
        first,alt,policy=fields[platform]=[tk.StringVar(value=x) for x in options(db,platform)]
        grid=tk.Frame(card,bg='white')
        grid.pack(side='left',padx=12,pady=10)
        for i,(key,var) in enumerate([('主消息',first),('备选消息',alt)]):
            tk.Label(grid,text=key,bg='white').grid(row=i,column=0,padx=6)
            ttk.Entry(grid,textvariable=var,width=42).grid(row=i,column=1,pady=3,ipady=3)
        choices=['仅主消息','每日轮换','表情不可用时备选']
        ttk.Combobox(card,textvariable=policy,state='readonly',values=choices,width=19).pack(side='left',padx=7)
    def storeprefs():
        data={k:[v.get().strip() for v in vs] for k,vs in fields.items()}
        count=0
        for k,(first,alt,policy) in data.items():
            if not first or (policy!='仅主消息' and not alt) or (alt and any(not x.strip() or x.strip()=='[续火花]' for x in alt.split('|'))) or (policy=='表情不可用时备选' and first!='[续火花]') or any(ord(c)<32 for c in first+alt):
                return mb.showerror('检查设置',k+' 请填写对应主消息和非空备选文字。表情备选模式要求主消息为 [续火花]。')
            count+=db.execute('select count(*) from jobs where app=? and msg in (?,?)',(k,options(db,k)[0],first)).fetchone()[0]
        if not mb.askyesno('保存设置',f'同时更新与原默认消息相同的任务。新策略可能影响 {count} 条任务，包含自动发送。继续吗？'):return
        with db:
            for k,(first,alt,policy) in data.items():
                old=options(db,k)[0]
                if first:db.execute('update jobs set msg=? where app=? and msg=?',(first,k,old))
                db.execute('insert or replace into prefs values(?,?,?,?)',(k,first,'|'.join(x.strip() for x in alt.split('|')),policy))
        refresh()
        mb.showinfo('设置','消息设置已保存')
    tk.Label(settings,text='多条备选文字用 | 隔开。每日轮换包括主消息。表情不可用时只用第一条备选，结果不明不重发。',bg=settings['bg'],fg='#39526a').pack(anchor='w',pady=6)
    savebar=tk.Frame(settings,bg=settings['bg'])
    savebar.pack(fill='x')
    btn(savebar,'保存消息设置',storeprefs,True)
    btn(savebar,'恢复抖音主消息为原生表情',lambda:fields['抖音'][0].set('[续火花]'))
    tk.Label(settings,bg=settings['bg'],fg='#243954',justify='left',text='每天按电脑时间执行。请保持电脑开机、桌面解锁，错过不补发。\n\n抖音  ·  登录后自动同步好友和最近会话，两份名单分开显示。\n[续火花] 代表原生表情。可在上方设置表情无法使用时的备选文字。\n选中任务后点击「查看消息」可打开抖音原生会话，可输入文字、选择表情并发送。\n\n自动操作可能误发或导致账号受限。请先测试定位，执行期间不要操作桌面。\n任务、日志和登录信息仅保存在本机，请勿分享数据目录。').pack(anchor='w',pady=24)
    btn(settings,'打开数据目录',lambda:os.startfile(str(home)))
    btn(settings,'暂停所有任务',pause)
    def conversation_plans(who):
        today=dt.date.today().isoformat()
        return [(h,k,'已暂停' if k=='暂停' else (s or ('已错过' if h<time.strftime('%H:%M') else '等待')))
                for h,k,s in db.execute("""select j.hm,j.mode,s.s from jobs j left join states s
                    on s.id=j.id and s.day=? where j.app='抖音' and j.name=? order by j.hm""",(today,who))]

    def create_for(who):
        if not who:return
        new_job()
        set_targets([who])

    def sync_inbox():
        recent=cache.get(('抖音','最近会话'))
        dup={n for n,count in Counter(cache.get(('抖音','通讯录'),())).items() if count>1}
        inbox.sync(recent,recent_details,dup,state,recent_issue)

    inbox=Inbox(body,portraits,lambda who:open_messages(('', '抖音',who,'','','查看')),create_for,conversation_plans)
    nav={}
    def show(tab):
        if tab=='消息会话' and page.get()==tab:
            inbox.redraw()
            return
        if conversation:conversation.close()
        page.set(tab)
        title.configure(text='任务总览' if tab=='首页' else '续火花' if tab in tab_controls else tab)
        if tab in tab_controls:
            daylabel.pack_forget()
            view_tabs.pack(side='left',padx=24,pady=(8,3))
            for k,b in tab_controls.items():
                b.configure(bg=ACCENT if k==tab else PAPER,fg=PAPER if k==tab else INK,
                            font=(FONT,10,'bold' if k==tab else 'normal'))
        else:
            view_tabs.pack_forget()
            daylabel.pack(side='left',padx=14,pady=(13,4))
        edit_id[0]=None
        tree.clear_selection()
        if search_text.get():search_text.set('')
        if filter_mode.get()!='全部方式':filter_mode.set('全部方式')
        update_hint()
        for key,paint in nav.items():paint(key==tab)
        for w in body.winfo_children():
            if w!=top:w.pack_forget()
        def place(w,stretch=False):
            w.pack(fill='both' if stretch else 'x',expand=stretch,padx=20,pady=7)
        if tab=='日志':place(lines,True)
        elif tab=='文案库':place(library);place(texts,True)
        elif tab=='设置':place(settings)
        elif tab=='消息会话':
            place(accounts)
            inbox.pack(fill='both',expand=True,padx=20,pady=(4,16))
            sync_inbox()
        else:
            if tab=='首页':place(stats)
            place(accounts)
            if tab!='首页':
                app.set('抖音')
                name.set('');msg.set(options(db,app.get())[0]);mode.set('提醒')
                place(editor)
            place(section)
            actions.pack(side='bottom',fill='x',padx=18,pady=(3,15))
            note.pack(side='bottom',fill='x',padx=21,pady=(5,3))
            task_frame.pack(fill='both',expand=True,padx=20,pady=(4,0))
            refresh()
    def new_job():
        show('续火花')
        tree.selection_remove(*tree.selection())
        hm.set((dt.datetime.now()+dt.timedelta(minutes=10)).strftime('%H:%M'))
    def edit_selected():
        j=selected()
        if j:
            show('续火花')
            edit_id[0]=j[0]
            tree.selection_set(j[0]);tree.focus(j[0]);tree.see(j[0])
            load(None);selection_changed()
    for glyph,tab in zip('\ue80f\ue945\ue8bd\ue8a5\ue81c\ue713',['首页','续火花','消息会话','文案库','日志','设置']):
        if tab in ('文案库','设置'):
            tk.Frame(side,bg='#2B4750',height=1).pack(fill='x',padx=21,pady=13)
        nav[tab]=nav_entry(side,tab,glyph,lambda k=tab:show(k))
    show('首页')
    waiting=deque()
    minute=['']
    updates=queue.Queue()
    progress_updates=queue.Queue()
    recent_updates=queue.Queue()
    next_deep=[0.]
    checking=False
    last=0.
    state='unknown'
    db.execute('create table if not exists remembered(platform text primary key)')
    remembered=db.execute("select 1 from remembered where platform='抖音'").fetchone() is not None
    next_open=[0.]
    next_health=0.
    recent_issue=''
    def check_now():
        nonlocal last
        if conversation:
            if 'view' in active:return
            conversation.close()
        last=next_open[0]=next_deep[0]=0.
        syncinfo.set('正在检查登录并同步好友和会话…')

    def inspect_account(allow,deep,signing,clear_mask):
        try:
            with gate:
                if active or conversation:
                    updates.put(('skip',None))
                    return
                dy=Embedded(host)
                session.release(dy)
                if clear_mask:release_login(dy)
                if signing:
                    result=(login_step(dy),None)
                else:
                    dy.publish_recent=recent_updates.put
                    result=probe(dy,allow,deep,lambda:bool(active) or login.visible or conversation is not None,progress_updates.put)
            updates.put(result)
        except Exception:
            updates.put(('unknown',None))

    def notify_picker(message):
        if contact_window and contact_window.winfo_exists():contact_window.sync_dy(message)

    def display_account(value):
        dytext.set('抖音 · '+login_label(value,remembered))
        badge.configure(fg={'in':'#08715e','out':'#b44926'}.get(value,'#765825'))
        if value=='in':
            login_button.pack_forget()
        elif not login_button.winfo_manager():
            login_button.pack(side='right',padx=4)

    def check_chat(win,request_yield):
        can_yield=None
        streak=None
        try:
            with gate:
                dy=Embedded(host)
                result=session.health(dy) if win.showing and win is conversation else 'closed'
                if request_yield and result=='ready':
                    can_yield=session.can_yield(dy)
                if result=='ready':streak=read_streak(dy,win.name)
        except Exception:result='changed'
        updates.put(('chat',(win,result,can_yield,streak)))

    def monitor():
        nonlocal state,checking,last,remembered,next_health,recent_issue
        if os.getenv('SPARKMATE_SMOKE')=='1':return
        now=time.monotonic()
        if not recent_updates.empty():
            while not recent_updates.empty():early=recent_updates.get()
            if not login.visible and not conversation and state!='out':
                cache['抖音','最近会话']=list(early)
                recent_details.clear()
                recent_details.update(getattr(early,'details',{}))
                recent_issue=''
                display_account('in')
                sync_inbox()
                syncinfo.set(f'已加载 {len(early)} 条会话，正在同步好友和头像')
                notify_picker('正在同步好友和头像')
        if not progress_updates.empty():
            while not progress_updates.empty():names=progress_updates.get()
            pending_friends[0]=names
            core.prepare(getattr(names,'avatars',{}).values())
            if names and ('抖音','通讯录') not in cache:refresh_photos(names)
            if names:
                expected=f' / {names.total}' if names.total is not None else ''
                progress=f'正在同步好友 · {len(names)}{expected} 人'
                notify_picker(progress)
                display_account('in')
                syncinfo.set(progress)
        while not updates.empty():
            status,names=updates.get()
            checking=False
            if status=='chat':
                win,health,can_yield,streak=names
                if win is conversation and win.showing and health=='ready' and streak is not None:
                    inbox.set_live(streak)
                if win is conversation and win.showing and can_yield is not None and waiting:
                    win.allow_schedule=can_yield
                    if not can_yield and win.wait_since is None:
                        win.wait_since=now
                        win.wait_for_draft(True)
                if win is conversation and win.showing and health!='ready':
                    if health in ('expired','close'):
                        win.close()
                        if health=='expired':
                            cache.clear()
                            recent_details.clear()
                            core.reset_photos()
                            refresh_photos(None)
                            state='out'
                            display_account('out')
                            sync_inbox()
                        last=0.
                    else:
                        win.show_error('会话已变化，已隐藏消息。请重新打开。')
                        tasks.put(('release',None,''))
                continue
            if status=='skip':
                last=0.
                continue
            if status in ('login_ready','login_wait'):
                if login.visible:login.render(status)
                else:login.needs_reset=True
                status='out'
            elif login.visible and status=='unknown':login.render('login_wait')
            old=state
            state=status
            if status=='in' and not remembered:
                with db:db.execute("insert or ignore into remembered values('抖音')")
                remembered=True
            display_account(status)
            if status!=old and status in ('in','out'):log('抖音 · '+login_label(status,remembered))
            interrupted=pending_friends[0] is not None and names is None
            pending_friends[0]=None
            if interrupted:
                next_deep[0]=next_open[0]=0
                notify_picker('本次同步中断，将自动重试')
            if status=='out':
                cache.clear()
                recent_details.clear()
                core.reset_photos()
                recent_issue=''
                refresh_photos(None)
                syncinfo.set('请登录抖音，登录后将自动同步好友和最近会话')
                if contact_window and contact_window.winfo_exists():contact_window.destroy()
                if conversation:conversation.close()
                sync_inbox()
                next_open[0]=next_deep[0]=0
            elif status=='in':
                if login.visible:login.hide()
                if names is not None:
                    roster=names.friends
                    previous=cache.get(('抖音','通讯录'))
                    if roster is not None and not (roster.reason and previous and len(previous)>len(roster)):
                        core.prepare(getattr(roster,'avatars',{}).values())
                        cache['抖音','通讯录']=roster
                        refresh_photos(roster)
                        note=roster.summary()
                    elif previous is not None:
                        note=f'本次好友同步未完成，保留上次 {len(previous)} 人'
                    else:
                        note=names.issue or '未识别到好友列表'
                    next_deep[0]=now+(180 if roster is not None and not roster.reason else 30)
                    recent_issue=getattr(names,'recent_issue','')
                    if recent_issue:
                        kept=cache.get(('抖音','最近会话'),[])
                        recent_note=recent_issue+(f'，保留 {len(kept)} 项' if kept else '')
                        next_deep[0]=min(next_deep[0],now+15)
                    else:
                        cache['抖音','最近会话']=list(names)
                        recent_details.clear()
                        recent_details.update(getattr(names,'details',{}))
                        core.prepare(x.get('avatar','') for x in recent_details.values())
                        recent_note=f'最近会话 {len(names)} 项'
                    sync_inbox()
                    syncinfo.set(f'{note}    {recent_note}    {time.strftime("%H:%M:%S")}')
                    notify_picker(note)
                    log(f'抖音 · {note}，{recent_note}')
                elif not cache.get(('抖音','通讯录')):
                    syncinfo.set('已登录，正在同步好友和最近会话')
                    if old!='in':check_now()
            else:
                syncinfo.set('暂未确认抖音状态，稍后自动重试')
                notify_picker('暂未确认登录或好友列表，稍后自动重试')
        if active or checking:return
        if conversation:
            if conversation.showing and now>=next_health:
                next_health=now+.85
                checking=True
                threading.Thread(target=check_chat,args=(conversation,bool(waiting)),daemon=True).start()
            return
        delay=1.2 if login.visible else (3 if state=='unknown' else 15)
        if now-last<delay:return
        allow=now>=next_open[0] or (state=='in' and now>=next_deep[0])
        deep=now>=next_deep[0] or state!='in'
        if allow:next_open[0]=now+(8 if state=='unknown' else 45)
        checking=True
        last=now
        clear_mask,login.needs_reset=login.needs_reset,False
        threading.Thread(target=inspect_account,args=(allow,deep,login.visible,clear_mask),daemon=True).start()

    for a,b in db.execute("select * from logs where event like '抖音%' or event like '已%' order by rowid desc limit 100"):
        lines.insert('end',a+'   '+b)
    def drain_results():
        nonlocal manual_pending,last_receipt,last,pending_view,next_health
        while not results.empty():
            j,s,bad,outcome=results.get()
            act=active.pop()
            if act=='view':
                if pending_view and conversation:
                    requested,pending_view=pending_view,None
                    if requested[2]!=j[2] or bad and cancel_search.is_set():
                        open_messages(requested)
                        continue
                if conversation:
                    if bad:conversation.show_error(s)
                    else:
                        conversation.reveal()
                        next_health=0.
                if bad:last=0.
                continue
            if bad:last=0.
            if act=='send':mark(j,outcome or '待核实')
            if outcome:
                source='手动' if manual_pending else '定时'
                if manual_pending or act=='send':
                    short_name=j[2] if len(j[2])<=12 else j[2][:11]+'…'
                    brief=s if len(s)<=32 else s[:31]+'…'
                    color=('#a82828' if outcome!='待核实' else '#aa522b') if bad else '#11766e'
                    manual_result[:]=[f'{source}  {time.strftime("%H:%M:%S")}  ·  {outcome}  ·  {short_name}  ·  {brief}',color]
                    last_receipt=j if act=='send' else None
                manual_pending=False
                update_hint()
                log(f'抖音 · {j[2]}   {source} · {outcome}   {s}')
    def tick():
        nonlocal next_health
        now=dt.datetime.now()
        drain_results()
        clock.set(now.strftime('%H:%M:%S')+('   执行中' if active else '   监测中'))
        if minute[0]!=now.strftime('%Y%m%d%H%M'):
            minute[0]=now.strftime('%Y%m%d%H%M')
            daylabel.configure(text=f"{now.month} 月 {now.day} 日    星期{'一二三四五六日'[now.weekday()]}")
            refresh()
        new=list(due(db,now)) if core.poll(now) else []
        if new:
            if conversation and conversation.showing:next_health=0.
            with db:
                for j in new:
                    waiting.append((j,now.date()))
                    db.execute('insert or replace into states values(?,?,?)',(j[0],now.date().isoformat(),'排队中'))
            refresh()
        while waiting and not active:
            j,day=waiting[0]
            if day!=now.date() or db.execute("select * from jobs where id=? and app='抖音'", (j[0],)).fetchone()!=j:
                waiting.popleft()
                if day==now.date():mark(j,'已取消')
                continue
            if j[5]=='自动发送' and conversation and conversation.showing and not conversation.allow_schedule:
                # Wait for a fresh page check. Timed jobs never clear a user's
                # draft, and cannot be submitted hours later once it is gone.
                since=conversation.wait_since
                if since is None or time.monotonic()-since<DRAFT_WAIT_SECONDS:break
                waiting.popleft()
                mark(j,'未发出')
                log(f'抖音 · {j[2]}   定时 · 未发出   私信仍在编辑，未切换会话')
                continue
            waiting.popleft()
            log(f'{j[1]} · {j[2]}   {j[5]} 到时')
            if j[5]=='提醒':
                mark(j,'已提醒')
                j,_=resolve(j,options(db,j[1]),now.date())
                root.bell()
                root.deiconify()
                root.lift()
                root.after(10,lambda job=j:mb.showinfo('到点提醒 · 请手动发送',f'{job[1]} · {job[2]}\n{job[4]}'))
            else:
                mark(j,'执行中')
                submit('send',j)
        if not waiting and conversation:
            conversation.allow_schedule=False
            if conversation.wait_since is not None:
                conversation.wait_since=None
                conversation.wait_for_draft(False)
        monitor()
        root.after(125 if checking or active or core.running else 350,tick)
    def close():
        if active:return mb.showinfo('执行中','请等待当前操作结束')
        if waiting and not mb.askyesno('仍有排队任务','退出会取消尚未执行的排队任务。确定退出吗？'):return
        if conversation:
            conversation.close()
        tasks.put(('exit',None,''))
        root.withdraw()
        th.join(1)
        host.close()
        root.destroy()
    root.protocol('WM_DELETE_WINDOW',close)
    tick()
    if os.getenv('SPARKMATE_SMOKE')=='1' and os.getenv('SPARKMATE_WEB_TEST')!='1':
        for i,key in enumerate(nav):root.after(120*i,lambda k=key:show(k))
        root.after(900,close)
    elif os.getenv('SPARKMATE_WEB_TEST')=='1':
        def verify():
            try:
                if host.request('js','document.body.innerText')=='Local WebView':
                    (home/'verified.txt').write_text('passed',encoding='utf8')
            finally:root.after(100,close)
        root.after(200,lambda:threading.Thread(target=verify,daemon=True).start())
    try:root.mainloop()
    finally:core.close()
if __name__=='__main__':
    import ctypes
    ctypes.windll.kernel32.CreateMutexW.restype=ctypes.c_void_p
    mutex=ctypes.windll.kernel32.CreateMutexW(None,False,'Local\\SparkMateDailyV2')
    if ctypes.windll.kernel32.GetLastError()==183 and os.getenv('SPARKMATE_SMOKE')!='1':
        ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(mutex))
        ctypes.windll.user32.MessageBoxW(None,'程序已运行，请查看任务栏','SparkMate',0)
    else:
        import sys
        home=(Path(sys.executable).resolve().parents[2] if getattr(sys,'frozen',False) else Path(__file__).resolve().parent)/'private_data'
        if os.getenv('SPARKMATE_SMOKE')=='1':home=Path.cwd()/'smoke'
        try:
            home.mkdir(exist_ok=True)
            if os.getenv('SPARKMATE_SMOKE')=='1' or os.getenv('SPARKMATE_WEB_TEST')=='1':
                main(home)
            else:
                from desktop import launch
                launch(home)
        except Exception:
            import traceback
            (home.parent/'startup-error.txt').write_text(traceback.format_exc(),encoding='utf8')
            raise
