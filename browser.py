import ctypes as C,queue,json,time,threading
from tkinter import TclError
from ctypes.wintypes import RECT
from pathlib import Path
from native_chat import CHAT_SCALE
HOME_URL = 'https://www.douyin.com/'
SIGNIN_URL = HOME_URL + 'user/self'
P=C.c_void_p
W=C.c_wchar_p
I=C.c_long
def call(p,i,args=(),*vals):
    addr=C.cast(p,C.POINTER(C.POINTER(P)))[0][i]
    hr=C.WINFUNCTYPE(I,P,*args)(addr)(p,*vals)
    if hr<0:raise RuntimeError(f'WebView2 调用失败 {hr&0xffffffff:08x}')
def method(p,i,*args):
    call(p,i,[W]*len(args),*args)
class Handler:
    def __init__(self,fn):
        def query(this,iid,out):
            out[0]=this
            return 0
        self.callbacks=[C.WINFUNCTYPE(I,P,P,C.POINTER(P))(query),C.WINFUNCTYPE(I,P)(lambda s:2),C.WINFUNCTYPE(I,P)(lambda s:1),C.WINFUNCTYPE(I,P,P,P)(lambda s,x,y:fn(x,y) or 0)]
        self.v=(P*4)(*[C.cast(f,P) for f in self.callbacks])
        self.obj=C.pointer(C.cast(self.v,P))
class Browser:
    def __init__(self,frame,directory,mock=False):
        C.windll.ole32.CoInitializeEx(None,2)
        self.f=frame;self.folder=str(directory.resolve());self.mock=mock
        # Keep Tcl timer callbacks on a stable widget even if a chat frame
        # is destroyed after the controller has moved back to the login view.
        self.root=frame._root()
        self.owner=threading.get_ident()
        self.parent_hwnd=None
        self.requested_hwnd=frame.winfo_id()
        self.position=None
        self.pending=queue.Queue()
        self.chat_mode=False
        self.handlers=[]
        self.web=P();self.ctrl=None;self.error=None;self.busy=False
        self.closed=False
        self._media_frame=''
        self._frame_lock=threading.Lock()
        self.timer=self.root.after(5,self.poll)
    def attach(self,frame):
        """Move the existing WebView between Tk frames on its creating STA."""
        if threading.get_ident()!=self.owner:
            raise RuntimeError('请在 Tk 主线程切换抖音窗口')
        if self.closed:raise RuntimeError('抖音窗口已关闭')
        if frame.tk is not self.root.tk or not frame.winfo_exists():
            raise RuntimeError('抖音窗口不可用')
        hwnd=frame.winfo_id()
        if self.ctrl:
            self._reparent(hwnd)
        self.f=frame
        self.requested_hwnd=hwnd
        if self.timer is not None:self.root.after_cancel(self.timer)
        # Let Tk settle geometry first. Never show the old page for one frame
        # at its previous bounds/zoom in the new host.
        self.timer=self.root.after_idle(self.poll)
    def _reparent(self,hwnd):
        call(self.ctrl,4,[I],0)
        self.vis=False
        self.dim=self.position=None
        if hwnd!=self.parent_hwnd:
            # ICoreWebView2Controller.put_ParentWindow(HWND). Reparenting the
            # child HWND via Win32 SetParent alone would leave COM state stale.
            call(self.ctrl,22,[P],hwnd)
            self.parent_hwnd=hwnd
        call(self.ctrl,23)  # NotifyParentWindowPositionChanged
    def handler(self,fn):
        def guard(x,y):
            try:fn(x,y)
            except Exception as ex:self.error=str(ex)
            return 0
        h=Handler(guard)
        self.handlers.append(h)
        return h.obj
    def begin(self):
        self.busy=True
        self.loader=C.WinDLL(str(Path(__file__).parent/'webview/WebView2Loader.dll'))
        start=self.loader.CreateCoreWebView2EnvironmentWithOptions
        start.argtypes=[W,W,P,P]
        hr=start(None,self.folder,None,self.handler(self.onenv))
        if hr<0:raise RuntimeError('请检查 WebView2 运行环境')
    def onenv(self,hr,env):
        if self.closed:return
        if not env:raise RuntimeError('WebView2 初始化失败 '+str(hr))
        # Do not re-enter the Tk interpreter from a native completion callback.
        self.parent_hwnd=self.requested_hwnd
        call(env,3,[P,P],self.parent_hwnd,self.handler(self.onctrl))
    def onctrl(self,hr,c):
        if not c:raise RuntimeError('内嵌窗口初始化失败 '+str(hr))
        if self.closed:
            call(c,24)
            return
        call(c,1)
        self.ctrl=c
        call(c,25,[C.POINTER(P)],C.byref(self.web))
        # attach() may have run while CreateCoreWebView2Controller was pending.
        self._reparent(self.requested_hwnd)
        call(c,8,[C.c_double],.85)
        self.zoom=.85
        call(c,6,[RECT],RECT(0,0,1000,640))
        self.navigate_initial()
    def navigate_initial(self):
        if self.mock:method(self.web,6,'<html><body>Local WebView</body></html>')
        else:method(self.web,5,SIGNIN_URL if getattr(self,'start_for_login',False) else HOME_URL)
    def poll(self,immediate=False):
        if self.closed:return
        if immediate and self.timer is not None:self.root.after_cancel(self.timer)
        self.timer=None
        try:
            if self.ctrl and not self.error:
                w,h=self.f.winfo_width(),self.f.winfo_height()
                vis=self.f.winfo_ismapped() and min(w,h)>90
                if not vis and self.vis!=vis:
                    call(self.ctrl,4,[I],0);self.vis=vis
                zoom=1.1 if self.chat_mode else getattr(self,'base_zoom',.85)
                # The native conversation occupies the left 40% of a desktop
                # viewport. The parent HWND clips the rest, even after resize.
                dim=(round(w*CHAT_SCALE) if self.chat_mode else w,h) if vis else (1000,640)
                if zoom!=self.zoom:
                    call(self.ctrl,8,[C.c_double],zoom);self.zoom=zoom
                if min(dim)>90 and dim!=self.dim:
                    call(self.ctrl,6,[RECT],RECT(0,0,*dim));self.dim=dim
                if vis:
                    position=(self.f.winfo_rootx(),self.f.winfo_rooty())
                    if position!=self.position:
                        call(self.ctrl,23)
                        self.position=position
                if vis and self.vis!=vis and min(dim)>90:
                    call(self.ctrl,4,[I],1);self.vis=vis
            if not self.pending.empty():
                cmd,arg,out=self.pending.queue[0]
                if not self.busy:self.begin()
                if self.error or self.web.value:
                    self.pending.get()
                    try:self.execute(cmd,arg,out)
                    except Exception as e:out.put(e)
        except Exception as e:self.error=str(e)
        if not self.closed:
            self.timer=self.root.after(12 if not self.pending.empty() else 45,self.poll)
    def execute(self,cmd,arg,out):
        if self.error:raise RuntimeError(self.error)
        if cmd in ('js','text','enter','up','logout_cookies','logout_storage','image_frame','image_content'):
            def result(hr,value):
                try:
                    if hr:out.put(RuntimeError('网页执行失败'))
                    else:out.put(C.wstring_at(value) if value else 'null')
                finally:
                    self.finished.append(holder)
            cb=self.handler(result)
            holder=self.handlers[-1]
            if not hasattr(self,'finished'):self.finished=[]
            for done in self.finished:
                if done in self.handlers:self.handlers.remove(done)
            self.finished.clear()
            if cmd=='js':call(self.web,29,[W,P],arg,cb)
            elif cmd in ('image_frame','image_content'):
                call(self.web,36,[W,W,P],'Page.getFrameTree' if cmd=='image_frame' else 'Page.getResourceContent',
                     '{}' if cmd=='image_frame' else json.dumps(arg),cb)
            elif cmd.startswith('logout_'):
                # This host has a dedicated, app-only Douyin profile.
                if cmd=='logout_cookies':
                    call(self.web,36,[W,W,P],'Network.clearBrowserCookies','{}',cb)
                else:
                    call(self.web,36,[W,W,P],'Storage.clearDataForOrigin',
                         json.dumps(dict(origin='https://www.douyin.com',storageTypes='all')),cb)
            else:
                name='Input.insertText' if cmd=='text' else 'Input.dispatchKeyEvent'
                data={'text':arg} if cmd=='text' else dict(type='keyDown' if cmd=='enter' else 'keyUp',key='Enter',code='Enter',windowsVirtualKeyCode=13)
                call(self.web,36,[W,W,P],name,json.dumps(data),cb)
            return
        if cmd in ('home','signin'):
            self._media_frame=''
            method(self.web,5,SIGNIN_URL if cmd=='signin' else HOME_URL)
        out.put('ok')
    def request(self,cmd,arg=''):
        if self.closed:raise RuntimeError('抖音窗口已关闭')
        if cmd=='start' and self.web.value and not self.error:return 'ok'
        out=queue.Queue()
        self.pending.put((cmd,arg,out))
        # Tk marshals this event to the STA thread. Don't wait for the next
        # visibility/resize poll before dispatching an interactive request.
        try:self.root.after(0,self.poll,True)
        except (RuntimeError,TclError) as exc:
            if self.closed:raise RuntimeError('抖音窗口已关闭') from exc
        try:r=out.get(timeout=15)
        except queue.Empty:raise RuntimeError('浏览器响应超时，请重启助手再试')
        if isinstance(r,Exception):raise r
        return json.loads(r) if cmd=='js' else r
    def cached_image(self,src):
        """Read one validated picker resource from the current renderer's image cache."""
        from sticker_media import allowed,MAX_ORIGINAL
        import base64
        if self.mock or self.closed or not allowed(src):return b''
        with self._frame_lock:
            if not self._media_frame:
                info=json.loads(self.request('image_frame'))
                self._media_frame=info['frameTree']['frame']['id']
            frame=self._media_frame
        data=json.loads(self.request('image_content',{'frameId':frame,'url':src}))
        raw=data.get('content','')
        if not data.get('base64Encoded') or len(raw)>MAX_ORIGINAL*1.4:return b''
        return base64.b64decode(raw,validate=True)
    def close(self):
        self.closed=True
        if self.timer is not None:self.root.after_cancel(self.timer)
        if self.ctrl:
            call(self.ctrl,24)
            call(self.web,2)
            call(self.ctrl,2)
            self.ctrl=None
if __name__=='__main__':
    import tkinter as tk,threading
    r=tk.Tk();r.geometry('900x600')
    f=tk.Frame(r);f.pack(fill='both',expand=True)
    b=Browser(f,Path('smoke/testnative'),True)
    state=[]
    def check():
        try:
            print(b.request('start'),flush=True);time.sleep(1.2)
            state.append(b.request('js','document.body.innerText'))
            print(state,flush=True)
        finally:r.after(200,r.quit)
    threading.Thread(target=check,daemon=True).start()
    r.after(18500,r.quit);r.mainloop();b.close();r.destroy()
    assert state==['Local WebView']
