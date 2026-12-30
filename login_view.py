"""Expose only Douyin's own sign-in panel. No login data passes through Tk."""
import time
import tkinter as tk
from accounts import PROBE

BG = '#F3F6F8'
INK = '#162F3E'
MUTED = '#607582'
ACCENT = '#F45125'
PAPER = '#FFFFFF'
FONT = 'Microsoft YaHei UI'


def button(parent, text, command, primary=False, *, side='left', padx=12, danger=False):
    base = ACCENT if primary else ('#FBECEB' if danger else PAPER)
    fg = PAPER if primary else ('#A13934' if danger else '#274753')
    hover = '#DC441F' if primary else ('#F8DCDA' if danger else '#E1F1EE')
    control = tk.Button(parent, text=text, command=command, relief='flat', borderwidth=0,
                        bg=base, fg=fg, activebackground=hover, activeforeground=fg,
                        disabledforeground='#9DACB4', cursor='hand2', padx=padx, pady=6,
                        font=(FONT, 10, 'bold' if primary else 'normal'), takefocus=True)
    control.pack(side=side, padx=4)
    control.bind('<Enter>', lambda e: control.configure(bg=hover) if control['state']=='normal' else None)
    control.bind('<Leave>', lambda e: control.configure(bg=base) if control['state']!='disabled' else None)
    return control


# Hide page siblings only during sign-in. Keep the site's controls and login
# challenges intact. Never read form values, QR images, cookies or storage.
UNMASK = r"""() => {
  document.querySelector('style[data-sparkmate-login]')?.remove();
  document.querySelectorAll('[data-sparkmate-signin],[data-sparkmate-branch]').forEach(el=>{
    el.removeAttribute('data-sparkmate-signin');
    el.removeAttribute('data-sparkmate-branch');
  });
  return true;
}"""

# The active card is unchanged during most polls. Avoid stripping its styles or
# walking the video feed again on each check. Only its ancestors need masking.
LOGIN_CHECK = r"""(parked=false) => {
  const reset=__UNMASK__;
  const visible=e=>e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden';
  const panelText=/(扫码登录|验证码登录|密码登录|手机号登录|扫码验证|打开抖音|安全验证|请使用抖音|登录抖音|抖音登录|使用抖音扫码|已扫码|扫码成功|确认登录|请在手机)/;
  const isPanel=e=>{
    if(!e||!panelText.test(e.textContent||''))return false;
    const r=e.getBoundingClientRect();
    return r.width>190&&r.height>145&&visible(e);
  };
  const challenge='[id*=captcha i],[class*=captcha i],[class*=verify-dialog i],[class*=verify_dialog i],iframe[src*=captcha i]';
  const reveal=e=>{
    e.setAttribute('data-sparkmate-signin','');
    for(let p=e.parentElement;p&&p!==document.body&&p!==document.documentElement;p=p.parentElement)
      p.setAttribute('data-sparkmate-branch','');
  };
  const css=document.querySelector('style[data-sparkmate-login]');
  const active=document.querySelector('[data-sparkmate-signin=card]');
  if(active&&css&&isPanel(active)){
    for(const e of document.querySelectorAll(challenge))
      if(!active.contains(e)&&!e.contains(active)&&!e.hasAttribute('data-sparkmate-signin'))reveal(e);
    return 'login_ready';
  }
  if(css||active)reset();
  const cover=result=>{
    // A parked WebView is fully clipped by its native parent. Keep its login
    // scripts painting normally, without exposing any page content to the user.
    if(!parked&&document.head){
      const curtain=document.createElement('style');
      curtain.setAttribute('data-sparkmate-login','');
      curtain.textContent='body,body * {visibility:hidden!important;pointer-events:none!important}';
      document.head.append(curtain);
    }
    return result;
  };
  if(!document.body||!navigator.onLine)return cover('unknown');
  const forms='.douyin_login_new_class,[data-e2e=login-modal],[class*=login-modal i],[class*=loginModal i],[class*=login-panel i],[class*=loginPanel i],[role=dialog],.semi-modal';
  let panel=Array.from(document.querySelectorAll(forms)).find(isPanel);
  if(!panel&&panelText.test(document.body.textContent||'')){
    const label=Array.from(document.querySelectorAll('h1,h2,h3,p,span,div')).find(e=>
      e.children.length<=1&&/^(扫码登录|验证码登录|密码登录|扫码验证|安全验证|使用抖音扫码登录)$/.test(e.textContent.trim())&&visible(e));
    for(let e=label?.parentElement;e&&e!==document.body;e=e.parentElement){
      if(isPanel(e)&&e.querySelector('canvas,img,input,iframe')&&e.getBoundingClientRect().height>260){
        panel=e;break;
      }
    }
  }
  if(panel){
    const target=panel.closest('.douyin_login_new_class')||panel.closest('[role=dialog],.semi-modal')||panel;
    reveal(target);
    target.setAttribute('data-sparkmate-signin','card');
    for(const e of document.querySelectorAll(challenge))
      if(!target.contains(e)&&!e.contains(target))reveal(e);
    const style=document.createElement('style');
    style.setAttribute('data-sparkmate-login','');
    const outside=':is(body,[data-sparkmate-branch]) > :not([data-sparkmate-signin]):not([data-sparkmate-branch])';
    style.textContent='body{background:#f3f6f8!important} '+outside+','+outside+' *{visibility:hidden!important;pointer-events:none!important}';
    document.head.append(style);
    return 'login_ready';
  }
  const valid=e=>!e.closest('article,[class*=comment i],.imContainer,[contenteditable=true],[role=dialog],.semi-modal,[class*=login-panel i],form')&&visible(e);
  const named=e=>/^(登录|立即登录|重新登录)$/.test(e.textContent.trim())&&valid(e);
  const login=Array.from(document.querySelectorAll('[data-e2e="login-button"]')).find(valid)||
    Array.from(document.querySelectorAll('header button,header [role=button],button,[role=button]')).find(named)||
    Array.from(document.querySelectorAll('header div,header span,nav div,nav span')).find(e=>e.children.length<=1&&named(e));
  if(login){
    if(!login.dataset.sparkmateClicked||Date.now()-Number(login.dataset.sparkmateClicked)>4000){
      login.dataset.sparkmateClicked=String(Date.now());
      login.click();
    }
    return cover('login_wait');
  }
  const state=(__PROBE__)(false);
  return cover(state==='in'||state==='panel'?'in':'unknown');
}""".replace('__UNMASK__', UNMASK).replace('__PROBE__', PROBE)


def release_login(dy):
    dy.evaluate(UNMASK)


def login_step(dy, parked=False):
    return dy.evaluate(LOGIN_CHECK, parked)


class LoginWindow(tk.Toplevel):
    def __init__(self, root, recheck):
        super().__init__(root)
        self.withdraw()
        self.title('登录抖音')
        self.configure(bg=BG)
        self.transient(root)
        self.visible = False
        self.needs_reset = False
        self.recheck = recheck
        self.dismiss = self.hide
        self.protocol('WM_DELETE_WINDOW', lambda: self.dismiss())
        self.bind('<Escape>', lambda e: self.hide() if self.visible else None)
        self.size_hint=(min(860,root.winfo_screenwidth()-40), min(650,root.winfo_screenheight()-90))
        self.geometry('%dx%d'%self.size_hint)
        self.minsize(min(680,self.size_hint[0]), min(510,self.size_hint[1]))
        self.bar=bar = tk.Frame(self, bg=PAPER, padx=16, pady=9)
        bar.pack(fill='x')
        tk.Label(bar, text='登录抖音', font=(FONT,14,'bold'), bg=PAPER, fg=INK).pack(side='left')
        button(bar, '关闭', self.hide, side='right')
        self.retry_requested=False
        self.ready=False
        self.since=0.
        self.timer=None
        self.stage='unknown'
        self.reload_button=button(bar, '重新加载', self.retry, side='right')
        self.info = tk.Label(self, text='正在载入抖音登录界面…', bg=BG, fg=MUTED,
                             font=(FONT,11), justify='center')
        self.info.pack(expand=True,fill='both')
        self.frame = tk.Frame(self, width=1000, height=640, bg=BG)

    def show(self):
        if not self.visible:
            self.bar.pack_forget()
            self.frame.pack_forget()
            self.frame.place_forget()
            self.info.pack_forget()
            self.bar.pack(fill='x')
            self.title('登录抖音')
            self.minsize(min(680,self.size_hint[0]), min(510,self.size_hint[1]))
            self.visible = True
            self.ready=False
            self.retry_requested=False
            self.since=time.monotonic()
            self.render('unknown')
            w,h = self.size_hint
            x = max(0,self.master.winfo_rootx()+(self.master.winfo_width()-w)//2)
            y = max(0,self.master.winfo_rooty()+(self.master.winfo_height()-h)//2)
            x = max(0,min(x,self.winfo_screenwidth()-w-16))
            y = max(0,min(y,self.winfo_screenheight()-h-82))
            self.geometry(f'{w}x{h}+{x}+{y}')
            self.deiconify()
            self.recheck()
        self.lift()

    def update_wait(self):
        self.timer=None
        if not self.visible or self.ready:return
        delay=time.monotonic()-self.since
        if delay>=8:
            title='抖音响应较慢，仍在尝试加载'
            detail='可以点击右上角“重新加载”，或检查网络连接。'
        elif self.stage=='login_wait':
            title='正在打开抖音登录面板'
            detail='登录后将自动同步好友与会话'
        else:
            title='正在连接抖音'
            detail='等待抖音网页响应'
        self.info.configure(text=f'{title}  ·  {int(delay)} 秒\n\n{detail}')
        self.timer=self.after(500,self.update_wait)

    def retry(self):
        if not self.visible or self.ready:return
        self.retry_requested=True
        self.since=time.monotonic()
        self.stage='unknown'
        self.recheck()

    def render(self,state):
        self.stage=state
        if state=='login_ready':
            if self.ready:return
            self.ready=True
            if self.timer is not None:self.after_cancel(self.timer);self.timer=None
            self.info.pack_forget()
            self.reload_button.pack_forget()
            self.frame.place_forget()
            self.frame.pack(fill='both',expand=True)
            return
        if self.ready:
            self.ready=False
            self.since=time.monotonic()
        # Move the live controller outside the clipped client area while
        # waiting. An unmapped WebView can throttle the login app's renderer.
        if self.frame.winfo_manager()!='place':
            self.frame.pack_forget()
            self.frame.place(relx=1,x=8,y=0,width=self.size_hint[0],height=self.size_hint[1]-56)
        if not self.reload_button.winfo_manager():self.reload_button.pack(side='right',padx=4)
        if not self.info.winfo_manager():self.info.pack(fill='both',expand=True)
        if self.timer is None:self.update_wait()

    def hide(self):
        self.visible=False
        self.ready=False
        self.retry_requested=False
        if self.timer is not None:self.after_cancel(self.timer);self.timer=None
        self.withdraw()
        self.frame.pack_forget()
        self.frame.place_forget()
        self.needs_reset=True
        self.recheck()
