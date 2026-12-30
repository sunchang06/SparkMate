import tkinter as tk,threading, time
from browser import Browser
from embedded import Embedded
from pathlib import Path
r=tk.Tk();r.geometry('970x660')
f=tk.Frame(r);f.pack(fill='both',expand=True)
host=Browser(f,Path('smoke/nativecheck'),True)
dy=Embedded(host)
done=[]
def validate():
    try:
        dy.open(None);time.sleep(1)
        host.request('js',"""document.body.innerHTML=`<li class="friend-list" style="width:150px;height:50px"><span class="nickname">好友甲</span></li>
        <div style="margin-left:220px"><header><span>小明</span></header>
        <div id="log"></div>
        <div style="margin-top:40px" contenteditable="true" onkeydown="if(event.key==='Enter'){
          event.preventDefault();document.title=this.innerText;
          const row=document.createElement('div');row.dataset.messageServerId='102';
          const msg=document.createElement('span');msg.dataset.fromMe='true';msg.innerText=this.innerText;
          row.append(msg);document.getElementById('log').append(row);this.innerText=''}"></div>
        <section style="width:310px"><button onclick="document.title+='OK';document.getElementById('log').innerHTML='<div data-message-server-id=101><div data-from-me=true><img data-sticker-name=续火花></div></div>'">续火花</button>比心</section></div>`""")
        r.after(0,f.pack_forget);time.sleep(.4);assert dy.names(False)==['好友甲']
        print('contacts OK',flush=True)
        dy.run('小明','[续火花]',True)
        assert host.request('js','document.title')==''
        dy.run('小明','[续火花]',False)
        assert host.request('js','document.title')=='OK'
        print('sticker OK',flush=True)
        dy.run('小明','测试',False)
        assert host.request('js','document.title')=='测试'
        print('text OK',flush=True)
        done.append(True)
    finally:r.after(100,r.quit)
threading.Thread(target=validate,daemon=True).start()
r.after(24000,r.quit);r.mainloop();host.close();r.destroy()
assert done
