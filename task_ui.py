"""Shared desktop styling, in-memory portraits and the selectable task table."""
import tkinter as tk
from tkinter import ttk
from collections import Counter
from avatar_list import _placeholder, decode_avatar


BG = '#F3F6F8'
INK = '#162F3E'
MUTED = '#607582'
ACCENT = '#087F73'
NAV = '#102C36'
PAPER = '#FFFFFF'
FONT = 'Microsoft YaHei UI'


def setup(root):
    root.configure(bg=BG)
    root.option_add('*Font', (FONT, 10))
    style = ttk.Style(root)
    style.theme_use('clam')
    style.configure('.', font=(FONT, 10), foreground=INK)
    for widget in ('TEntry', 'TCombobox'):
        style.configure(widget, bordercolor='#D5E0E5', lightcolor='white', darkcolor='white',
                        fieldbackground=PAPER, background=PAPER, arrowcolor=MUTED, padding=4)
        style.map(widget, bordercolor=[('focus', ACCENT), ('active', '#85AAA7')],
                  fieldbackground=[('disabled', '#EFF3F5'), ('readonly', PAPER)],
                  foreground=[('disabled', '#93A3AC'), ('readonly', INK)])
    style.configure('Vertical.TScrollbar', gripcount=0, arrowsize=12,
                    background='#CEDADE', troughcolor='#F7F9FA', borderwidth=0, relief='flat')
    style.configure('Treeview', rowheight=48, font=(FONT, 10), background=PAPER,
                    fieldbackground=PAPER, borderwidth=0)
    style.map('Treeview', background=[('selected', '#DDF3EE')], foreground=[('selected', '#075E58')])
    style.configure('Task.Treeview', rowheight=51, borderwidth=0, relief='flat',
                    background=PAPER, fieldbackground=PAPER, foreground=INK, indent=0)
    style.configure('Task.Treeview.Heading', font=(FONT, 10, 'bold'), foreground='#526A77',
                    background='#E7EFF2', borderwidth=0, relief='flat', padding=(8, 9))
    style.map('Task.Treeview.Heading', background=[('active', '#DBE8EB')])
    style.layout('Task.Treeview', [('Treeview.treearea', {'sticky': 'nswe'})])
    style.layout('Task.Treeview.Item', [
        ('Treeitem.padding', {'sticky': 'nswe', 'children': [
            ('Treeitem.image', {'side': 'left', 'sticky': ''}),
            ('Treeitem.text', {'side': 'left', 'sticky': 'w'})]})])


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


def brand(parent):
    bar = tk.Frame(parent, bg=NAV)
    bar.pack(fill='x', padx=18, pady=(27, 26))
    mark = tk.Canvas(bar, width=34, height=43, highlightthickness=0, bg=NAV)
    mark.pack(side='left', padx=(0, 8))
    mark.create_polygon(17,1, 33,16, 34,31, 27,41, 15,42, 4,37, 0,27, 5,14,
                        9,22, 18,14, 17,1, smooth=True, fill='#FF8953')
    mark.create_polygon(18,18, 30,31, 23,41, 16,42, 9,38, 8,32, 15,26, 18,18,
                        smooth=True, fill='#FFDC93')
    tk.Label(bar, text='SparkMate', font=('Segoe UI', 16, 'bold'), bg=NAV,
             fg=PAPER, anchor='w').pack(fill='x')
    tk.Label(bar, text='火花助手', font=(FONT, 9), bg=NAV,
             fg='#A1BEBC', anchor='w').pack(fill='x')


def nav_entry(parent, tab, glyph, command):
    bar = tk.Frame(parent, bg=NAV)
    bar.pack(fill='x', padx=12, pady=2)
    line = tk.Frame(bar, width=3, bg=NAV)
    line.pack(side='left', fill='y')
    icon = tk.Label(bar, text=glyph, width=3, font=('Segoe MDL2 Assets', 13), bg=NAV, cursor='hand2')
    icon.pack(side='left', fill='y')
    text = tk.Button(bar, text=tab, command=command, anchor='w', borderwidth=0, pady=11,
                     padx=5, font=(FONT, 11), cursor='hand2', activebackground='#1F4B53',
                     activeforeground=PAPER, relief='flat', takefocus=True)
    text.pack(side='left', fill='x', expand=True)
    def paint(selected, over=False):
        bg = '#1C514F' if selected else ('#1B3B45' if over else NAV)
        line.configure(bg='#58D2BC' if selected else bg)
        text.configure(fg=PAPER if selected else '#C1D5DA', bg=bg)
        icon.configure(fg='#6EE0C9' if selected else '#99B5BC', bg=bg)
        bar.configure(bg=bg)
        text.chosen = selected
    icon.bind('<Button-1>', lambda e: command())
    for widget in (text, icon):
        widget.bind('<Enter>', lambda e: paint(text.chosen, True))
        widget.bind('<Leave>', lambda e: paint(text.chosen))
    paint(False)
    return paint


class Portraits:
    """Only unique, platform-matched contacts are eligible for a photo."""
    def __init__(self, root):
        self.root = root
        self.fallback = _placeholder(root)
        self.by_name = {}
        self.decoded = {}
        self.strip = {}

    def update(self, roster):
        counts = Counter(roster or ())
        self.by_name = {n: data for n, data in getattr(roster, 'avatars', {}).items()
                        if counts[n] == 1 and isinstance(data, str)}
        current = set(self.by_name.values())
        self.decoded = {k: p for k, p in self.decoded.items() if k in current}
        live={str(p) for p in self.decoded.values()}|{str(self.fallback)}
        self.strip={k:v for k,v in self.strip.items() if k[0] in live}

    def get(self, app, name):
        data = self.by_name.get(name) if app == '抖音' else None
        if data is None:
            return self.fallback
        if data not in self.decoded:
            self.decoded[data] = decode_avatar(self.root, data) or self.fallback
        return self.decoded[data]

    def group(self, app, names):
        """Preview the first few recipients without growing the form for large lists."""
        photos = [self.get(app, name) for name in names[:3]]
        if len(photos) < 2:
            return photos[0] if photos else self.fallback
        strip = tk.PhotoImage(master=self.root, width=36 + 21*(len(photos)-1), height=36)
        for index, pic in enumerate(photos):
            strip.tk.call(strip, 'copy', pic, '-to', 21*index, 0)
        return strip

    def row_icon(self, app, name, checked):
        pic = self.get(app, name)
        key = (str(pic), checked)
        if key not in self.strip:
            icon = tk.PhotoImage(master=self.root, width=92, height=36)
            icon.tk.call(icon, 'copy', pic, '-to', 45, 0)
            color = ACCENT if checked else '#AABEC7'
            icon.put(color, to=(14, 10, 30, 26))
            icon.put(color, to=(13, 11, 31, 25))
            if checked:
                for x,y in [(17,17),(18,18),(19,19),(20,20),(21,19),(22,18),
                            (23,17),(24,16),(25,15),(26,14)]:
                    icon.put(PAPER, to=(x, y, x+2, y+2))
            else:
                icon.put(PAPER, to=(15, 11, 29, 25))
                icon.put(PAPER, to=(14, 12, 30, 24))
            self.strip[key] = icon
        return self.strip[key]


class TaskTable(ttk.Treeview):
    def __init__(self, parent, portraits, edit):
        super().__init__(parent, columns=('time','msg','mode','status'),
                         show='tree headings', selectmode='extended', height=5,
                         style='Task.Treeview')
        self.portraits = portraits
        self.targets = {}
        self.edit = edit
        for c, name, width, minimum, anchor, stretch in (
            ('#0','   选择        目标',244,190,'w', True),
            ('time','时间',88,75,'center',False),
            ('msg','消息内容',245,110,'w', True),
            ('mode','执行方式',115,94,'center',False),
            ('status','今日状态',114,100,'center',False)):
            self.heading(c, text=name, anchor=anchor)
            self.column(c, width=width, minwidth=minimum, stretch=stretch, anchor=anchor)
        self.heading('#0', command=self.toggle_all)
        self.tag_configure('even', background=PAPER)
        self.tag_configure('odd', background='#F7FAFB')
        for tag, color in [('未发出','#A23430'),('待核实','#A25D24'),('已暂停','#758994'),
                           ('已错过','#96603D'),('已发出','#087568'),('已提醒','#087568'),
                           ('已执行','#087568')]:
            self.tag_configure(tag, foreground=color)
        self.bind('<Button-1>', self._press)
        self.bind('<Double-Button-1>', self._double)
        self.bind('<Control-a>', lambda e: self.select_all())
        self.bind('<Control-A>', lambda e: self.select_all())
        self.bind('<Escape>', lambda e: self.clear_selection())
        self.bind('<space>', self._space)
        self.bind('<Return>', lambda e: self.edit())

    def _press(self, event):
        item = self.identify_row(event.y)
        if item and event.x < 43 and self.identify_column(event.x)=='#0':
            self.focus_set()
            self.focus(item)
            self.selection_toggle(item)
            return 'break'

    def _double(self, event):
        item = self.identify_row(event.y)
        if item and event.x>=43:
            self.selection_set(item)
            self.edit()
        return 'break'

    def _space(self, event):
        if self.focus():self.selection_toggle(self.focus())
        return 'break'

    def clear_selection(self):
        self.selection_remove(*self.selection())
        return 'break'

    def select_all(self):
        self.selection_set(self.get_children())
        return 'break'

    def toggle_all(self):
        if self.get_children() and len(self.selection())==len(self.get_children()):
            self.clear_selection()
        else:self.select_all()

    def redraw_icons(self):
        selected = set(self.selection())
        for key, (platform,name) in self.targets.items():
            self.item(key,image=self.portraits.row_icon(platform,name,key in selected))

    def replace(self, rows):
        selection = set(self.selection())
        focus = self.focus()
        scroll = self.yview()[0]
        self.delete(*self.get_children())
        self.targets.clear()
        for i, (key,platform,name,hm,msg,mode,status) in enumerate(rows):
            self.targets[key]=(platform,name)
            self.insert('', 'end', iid=key, text=name, values=(hm,msg,mode,status),
                        image=self.portraits.row_icon(platform,name,key in selection),
                        tags=(status,'odd' if i%2 else 'even'))
        kept = [key for key in self.targets if key in selection]
        if kept:self.selection_set(kept)
        if focus in self.targets:self.focus(focus)
        self.yview_moveto(scroll)
