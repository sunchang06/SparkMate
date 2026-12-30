"""In-memory Douyin inbox. The original web page owns all chat history and input."""
from collections import Counter
import tkinter as tk
from tkinter import ttk, font as tkfont
from avatar_list import decode_avatar
from task_ui import FONT, INK, MUTED, PAPER, ACCENT, button

LINE='#E1E8EB'
DARK='#252632'


def fit(font,text,width):
    if width<=0:return ''
    if font.measure(text)<=width:return text
    lo,hi=0,len(text)
    while lo<hi:
        mid=(lo+hi+1)//2
        if font.measure(text[:mid]+'…')<=width:lo=mid
        else:hi=mid-1
    return text[:lo]+'…' if lo else ''


class Inbox(tk.Frame):
    """The left rail mirrors the sidebar. Only explicit selection opens a chat."""
    def __init__(self,parent,portraits,open_chat,create_task,plans):
        super().__init__(parent,bg=LINE,highlightthickness=1,highlightbackground=LINE)
        self.open_chat=open_chat
        self.create_task=create_task
        self.plans=plans
        self.portraits=portraits
        self.names=[]
        self.details={}
        self.selected=''
        self.ambiguous=set()
        self.filtered=[]
        self.index=-1
        self.hover=-1
        self.pending_paint=None
        self.pictures={}
        self.live={}
        self.current=None
        self.was_opened=False
        self.known=False
        self.account='unknown'
        self.issue=''
        self.font_name=tkfont.Font(self,family=FONT,size=10,weight='bold')
        self.font_note=tkfont.Font(self,family=FONT,size=9)
        self.font_time=tkfont.Font(self,family='Segoe UI',size=9)
        self.line_height=max(68,self.font_name.metrics('linespace')+self.font_note.metrics('linespace')+23)
        self.rail=tk.Frame(self,bg=PAPER,width=300)
        self.rail.pack(side='left',fill='y')
        self.rail.pack_propagate(False)
        strip=tk.Frame(self.rail,bg=PAPER)
        strip.pack(fill='x',padx=15,pady=(14,9))
        tk.Label(strip,text='全部会话',fg=INK,bg=PAPER,font=(FONT,12,'bold')).pack(side='left')
        self.count=tk.Label(strip,text='',fg=ACCENT,bg=PAPER,font=('Segoe UI',11,'bold'))
        self.count.pack(side='left',padx=7)
        self.query=tk.StringVar(master=self)
        search=tk.Frame(self.rail,bg='#F1F5F6',highlightthickness=1,highlightbackground=LINE)
        search.pack(fill='x',padx=14,pady=(0,10))
        tk.Label(search,text='\ue721',font=('Segoe MDL2 Assets',11),fg=MUTED,bg=search['bg']).pack(side='left',padx=(10,4))
        self.input=tk.Entry(search,textvariable=self.query,relief='flat',bg=search['bg'],fg=INK,
                            insertbackground=ACCENT,bd=0,width=1)
        self.input.pack(side='left',fill='x',expand=True,pady=8)
        self.placeholder=tk.Label(self.input,text='搜索会话',bg=search['bg'],fg=MUTED,cursor='xterm')
        self.placeholder.place(x=1,rely=.5,anchor='w')
        self.placeholder.bind('<Button-1>',lambda ev:self.input.focus_set())
        self.input.bind('<FocusIn>',lambda e:self.placeholder.place_forget())
        self.input.bind('<FocusOut>',lambda e:self.hint())
        self.clear=tk.Button(search,text='×',font=('Segoe UI',12),fg=MUTED,bg=search['bg'],
            relief='flat',cursor='hand2',bd=0,command=lambda:self.query.set(''))
        self.query.trace_add('write',self.filter)
        self.input.bind('<Escape>',lambda e:self.query.set(''))
        self.input.bind('<Return>',lambda e:self.choose(self.index if self.index>=0 else 0))
        self.input.bind('<Down>',lambda e:self.step(1))
        tk.Frame(self.rail,bg=LINE,height=1).pack(fill='x')
        wrap=tk.Frame(self.rail,bg=PAPER)
        wrap.pack(fill='both',expand=True)
        self.canvas=c=tk.Canvas(wrap,bg=PAPER,highlightthickness=0,bd=0,takefocus=True,
                                yscrollincrement=1,width=1,height=1)
        self.scroll=ttk.Scrollbar(wrap,command=self.scroll_to)
        self.scroll.pack(side='right',fill='y')
        c.configure(yscrollcommand=self.scroll.set)
        c.pack(fill='both',expand=True)
        c.bind('<Configure>',self.redraw)
        c.bind('<Motion>',self.move)
        c.bind('<Leave>',lambda e:self.move(None))
        c.bind('<Button-1>',self.click)
        c.bind('<MouseWheel>',self.wheel)
        c.bind('<Down>',lambda e:self.step(1))
        c.bind('<Up>',lambda e:self.step(-1))
        c.bind('<Return>',lambda e:self.choose(self.index))
        c.bind('<space>',lambda e:self.choose(self.index))
        self.right=tk.Frame(self,bg=PAPER)
        self.right.pack(side='left',fill='both',expand=True,padx=(1,0))
        self.bar=tk.Frame(self.right,bg=PAPER)
        self.badge=tk.Label(self.bar,bg='#FFF1E6',fg='#A44712',font=(FONT,10,'bold'),padx=9,pady=5)
        self.badge.pack(side='left',padx=(12,6),pady=8)
        self.close_button=button(self.bar,'关闭会话',lambda:self.current and self.current.close(),side='right',padx=8)
        self.plan_button=button(self.bar,'为此人建任务',lambda:self.create_task(self.selected),side='right',padx=8)
        self.more=button(self.bar,'火花详情',self.toggle,side='right',padx=8)
        self.summary=tk.Label(self.bar,bg=PAPER,fg=MUTED,anchor='w',width=1,font=(FONT,9))
        self.summary.pack(side='left',fill='x',expand=True,padx=4)
        self.info=tk.Frame(self.right,bg='#F6F9F9',padx=14,pady=8)
        self.info_title=tk.Label(self.info,bg=self.info['bg'],fg=INK,anchor='w',font=(FONT,10,'bold'))
        self.info_title.pack(fill='x')
        self.info_text=tk.Label(self.info,bg=self.info['bg'],fg='#48636C',anchor='w',justify='left',font=(FONT,9))
        self.info_text.pack(fill='x',pady=(3,0))
        self.notice=tk.Label(self.right,bg='#FFF3DB',fg='#884810',anchor='center',pady=5,
                             text='正在编辑，定时任务最多等待 1 分钟')
        self.stage=tk.Frame(self.right,bg='#F9FBFC')
        self.stage.pack(fill='both',expand=True)
        self.web=tk.Frame(self.stage,bg=DARK)
        self.blank=tk.Frame(self.stage,bg=self.stage['bg'])
        self.art=tk.Canvas(self.blank,bg=self.stage['bg'],width=86,height=72,highlightthickness=0)
        self.art.pack(pady=(0,14))
        self.art.create_oval(5,4,78,66,fill='#E0F4F0',outline='')
        self.art.create_polygon(23,48,19,64,39,54,fill='#E0F4F0')
        for x in (27,42,57):self.art.create_oval(x-3,32,x+3,38,fill=ACCENT,outline='')
        self.head=tk.Label(self.blank,bg=self.stage['bg'],fg=INK,font=(FONT,14,'bold'))
        self.head.pack()
        self.note=tk.Label(self.blank,bg=self.stage['bg'],fg=MUTED,font=(FONT,10),wraplength=375,justify='center')
        self.note.pack(pady=(7,10))
        self.retry=button(self.blank,'重试',lambda:self.current and self.current.retry(),True)
        self.retry.pack_forget()
        self.idle()
        self.bind('<Configure>',self.resize)

    def resize(self,event):
        if event.widget is not self:return
        width=max(268,min(332,round(event.width*.31)))
        if self.rail.cget('width')!=width:self.rail.configure(width=width)
        self.info_text.configure(wraplength=max(280,event.width-width-44))
        self.redraw()

    def hint(self):
        if not self.query.get() and self.focus_get()!=self.input:self.placeholder.place(x=1,rely=.5,anchor='w')
        else:self.placeholder.place_forget()

    def idle(self):
        self.selected=''
        self.current=None
        self.bar.pack_forget()
        self.info.pack_forget()
        self.notice.pack_forget()
        self.web.pack_forget()
        self.more.configure(text='火花详情')
        self.message('选择一条会话','点击左侧头像或昵称查看聊天记录和火花状态')
        self.redraw()

    def message(self,title,note='',retry=False):
        self.head.configure(text=title)
        self.note.configure(text=note)
        self.retry.pack_forget()
        if retry:self.retry.pack(pady=(4,0))
        self.blank.place(relx=.5,rely=.48,anchor='center')

    def sync(self,names,details,duplicates,account,issue=''):
        self.account=account
        self.issue=issue
        self.known=names is not None
        self.names=list(names or ())
        self.ambiguous=set(duplicates)|{n for n,c in Counter(self.names).items() if c>1}
        self.details={k:dict(v) for k,v in details.items() if k not in self.ambiguous}
        self.live.clear()
        self.pictures.clear()
        self.filter(reset=False)
        if self.current:self.update_header()

    def filter(self,*_,reset=True):
        needle=self.query.get().strip().casefold()
        self.filtered=[n for n in self.names if needle in n.casefold()]
        self.index=self.filtered.index(self.selected) if self.selected in self.filtered else -1
        self.hover=-1
        self.count.configure(text=f'{len(self.filtered)} / {len(self.names)}' if needle else str(len(self.names)) if self.known else '')
        self.hint()
        if self.query.get():self.clear.pack(side='right',padx=6)
        else:self.clear.pack_forget()
        self.canvas.configure(scrollregion=(0,0,1,len(self.filtered)*self.line_height))
        if reset:self.canvas.yview_moveto(0)
        self.redraw()

    def scroll_to(self,*args):
        self.canvas.yview(*args)
        self.hover=-1
        self.redraw()

    def wheel(self,event):
        delta=int(-event.delta*self.line_height/80)
        self.scroll_to('scroll',delta,'units')
        return 'break'

    def move(self,event):
        pos=int(self.canvas.canvasy(event.y)//self.line_height) if event else -1
        if pos>=len(self.filtered):pos=-1
        if pos!=self.hover:
            self.hover=pos
            self.canvas.configure(cursor='hand2' if pos>=0 else '')
            self.redraw()

    def ensure_visible(self,i):
        if i<0:return
        y=self.canvas.canvasy(0)
        h=self.canvas.winfo_height()
        total=self.line_height*len(self.filtered)
        top=i*self.line_height
        if y>top:self.canvas.yview_moveto(top/total)
        elif top+self.line_height>y+h:self.canvas.yview_moveto(max(0,top+self.line_height-h)/total)

    def step(self,by):
        if not self.filtered:return 'break'
        self.canvas.focus_set()
        self.index=max(0,min(len(self.filtered)-1,self.index+by))
        self.ensure_visible(self.index)
        self.redraw()
        return 'break'

    def click(self,event):
        self.canvas.focus_set()
        self.choose(int(self.canvas.canvasy(event.y)//self.line_height))

    def choose(self,i):
        if not 0<=i<len(self.filtered):return
        self.index=i
        self.redraw()
        self.open_chat(self.filtered[i])

    def redraw(self,*_):
        if not self.pending_paint:self.pending_paint=self.after_idle(self.paint)

    def paint(self):
        self.pending_paint=None
        c=self.canvas
        c.delete('all')
        if not self.winfo_ismapped():return
        w,h=c.winfo_width(),c.winfo_height()
        if not self.filtered:
            label=('没有匹配的会话' if self.names else '请先登录抖音' if self.account=='out' else
                   self.issue or ('暂时没有会话' if self.known else '正在同步抖音会话…'))
            c.create_text(w/2,56,text=label,width=max(100,w-30),justify='center',font=self.font_note,fill=MUTED)
            return
        line=self.line_height
        first=max(0,int(c.canvasy(0)//line))
        for i in range(first,min(len(self.filtered),first+h//line+2)):
            n=self.filtered[i]
            data=self.details.get(n,{})
            y=i*line
            active=n==self.selected
            bg='#DEF2EE' if active else '#F0F6F7' if i in (self.hover,self.index) else PAPER
            c.create_rectangle(0,y,w,y+line,fill=bg,outline='')
            if active:c.create_rectangle(0,y,3,y+line,fill=ACCENT,outline='')
            pic=self.portraits.fallback
            if n not in self.ambiguous:
                raw=data.get('avatar')
                if raw and raw not in self.pictures:self.pictures[raw]=decode_avatar(self,raw)
                pic=self.pictures.get(raw) or self.portraits.get('抖音',n)
            c.create_image(32,y+line//2,image=pic)
            stamp=data.get('time','')
            if stamp:
                stamp=fit(self.font_time,stamp,83)
                c.create_text(w-11,y+line/2-11,text=stamp,anchor='e',fill=MUTED,font=self.font_time)
            right=w-15-self.font_time.measure(stamp)
            c.create_text(61,y+line/2-11,text=fit(self.font_name,n,right-65),anchor='w',fill=INK,font=self.font_name)
            streak=self.live.get(n,data.get('streak',''))
            status=streak_caption(streak,True)
            if status:
                status=fit(self.font_note,status,91)
                c.create_text(w-11,y+line/2+12,text=status,anchor='e',fill=streak_color(streak),font=self.font_note)
            subtitle='同名会话，请设置唯一备注' if n in self.ambiguous else data.get('preview') or '查看聊天记录'
            c.create_text(61,y+line/2+12,text=fit(self.font_note,subtitle,w-80-self.font_note.measure(status)),
                          anchor='w',fill='#557079' if active else MUTED,font=self.font_note)
            c.create_line(61,y+line-1,w-8,y+line-1,fill='#EDF1F3')

    def select(self,owner):
        self.current=owner
        self.selected=owner.name
        if self.selected not in self.filtered and self.query.get():self.query.set('')
        self.index=self.filtered.index(self.selected) if self.selected in self.filtered else -1
        self.bar.pack(fill='x',before=self.stage)
        def reveal_row():
            if owner is not self.current:return
            self.ensure_visible(self.index)
            self.redraw()
        self.after_idle(reveal_row)
        self.update_header()
        self.redraw()

    def set_live(self,streak):
        if self.selected and streak!=self.live.get(self.selected):
            if not streak and self.selected not in self.live:return
            self.live[self.selected]=streak
            self.update_header()
            self.redraw()

    def update_header(self):
        if not self.current:return
        n=self.selected
        streak=self.live.get(n,self.details.get(n,{}).get('streak',''))
        caption=streak_caption(streak)
        self.badge.configure(text=caption or '火花未显示',fg=streak_color(streak),bg='#FFF1E6' if streak else '#EDF2F4')
        plans=self.plans(n)
        self.summary.configure(text=(f'今日 {len(plans)} 项任务' if len(plans)>1 else
                                     '  ·  '.join(plans[0][::2]) if plans else '未设置任务'))
        self.info_title.configure(text=f'{n}   ·   '+(caption or '抖音未显示火花信息'))
        lines=['   ·   '.join(p) for p in plans]
        self.info_text.configure(text=('今日计划    '+'      '.join(lines[:4]) if lines else '今天没有为此会话安排任务')+
                                 (f'    另有 {len(lines)-4} 项' if len(lines)>4 else '')+
                                 '\n任务状态只记录助手的操作，火花以抖音显示为准。')

    def toggle(self):
        if self.info.winfo_manager():
            self.info.pack_forget()
            self.more.configure(text='火花详情')
        else:
            self.update_header()
            self.info.pack(fill='x',before=self.stage)
            self.more.configure(text='收起详情')


def streak_caption(value,short=False):
    if not isinstance(value,str) or not value:return ''
    if value.isdecimal():return f'{value} 天' if short else f'火花 {value} 天'
    return value[:18]


def streak_color(value):
    if not value or any(key in value for key in ('灰','未点亮','已熄灭','已断')):return '#617581'
    return '#B64B13'


class InlineChat:
    """One handle per request prevents late replies from revealing a previous chat."""
    def __init__(self,inbox,login,host,name,retry,on_close,previous=None):
        self.inbox=inbox
        self.login=login
        self.host=host
        self.name=name
        self.retry=retry
        self.on_close=on_close
        self.closed=False
        self.showing=False
        self.allow_schedule=False
        self.wait_since=None
        self.parked=False
        if previous is not None:
            previous.closed=True
            previous.showing=False
        inbox.select(self)
        self.loading()

    def park(self):
        # Keep the controller mapped at the same size. Its parent clips the
        # entire web child while the site returns to the conversation list.
        # Moving focus first prevents keystrokes reaching the old composer.
        box=self.inbox
        box.canvas.focus_set()
        if not self.host.chat_mode:
            self.host.chat_mode=True
            self.host.attach(box.web)
        box.web.place(relx=1,y=0,relwidth=1,relheight=1)
        box.web.update_idletasks()
        self.parked=True

    def hide_web(self):
        self.showing=False
        self.inbox.web.place_forget()
        self.parked=False
        if not self.host.chat_mode:return
        self.host.chat_mode=False
        self.host.attach(self.login.frame)

    def loading(self):
        self.allow_schedule=False
        self.wait_since=None
        self.inbox.notice.pack_forget()
        if self.inbox.was_opened:
            self.park()
        self.inbox.message('正在打开私信',self.name)

    def reveal(self):
        if self.closed or self.inbox.current is not self:return
        if not self.parked:
            self.host.chat_mode=True
            try:self.host.attach(self.inbox.web)
            except Exception:
                self.show_error('暂时无法显示内嵌会话，请重试')
                return
        self.inbox.blank.place_forget()
        self.inbox.web.place(relx=0,y=0,relwidth=1,relheight=1)
        self.parked=False
        self.inbox.was_opened=True
        self.showing=True

    def wait_for_draft(self,waiting):
        if waiting:self.inbox.notice.pack(fill='x',before=self.inbox.stage)
        else:self.inbox.notice.pack_forget()

    def show_error(self,reason):
        if self.closed:return
        self.hide_web()
        self.inbox.notice.pack_forget()
        self.inbox.message('暂时无法打开会话',reason,True)

    def close(self):
        if self.closed:return
        self.closed=True
        self.hide_web()
        self.inbox.idle()
        self.on_close()

