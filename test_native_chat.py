"""Offline user interactions with the original, live Douyin conversation pane."""
import os
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from playwright.sync_api import sync_playwright

from embedded import Embedded, BeforeSendError
from native_chat import NativeSession
from test_open_conversation import ReadOnlyHost


PAGE = """<!doctype html><meta charset="utf-8">
<style>
  .imContainer {transform:translate(265px,20px);overflow:hidden;max-width:330px}
  .slide {transform:translate3d(10px,0,0);contain:paint;filter:brightness(1)}
  #chat {width:320px;height:420px;background:rgb(37,38,50);color:white}
  #heading {height:40px}
  #messages {height:calc(100% - 100px);overflow-y:auto}
  .item {height:70px}
  .messageMsgInputinputRow {height:52px}
  .messageEditorinputArea {height:23px}
</style>
<nav id="feed">推荐页</nav>
<div class="imContainer">
 <section class="conversationConversationListwrapper">
  <div class="conversationConversationItemwrapper" id="contact">
   <div class="conversationConversationItemtitle">小明</div>
  </div>
 </section>
 <div class="slide"><div class="StackLayoutpagespageRoot" id="chat">
  <div class="StackLayoutStackChatHeadertitle" id="heading">小明</div>
  <div class="messageMessageListlist" id="messages"></div>
  <div class="messageMsgInputinputRow">
    <div class="messageEditorinputArea" id="edit" contenteditable="true">保留我原来的草稿</div>
    <button id="publish">发送</button><button id="other" inert>禁用</button>
    <button id="emoji">表情</button>
    <a id="external" href="#outside">打开链接</a>
  </div>
 </div></div>
</div>
<script>
window.events=[];window.sent=[];window.emojiChoice='external';
const submitText=()=>{if(edit.innerText.trim()){sent.push(edit.innerText.trim());edit.innerText='';}};
publish.onclick=submitText;
edit.onkeydown=e=>{
 if(e.key==='Enter'&&!e.isComposing&&!e.shiftKey){e.preventDefault();submitText();}
};
edit.onpaste=e=>{e.preventDefault();edit.innerText+=e.clipboardData.getData('text/plain');};
emoji.onclick=()=>{
  const box=document.createElement('div');
  box.id='host';
  box.style.cssText='transform:translateX(760px);position:absolute;z-index:1;overflow:hidden;width:20px;height:20px';
  box.innerHTML='<div class="componentsemojiemojiPanel" id="picker" style="width:280px;height:232px;position:absolute;left:780px;top:50px;background:#555">'+
    '<button class="emojiEmojiItememojiItem" id="spark">续火花</button></div><aside id="unrelated">其他弹层</aside>';
  (emojiChoice==='external'?document.body:chat).append(box);
  box.querySelector('button').onclick=()=>{sent.push('[续火花]');box.remove();};
};
for(let i=0;i<26;i++){
 const item=document.createElement('div');
 item.className='item';item.dataset.messageServerId=String(100+i);
 item.textContent='离线消息 '+i;messages.append(item);
}
const image=document.createElement('img');
image.className='MessageItemEmojiimage';image.id='sticker';
image.src='data:image/svg+xml,%3Csvg xmlns="http://www.w3.org/2000/svg" width="36" height="36"%3E%3Ccircle cx="18" cy="18" r="17" fill="orange"/%3E%3C/svg%3E';
messages.lastElementChild.append(image);
window.original=[chat,heading,messages,edit,image];
contact.onmousedown=()=>events.push('navigate');
for(const type of ['click','keydown','beforeinput','input','submit','paste','drop','contextmenu',
                   'compositionstart','compositionupdate','compositionend']){
  document.addEventListener(type,()=>events.push(type),true);
}
</script>"""


LONG_PICKER = """()=>{
  // The portal's outer shell normally supplies its background. The detached
  // panel itself is transparent, as in the original clipping regression.
  emoji.onclick=()=>{
    const host=document.createElement('div');
    host.id='host';
    host.style.cssText='position:absolute;left:950px;top:40px;background:#282932;transform:translateZ(0)';
    host.innerHTML='<div class="componentsemojiemojiPanel" id="picker" style="width:100vw;height:100vh;position:fixed;inset:0;background:transparent">'+
      '<div id="grid" class="componentsemojitabPanel" style="height:630px;overflow-y:auto"><div id="items" style="display:grid;grid-template-columns:repeat(4,1fr)"></div></div>'+
      '<div id="tabs" role="tablist" style="display:flex;height:40px"><button id="tab1">常用</button><button id="tab2">收藏</button></div></div>'+
      '<aside id="unrelated">其他内容</aside>';
    document.body.append(host);
    for(let i=0;i<48;i++){
      const button=document.createElement('button');
      button.className='emojiEmojiItememojiItem';
      button.style.height='64px';button.innerText=i===47?'最后一个':'表情'+i;
      button.onclick=()=>sent.push(button.innerText);items.append(button);
    }
    tab2.onclick=()=>{tab2.setAttribute('aria-selected','true');grid.scrollTop=0;};
  };
}"""


class NativeChatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw=sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        cls.browser=cls.pw.chromium.launch(channel='msedge',headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page=self.browser.new_page(viewport={'width':1250,'height':640})
        self.addCleanup(self.page.close)
        self.page.route('**/*',lambda route:route.abort())
        self.page.set_content(PAGE)
        self.dy=Embedded(ReadOnlyHost(self.page))
        self.session=NativeSession()

    def mount(self):
        self.assertEqual(self.session.open(self.dy,'小明'),'ready')
        self.assertEqual(self.session.health(self.dy),'ready')
        self.assertTrue(self.session.applied)

    def released(self):
        self.session.release(self.dy)
        self.session.release(self.dy)
        self.assertFalse(self.session.applied)
        self.assertEqual(self.session.health(self.dy),'changed')
        self.assertEqual(self.page.locator(
            '[data-sm-view],[data-sm-view-pane],[data-sm-view-style],[data-sm-scroll],[data-sm-view-path],'
            '[data-sm-emoji],[data-sm-popup-path],[data-sm-float],[data-sm-grid],[data-sm-tabs],[data-sm-popup-style]'
        ).count(),0)
        self.assertTrue(self.page.locator('#feed').is_visible())
        self.assertEqual(self.page.evaluate('[edit.inert,publish.inert,other.inert]'),[False,False,True])

    def test_keeps_original_nodes_and_sticker_on_resize_and_release(self):
        original_box=self.page.locator('#chat').bounding_box()
        self.mount()
        self.assertFalse(self.page.locator('#feed').is_visible())
        self.assertFalse(self.page.locator('#contact').is_visible())
        for w,h in ((1250,640),(1500,740),(1000,540)):
            self.page.set_viewport_size({'width':w,'height':h})
            box=self.page.locator('#chat').bounding_box()
            self.assertEqual(box,{'x':0,'y':0,'width':w*.4,'height':h})
            self.assertGreaterEqual(self.page.locator('#messages').bounding_box()['height'],50)
            self.assertTrue(self.page.evaluate(
                'original.every((el,i)=>el===[chat,heading,messages,edit,sticker][i])'))
            self.assertTrue(self.page.evaluate('sticker.complete && sticker.naturalWidth===36'))
            self.assertTrue(self.page.locator('#sticker').is_visible())
        self.page.evaluate("messages.append(document.createTextNode('新消息'))")
        self.assertIn('新消息',self.page.locator('#messages').inner_text())
        self.assertEqual(self.session.health(self.dy),'ready')
        self.released()
        self.assertEqual(self.page.locator('#chat').bounding_box(),original_box)
        self.assertEqual(self.page.evaluate('events'),[])

    def test_scroll_wheel_and_escape_do_not_change_session_or_send(self):
        self.mount()
        start=self.page.evaluate('messages.scrollTop')
        self.assertGreater(start,100)
        self.page.mouse.move(135,210)
        self.page.mouse.wheel(0,-300)
        self.page.wait_for_function('start=>messages.scrollTop<start',arg=start,timeout=2000)
        self.assertEqual(self.page.evaluate('events'),[])
        self.page.locator('#edit').click()
        self.page.keyboard.press('Escape')
        self.assertEqual(self.session.health(self.dy),'ready')
        self.assertEqual(self.page.evaluate('sent'),[])
        self.assertIn('keydown',self.page.evaluate('events'))
        self.released()

    def test_native_edit_paste_and_click_send_only_by_user(self):
        self.mount()
        self.assertEqual(self.page.locator('#edit').inner_text(),'保留我原来的草稿')
        self.assertEqual(self.page.evaluate('[sent,events]'),[[],[]])
        self.page.locator('#edit').click()
        self.page.keyboard.press('Control+a')
        self.page.keyboard.insert_text('本地输入')
        self.page.evaluate("""()=>{
          const data=new DataTransfer();data.setData('text/plain','粘贴内容');
          edit.dispatchEvent(new ClipboardEvent('paste',{bubbles:true,cancelable:true,clipboardData:data}));
        }""")
        self.assertEqual(self.page.locator('#edit').inner_text(),'本地输入粘贴内容')
        self.assertIn('paste',self.page.evaluate('events'))
        self.assertEqual(self.page.evaluate('sent'),[])
        self.page.locator('#publish').click(timeout=1500)
        self.assertEqual(self.page.evaluate('sent'),['本地输入粘贴内容'])
        self.assertTrue(self.page.evaluate('other.inert'))
        self.page.locator('#external').click(timeout=1500)
        self.assertEqual(self.page.url,'about:blank')
        self.released()
        self.assertEqual(self.page.evaluate('sent'),['本地输入粘贴内容'])

    def test_ime_composition_enter_and_draft_survive_until_explicit_submit(self):
        self.mount()
        self.page.locator('#edit').click()
        self.page.keyboard.press('Control+a')
        self.page.keyboard.insert_text('输入法测试')
        self.page.evaluate("""()=>{
          for(const type of ['compositionstart','compositionupdate'])
            edit.dispatchEvent(new CompositionEvent(type,{bubbles:true,data:'输入法测试'}));
          edit.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',isComposing:true,bubbles:true}));
          edit.dispatchEvent(new CompositionEvent('compositionend',{bubbles:true,data:'输入法测试'}));
        }""")
        self.assertEqual(self.page.evaluate('sent'),[])
        self.assertEqual(self.page.evaluate("events.filter(e=>e.startsWith('composition'))"),
                         ['compositionstart','compositionupdate','compositionend'])
        self.page.keyboard.press('Enter')
        self.assertEqual(self.page.evaluate('sent'),['输入法测试'])
        self.page.keyboard.insert_text('关闭时仍有草稿')
        self.released()
        self.assertEqual(self.page.locator('#edit').inner_text(),'关闭时仍有草稿')
        self.assertEqual(self.page.evaluate('sent'),['输入法测试'])

    def test_schedule_checks_drafts_ime_stickers_and_quotes_without_modifying_them(self):
        self.mount()
        self.assertFalse(self.session.can_yield(self.dy))
        self.page.evaluate("edit.innerText=''")
        self.assertTrue(self.session.can_yield(self.dy))
        self.page.locator('#emoji').click()
        self.assertFalse(self.session.can_yield(self.dy))
        self.page.evaluate("host.remove()")
        self.page.evaluate("""edit.insertAdjacentHTML('afterend','<div id="quote" data-reply-to="524">引用</div>')""")
        self.assertFalse(self.session.can_yield(self.dy))
        self.page.evaluate("quote.remove()")
        self.assertTrue(self.session.can_yield(self.dy))
        self.page.evaluate("edit.dispatchEvent(new CompositionEvent('compositionstart',{bubbles:true}))")
        self.assertFalse(self.session.can_yield(self.dy))
        self.assertEqual(self.page.evaluate('sent'),[])
        self.released()

    def test_external_emoji_portal_can_be_clicked_without_revealing_other_popups(self):
        self.mount()
        self.page.locator('#emoji').click(timeout=1500)
        self.page.locator('#spark').wait_for(state='visible',timeout=1500)
        box=self.page.locator('#picker').bounding_box()
        self.assertGreaterEqual(box['x'],0)
        self.assertLessEqual(box['x']+box['width'],500)
        self.assertLessEqual(box['y']+box['height'],640)
        self.assertFalse(self.page.locator('#unrelated').is_visible())
        self.assertFalse(self.page.locator('#feed').is_visible())
        self.assertEqual(self.page.evaluate('sent'),[])
        self.page.locator('#spark').click(timeout=1500)
        self.assertEqual(self.page.evaluate('sent'),['[续火花]'])
        self.assertEqual(self.session.health(self.dy),'ready')
        self.page.locator('#emoji').click(timeout=1500)
        self.released()
        self.assertEqual(self.page.evaluate('sent'),['[续火花]'])
        self.assertEqual(self.page.evaluate("document.querySelector('#host').style.transform"),'translateX(760px)')

    def test_nested_offscreen_emoji_picker_is_visibly_repositioned(self):
        self.mount()
        self.page.evaluate("window.emojiChoice='internal'")
        self.page.locator('#emoji').click(timeout=1500)
        button=self.page.locator('#spark')
        box=button.bounding_box()
        self.assertTrue(0<=box['x']<500 and 0<=box['y']<640)
        button.click(timeout=1500)
        self.assertEqual(self.page.evaluate('sent'),['[续火花]'])
        self.released()

    def test_transparent_fullscreen_picker_stays_above_input_across_sizes(self):
        self.page.evaluate(LONG_PICKER)
        self.mount()
        self.page.locator('#emoji').click(timeout=1500)
        for width,height in [(340,405),(460,690),(900,820),(365,460)]:
            with self.subTest(width=width,height=height):
                self.page.set_viewport_size({'width':round(width*2.5),'height':height})
                self.page.evaluate('()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(true))))')
                panel=self.page.locator('#picker').bounding_box()
                field=self.page.locator('.messageMsgInputinputRow').bounding_box()
                tabs=self.page.locator('#tabs').bounding_box()
                self.assertGreaterEqual(panel['x'],0)
                self.assertLessEqual(panel['x']+panel['width'],width)
                self.assertLessEqual(panel['width'],420)
                self.assertGreater(panel['y'],height*.25)
                self.assertLessEqual(panel['height'],height*.62)
                self.assertLessEqual(panel['y']+panel['height'],field['y'])
                self.assertGreaterEqual(tabs['y'],panel['y'])
                self.assertLessEqual(tabs['y']+tabs['height'],panel['y']+panel['height']+1)
                self.assertEqual(self.page.evaluate("getComputedStyle(picker).backgroundColor.startsWith('rgb(')"),True)
                self.assertEqual(self.page.evaluate("getComputedStyle(picker).opacity"),'1')
                self.assertTrue(self.page.evaluate("document.elementFromPoint(12,20)===heading"))
                self.assertFalse(self.page.locator('#unrelated').is_visible())
        self.assertEqual(self.page.evaluate('sent'),[])
        self.released()
        self.assertEqual(self.page.evaluate('getComputedStyle(picker).backgroundColor'),'rgba(0, 0, 0, 0)')

    def test_grid_scroll_and_tab_bar_do_not_scroll_chat_or_eat_outside_wheel(self):
        self.page.evaluate(LONG_PICKER)
        self.mount()
        self.page.locator('#emoji').click(timeout=1500)
        before=self.page.evaluate('messages.scrollTop')
        tab_box=self.page.locator('#tabs').bounding_box()
        grid=self.page.locator('#grid').bounding_box()
        self.page.mouse.move(grid['x']+28,grid['y']+20)
        self.page.mouse.wheel(0,300)
        self.page.wait_for_function('grid.scrollTop>10',timeout=1500)
        self.assertEqual(self.page.evaluate('messages.scrollTop'),before)
        self.assertEqual(self.page.locator('#tabs').bounding_box(),tab_box)
        self.page.evaluate("grid.scrollTop=grid.scrollHeight")
        self.page.locator('#items button').last.click(timeout=1500)
        self.assertEqual(self.page.evaluate('sent'),['最后一个'])
        self.page.locator('#tab2').click(timeout=1500)
        self.assertEqual(self.page.evaluate('grid.scrollTop'),0)
        self.assertEqual(self.page.locator('#tabs').bounding_box(),tab_box)
        self.page.mouse.move(85,90)
        self.page.mouse.wheel(0,-270)
        self.page.wait_for_function('before=>messages.scrollTop<before',arg=before,timeout=1800)
        self.assertEqual(self.page.evaluate('grid.scrollTop'),0)
        self.released()

    def test_native_back_returns_to_inbox_without_clicking_or_sending(self):
        self.page.evaluate("""heading.insertAdjacentHTML('beforebegin',
           '<button id="back" class="StackLayoutStackTitleBarbackBtn" onclick="sent.push(1)">返回</button>')""")
        self.mount()
        self.page.locator('#back').click(timeout=1500)
        self.assertEqual(self.session.health(self.dy),'close')
        self.assertEqual(self.page.evaluate('sent'),[])
        self.released()

    def test_changed_conversation_hides_picker_and_stops_pending_actions(self):
        self.mount()
        self.page.locator('#emoji').click(timeout=1500)
        self.page.evaluate("""()=>{
          heading.textContent='别人';
          publish.click();
          document.querySelector('#spark').click();
        }""")
        self.assertEqual(self.session.health(self.dy),'changed')
        self.assertEqual(self.page.evaluate('sent'),[])
        self.assertEqual(self.page.evaluate('getComputedStyle(picker).opacity'),'0')
        self.released()

    def test_replaced_title_and_changed_chat_concealed_until_release(self):
        for mutation in ("heading.replaceWith(heading.cloneNode(true))",
                         "heading.textContent='其他人'",
                         "messages.replaceWith(messages.cloneNode(true))",
                         "chat.replaceWith(chat.cloneNode(true))"):
            with self.subTest(mutation=mutation):
                self.page.set_content(PAGE)
                self.mount()
                self.page.evaluate(mutation)
                self.assertEqual(self.session.health(self.dy),'changed')
                self.assertEqual(self.page.evaluate('getComputedStyle(chat).opacity'),'0')
                self.assertFalse(self.page.locator('#feed').is_visible())
                self.released()

    def test_login_expiry_before_and_after_view(self):
        self.mount()
        self.page.evaluate("""document.body.insertAdjacentHTML('beforeend',
          '<button data-e2e="login-button">登录</button>')""")
        self.assertEqual(self.session.health(self.dy),'expired')
        self.assertEqual(self.page.evaluate('getComputedStyle(chat).opacity'),'0')
        self.released()
        with self.assertRaisesRegex(RuntimeError,'登录'):
            self.session.open(self.dy,'小明')
        self.assertFalse(self.session.applied)

    def test_duplicate_or_mismatched_contact_does_not_select_or_send(self):
        self.page.evaluate("contact.after(contact.cloneNode(true))")
        with self.assertRaisesRegex(BeforeSendError,'同名'):
            self.session.open(self.dy,'小明')
        self.page.evaluate("document.querySelectorAll('#contact')[1].remove();heading.innerText='他人'")
        with self.assertRaisesRegex(BeforeSendError,'草稿'):
            self.session.open(self.dy,'小明')
        self.assertEqual(self.page.evaluate('events'),[])
        self.assertEqual(self.page.locator('#edit').inner_text(),'保留我原来的草稿')
        self.released()

    def test_layout_timeout_unwinds_all_changes(self):
        self.page.evaluate("messages.style.height='42px'")
        clock=Mock()
        clock.monotonic.side_effect=[0,5]
        with patch('native_chat.time',clock),self.assertRaisesRegex(RuntimeError,'原始消息界面'):
            self.session.open(self.dy,'小明')
        self.assertFalse(self.session.applied)
        self.released()

    def test_release_failure_is_not_reported_as_unmounted(self):
        self.mount()
        with patch.object(self.dy,'evaluate',side_effect=RuntimeError('模拟网页未响应')):
            with self.assertRaises(BeforeSendError):
                self.session.release(self.dy)
        self.assertTrue(self.session.applied)
        self.released()


if __name__=='__main__':
    unittest.main()
