"""Test only the Tk and queue integration with a controlled login event."""
import os, tempfile, base64, tkinter as tk
from tkinter import ttk
from pathlib import Path
import main
from friends import Friends, Snapshot
from unittest.mock import patch
from threading import Event
from avatar_list import AvatarList

def descendants(parent):
    for w in parent.winfo_children():
        yield w
        yield from descendants(w)

def verify_picker():
    trigger=Event()
    pictures={}
    def feed(dy,allow,deep,cancel,progress):
        progress(Friends(['第一位'],3))
        trigger.wait(5)
        return 'in',Snapshot(['最近的群'],Friends(['第一位','未聊过','最后一位'],3,avatars=pictures))
    def loop(root):
        for who,color in [('第一位','#267a80'),('最后一位','#af4408')]:
            image=tk.PhotoImage(master=root,width=36,height=36)
            image.put(color,to=(0,0,36,36))
            pictures[who]=base64.b64encode(root.tk.call(image,'data','-format','png')).decode('ascii')
        def press(text):
            button=next(w for w in descendants(root) if isinstance(w,tk.Button) and w.cget('text')==text and w.winfo_ismapped())
            button.invoke()
            root.update_idletasks()
        def start():
            press('＋ 新建任务')
            press('选择对象')
            trigger.set()
        def finish():
            box=next(w for w in descendants(root) if isinstance(w,AvatarList) and w.winfo_ismapped())
            root.names=set(box.get(0,'end'))
            assert {v:k for _,v,k in box._rows if k}==pictures
            box.selection_set(box.get(0,'end').index('第一位'))
            box.event_generate('<<ListboxSelect>>')
            search=next(w for w in descendants(box.winfo_toplevel()) if isinstance(w,ttk.Entry))
            search.insert(0,'最后')
            assert box.get(0,'end')==('最后一位',) and box._rows[0][2]==pictures['最后一位']
            box.selection_set(0)
            box.event_generate('<<ListboxSelect>>')
            search.delete(0,'end')
            assert {box.get(i) for i in box.curselection()}==set(pictures)
            press('最近会话')
            assert box.get(0,'end')==('最近的群',) and not box._rows[0][2]
            press('好友列表')
            assert {v:k for _,v,k in box._rows if k}==pictures
            assert {box.get(i) for i in box.curselection()}==set(pictures)
            press('使用选中对象')
            assert any(isinstance(w,ttk.Entry) and w.get()=='已选 2 个对象' for w in descendants(root))
            root.avatar_test_passed=True
            root.quit()
        root.after(800,start)
        root.after(2350,finish)
        root.after(4000,root.quit)
        original(root)
        root.destroy()
        assert root.names=={'第一位','未聊过','最后一位'},root.names
        assert root.avatar_test_passed
    original=tk.Tk.mainloop
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d,patch.dict(os.environ,{'SPARKMATE_SMOKE':'0'}),patch.object(main,'probe',feed),patch.object(tk.Tk,'mainloop',loop),patch.object(main,'Browser'):
        main.main(Path(d))
    print('picker updates, avatars, search, selection and recent-list isolation OK')
if __name__=='__main__':verify_picker()
