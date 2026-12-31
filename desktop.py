"""Windows desktop coordinator: local UI, isolated platform profile and a single browser worker."""
from collections import deque, Counter
from datetime import date, datetime, timedelta
import os
from pathlib import Path
import queue
import sqlite3
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox
from uuid import uuid4

from accounts import probe
from friends import Friends, Snapshot
from local_cache import LocalCache, FRIEND_TTL, RECENT_TTL
import live_watch
from group_photos import GroupPhotos
import live_directory
import quick_friends
import chat_capture
import chat_store
import contact_cache
import sticker_media
from video_view import ChatBrowser as Browser, VideoWindow
from embedded import Embedded, BeforeSendError, SCRIPT
from login_view import LoginWindow, login_step, release_login
from main import due, options, DRAFT_WAIT_SECONDS
from native_chat import NativeSession
from runtime_core import RuntimeCore
from streak_status import read_streak, prefer_streak
from ui_shell import Shell, UI
import logbook
import presets
import sticker_catalog
import task_service as svc
from release_feed import ReleaseFeed, VERSION
from update_install import Updater, after_restart


class Desktop:
    def __init__(self, root, home, *, offline=False):
        self.started=time.monotonic()
        self.startup_marks=set()
        self.root,self.home,self.offline=root,Path(home),offline
        root.title('SparkMate   ·   抖音火花助手')
        root.configure(bg='#f6f7f9')
        root.iconbitmap(default=str(UI/'SparkMate.ico'))
        w,h=root.winfo_screenwidth(),root.winfo_screenheight()
        root.geometry(f'{min(1360,w-30)}x{min(860,h-85)}')
        root.minsize(min(1020,w-36),min(650,h-88))
        self.home.mkdir(exist_ok=True,parents=True)
        self.feed=ReleaseFeed(self.home)
        self.release_busy=False
        self.next_release_check=self.started+3
        path=self.home/'tasks.db'
        if not offline and path.exists() and not (self.home/'before-ui-v3.db').exists():
            with sqlite3.connect(path) as old, sqlite3.connect(self.home/'before-ui-v3.db') as backup:
                old.backup(backup)
            old.close()
            backup.close()
        self.db=svc.initialize(':memory:' if offline else path)
        self.cache=LocalCache(self.home,offline)
        self.watch=live_watch.Timers()
        self.friends_stamp=self.recent_stamp=self.next_capture=0
        self.force_refresh=False
        self.probe_attempts=0
        self.next_pixels=0
        self.core=RuntimeCore(enabled=not offline)
        self.shellframe=tk.Frame(root,bg='#f6f7f9')
        self.shellframe.pack(fill='both',expand=True)
        self.native=tk.Frame(root,bg='#f7f8fa')
        self.login=LoginWindow(root,self.recheck)
        self.web=Browser(self.login.frame,self.home/'WebView2',mock=offline)
        self.video=None
        self.shell=Shell(self.shellframe,self.home/'Interface')
        self.ready=False
        self.closing=False
        self.active=None
        self.cancel=threading.Event()
        self.results=queue.SimpleQueue()
        self.updater=Updater(self.results,offline,self.home)
        self.manual_check=0
        self.restart_checked=offline
        self.quit_after_download=False
        self.group_photos=GroupPhotos(self.results)
        self.pending_photos={}
        self.waiting=deque()
        self.pending=None
        self.session=NativeSession()
        self.state='unknown'
        self.checked=''
        self.remembered=bool(self.db.execute("SELECT 1 FROM remembered WHERE platform='抖音'").fetchone())
        # Avoid loading the video feed before the first sign-in. Returning
        # accounts retain the existing IM startup and cached-session path.
        self.web.start_for_login=not self.remembered
        self.friends=[]
        self.recent=[]
        self.details={}
        self.chat=''
        self.last_chat=''
        self.rect=None
        self.last_sync=''
        self.sync_note='正在恢复登录状态…'
        self.catalog={'items':[],'complete':False}
        self.next_probe=self.next_deep=self.next_health=0
        self.defer_until=self.next_timer=0
        self.minute=''
        self.changed=True
        self.session_ready=False
        self.stowed=False
        self.logged_error=False
        self.sent_assets={}
        self.sync_plan()
        self.db.execute("UPDATE states SET s='待核实' WHERE day=? AND s IN ('排队中','执行中')",
                        (date.today().isoformat(),))
        self.db.commit()
        self.log('系统运行','启动 SparkMate · '+VERSION,status='已完成')
        root.protocol('WM_DELETE_WINDOW',self.close)
        self.shell.begin()
        if not offline:self.web.begin()
        self.timer=root.after(16,self.tick)

    def log(self,kind,summary,**fields):
        return logbook.record(self.db,kind,summary,**fields)

    def milestone(self,stage):
        if stage in self.startup_marks:return
        self.startup_marks.add(stage)
        self.log('系统运行',stage,step='启动耗时',status='已完成',
                 duration_ms=round((time.monotonic()-self.started)*1000))

    def emit(self,kind,data=None):
        if self.ready and not self.closing:self.shell.emit(kind,data)

    def note(self,msg):
        self.emit('toast',str(msg)[:360])

    def recheck(self):
        self.next_probe=self.next_deep=0
        if self.active in ('probe','watch'):self.cancel.set()
        self.changed=True

    def sync_plan(self):
        self.core.load_schedule(list(self.db.execute(
            "SELECT id,hm FROM jobs WHERE app='抖音' AND mode!='暂停' ORDER BY id")))

    def snapshot(self):
        repeated={k for seq in (self.friends,self.recent) for k,v in Counter(seq).items() if v>1}
        photos={n:img for n,img in getattr(self.friends,'avatars',{}).items() if n not in repeated}
        roster=[dict(name=n,avatar=photos.get(n,''),ambiguous=n in repeated) for n in dict.fromkeys(self.friends)]
        recent=[dict(self.details.get(n,{}), name=n, ambiguous=n in repeated) for n in dict.fromkeys(self.recent)]
        fresh=bool(self.catalog.get('fresh') and time.time()-self.catalog.get('synced',0)<sticker_media.CATALOG_TTL)
        catalog=dict(self.catalog,fresh=fresh)
        release=dict(self.feed.snapshot(),busy=self.release_busy) if hasattr(self,'feed') else None
        if release and hasattr(self,'updater'):
            release.update(install=self.updater.snapshot(release['source']),manual=self.manual_check,
                           canPrompt=not self.offline and not self.login.visible and not self.chat)
        return dict(jobs=svc.schedule(self.db),trend=svc.trend(self.db),loggedIn=self.state=='in',release=release,
                    account=self.state,remembered=self.remembered,checked=self.checked,synced=self.last_sync,
                    syncNote=self.sync_note,friends=roster,recent=recent,presets=presets.list_all(self.db),
                    catalog=catalog,catalogBusy=self.active=='catalog' or bool(self.cache.loader.pending),busy='' if self.active in ('health','watch','probe') else self.active or '',
                    offline=self.offline,legacy=list(options(self.db)),chat=self.chat,
                    ready=self.session_ready,canCatalog=bool(self.last_chat),queued=len(self.waiting))

    def run(self,kind,fn):
        if self.active:raise ValueError('正在执行其他操作，请稍后重试')
        self.cancel=threading.Event()
        self.active=kind
        epoch=self.cache.generation
        if kind not in ('watch','health'):self.changed=True
        def worker():
            try:
                dy=Embedded(self.web)
                dy.queue_group_avatar=lambda name,src:self.results.put(('groupSource',(name,epoch,src),None))
                result=fn(dy)
                self.results.put((kind,result,None))
            except Exception as err:
                reason=(str(err).splitlines() or ['暂时无法完成操作'])[0][:230]
                self.results.put((kind,None,reason))
        threading.Thread(target=worker,name='sparkmate-'+kind,daemon=True).start()

    def request(self,kind,payload):
        if self.pending and self.pending[0] in ('test','manual','logout'):
            raise ValueError('已有操作正在等待，请稍候')
        if self.active in ('probe','health','watch','open','release','catalog'):
            if self.active in ('probe','watch'):self.cancel.set()
            if self.active=='open':self.cancel.set()
            self.pending=(kind,payload)
            return
        if self.active:raise ValueError('当前操作还在进行中，请稍候')
        self.begin(kind,payload)

    def park(self):
        self.dismiss_video()
        if self.web.chat_mode:
            self.shellframe.focus_set()
            self.native.place(x=self.root.winfo_width()+4,y=0)
            self.native.update_idletasks()

    def attach(self):
        if self.stowed or not self.chat or not self.session_ready or not self.rect or self.active in ('send','test','catalog','release','open'):return
        x,y,w,h=self.rect
        if w<180 or h<120:return
        if not self.web.chat_mode:
            self.web.chat_mode=True
            self.web.attach(self.native)
        self.native.place(x=x,y=y,width=w,height=h)
        self.native.lift()

    def dismiss_video(self):
        if getattr(self,'video',None):self.video.hide()
        if hasattr(self.web,'pending_video'):self.web.pending_video=''

    def show_pending_video(self):
        url=getattr(self.web,'pending_video','')
        if not url:return
        self.web.pending_video=''
        if (not self.chat or self.stowed or not self.session_ready or not self.web.chat_mode
                or self.state!='in' or self.pending or self.active not in (None,'health')):return
        if url=='unavailable':
            self.note('这条视频暂时无法播放，未获取到有效的作品地址')
            return
        try:
            if self.video is None:self.video=VideoWindow(self.root,self.home/'WebView2')
            self.video.show(url)
        except (OSError,RuntimeError,ValueError,tk.TclError):
            self.note('暂时无法打开视频，请重试')

    def detach(self):
        self.dismiss_video()
        self.native.place_forget()
        if self.web.chat_mode:
            self.web.chat_mode=False
            self.web.attach(self.login.frame)
        self.chat=''
        self.stowed=False
        self.session_ready=False
        self.rect=None
        self.changed=True

    def clear_account(self):
        self.watch=live_watch.Timers()
        self.group_photos.clear()
        self.pending_photos.clear()
        self.friends=[]
        self.recent=[]
        self.details={}
        self.catalog={'items':[],'complete':False}
        self.last_chat=self.last_sync=''
        self.web._recent_offsets={}
        self.web._inbox_seen=False
        self.web._inbox_started=False
        self.next_deep=0
        self.friends_stamp=self.recent_stamp=0
        self.emit('forgetCache')
        self.detach()

    def restore_account(self,identity):
        """This runs only after the current WebView has confirmed sign-in."""
        if not self.cache.bind(identity,self.remembered):return
        self.clear_account()
        self.catalog=self.cache.catalog() or self.catalog
        info,recent_stamp=self.cache.contacts()
        if info:
            self.friends,self.recent,self.details=info.friends,info.recent,info.details
            self.friends_stamp,self.recent_stamp=info.synced,recent_stamp
            last=max(info.synced,recent_stamp)
            self.last_sync=time.strftime('%m-%d %H:%M',time.localtime(last))
            self.sync_note='已读取缓存 · '+self.last_sync
            self.watch.roster=time.monotonic()+6
            if not self.force_refresh:self.plan_sync()
            self.milestone('已恢复本机好友和会话缓存')
        else:self.sync_note='正在同步好友和会话…'
        self.next_probe=0
        self.changed=True

    def plan_sync(self):
        age=time.time()
        def remaining(stamp,ttl):
            return max(0,ttl-(age-stamp)) if 0<stamp<=age else 0
        self.next_deep=time.monotonic()+min(remaining(self.friends_stamp,FRIEND_TTL),
                                             remaining(self.recent_stamp,RECENT_TTL))

    def saved_chat(self,name):
        self.validate_name(name)
        if self.state!='in' or not self.cache.key:return
        if name not in self.friends and name not in self.recent:return
        self.emit('chatCache',chat_store.load(self.cache.db,self.cache.key,name))

    def update_streak(self,name,value):
        """Publish a verified title change without refreshing either directory."""
        if not value or self.state!='in' or name!=self.chat or not self.session_ready:return
        if self.recent.count(name)!=1 or self.friends.count(name)>1:return
        row=self.details.setdefault(name,{})
        old=row.get('streak')
        new=prefer_streak(old,value)
        if new==old:return
        row['streak']=new
        self.changed=True
        if self.cache.key:
            self.cache.save_contacts(self.friends,self.recent,self.details,self.friends_stamp,self.recent_stamp)

    def capture_chat(self,dy,name,epoch,removed=()):
        try:
            rows=chat_capture.capture(dy,name)
            if rows or removed:self.results.put(('history',(name,epoch,rows,removed),None))
        except Exception:
            pass  # A missing history row may never interrupt the live pane.

    def validate_name(self,name):
        if not isinstance(name,str) or not name.strip():raise ValueError('请先选择好友')
        if self.friends.count(name)>1 or self.recent.count(name)>1:
            raise ValueError('存在同名对象，请在抖音设置唯一备注')

    def begin(self,kind,p):
        if self.offline and kind not in ('release',):
            raise ValueError('离线预览不连接抖音')
        if kind=='open':
            name=p.get('name')
            self.validate_name(name)
            if self.state=='out':
                self.login.show()
                self.emit('chatFailed','请先登录抖音，完成后重试')
                return
            if self.login.visible:raise ValueError('完成登录后再打开会话')
            self.stowed=False
            if self.session_ready and self.chat==name:
                self.changed=True
                self.attach()
                return
            old_name=self.chat if self.session_ready else ''
            epoch=self.cache.generation
            self.park()
            self.chat=name
            self.session_ready=False
            self.rect=None
            def open_chat(dy):
                dy.open(self.home)
                dy.cancel_search=self.cancel.is_set
                if old_name and self.session.applied and self.session.health(dy)=='ready' and not self.session.can_yield(dy):
                    return old_name,None,'请先处理当前会话中的草稿或关闭表情面板'
                if old_name and self.session.applied:self.capture_chat(dy,old_name,epoch)
                self.session.open(dy,name)
                try:
                    src=dy.evaluate(live_watch.GROUP_ICON,name)
                    if src and sticker_media.allowed(src):
                        self.results.put(('groupSelected',(name,epoch,src),None))
                except RuntimeError:pass
                return name,read_streak(dy,name)
            self.run('open',open_chat)
        elif kind=='stow':
            self.park()
            self.stowed=True
            self.rect=None
            self.next_health=0
            if not self.session_ready:self.detach()
        elif kind=='release':
            self.detach()
            if self.session.applied:self.run('release',self.session.release)
        elif kind=='catalog':
            if self.state!='in':raise ValueError('请先登录抖音')
            name=p.get('name') or self.last_chat
            if not name:
                self.emit('catalogTarget')
                return
            self.validate_name(name)
            if name not in self.recent:raise ValueError('请先选择一个已同步的最近会话')
            self.park()
            source_before=self.catalog
            self.catalog_epoch=self.cache.generation
            def catalog(dy):
                dy.open(self.home)
                if self.session.applied and not self.session.can_yield(dy):
                    raise BeforeSendError('请先处理私信草稿或关闭表情面板')
                if self.session.applied and self.chat==name:
                    if self.session.health(dy)!='ready' or not self.session.can_yield(dy):
                        raise BeforeSendError('请先处理私信草稿或关闭表情面板')
                else:
                    self.session.release(dy)
                    dy.open_conversation(name)
                    if dy.evaluate(SCRIPT,'composerBusy') is not False:
                        raise BeforeSendError('会话存在草稿，请先处理后刷新表情')
                return name,sticker_catalog.read_catalog(dy,name,catalog=source_before)
            self.run('catalog',catalog)
        elif kind=='logout':
            if self.waiting:raise ValueError('任务排队中，请结束后再退出登录')
            self.detach()
            def logout(dy):
                self.session.release(dy)
                dy.open(self.home)
                self.web.request('logout_storage')
                self.web.request('logout_cookies')
                self.web.request('signin')
            self.run('logout',logout)
        elif kind in ('manual','test'):
            job=svc.lookup(self.db,[p.get('id')])[0]
            svc.check_busy(self.db,[job])
            self.validate_name(job[2])
            if kind=='manual' and p.get('confirmed')!=(job,svc.content(job,options(self.db),date.today())):
                raise ValueError('任务或消息已变更，已取消本次发送，请重新核对')
            if self.login.visible or self.login.needs_reset:raise ValueError('请先完成抖音登录')
            self.dispatch(job,kind=='test','手动',uuid4().hex[:12])
        elif kind=='login':
            if self.session.applied:
                self.begin('release',{})
                self.pending=('login',{})
            else:self.login.show()
        elif kind=='refresh':
            self.force_refresh=True
            if self.session.applied:
                self.begin('stow',{})
            self.recheck()

    def mark(self,job,status,day=None):
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO states VALUES(?,?,?)',(job[0],(day or date.today()).isoformat(),status))
        self.changed=True

    def dispatch(self,job,test,trigger,batch):
        self.validate_name(job[2])
        preset,backup=svc.content(job,options(self.db),date.today())
        started=time.monotonic()
        props=dict(task=job[0],name=job[2],batch=batch,trigger=trigger,planned=job[3],
                   preset=preset['title'],version=preset['version'])
        self.running_job=job,props,test,started
        def do(dy):
            if self.session.applied:
                if not self.session.can_yield(dy):
                    raise BeforeSendError('私信正在编辑，请先处理草稿或关闭表情面板')
                parked=threading.Event()
                self.results.put(('park',parked,None))
                if not parked.wait(4) or not self.session.can_yield(dy):
                    raise BeforeSendError('私信正在编辑，请先处理草稿或关闭表情面板')
            self.session.release(dy)
            self.results.put(('released',None,None))
            dy.open(self.home)
            def record(summary,**extra):
                self.results.put(('event',(summary,dict(props,at=datetime.now().isoformat(),**extra)),None))
            record(('测试定位' if test else '执行任务')+' · '+preset['title'],step='任务开始',status='记录')
            return svc.deliver(dy,job,preset,backup,test,record)
        self.run('test' if test else 'send',do)

    def merge_photos(self):
        for name,(epoch,key,photo) in list(self.pending_photos.items()):
            if (epoch!=self.cache.generation or self.state!='in' or not self.cache.key or
                    self.group_photos.current.get(name,())[:2]!=(epoch,key)):
                self.pending_photos.pop(name)
                continue
            if self.recent.count(name)!=1 or self.friends.count(name)>1:continue
            row=self.details.get(name,{})
            if not row.get('group'):continue
            self.pending_photos.pop(name)
            row.update(avatar=photo,iconKey=key)
            self.cache.save_contacts(self.friends,self.recent,self.details,self.friends_stamp,self.recent_stamp)
            self.changed=True

    def poll_idle(self,now):
        """Look only at a signed-in, unoccupied view. Never select a chat here."""
        w=self.watch
        if now<w.pulse or self.login.visible or self.login.needs_reset or self.waiting or self.session.applied:return
        w.pulse=now+1.35
        epoch,scope=self.cache.generation,self.cache.key
        prior=self.catalog
        # A picker the user already synchronized can recheck its existing
        # conversation. A new login has no implicit recipient.
        name=self.last_chat
        picker=bool(w.picker_visible and now>=w.picker and name and not self.cache.loader.pending
                    and self.recent.count(name)==1 and self.friends.count(name)<=1)
        if picker:w.picker=now+25
        roster=now>=w.roster and bool(self.friends_stamp)
        ensure=now>=w.inbox
        return_name=w.return_name or name
        back=bool(return_name and not w.picker_visible and w.back_after and now>=w.back_after)
        def poll(dy):
            change=live_watch.sample(dy,epoch)
            if not change or change.get('login'):return epoch,change
            if change.get('directory') or ensure or roster or picker or back:
                owner=contact_cache.account_key(dy)
                if owner and owner!=scope:return epoch,{'mismatch':True}
            if self.cancel.is_set():return epoch,{}
            if picker:
                # 'ready' verifies one matching title and an empty editor.
                # This branch cannot navigate, dwell on, or mark a new chat read.
                try:
                    if (dy.evaluate(SCRIPT,'ready',name)=='ready' and
                            dy.evaluate(live_watch.SAFE_PICKER) is True and not self.cancel.is_set()):
                        source=sticker_catalog.read_catalog(dy,name,catalog=prior,cancel=self.cancel.is_set)
                        if not source.get('cancelled') and not source.get('error'):
                            change['catalog']=source
                except RuntimeError:pass
            elif back:
                change['back']=live_watch.back_to_list(dy,return_name)
            elif change.get('sidebar') and roster:
                change['rosterChecked']=True
                change['rosterChanged']=quick_friends.check(dy,self.friends,self.cancel.is_set,epoch)
            elif ensure and change.get('idle') and not change.get('sidebar'):
                change['entered']=live_watch.ensure_sidebar(dy)
            return epoch,change
        self.run('watch',poll)

    def apply_changes(self,epoch,change):
        if not change or epoch!=self.cache.generation or not self.cache.key or self.state!='in':return
        w=self.watch
        now=time.monotonic()
        if change.get('login') or change.get('mismatch') or change.get('entered')=='out':
            self.next_probe=0
            return
        if change.get('sidebar'):w.inbox=now+4
        elif 'entered' in change:w.inbox=now+(10 if change['entered']=='opening' else 25)
        if 'back' in change:
            if change['back'] or change.get('sidebar') and change.get('idle'):
                w.back_after=0
                w.return_name=''
                if w.inbox_misses:self.next_probe=self.next_deep=0
            else:w.back_after=now+12
        if change.get('rosterChecked'):
            w.last_roster=now
            w.roster=now+60
        delta=live_directory.merge(change.get('directory'),self.friends,self.recent,self.details)
        if delta.changed:
            self.friends,self.recent,self.details=delta.friends,delta.recent,delta.details
            self.merge_photos()
            self.cache.save_contacts(self.friends,self.recent,self.details,self.friends_stamp,self.recent_stamp)
            self.last_sync=time.strftime('%H:%M:%S')
            self.sync_note='会话已更新 · '+self.last_sync
            self.changed=True
        if delta.refresh_friends or change.get('rosterChanged'):w.friends_dirty=True
        if delta.refresh_recent:w.recent_dirty=True
        if w.friends_dirty or w.recent_dirty:
            # Coalesce a burst and rate-limit uncertain virtual-list counts.
            at=max(now+.4,w.last_scan+12)
            self.next_deep=min(self.next_deep,at)
            self.next_probe=min(self.next_probe,at)
        source=change.get('catalog')
        if source is None:
            source=sticker_catalog.merge_visible(change.get('panel'),self.catalog)
        if source:
            count=len(source['items'])
            partial=source.get('partial')
            self.cache.start_catalog(source,self.catalog,self.web)
            source['updated']=time.strftime('%H:%M:%S')
            self.catalog=source
            self.changed=True
            if partial:self.log('表情同步',f'更新了 {count} 个表情',status='已完成',step='面板变动')

    def monitor(self,now):
        if self.offline or self.active or self.pending:return
        if self.chat:
            if self.session_ready and now>=self.next_health:
                self.next_health=now+.55
                name=self.chat
                def health(dy):
                    health=self.session.health(dy)
                    if health=='ready':
                        try:change=live_watch.sample(dy,epoch,name)
                        except (RuntimeError,ValueError,TypeError):change={}
                        if change.get('login'):return 'expired',None
                        if change.get('messages') or self.stowed or now>=self.next_capture:
                            self.capture_chat(dy,name,epoch,change.get('removed',()))
                            self.next_capture=now+15
                        if change.get('stickers'):
                            try:change['panel']=sticker_catalog.read_visible(dy,name,self.catalog)
                            except (RuntimeError,ValueError,TypeError):pass
                        if change.get('panel') or change.get('directory'):
                            self.results.put(('delta',(epoch,change),None))
                    if self.stowed and health=='ready' and self.session.can_yield(dy):
                        self.session.release(dy)
                        return 'released',None
                    if health=='ready' and (change.get('streak') or now>=self.watch.streak):
                        self.watch.streak=now+2
                        return health,read_streak(dy,name)
                    return health,None
                epoch=self.cache.generation
                self.run('health',health)
            return
        if now<self.next_probe:
            if self.state=='in' and self.cache.key:self.poll_idle(now)
            return
        signing=self.login.visible
        # Resolve the account first. A warm start should never walk the contact
        # picker or the IM list just to confirm whether the session is alive.
        bound=bool(self.cache.key)
        deep=bound and self.state=='in' and not self.waiting and now>=self.next_deep
        refresh_friends=self.force_refresh or self.watch.friends_dirty or not 0<=time.time()-self.friends_stamp<FRIEND_TTL
        need_entry=self.state=='unknown' and self.probe_attempts>=3 and (self.remembered or now-self.started>12)
        if deep:self.watch.last_scan=now
        return_name=self.watch.return_name or self.last_chat
        allow_reload=self.watch.inbox_misses>=1 and now>=self.watch.reload_after
        reset=self.login.needs_reset
        self.login.needs_reset=False
        parked=signing and not self.login.ready
        retry=parked and self.login.retry_requested
        if retry:self.login.retry_requested=False
        interval=(.18 if now-self.login.since<10 else .65) if parked else .7
        self.next_probe=now+(interval if signing else .55 if self.state=='unknown' else 5 if self.state!='in' else 18)
        def inspect(dy):
            self.session.release(dy)
            dy.open(self.home)
            if reset:release_login(dy)
            if signing:
                if retry:
                    if not self.cancel.is_set():dy.host.request('home')
                    return 'unknown',None,''
                state=login_step(dy,parked)
                return state,None,contact_cache.account_key(dy) if state=='in' else ''
            if not deep:
                status,snap=probe(dy,need_entry,False,self.cancel.is_set)
                return status,snap,contact_cache.account_key(dy) if status=='in' else ''
            identity=contact_cache.account_key(dy)
            if identity and identity!=self.cache.key:return 'in',None,identity
            dy.publish_recent=lambda rows:self.results.put(('early',rows,None))
            status,snap=probe(dy,True,True,self.cancel.is_set,lambda rows:self.results.put(('progress',rows,None)),
                              refresh_friends=refresh_friends)
            if (status=='in' and (snap is None or snap.recent_issue) and not self.cancel.is_set()
                    and not self.watch.picker_visible):
                if snap is None:snap=Snapshot([],recent_issue='正在重新连接私信列表')
                try:
                    snap.recovery=live_watch.recover_inbox(dy,return_name,self.cancel.is_set,reload=allow_reload)
                except RuntimeError:snap.recovery='retry'
            return status,snap,identity
        self.run('probe',inspect)

    def account_result(self,status,snap,identity=''):
        if self.cancel.is_set():return
        self.checked=time.strftime('%H:%M:%S')
        if status in ('login_ready','login_wait'):
            if self.login.visible:
                if status=='login_ready' and not self.login.ready:
                    self.log('登录检测','抖音登录面板已显示',step='登录耗时',status='已完成',
                             duration_ms=round((time.monotonic()-self.login.since)*1000))
                self.login.render(status)
            else:self.login.needs_reset=True
            status='out'
        elif self.login.visible and status=='unknown' and self.login.ready:
            self.login.render('unknown')
        if status not in ('in','out'):status='unknown'
        previous=self.state
        self.state=status
        self.probe_attempts=self.probe_attempts+1 if status=='unknown' else 0
        if not self.login.visible and status=='unknown' and self.probe_attempts>5:
            self.next_probe=time.monotonic()+5
        if status=='out':
            if self.cache.key or previous!='out' or self.friends or self.recent or self.chat:
                self.cache.unbind()
                self.clear_account()
            self.sync_note='登录已失效，请重新登录' if self.remembered else '请登录抖音'
        elif status=='in':
            if self.login.visible:self.login.hide()
            self.milestone('已确认抖音登录')
            self.restore_account(identity)
            if not self.remembered:
                with self.db:self.db.execute("INSERT OR IGNORE INTO remembered VALUES('抖音')")
                self.remembered=True
            if snap is not None:
                friends=snap.friends
                if friends is not None and not (friends.reason and len(self.friends)>len(friends)):
                    self.friends=friends
                    if not friends.reason:
                        self.friends_stamp=time.time()
                        self.watch.friends_dirty=False
                        self.watch.roster=time.monotonic()+60
                if not snap.recent_issue:
                    self.recent=list(snap)
                    self.details=dict(snap.details)
                    self.merge_photos()
                    self.recent_stamp=time.time()
                    self.watch.recent_dirty=False
                    self.watch.inbox_misses=0
                else:
                    self.watch.inbox_misses+=1
                self.force_refresh=False
                self.cache.save_contacts(self.friends,self.recent,self.details,self.friends_stamp,self.recent_stamp)
                cached,_=self.cache.contacts()
                if cached:
                    self.friends=cached.friends
                    for name,row in cached.details.items():
                        if row.get('avatar'):self.details.setdefault(name,{})['avatar']=row['avatar']
                if not snap.recent_issue:self.last_sync=self.checked
                self.sync_note=snap.recent_issue or snap.issue or (getattr(friends,'reason','') if friends is not None else '') or '同步完成'
                self.plan_sync()
                if snap.recent_issue:
                    recovery=getattr(snap,'recovery','retry')
                    now=time.monotonic()
                    if recovery=='reloading':self.watch.reload_after=now+300
                    delay=3 if self.watch.inbox_misses<=2 or recovery=='reloading' else min(90,10*self.watch.inbox_misses)
                    self.next_deep=now+delay
                    self.next_probe=min(self.next_probe,self.next_deep)
                    self.sync_note=('正在恢复会话 · 暂用缓存' if self.recent else '正在恢复私信列表')
                    if recovery=='protected':self.sync_note='会话同步暂缓 · 请检查草稿或弹窗'
                elif self.sync_note!='同步完成':self.next_deep=time.monotonic()+45
                self.log('好友同步',f'好友 {len(self.friends)} 人，最近会话 {len(self.recent)} 个',
                         status='已完成' if self.sync_note=='同步完成' else '需关注',description=self.sync_note,
                         recovery=getattr(snap,'recovery',''),attempt=self.watch.inbox_misses)
                if self.sync_note=='同步完成':self.milestone('已完成首次后台同步')
            elif previous!='in':
                if self.force_refresh:self.next_deep=0
                self.next_probe=0
                if self.friends_stamp and self.next_deep>time.monotonic():
                    self.sync_note='已读取缓存 · '+self.last_sync
        else:self.sync_note='暂时无法确认登录，稍后自动重试'
        if previous!=status or snap is not None:
            self.log('登录检测',{'in':'抖音账号已登录','out':'抖音账号未登录','unknown':'暂未确认登录状态'}[status],
                     status='正常' if status=='in' else '需关注')


    def publish(self):
        if self.ready:
            payload=self.snapshot()
            # Reuse large, immutable lists and sticker bitmaps across clock/queue updates.
            # A fresh shell always gets all fields on its first ready handshake.
            for key in ('friends','recent','catalog','presets'):
                if payload[key]==self.sent_assets.get(key):del payload[key]
            self.emit('snapshot',payload)
            for key in ('friends','recent','catalog','presets'):
                if key in payload:self.sent_assets[key]=payload[key]
            self.changed=False

    def confirm(self,title,body):
        return messagebox.askyesno(title,body,parent=self.root,default='no')

    def set_rect(self,p):
        if not self.chat or p.get('name')!=self.chat:return
        if not p.get('w'):
            self.rect=None
            self.park()
            return
        rw,rh=self.root.winfo_width(),self.root.winfo_height()
        sx,sy=rw/max(1,p['vw']),rh/max(1,p['vh'])
        x,y,w,h=round(p['x']*sx),round(p['y']*sy),round(p['w']*sx),round(p['h']*sy)
        if x<0 or y<0 or x+w>rw+2 or y+h>rh+2:return
        self.rect=(x,y,w,h)
        self.attach()

    def settings(self,p):
        first,alt,policy=(str(p.get(k,'')).strip() for k in ('primary','backup','policy'))
        if (not first or first.startswith(presets.PREFIX) or
            policy not in ('仅主消息','每日轮换','表情不可用时备选') or
            (policy!='仅主消息' and not alt) or
            (alt and any(not x.strip() or x.strip()=='[续火花]' for x in alt.split('|'))) or
            (policy=='表情不可用时备选' and first!='[续火花]') or any(ord(c)<32 for c in first+alt)):
            raise ValueError('检查主消息和备选文字。表情备选模式需要将主消息设为 [续火花]。')
        old=options(self.db)[0]
        affected=list(self.db.execute("SELECT * FROM jobs WHERE app='抖音' AND msg IN (?,?)",(old,first)))
        svc.check_busy(self.db,affected)
        if affected and not self.confirm('保存设置',f'新策略可能影响 {len(affected)} 条旧任务，包括自动发送。确定保存吗？'):return
        with self.db:
            self.db.execute("UPDATE jobs SET msg=? WHERE app='抖音' AND msg=?",(first,old))
            self.db.execute("INSERT OR REPLACE INTO prefs VALUES('抖音',?,?,?)",
                            (first,'|'.join(x.strip() for x in alt.split('|')),policy))
        self.log('设置','已保存旧任务的默认消息和备选规则',status='已保存',policy=policy,count=len(affected))
        self.changed=True
        self.note('设置已保存')

    def jobs_action(self,action,p):
        jobs=svc.lookup(self.db,p['ids']) if p.get('ids') else []
        if action=='pauseAll':
            if not self.confirm('暂停全部任务','暂停所有计划并取消排队中的任务？正在发送的消息会继续执行。'):return
            with self.db:
                self.db.execute("UPDATE jobs SET mode='暂停' WHERE app='抖音'")
                self.db.execute("UPDATE states SET s='已取消' WHERE day=? AND s='排队中'",(date.today().isoformat(),))
            self.waiting.clear()
            self.log('任务管理','已暂停全部任务',status='已完成')
            self.note('已暂停全部任务')
        elif action=='deleteJobs':
            if not jobs:raise ValueError('请先选择任务')
            svc.check_busy(self.db,jobs)
            if not self.confirm('删除任务',f'删除选中的 {len(jobs)} 项任务？已记录的执行日志会保留。'):return
            with self.db:
                for j in jobs:
                    self.db.execute('DELETE FROM jobs WHERE id=?',(j[0],))
                    self.log('任务管理','已删除任务',task=j[0],name=j[2],planned=j[3],status='已完成')
            self.note(f'已删除 {len(jobs)} 项任务')
        else:
            def confirm_today(rows):
                times='、'.join(sorted({when for _,when in rows}))
                return self.confirm('今天也按新时间发送吗？',
                    f'其中 {len(rows)} 项今天已提醒过。是否在今天 {times} 自动发送？\n\n'
                    '选择“是”会安排今天的发送。选择“否”只保存新计划，从明天开始执行。')
            changed=svc.save_jobs(self.db,p,self.friends,self.recent,self.catalog,confirm_today=confirm_today)
            verb='更新' if jobs else '创建'
            batch=uuid4().hex[:12]
            for j in svc.lookup(self.db,changed):
                preset,_=svc.content(j,options(self.db),date.today())
                self.log('任务管理',f'已{verb}任务 · {j[2]} · {j[3]} · {j[5]}',status='已保存',
                         task=j[0],name=j[2],planned=j[3],preset=preset['title'],version=preset['version'],
                         mode=j[5],batch=batch,batch_title=f'{verb} {len(changed)} 项任务')
            self.note(f'已{verb} {len(changed)} 项任务')
        self.sync_plan()
        self.publish()
        self.emit('jobsSaved')

    def check_release(self,manual=False):
        if hasattr(self,'updater') and self.updater.locked:return
        if self.release_busy:return
        self.next_release_check=time.monotonic()+4*3600
        if self.offline:
            if manual:self.note('离线预览不会连接更新源')
            return
        if not self.feed.source:
            if manual:self.note('请先在设置中填写更新源')
            return
        if not manual and not self.feed.auto:return
        self.release_busy=self.changed=True
        def worker():
            try:
                self.feed.check(manual)
                self.results.put(('release',manual,None))
            except Exception:
                self.results.put(('release',manual,'无法保存更新状态，请检查数据目录'))
        threading.Thread(target=worker,name='sparkmate-updates',daemon=True).start()

    def restart_blocker(self):
        if self.login.visible or self.chat or self.session.applied:
            return '请先完成登录或关闭聊天窗口，再安装并重启。'
        if self.waiting or self.pending or self.active not in (None,'watch','probe','health'):
            return '正在处理任务，请等任务结束后再安装。'
        now=datetime.now()
        for moment in (now,now+timedelta(minutes=1)):
            if self.db.execute("""SELECT 1 FROM jobs j WHERE app='抖音' AND hm=?
                AND mode IN ('自动发送','提醒') AND NOT EXISTS
                (SELECT 1 FROM history h WHERE h.id=j.id AND h.day=?) LIMIT 1""",
                (moment.strftime('%H:%M'),moment.date().isoformat())).fetchone():
                return '有定时任务即将执行，请在任务结束后再安装。'
        return ''

    def action(self,action,p):
        if getattr(self,'updater',None) and self.updater.locked and action in (
                'releaseSettings','releaseCheck','releaseIgnore'):
            raise ValueError('请先完成或取消当前更新')
        if action=='ready':
            self.ready=True
            self.milestone('主界面已就绪')
            self.sent_assets.clear()
            self.publish()
            if not getattr(self,'restart_checked',True):
                self.restart_checked=True
                notice=after_restart()
                if notice:
                    self.note(notice)
                    self.log('系统运行',notice,step='版本更新')
        elif action=='chatRect':self.set_rect(p)
        elif action=='releaseCheck':self.check_release(True)
        elif action=='releaseInstall':
            if self.release_busy:raise ValueError('正在检查更新，请稍候')
            self.updater.start(self.feed,p.get('version'))
            self.changed=True
        elif action=='releaseCancel':
            self.updater.stop()
            self.changed=True
        elif action=='releaseApply':
            self.feed.download_url(p.get('version'))
            self.updater.apply(p.get('version'),self.restart_blocker())
            self.changed=True
        elif action=='releaseSettings':
            self.feed.configure(p.get('url'),p.get('auto'))
            self.changed=True
            self.next_release_check=time.monotonic()+1
            self.note('更新设置已保存')
        elif action=='releaseRead':
            self.feed.mark_read(p.get('id'))
            self.changed=True
        elif action=='releaseIgnore':
            self.feed.ignore(p.get('version'))
            self.changed=True
        elif action=='releaseOpen':
            url=self.feed.download_url(p.get('version'))
            if not self.offline and self.confirm('打开下载页','将在浏览器中打开下方地址，请核对来源后下载安装。\n\n'+url):
                os.startfile(url)
        elif action=='logs':self.emit('logs',logbook.query(self.db,p))
        elif action=='logsExport':
            path=filedialog.asksaveasfilename(parent=self.root,title='导出日志（含好友昵称和任务消息，请妥善保管）',
                initialfile='SparkMate-'+date.today().isoformat()+'.csv',defaultextension='.csv',
                filetypes=[('CSV 表格','*.csv')])
            if path:self.note(f'已导出 {logbook.export(self.db,p,path)} 条原始日志')
        elif action=='settings':self.settings(p)
        elif action=='openData':os.startfile(str(self.home))
        elif action=='clearCache':
            if self.confirm('清除本机缓存','清除所有账号在本机缓存的好友头像、会话列表、聊天记录和表情图片？不会删除抖音里的消息，也不会影响登录、预设或定时计划。'):
                if self.active in ('watch','probe'):self.cancel.set()
                self.cache.clear()
                self.group_photos.clear()
                self.pending_photos.clear()
                self.watch=live_watch.Timers()
                self.catalog={'items':[],'complete':False}
                self.friends_stamp=self.recent_stamp=0
                self.last_sync=''
                self.emit('forgetCache')
                self.changed=True
                self.note('本机缓存已清除，后续同步时会重新建立')
        elif action in ('saveJobs','deleteJobs','pauseAll'):self.jobs_action(action,p)
        elif action in ('savePreset','deletePreset'):
            if action=='savePreset':
                key=presets.save(self.db,p)
                title='保存预设 · '+p['title']
            else:
                presets.delete(self.db,p.get('id'))
                title='已删除预设，原有任务保留已选消息'
                key=''
            self.log('消息预设',title,status='已保存',preset=p.get('title',''),sync=bool(p.get('sync')),
                     count=len(p.get('items',[])))
            self.publish()
            self.emit('presetSaved',key)
            self.note('预设已保存' if key else '已删除预设')
        elif action=='newTask':self.emit('create',p)
        elif action=='watchPicker':
            self.watch.picker_visible=p.get('visible') is True
            if not self.watch.picker_visible:self.watch.back_after=time.monotonic()+4
            if not self.watch.picker_visible and self.active=='watch':self.cancel.set()
        elif action=='checkFriends':
            if time.monotonic()-self.watch.last_roster>8:self.watch.roster=0
        elif action=='syncStickers':self.request('catalog',p)
        elif action=='stickerPreview':
            idx=p.get('id')
            src=sticker_media.preview(self.cache.db,self.cache.key,idx) if self.state=='in' else ''
            self.emit('stickerPreview',{'id':idx,'src':src})
        elif action=='chatCache':self.saved_chat(p.get('name'))
        elif action=='closeChat':self.request('stow',p)
        elif action=='chat':
            self.validate_name(p.get('name'))
            self.emit('showChat',p['name'])
            self.saved_chat(p['name'])
            self.request('open',p)
        elif action=='logout':
            if self.confirm('退出抖音登录','清除本助手中的抖音登录状态？退出后自动发送将无法完成，定时计划和日志会保留。'):
                self.request('logout',p)
        elif action in ('manual','test'):
            job=svc.lookup(self.db,[p.get('id')])[0]
            if action=='manual':
                preset,fallback=svc.content(job,options(self.db),date.today())
                p=dict(p,confirmed=(job,(preset,fallback)))
                preview='\n'.join(f'{i}. {svc.message_label(m)}' for i,m in enumerate(preset['items'],1))
                if fallback:preview+='\n表情不可用时改发 '+fallback
                if len(preview)>600:preview=preview[:600]+'…'
                if not self.confirm('立即发送',f'向「{job[2]}」发送 {len(preset["items"])} 条消息？\n\n{preview}\n\n这次发送不会取消今天的定时计划。'):return
            self.request(action,p)
        elif action in ('login','refresh'):self.request(action,p)

    def failure(self,action,error):
        reason=str(error)[:290] or '操作未完成，请稍后重试'
        if action in ('savePreset','deletePreset'):self.emit('presetFailed',reason)
        elif action in ('chat','open'):self.emit('chatFailed',reason)
        elif action=='saveJobs':self.emit('jobsFailed',reason)
        elif action=='logs':self.emit('logs',logbook.query(self.db,{}))
        self.note(reason)

    def finish(self,kind,data,error):
        if kind in ('updateProgress','updateReady'):
            self.updater.receive(kind,data,error)
            self.changed=True
            if kind=='updateReady':
                state=self.updater.state
                if state['phase']=='ready':self.note('新版已下载并通过校验')
                if state['phase']=='error':self.note(state['error'])
                self.log('系统运行','版本更新 · '+state['version'],step='下载安装包',
                         status={'idle':'已取消','ready':'已完成','error':'失败'}[state['phase']],
                         description=state['error'])
            return
        if kind=='release':
            self.release_busy=False
            self.changed=True
            state=self.feed.snapshot()
            if data and not error and not state['error']:self.manual_check=getattr(self,'manual_check',0)+1
            if error or state['error']:self.next_release_check=time.monotonic()+1800
            if data:self.note(error or state['error'] or state['status'])
            return
        if kind in ('groupSource','groupSelected'):
            name,epoch,src=data
            if epoch==self.cache.generation and self.cache.key and self.state=='in':
                if kind=='groupSelected' and self.recent.count(name)==1:
                    self.details.setdefault(name,{})['group']=True
                self.group_photos.enqueue(name,src,epoch,self.details.get(name))
            return
        if kind=='groupPhoto':
            name,epoch,key,photo=data
            if self.group_photos.current.get(name,())[:2]==(epoch,key):
                self.pending_photos[name]=(epoch,key,photo)
                self.merge_photos()
            return
        if kind in ('watch','delta'):
            if kind=='watch':self.active=None
            if not error and data and not self.cancel.is_set():self.apply_changes(*data)
            return
        if kind=='history':
            name,generation,rows,*extra=data
            if (generation==self.cache.generation and self.cache.key and self.state=='in'
                    and self.friends.count(name)<=1 and self.recent.count(name)<=1):
                try:
                    if chat_store.save(self.cache.db,self.cache.key,name,rows,removed=extra[0] if extra else ()):
                        self.emit('historyChanged',name)
                except (sqlite3.Error,OSError,ValueError):pass
            return
        if kind=='park':
            self.park()
            data.set()
            return
        if kind=='event':
            self.log('任务执行',data[0],**data[1])
            return
        if kind=='released':
            if self.chat:self.emit('chatClosed')
            self.detach()
            return
        if kind in ('early','progress'):
            if self.cancel.is_set():return
            self.state='in'
            if kind=='early':
                self.recent=list(data)
                self.details=dict(getattr(data,'details',{}))
            elif len(data)>=len(self.friends):
                if isinstance(data,Friends):
                    old=getattr(self.friends,'avatars',{})
                    merged={n:old[n] for n,count in Counter(data).items() if count==1 and n in old}
                    data=Friends(data,data.total,data.reason,{**merged,**data.avatars})
                self.friends=data
            self.sync_note='正在同步好友和会话…'
            self.changed=True
            return
        self.active=None
        if kind not in ('watch','health'):self.changed=True
        if kind=='probe':
            if error:
                self.account_result('unknown',None)
                self.sync_note=error
            else:self.account_result(*data)
        elif kind=='open':
            if self.cancel.is_set():
                self.detach()
            elif error:
                self.detach()
                if '会话列表' in error or '最近会话' in error:self.recheck()
                self.emit('chatFailed',error)
                self.log('系统运行','打开会话失败',status='失败',description=error)
            else:
                name,streak,*notice=data
                if notice:
                    self.chat=name
                    self.emit('showChat',name)
                    self.note(notice[0])
                self.session_ready=True
                self.last_chat=name
                self.watch.return_name=''
                self.next_capture=0
                self.watch.streak=0
                self.watch.back_after=0
                self.next_health=time.monotonic()+.25
                self.update_streak(name,streak)
                self.attach()
        elif kind=='health':
            state,streak=data or ('changed',None)
            if state!='ready':
                self.detach()
                if state=='expired':self.account_result('out',None)
                if not self.pending or self.pending[0]!='open':
                    if state in ('released','close'):self.emit('chatClosed')
                    else:self.emit('chatFailed','登录已失效' if state=='expired' else '会话已变化，请重新打开')
                if state!='released':self.recheck()
                else:
                    self.next_probe=0
                    self.watch.back_after=time.monotonic()+5
            elif streak:self.update_streak(self.chat,streak)
        elif kind=='catalog':
            if getattr(self,'catalog_epoch',self.cache.generation)!=self.cache.generation:
                self.attach()
                return
            self.watch.picker=time.monotonic()+25
            if data:
                name,source=data
                self.last_chat=name
                self.watch.return_name=name
                self.watch.back_after=time.monotonic()+4
            else:source={'items':[],'complete':False,'error':error}
            self.cache.start_catalog(source,self.catalog,None if self.offline else self.web)
            source['updated']=time.strftime('%H:%M:%S') if not source.get('error') else self.catalog.get('updated','')
            self.catalog=source
            self.log('表情同步',source.get('error') or f'已读取 {len(source["items"])} 个表情',
                     status='已完成' if source['complete'] else '需关注',complete=source['complete'])
            if not self.session.applied:self.detach()
            else:self.attach()
        elif kind=='logout' and not error:
            self.cache.unbind(erase=True)
            self.remembered=False
            with self.db:self.db.execute("DELETE FROM remembered WHERE platform='抖音'")
            self.account_result('out',None)
            self.note('已退出本助手中的抖音账号')
            self.next_probe=time.monotonic()+2
        elif kind in ('send','test'):
            job,props,test,started=self.running_job
            if not self.session.applied:
                self.watch.return_name=job[2]
                self.watch.back_after=time.monotonic()+4
            status,desc,messages=data or ('定位失败' if test else '未发出',error,[])
            if (error and error.startswith('私信正在编辑') and props['trigger']=='定时' and
                    time.monotonic()-self.queue_time<DRAFT_WAIT_SECONDS):
                self.waiting.appendleft((job,self.queue_day,props['batch'],self.queue_time))
                self.defer_until=time.monotonic()+1.5
                self.mark(job,'排队中')
                self.attach()
                return
            if props['trigger']=='定时':self.mark(job,status,self.queue_day)
            if status in ('未发出','定位失败') and '会话' in (desc or ''):self.next_deep=0
            self.log('任务执行',job[2]+' · '+status,**props,status=status,description=desc,
                     step='定位结果' if test else '任务结果',messages=messages,duration_ms=round((time.monotonic()-started)*1000))
            if props['trigger']!='定时' or status!='已发出':self.note(job[2]+' · '+status+' · '+desc)
            self.attach()
            self.next_probe=0
        elif error:self.failure(kind,error)

    def scheduler(self,now,stamp):
        if self.offline or stamp<self.next_timer:return
        self.next_timer=stamp+.3
        if self.core.poll(now):
            batch=uuid4().hex[:12]
            for job in due(self.db,now):
                self.waiting.append((job,now.date(),batch,stamp))
                self.mark(job,'排队中')
                self.log('任务执行',job[2]+' · 已加入执行队列',status='排队中',step='定时触发',batch=batch,
                         trigger='定时',planned=job[3],task=job[0],name=job[2],batch_title=job[3]+' 定时任务')
            if self.waiting and self.active in ('probe','watch') and self.state=='in' and not self.login.visible:self.cancel.set()
        if self.active or not self.waiting or stamp<self.defer_until:return
        job,day,batch,added=self.waiting.popleft()
        if day!=now.date() or self.db.execute("SELECT * FROM jobs WHERE id=?",(job[0],)).fetchone()!=job:
            self.mark(job,'已取消',day)
            return
        try:
            if job[5]=='提醒':
                preset,_=svc.content(job,options(self.db),day)
                self.mark(job,'已提醒')
                self.log('任务执行',job[2]+' · 已提醒',status='已提醒',trigger='定时',task=job[0],name=job[2],
                         batch=batch,planned=job[3],preset=preset['title'],step='显示提醒')
                self.root.bell()
                self.root.deiconify()
                self.root.lift()
                msg=job[2]+' · '+preset['title']+'\n'+'\n'.join(map(svc.message_label,preset['items']))[:480]
                self.root.after(1,lambda:messagebox.showinfo('到点提醒 · 请手动发送',msg,parent=self.root))
            else:
                if self.login.visible or self.login.needs_reset or self.state!='in':
                    if stamp-added<DRAFT_WAIT_SECONDS:
                        self.waiting.appendleft((job,day,batch,added))
                        self.next_probe=min(self.next_probe,stamp+1)
                        return
                    raise ValueError('抖音登录状态未确认，本次未发出')
                self.queue_time,self.queue_day=added,day
                self.dispatch(job,False,'定时',batch)
                self.mark(job,'执行中')
        except ValueError as exc:
            self.mark(job,'未发出')
            self.log('任务执行',str(exc),name=job[2],task=job[0],batch=batch,status='未发出')

    def tick(self):
        if self.closing:return
        try:
            if not self.ready and (self.shell.error or time.monotonic()-self.started>20):
                messagebox.showerror('界面加载失败',self.shell.error or 'WebView2 未完成启动，请检查运行环境。',parent=self.root)
                self.close(force=True)
                return
            for _ in range(80):
                if self.results.empty():break
                self.finish(*self.results.get_nowait())
            if getattr(self,'quit_after_download',False) and not self.updater.locked:
                self.quit_after_download=False
                self.close()
                if self.closing:return
            for _ in range(48):
                if self.shell.commands.empty():break
                action,p=self.shell.commands.get_nowait()
                try:self.action(action,p)
                except (ValueError,TypeError,RuntimeError,KeyError,sqlite3.Error,OSError) as exc:self.failure(action,exc)
            stamp=time.monotonic()
            now=datetime.now()
            minute=now.strftime('%Y-%m-%d %H:%M')
            if self.minute!=minute:
                self.minute=minute
                self.changed=True
            if self.ready:
                if getattr(self,'updater',None) and self.updater.helper is not None:
                    if self.updater.handoff(self.restart_blocker()):
                        self.close(force=True)
                        return
                    self.changed=True
                    self.publish()
                    return
                if stamp>=self.next_release_check and not self.release_busy:self.check_release()
                if self.cache.loader.pending and stamp>=self.next_pixels:
                    self.next_pixels=stamp+.14
                    update=self.cache.images(self.catalog)
                    if update:
                        self.emit('stickerPixels',update)
                        if not update['loading']:
                            self.changed=True
                self.scheduler(now,stamp)
                if not self.active and self.pending:
                    op,p=self.pending
                    self.pending=None
                    try:self.begin(op,p)
                    except (RuntimeError,ValueError) as exc:self.failure(op,exc)
                if not self.waiting or self.login.visible or self.login.needs_reset or self.state!='in':self.monitor(stamp)
                self.show_pending_video()
                if self.changed:self.publish()
        except Exception as exc:
            if not self.logged_error:
                self.logged_error=True
                self.log('系统运行','界面同步失败',status='失败',description=str(exc)[:240])
                self.note('同步异常 · '+str(exc))
        finally:
            if not self.closing:self.timer=self.root.after(42,self.tick)

    def close(self,force=False):
        if self.closing:return
        if not force and (self.active in ('send','test') or self.waiting):
            self.note('等待当前任务结束后再退出，可在设置中暂停未执行的任务')
            return
        if getattr(self,'updater',None):
            if not force and self.updater.helper is not None:return
            self.updater.stop()
            if not force and self.updater.locked:
                self.quit_after_download=True
                self.changed=True
                self.note('正在取消更新并清理临时文件，完成后将自动退出')
                return
        self.closing=True
        self.root.after_cancel(self.timer)
        self.cancel.set()
        self.group_photos.close()
        self.cache.close()
        if getattr(self,'video',None):self.video.close()
        self.web.close()
        self.shell.close()
        self.core.close()
        self.db.close()
        self.root.destroy()


def launch(home):
    root=tk.Tk()
    app=Desktop(root,home)
    try:root.mainloop()
    finally:
        if not app.closing:app.close(force=True)
