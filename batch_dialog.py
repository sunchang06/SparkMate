"""Edit a snapshot of the selected tasks without starting the scheduler."""
import sqlite3
import tkinter as tk
from tkinter import ttk, messagebox

from batch_edit import preview_batch, apply_batch


INK = '#162F3E'
MUTED = '#607582'
TEAL = '#087F73'
SURFACE = '#F3F6F8'
FONT = 'Microsoft YaHei UI'
FIELDS = (('hm', '发送时间', 3), ('msg', '消息内容', 4), ('mode', '执行方式', 5))


def _confirmation(changes, values):
    lines = [f'将修改 {len(changes)} 条任务，保留各自的发送对象。', '']
    for key, title, _ in FIELDS:
        if key in values:
            lines.append(f'{title}改为「{values[key]}」')
    automatic = sum(after[5] == '自动发送' for _, after in changes)
    if automatic:
        lines.extend(('', f'修改后有 {automatic} 条任务会自动发送。若时间恰好是当前分钟，'
                      '任务可能立即触发。请核对对象、时间和消息，避免误发。'))
    lines.extend(('', '确认保存这些修改吗？'))
    return '\n'.join(lines)


def open_batch_dialog(parent, db, jobs, busy, on_saved, avatar_for):
    """Show a modal, nonblocking editor. Only apply explicitly enabled fields."""
    jobs = [tuple(job) for job in jobs]
    if not jobs:
        messagebox.showinfo('批量编辑', '请先选择要编辑的任务。', parent=parent)
        return None
    if any(len(job) != 6 or job[1] != '抖音' for job in jobs):
        messagebox.showwarning('批量编辑', '只能修改抖音任务，请重新选择。', parent=parent)
        return None

    win = tk.Toplevel(parent)
    win.withdraw()
    win.title('批量编辑任务')
    win.transient(parent)
    win.configure(bg='white')
    win.columnconfigure(0, weight=1)
    win.rowconfigure(1, weight=1)
    win.bind('<Escape>', lambda event: win.destroy())

    head = tk.Frame(win, bg='white')
    head.grid(row=0, column=0, sticky='ew', padx=24, pady=(18, 12))
    tk.Label(head, text='批量编辑任务', font=(FONT, 16, 'bold'), fg=INK, bg='white').pack(side='left')
    tk.Label(head, text=f'已选 {len(jobs)} 条', font=(FONT, 10, 'bold'),
             fg=TEAL, bg='#E3F4F0', padx=11, pady=4).pack(side='right')

    preview = tk.Frame(win, bg=SURFACE, highlightthickness=1, highlightbackground='#DFE8EB')
    preview.grid(row=1, column=0, sticky='nsew', padx=24)
    style = ttk.Style(win)
    style.configure('Batch.Treeview', rowheight=44, font=(FONT, 10), background='white',
                    foreground=INK, fieldbackground='white', relief='flat', borderwidth=0)
    style.configure('Batch.Treeview.Heading', font=(FONT, 9, 'bold'), background=SURFACE,
                    foreground=MUTED, padding=(4, 6), relief='flat')
    table = ttk.Treeview(preview, columns=('hm', 'mode'), height=4,
                         style='Batch.Treeview', selectmode='none', show='tree headings')
    for key, title, width in (('#0', '发送对象', 272),
                              ('hm', '当前时间', 128), ('mode', '当前方式', 128)):
        anchor = 'w' if key == '#0' else 'center'
        table.heading(key, text=title, anchor=anchor)
        table.column(key, width=width, minwidth=66, anchor=anchor, stretch=key == '#0')
    scroll = ttk.Scrollbar(preview, command=table.yview)
    table.configure(yscrollcommand=scroll.set)
    scroll.pack(side='right', fill='y')
    table.pack(side='left', fill='both', expand=True)
    for _, _, name, hm, _, mode in jobs:
        table.insert('', 'end', text='  ' + name, values=(hm, mode))

    def refresh_photos():
        table.photos = [avatar_for(job[1], job[2]) for job in jobs]
        for item, image in zip(table.get_children(), table.photos):
            table.item(item, image=image if image else '')

    win.refresh_photos = refresh_photos
    refresh_photos()

    form = tk.Frame(win, bg='white')
    form.grid(row=2, column=0, sticky='ew', padx=24, pady=(14, 8))
    form.columnconfigure(1, weight=1)
    tk.Label(form, text='勾选要统一修改的字段，未勾选的保留原值。', fg=MUTED, bg='white',
             font=(FONT, 10), anchor='w').grid(row=0, column=0, columnspan=3, sticky='ew', pady=(0, 5))
    enabled, variables, editors = {}, {}, {}
    summary = tk.StringVar(master=win)

    def selected_values():
        return {key: variables[key].get().strip() for key in enabled if enabled[key].get()}

    def update_summary(*_):
        values = selected_values()
        changed = sum(any(key in values and values[key] != job[index] for key, _, index in FIELDS)
                      for job in jobs)
        if not values:
            text = '请选择要修改的字段'
        elif not all(values.values()):
            text = '请填好已勾选的字段'
        else:
            text = f'将修改 {changed} 条任务' if changed else '与原值相同'
        summary.set(text)

    def toggle(key):
        widget = editors[key]
        normal = 'readonly' if key == 'mode' else 'normal'
        widget.configure(state=normal if enabled[key].get() else 'disabled')
        if enabled[key].get():
            widget.focus_set()
            widget.selection_range(0, 'end')
        update_summary()

    for row, (key, title, index) in enumerate(FIELDS, 1):
        enabled[key] = tk.BooleanVar(master=win, value=False)
        common = {job[index] for job in jobs}
        variables[key] = tk.StringVar(master=win, value=common.pop() if len(common) == 1 else '')
        variables[key].trace_add('write', update_summary)
        tk.Checkbutton(form, text=title, variable=enabled[key], command=lambda k=key: toggle(k),
                       fg=INK, bg='white', activebackground='white', activeforeground=TEAL,
                       cursor='hand2', font=(FONT, 10), padx=5, anchor='w').grid(
                           row=row, column=0, sticky='w', padx=(0, 16), pady=9)
        if key == 'mode':
            widget = ttk.Combobox(form, values=('提醒', '自动发送', '暂停'), width=14,
                                  font=(FONT, 10), textvariable=variables[key], state='disabled')
        else:
            widget = ttk.Entry(form, textvariable=variables[key], width=10,
                               font=(FONT, 10), state='disabled')
        editors[key] = widget
        widget.grid(row=row, column=1, sticky='ew' if key == 'msg' else 'w', ipady=5, pady=6)

    tk.Label(form, text='24 小时制，如 20:30', fg=MUTED, bg='white',
             font=(FONT, 9)).grid(row=1, column=1, columnspan=2, sticky='e')

    def use_sticker():
        enabled['msg'].set(True)
        variables['msg'].set('[续火花]')
        toggle('msg')

    tk.Button(form, text='续火花表情', command=use_sticker, bg='#E3F4F0', fg=TEAL,
              activebackground='#CFECE5', relief='flat', bd=0, cursor='hand2',
              font=(FONT, 10), padx=10, pady=5).grid(row=2, column=2, padx=(8, 0))

    def save():
        opts = selected_values()
        try:
            if busy():
                raise ValueError('正在执行其他操作，请稍后再保存。')
            if not opts:
                raise ValueError('请至少勾选一个要修改的字段。')
            proposed = preview_batch(db, jobs, **opts)
            if not messagebox.askyesno('确认批量编辑', _confirmation(proposed, opts),
                                       parent=win, default='no'):
                return
            # The scheduler can run inside Tk's confirmation message loop.
            if busy():
                raise ValueError('有任务开始执行，请等待执行结束后再保存。')
            changes = apply_batch(db, jobs, **opts)
        except ValueError as exc:
            messagebox.showwarning('请检查批量修改', str(exc), parent=win)
            return
        except sqlite3.Error:
            messagebox.showerror('保存失败', '无法更新任务库，请检查文件是否可写后重试。', parent=win)
            return
        win.destroy()
        on_saved(changes)

    foot = tk.Frame(win, bg=SURFACE, padx=24, pady=14)
    foot.grid(row=3, column=0, sticky='ew')
    tk.Label(foot, textvariable=summary, bg=SURFACE, fg=MUTED, font=(FONT, 10)).pack(side='left')
    tk.Button(foot, text='应用修改', bg=TEAL, fg='white', activebackground='#06665D',
              activeforeground='white', font=(FONT, 10, 'bold'), padx=17, pady=7,
              relief='flat', bd=0, cursor='hand2', command=save).pack(side='right')
    tk.Button(foot, text='取消', bg='white', fg=INK, font=(FONT, 10), padx=16, pady=7,
              relief='flat', bd=0, cursor='hand2', command=win.destroy).pack(side='right', padx=10)
    update_summary()

    win.update_idletasks()
    screen_w, screen_h = win.winfo_screenwidth(), win.winfo_screenheight()
    width = min(672, screen_w - 32)
    height = min(max(510, win.winfo_reqheight()), screen_h - 94)
    x = max(0, min(screen_w - width - 12, parent.winfo_rootx() + (parent.winfo_width()-width)//2))
    y = max(0, min(screen_h - height - 85, parent.winfo_rooty() + (parent.winfo_height()-height)//2))
    win.minsize(min(width, 610), min(450, height))
    win.geometry(f'{width}x{height}+{x}+{y}')
    win.deiconify()
    win.grab_set()
    return win
