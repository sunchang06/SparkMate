import tkinter as tk, threading, time
from browser import Browser
from embedded import Embedded
from accounts import probe,login_label
from pathlib import Path
root=tk.Tk()
root.geometry('900x600')
f=tk.Frame(root)
host=Browser(f,Path('smoke/passive'),True)
out=[]
def run():
    try:
        d=Embedded(host)
        d.open(None)
        time.sleep(1)
        host.request('js','document.body.innerHTML="<button>登录</button>"')
        assert probe(d,True)==('out',None)
        host.request('js',"""document.body.innerHTML=`<button onclick="document.querySelector('section').hidden=false">私信</button><section class="conversation-list" hidden><div class="conversation-item" style="width:240px;height:50px"><span class="nickname">测试甲</span></div><div class="conversation-item" style="width:240px;height:50px"><span class="nickname">测试乙</span></div></section>`""")
        assert probe(d,True)==('in',['测试甲','测试乙'])
        host.request('js','document.body.innerHTML="<div>登录已过期</div>"')
        assert login_label(probe(d,False)[0],True).startswith('登录已失效')
        print('passive login, hidden sync and expiry OK',flush=True)
        out.append(True)
    finally:root.after(120,root.quit)
threading.Thread(target=run,daemon=True).start()
root.after(23000,root.quit);root.mainloop();host.close();root.destroy()
assert out
