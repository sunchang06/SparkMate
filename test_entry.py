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
        host.request('js',"""(()=>{
        document.body.innerHTML='<div data-e2e="im-entry"><div><div data-e2e="something-button"><p>消息</p></div></div></div><div class="conversation-list" style="display:none;width:290px;height:300px;overflow:auto"><div id="content" style="height:6900px"></div></div>';
        const list=document.querySelector('.conversation-list');
        function render(){
          const start=Math.floor(list.scrollTop/50);
          const rows=Array.from({length:Math.min(7,138-start)},(_,i)=>'<div class="conversation-item" style="height:50px"><span class="nickname">User'+(start+i)+'</span></div>');
          document.getElementById('content').innerHTML=rows.join('');
        }
        list.addEventListener('scroll',render);
        document.querySelector('[data-e2e=something-button]').onclick=()=>setTimeout(()=>{list.style.display='block';render()},1150);
        return 1})()""")
        status,names=probe(d,True)
        print('automatic deep scan:',status,len(names),flush=True)
        assert set(names)=={'User'+str(i) for i in range(138)}
        assert host.request('js','document.querySelector(".conversation-list").scrollTop')==0
        host.request('js','document.body.innerHTML="<div>登录已过期</div>"')
        assert login_label(probe(d,False)[0],True).startswith('登录已失效')
        print('passive login, hidden sync and expiry OK',flush=True)
        out.append(True)
    finally:root.after(120,root.quit)
threading.Thread(target=run,daemon=True).start()
root.after(49000,root.quit);root.mainloop();host.close();root.destroy()
assert out
