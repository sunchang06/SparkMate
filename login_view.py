"""Expose only Douyin's own sign-in panel. No login data passes through Tk."""
import tkinter as tk
from accounts import PROBE

BG = '#F3F6F8'
INK = '#162F3E'
MUTED = '#607582'
ACCENT = '#087F73'
PAPER = '#FFFFFF'
FONT = 'Microsoft YaHei UI'


def button(parent, text, command, primary=False, *, side='left', padx=12, danger=False):
    base = ACCENT if primary else ('#FBECEB' if danger else PAPER)
    fg = PAPER if primary else ('#A13934' if danger else '#274753')
    hover = '#066B62' if primary else ('#F8DCDA' if danger else '#E1F1EE')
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
  document.querySelectorAll('[data-sparkmate-signin]').forEach(el=>el.removeAttribute('data-sparkmate-signin'));
  return true;
}"""

SIGN_IN = r"""() => {
  const visible=e=>e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden';
  const nodes=s=>[...document.querySelectorAll(s)].filter(visible);
  const controls=nodes('[data-e2e="login-button"],header button,header [role=button],button,[role=button]');
  const login=controls.find(e=>e.matches('[data-e2e="login-button"]'))||
    controls.find(e=>/^(登录|立即登录|重新登录)$/.test(e.innerText.trim())&&!e.closest('article,[class*=comment i],.imContainer'));
  const forms=nodes('.douyin_login_new_class,[data-e2e=login-modal],[class*=login-modal i],[class*=loginModal i],[class*=login-panel i],[class*=loginPanel i],[role=dialog],.semi-modal');
  const isPanel=e=>{
    const r=e.getBoundingClientRect();
    return r.width>190 && r.height>145 && /(扫码登录|验证码登录|密码登录|手机号登录|扫码验证|打开抖音|安全验证|请使用抖音|登录抖音|抖音登录|使用抖音扫码)/.test(e.innerText);
  };
  let panel=forms.find(isPanel);
  if(!panel) {
    const label=nodes('div,span,h1,h2,h3,p').find(e=>e.children.length<=1&&/^(扫码登录|验证码登录|密码登录|扫码验证|安全验证|使用抖音扫码登录)$/.test(e.innerText.trim()));
    for(let e=label?.parentElement;e&&e!==document.body;e=e.parentElement){
      if(isPanel(e)&&e.querySelector('canvas,img,input,iframe')&&e.getBoundingClientRect().height>260){
        panel=e;break;
      }
    }
  }
  if(!panel){
    if(login && !(login.closest('[role=dialog],.semi-modal,[class*=login-panel i]')) &&
        (!login.dataset.sparkmateClicked || Date.now()-Number(login.dataset.sparkmateClicked)>4000)){
      login.dataset.sparkmateClicked=String(Date.now());login.click();
    }
    return login?'login_wait':'unknown';
  }
  const target=panel.closest('.douyin_login_new_class')||panel.closest('[role=dialog],.semi-modal')||panel;
  target.setAttribute('data-sparkmate-signin','');
  for(const e of nodes('[id*=captcha i],[class*=captcha i],[class*=verify-dialog i],[class*=verify_dialog i],iframe[src*=captcha i]'))
    e.setAttribute('data-sparkmate-signin','');
  const style=document.createElement('style');
  style.setAttribute('data-sparkmate-login','');
  style.textContent='body {background:#f3f6f8!important} body *:not([data-sparkmate-signin]):not([data-sparkmate-signin] *):not(:has([data-sparkmate-signin])) {visibility:hidden!important;pointer-events:none!important}';
  document.head.append(style);
  return 'login_ready';
}"""


def release_login(dy):
    dy.evaluate(UNMASK)


# Detect changes and restore styles within one page turn, so the feed cannot
# flash between checks. Keep masking the page until Tk withdraws this window.
LOGIN_CHECK = r"""() => {
  (__UNMASK__)();
  const state=(__PROBE__)(false);
  const result=state==='in'||state==='panel'?'in':(__SIGN_IN__)();
  if(result!=='login_ready'){
    const curtain=document.createElement('style');
    curtain.setAttribute('data-sparkmate-login','');
    curtain.textContent='body,body * {visibility:hidden!important;pointer-events:none!important}';
    document.head?.append(curtain);
  }
  return result;
}""".replace('__UNMASK__', UNMASK).replace('__PROBE__', PROBE).replace('__SIGN_IN__', SIGN_IN)


def login_step(dy):
    return dy.evaluate(LOGIN_CHECK)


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
        self.info = tk.Label(self, text='正在载入抖音登录界面…', bg=BG, fg=MUTED,
                             font=(FONT,11), justify='center')
        self.info.pack(expand=True,fill='both')
        self.frame = tk.Frame(self, width=1000, height=640, bg=BG)
        self.started = 0

    def show(self):
        if not self.visible:
            self.bar.pack_forget()
            self.frame.pack_forget()
            self.info.pack_forget()
            self.bar.pack(fill='x')
            self.title('登录抖音')
            self.minsize(min(680,self.size_hint[0]), min(510,self.size_hint[1]))
            self.visible = True
            self.started = 0
            self.render('login_wait')
            w,h = self.size_hint
            x = max(0,self.master.winfo_rootx()+(self.master.winfo_width()-w)//2)
            y = max(0,self.master.winfo_rooty()+(self.master.winfo_height()-h)//2)
            x = max(0,min(x,self.winfo_screenwidth()-w-16))
            y = max(0,min(y,self.winfo_screenheight()-h-82))
            self.geometry(f'{w}x{h}+{x}+{y}')
            self.deiconify()
            self.recheck()
        self.lift()

    def render(self, state):
        if state == 'login_ready':
            self.started = 0
            self.info.pack_forget()
            if not self.frame.winfo_manager():self.frame.pack(fill='both',expand=True)
        else:
            self.frame.pack_forget()
            self.started += 1
            self.info.configure(text='正在载入抖音登录界面…' if self.started<8 else
                                '暂时无法打开抖音登录界面，正在重试。请检查网络连接。')
            self.info.pack(fill='both',expand=True)

    def hide(self):
        self.visible = False
        self.withdraw()
        self.frame.pack_forget()
        self.needs_reset = True
        self.recheck()
