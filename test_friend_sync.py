"""Regression fixtures for the login -> friends -> picker path. No network requests."""
import os
import unittest
from collections import Counter
from pathlib import Path
from playwright.sync_api import sync_playwright
from embedded import Embedded
from accounts import probe
from friends import read_friends

class LocalPage:
    mock=True
    def __init__(self,page):
        self.page=page
    def request(self,action,source):
        assert action=='js'
        return self.page.evaluate(source)

PANEL="""<style>li,.item{width:260px;height:40px}ul{margin:0;padding:0;width:280px}</style>
<section role=dialog>
<button role=tab onclick="recent.hidden=false;friends.hidden=true">最近聊天</button>
<button role=tab onclick="recent.hidden=true;setTimeout(()=>friends.hidden=false,700)">我的好友（3）</button>
<div class=conversation-list id=recent><div class=item><span class=nickname>群聊</span></div></div>
<ul id=friends class=friend-list hidden>
<li><a href="/user/123"><span class=nickname>小李</span></a></li>
<li><a href="/user/456"><span class=nickname>小赵</span></a></li>
<li><a href="/user/789"><span class=nickname>没聊过</span></a></li>
</ul></section>"""

# The desktop site's compact IM drawer has an icon and a virtual contact picker.
# No person, checkbox or confirmation control may be clicked during a scan.
COMPACT="""<div class="imContainer"><div class="LeftPanelHeaderheader">
  <div class="GroupMangerCreateGroupcreate"><svg class="GroupMangerCreateGroupicon" width="24" height="24"
    onclick="document.getElementById('selector').hidden=false"></svg></div></div>
  <div class="conversationConversationListwrapper"><div class="conversation-item" style="width:260px;height:64px">
  <span class="conversationConversationItemtitle">最近的群</span></div></div></div>
  <section id="selector" class="GroupMangerCreateGroupModalbox" hidden>
    <div class="componentsHeaderheader"><div class="componentsHeadertitle">发起群聊</div>
    <div class="componentsHeaderclose" onclick="this.closest('section').hidden=true"><svg width="15" height="15"></svg></div></div>
    <div class="componentsUserListlist" style="height:240px;width:272px;overflow-y:scroll" onclick="document.title='wrong'">
     <div id="space" style="height:1920px;position:relative"></div>
    </div>
    <button onclick="document.title='wrong'">确定</button>
  </section><script>
  const list=document.querySelector('.componentsUserListlist');
  function paint(){
    const start=Math.floor(list.scrollTop/64);
    space.innerHTML=Array.from({length:Math.min(6,30-start)},(_,k)=>{
        const n=start+k;
        return '<div data-index="'+n+'" style="height:64px;position:absolute;top:'+(64*n)+'px"><div class="componentsUserItemitem componentsUserItemmode_selectable"><span role="listitem"></span><div class="componentsUserItemuser"><div class="componentsUserItemtitle">用户'+n+'</div><div class="commonStreaknormalText">12</div></div><div class="componentsUserItemcheck"></div></div></div>';
    }).join('');
  }
  list.onscroll=paint;paint()
  </script>"""

class LocalPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw=sync_playwright().start()
        cls.browser=cls.pw.chromium.launch(channel='msedge',headless=True)
    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
    def setUp(self):
        self.page=self.browser.new_page()
        self.page.route('**/*',lambda route:route.abort())
        self.addCleanup(self.page.close)
        self.dy=Embedded(LocalPage(self.page))


class DirectoryTests(LocalPageTests):
    def test_login_loads_non_chat_friends(self):
        self.page.set_content(PANEL)
        state,data=probe(self.dy,True)
        self.assertEqual(state,'in')
        self.assertCountEqual(getattr(data,'friends',[]),['小李','小赵','没聊过'])
        self.assertEqual(list(data),['群聊'])
        self.assertTrue(self.page.locator('#recent').is_visible())
    def test_manual_and_automatic_share_directory(self):
        self.page.set_content(PANEL)
        self.assertCountEqual(self.dy.names(False),['小李','小赵','没聊过'])
    def test_compact_douyin_uses_only_the_contact_chooser(self):
        self.page.set_content(COMPACT)
        state,data=probe(self.dy,True)
        self.assertEqual(state,'in')
        self.assertCountEqual(data.friends or [],['用户'+str(i) for i in range(30)])
        self.assertEqual(data.friends.total,30)
        self.assertEqual(self.page.title(),'')
        self.assertFalse(self.page.locator('#selector').is_visible())
        self.assertEqual(list(data),['最近的群'])
    def test_virtual_avatars_follow_names_after_scroll(self):
        self.page.set_content(COMPACT)
        self.page.evaluate("""()=>{
            const render=paint;
            list.onscroll=()=>{
                render();
                for(const item of list.querySelectorAll('[data-index]')){
                    const n=Number(item.dataset.index);
                    const c=document.createElement('canvas');c.width=60;c.height=72;
                    const ctx=c.getContext('2d');ctx.fillStyle='rgb('+(n+20)+',130,50)';ctx.fillRect(0,0,60,72);
                    const picture=new Image();picture.src=c.toDataURL();
                    const box=item.querySelector('[role=listitem]');
                    box.className='commonIMAvataravatarContainer';box.append(picture);
                }
            };list.onscroll()
        }""")
        _,data=probe(self.dy,True)
        avatars=getattr(data.friends,'avatars',{})
        self.assertEqual(set(avatars),set(data.friends))
        pixels=self.page.evaluate("""async images=>Promise.all(images.map(async encoded=>{
            const img=new Image();img.src='data:image/png;base64,'+encoded;await img.decode();
            const canvas=document.createElement('canvas');canvas.width=canvas.height=36;
            const ctx=canvas.getContext('2d');ctx.drawImage(img,0,0);
            return [img.width,img.height,ctx.getImageData(18,18,1,1).data[0],ctx.getImageData(0,0,1,1).data[3]]
        }))""",[avatars['用户'+str(i)] for i in range(30)])
        self.assertEqual(pixels,[[36,36,i+20,0] for i in range(30)])
    def test_broken_images_do_not_block_names_or_mix_duplicates(self):
        self.page.set_content("""<div role=dialog><button role=tab aria-selected=true>好友（3）</button>
          <ul class=friend-list><li data-uid=1><img src="data:image/png;base64,AA==">甲</li>
          <li data-uid=2>甲</li><li data-uid=3>乙</li></ul></div>""")
        f=self.dy.names(False)
        self.assertCountEqual(f,['甲','甲','乙'])
        self.assertEqual(f.avatars,{})
    def test_hidden_chooser_can_refresh_again(self):
        self.page.set_content(COMPACT)
        self.page.evaluate("""()=>{
           Object.defineProperty(document,'hidden',{value:true});
           const outer=document.createElement('div');
           const chooser=document.getElementById('selector');
           chooser.before(outer);
           outer.appendChild(chooser);
           document.querySelector('.componentsHeaderclose').onclick=()=>{
               outer.className='semi-modal-content-animate-hide';
           };
           outer.onanimationend=()=>{
               chooser.hidden=true;
               outer.className='';
           };
        }""")
        for _ in range(2):
            self.assertEqual(len(self.dy.names(False)),30)
            self.assertFalse(self.page.locator('#selector').is_visible())
        self.assertEqual(self.page.title(),'')
    def test_chooser_waits_for_virtual_height_to_grow(self):
        self.check_second_batch(950)
    def test_chooser_waits_for_slow_batch_without_spinner(self):
        self.check_second_batch(2400)
    def check_second_batch(self,delay_ms):
        self.page.set_content(COMPACT.replace('Math.min(6,30-start)','Math.min(6,space.offsetHeight/64-start)')
            .replace('height:1920px','height:960px').replace('list.onscroll=paint;',"""
            let pending=false;
            list.onscroll=()=>{
                paint();
                if(!pending&&list.scrollTop+list.clientHeight>=list.scrollHeight-1){
                    pending=true;
                    setTimeout(()=>{space.style.height='1920px';paint()},DELAY_MS)
                }
            };""").replace('DELAY_MS',str(delay_ms)))
        friends=self.dy.names(False)
        self.assertEqual((len(friends),friends.total),(30,30))
        self.assertCountEqual(friends,['用户'+str(i) for i in range(30)])
    def test_cancel_after_open_releases_delayed_chooser(self):
        self.page.set_content(COMPACT.replace("document.getElementById('selector').hidden=false",
            "setTimeout(()=>document.getElementById('selector').hidden=false,250)"))
        checks=iter([False,True])
        self.assertIsNone(read_friends(self.dy,cancel=lambda:next(checks,True)))
        self.page.wait_for_timeout(400)
        self.assertFalse(self.page.locator('#selector').is_visible())
        self.assertEqual(self.page.title(),'')
    def test_cancel_does_not_close_edited_chooser(self):
        self.page.set_content(COMPACT.replace('<div class="componentsHeaderheader">','<input value="搜索中"><div class="componentsHeaderheader">'))
        checks=iter([False,True])
        self.assertIsNone(read_friends(self.dy,cancel=lambda:next(checks,True)))
        self.assertTrue(self.page.locator('#selector').is_visible())
    def test_existing_chooser_is_not_touched(self):
        self.page.set_content(COMPACT)
        self.page.locator('.GroupMangerCreateGroupicon').click()
        with self.assertRaisesRegex(RuntimeError,'面板正在使用'):
            self.dy.names(False)
        self.assertTrue(self.page.locator('#selector').is_visible())
        self.assertEqual(self.page.title(),'')
    def test_late_directory_with_collapsed_friend_group(self):
        self.page.set_content("""<nav><button onclick="document.title='wrong'">朋友</button></nav>
        <section role=dialog>
        <button role=tab onclick="chats.hidden=false;book.hidden=true">最近聊天</button>
        <div id=chats class=conversation-list><div class=item style="width:240px;height:50px"><span class=nickname>临时群</span></div></div>
        <button id=entry role=tab hidden onclick="chats.hidden=true;book.hidden=false">通讯录</button>
        <div id=book class=contact-list hidden>
          <button aria-expanded=false aria-controls=people onclick="this.setAttribute('aria-expanded','true');people.hidden=false">我的好友（2）</button>
          <ul id=people role=list hidden><li>甲</li><li>乙</li></ul>
          <ul aria-label=群聊><li>群聊甲</li></ul>
        </div></section><script>setTimeout(()=>entry.hidden=false,650)</script>""")
        state,data=probe(self.dy,True)
        self.assertEqual(self.page.title(),'')
        self.assertEqual(state,'in')
        self.assertCountEqual(data.friends or [],['甲','乙'])
        self.assertEqual(data.friends.total,2)
        self.assertEqual(list(data),['临时群'])
    def test_partial_list_is_not_reported_complete(self):
        self.page.set_content("""<section role=dialog><button role=tab aria-selected=true>好友（4）</button>
        <ul class=friend-list><li>甲</li><li>乙</li><li>没有更多了</li></ul></section>""")
        names=self.dy.names(False)
        self.assertEqual(len(names),2)
        self.assertEqual(names.total,4)
        self.assertTrue(names.reason)
        self.assertNotIn('数量已核对',names.summary())
    def test_directory_with_unlabelled_rows(self):
        self.page.set_content("""<section role=dialog><button role=tab aria-controls=people aria-selected=true>好友（2）</button>
        <div id=people role=tabpanel><div><img alt=''><span>甲</span></div><div><img alt=''><span>乙</span></div></div></section>""")
        self.assertCountEqual(self.dy.names(False),['甲','乙'])
    def test_load_more_only_inside_friend_list(self):
        self.page.set_content("""<button onclick="document.title='wrong'">加载更多</button>
        <section role=dialog><button role=tab aria-selected=true>好友（3）</button>
        <div class=friend-list><div class=nickname>甲</div><div class=nickname>乙</div>
        <button onclick="this.outerHTML='<div class=nickname>丙</div>'">加载更多</button></div></section>""")
        self.assertCountEqual(self.dy.names(False),['甲','乙','丙'])
        self.assertEqual(self.page.title(),'')
    def test_repeated_friend_list_class_on_rows(self):
        self.page.set_content("""<section role=dialog><button role=tab aria-selected=true>好友（3）</button>
        <ul><li class=friend-list>甲</li><li class=friend-list>乙</li><li class=friend-list>丙</li></ul></section>""")
        self.assertCountEqual(self.dy.names(False),['甲','乙','丙'])
    def test_virtual_slow_pages_and_duplicate_names(self):
        self.page.set_content("""<section role=dialog><button role=tab aria-selected=true>好友 (43)</button>
        <div class="friend-list" style="width:280px;height:150px;overflow:auto"><div id=spacer></div></div>
        <div class=conversation-list style="width:230px;height:35px"><span class=nickname>最近</span></div>
        <script>
        const el=document.querySelector('.friend-list');let size=23,loading=false;
        function draw(){
          let index=Math.floor(el.scrollTop/30);
          spacer.style.height=(size*30)+'px';
          spacer.innerHTML=Array.from({length:Math.min(6,size-index)},(_,k)=>{
            const i=index+k;
            return '<div role="listitem" style="height:30px"><a href="/user/'+i+'"><span class=nickname>'+([2,38].includes(i)?'重名':'好友'+i)+'</span></a></div>';
          }).join('');
          if(!loading&&el.scrollTop+el.clientHeight>=el.scrollHeight-1){
            loading=true;el.setAttribute('aria-busy','true');
            setTimeout(()=>{size=43;el.removeAttribute('aria-busy');draw()},1900);
          }
        }
        draw();el.addEventListener('scroll',draw)
        </script></section>""")
        names=self.dy.names(False)
        self.assertEqual(len(names),43)
        self.assertEqual(Counter(names)['重名'],2)
        self.assertIn('好友42',names)
        self.assertNotIn('最近',names)
        self.assertEqual(self.page.locator('.friend-list').evaluate('e=>e.scrollTop'),0)
    def test_no_directory_does_not_relabel_chats(self):
        self.page.set_content('<div class=conversation-list><div class=item style="width:240px;height:50px"><span class=nickname>临时群</span></div></div>')
        with self.assertRaisesRegex(RuntimeError,'好友|通讯录'):
            self.dy.names(False)
    def test_cancelled_sync_is_not_complete(self):
        self.page.set_content(PANEL)
        status,data=probe(self.dy,True,cancel=lambda: True)
        self.assertIsNone(data)
if __name__=='__main__':unittest.main()
