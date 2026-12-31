"""Keep shared-video navigation and playback outside the IM controller."""
import ctypes as C
import json
from pathlib import Path
import time
import tkinter as tk
from urllib.parse import urlsplit

from browser import Browser, P, I, call, method
from login_view import button, FONT, INK, MUTED, PAPER
from shared_video import video_url


def _string(args, index):
    result = P()
    try:
        call(args, index, [C.POINTER(P)], C.byref(result))
        return C.wstring_at(result) if result.value else ''
    finally:
        if result.value:
            C.windll.ole32.CoTaskMemFree(result)


def _listen(host, index, callback):
    token = C.c_longlong()
    call(host.web, index, [P, C.POINTER(C.c_longlong)], host.handler(callback), C.byref(token))


class ChatBrowser(Browser):
    """Native callbacks run on the STA and only enqueue a validated work address."""
    pending_video = ''
    _last_video = ('', 0.)

    def navigate_initial(self):
        _listen(self, 7, self._navigation)
        _listen(self, 44, self._popup)
        _listen(self, 34, self._message)
        super().navigate_initial()

    def _queue(self, url):
        now = time.monotonic()
        old, stamp = self._last_video
        if url and (url != old or now - stamp > .6):
            self._last_video = url, now
            self.pending_video = url

    def _message(self, sender, args):
        if self.closed or not self.chat_mode:
            return
        try:
            source = urlsplit(_string(args, 3))
            if not (source.scheme == 'https' and source.netloc in ('douyin.com', 'www.douyin.com')
                    or self.mock and source.geturl() == 'about:blank'):
                return
            raw = _string(args, 4)
            if len(raw) > 4600:
                return
            obj = json.loads(raw)
            if isinstance(obj, dict) and set(obj) == {'sharedVideo'}:
                self._queue('unavailable' if obj['sharedVideo']=='' else video_url(obj['sharedVideo']))
        except (ValueError, RuntimeError, RecursionError):
            return

    def _navigation(self, sender, args):
        if not self.chat_mode or self.closed:
            return
        try:
            url = video_url(_string(args, 3))
            if url:
                call(args, 8, [I], 1)  # ICoreWebView2NavigationStartingEventArgs.Cancel
                self._queue(url)
        except RuntimeError:
            return

    def _popup(self, sender, args):
        if not self.chat_mode or self.closed:
            return
        try:
            call(args, 6, [I], 1)  # Handled. Never let a popup replace the IM view.
            self._queue(video_url(_string(args, 3)))
        except RuntimeError:
            return


class VideoBrowser(Browser):
    """A second WebView with the same user-data folder and no app command bridge."""
    target = ''
    state = 'idle'
    navigation_id = None

    def navigate_initial(self):
        _listen(self, 7, self._starting)
        _listen(self, 15, self._completed)
        _listen(self, 44, lambda sender, args: call(args, 6, [I], 1))
        if self.target:
            method(self.web, 5, self.target)

    def _starting(self, sender, args):
        raw = _string(args, 3)
        if raw == 'about:blank':
            return
        if not self.target or not video_url(raw):
            call(args, 8, [I], 1)
            if self.target and self.state == 'loading':
                self.state = 'failed'
            return
        nav_id = C.c_ulonglong()
        call(args, 9, [C.POINTER(C.c_ulonglong)], C.byref(nav_id))
        self.navigation_id = nav_id.value

    def _completed(self, sender, args):
        if not self.target:
            return
        nav_id = C.c_ulonglong()
        call(args, 5, [C.POINTER(C.c_ulonglong)], C.byref(nav_id))
        if nav_id.value != self.navigation_id:
            return
        success = I()
        call(args, 3, [C.POINTER(I)], C.byref(success))
        self.state = 'ready' if success.value else 'failed'

    def load(self, url):
        self.target = video_url(url)
        if not self.target:
            raise ValueError('无法识别这条视频的播放地址')
        self.state = 'loading'
        self.navigation_id = None
        if not self.busy:
            self.begin()
        elif self.web.value:
            method(self.web, 5, self.target)

    def stop(self):
        self.target = ''
        self.state = 'idle'
        self.navigation_id = None
        if self.ctrl and not self.closed:
            try:
                method(self.web, 5, 'about:blank')
            except RuntimeError:
                self.close()


class VideoWindow:
    """One reusable player per desktop. Closing discards the document and audio."""
    def __init__(self, root, folder):
        self.root = root
        self.window = w = tk.Toplevel(root)
        w.withdraw()
        w.title('好友分享的视频  ·  SparkMate')
        w.configure(bg=PAPER)
        w.transient(root)
        w.protocol('WM_DELETE_WINDOW', self.hide)
        w.bind('<Escape>', lambda _: self.hide())
        w.minsize(640, 440)
        bar = tk.Frame(w, bg=PAPER, padx=10, pady=8)
        bar.pack(fill='x')
        button(bar, '‹  返回会话', self.hide)
        tk.Frame(bar, width=1, height=18, bg='#e6e8ed').pack(side='left', padx=9)
        tk.Label(bar, text='好友分享的视频', font=(FONT, 11, 'bold'), fg=INK, bg=PAPER).pack(side='left', padx=7)
        button(bar, '重新加载', self.retry, side='right')
        self.status = tk.Label(bar, fg=MUTED, bg=PAPER, font=(FONT, 9))
        self.status.pack(side='right', padx=6)
        self.body = tk.Frame(w, bg='#18191f')
        self.body.pack(fill='both', expand=True)
        self.tip = tk.Label(self.body, bg='#18191f', fg='#eeeef2', font=(FONT, 11))
        self.tip.place(relx=.5, rely=.5, anchor='center')
        self.frame = tk.Frame(self.body, bg='#18191f')
        self.host = VideoBrowser(self.frame, Path(folder))
        self.visible = False
        self.timer = None
        self.url = ''

    def show(self, url):
        url = video_url(url)
        if not url:
            return
        if not self.visible:
            root = self.root
            width = min(1150, root.winfo_screenwidth()-40, max(820, root.winfo_width()-100))
            height = min(790, root.winfo_screenheight()-90, max(560, root.winfo_height()-60))
            x = max(0, root.winfo_rootx()+(root.winfo_width()-width)//2)
            y = max(0, root.winfo_rooty()+(root.winfo_height()-height)//2-15)
            self.window.geometry(f'{width}x{height}+{x}+{y}')
        self.visible = True
        self.window.deiconify()
        self.window.lift()
        self.url = url
        self.retry()

    def retry(self):
        if not self.visible:
            return
        if self.timer is not None:
            self.window.after_cancel(self.timer)
            self.timer = None
        self.frame.place_forget()
        self.tip.configure(text='正在打开视频…')
        self.status.configure(text='')
        self.started = time.monotonic()
        try:
            if self.host.error or self.host.closed:
                if not self.host.closed:
                    self.host.close()
                self.host = VideoBrowser(self.frame, Path(self.host.folder))
            self.host.load(self.url)
        except (RuntimeError, OSError):
            self.host.state = 'failed'
        self._check()

    def _check(self):
        self.timer = None
        if not self.visible:
            return
        elapsed = time.monotonic() - self.started
        if self.host.error or self.host.state == 'failed':
            self.frame.place_forget()
            self.tip.configure(text='视频暂时无法打开，请重新加载或返回会话')
            self.status.configure(text='加载失败')
            return
        if self.host.state == 'ready':
            self.frame.place(x=0, y=0, relwidth=1, relheight=1)
            self.status.configure(text='')
            return
        if elapsed > 22:
            self.host.stop()
            self.tip.configure(text='加载超时，请检查网络后重新加载')
            self.status.configure(text='加载超时')
            return
        self.status.configure(text='正在加载…' if elapsed < 5 else '网络较慢，仍在加载…')
        self.timer = self.window.after(90, self._check)

    def hide(self):
        if not self.visible:
            return
        self.visible = False
        if self.timer is not None:
            self.window.after_cancel(self.timer)
            self.timer = None
        self.url = ''
        self.window.withdraw()
        self.frame.place_forget()
        self.host.stop()

    def close(self):
        self.hide()
        self.host.close()
        self.window.destroy()
