"""Exercise the actual sender with a local, offline replica of the compact IM controls."""
import os
import unittest
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright

from embedded import Embedded, BeforeSendError

PAGE = """<style>.StackLayoutpagespageRoot{width:330px}.messageEditorinputArea{height:40px}</style>
<div class=imContainer>
  <div class=conversationConversationListwrapper>
    <div class=conversationConversationItemwrapper data-e2e=conversation-item>
      <div class=conversationConversationItemtitle>小明</div>
    </div>
  </div>
  <div class=StackLayoutpagespageRoot id=chat hidden>
    <div class=StackLayoutStackChatHeadertitle>小明</div>
    <div class=componentsRightPanelwrapper>
      <div class=messageMessageListlist id=messages></div>
      <div class=messageMsgInputinputRow>
        <div class=messageEditorinputArea id=edit contenteditable=true>&#8203;</div>
        <div class=messageMsgInputinputAction>
          <svg class=messageMsgInputiconAction width=32 height=32></svg>
          <svg class=messageMsgInputpublishBtn width=32 height=32></svg>
        </div>
      </div>
    </div>
  </div>
  <div class=componentsemojiemojiPanel hidden id=stickers>
    <div class=componentsemojitabPanel>
      <div class=emojiEmojiItememojiItem>
        <div class=emojiEmojiItemimgBox><img width=40 height=40 src="https://example.invalid/spark.webp"></div>
        <div class=emojiEmojiItememojiItemDesc>续火花</div>
      </div>
    </div>
  </div>
</div>
<script>
window.clicks=0;window.scenario='sent'; window.wait=30;
document.querySelector('.conversationConversationItemwrapper').onmousedown=()=>{
    setTimeout(()=>chat.hidden=false,window.wait);
};
document.querySelector('.messageMsgInputiconAction').onclick=()=>stickers.hidden=false;
function bubble(id,me,src){
  const row=document.createElement('div');row.className='messageMessageBoxmessageBox';
  if(id)row.dataset.messageServerId=id;
  const side=me?'messageMessageBoxisFromMe':'';
  row.innerHTML='<div class="messageMessageBoxcontentBox '+side+'"><div data-e2e="msg-item-content">'+
      '<img class="MessageItemEmojiimage" src="https://example.invalid/'+src+'.webp"></div></div>';
  messages.prepend(row);
}
bubble('100',true,'spark');
document.querySelector('.emojiEmojiItemimgBox').onclick=()=>{
   clicks++;stickers.hidden=true;
   if(scenario==='sent')setTimeout(()=>bubble('101',true,'spark'),200);
   if(scenario==='other')bubble('101',false,'spark');
   if(scenario==='wrong')bubble('101',true,'other');
   if(scenario==='old')bubble('99',true,'spark');
   if(scenario==='pending')bubble('',true,'spark');
};
</script>"""

class PageHost:
    mock=True
    def __init__(self,page):self.page=page
    def request(self,cmd,arg=''):
        if cmd=='js':return self.page.evaluate(arg)
        if cmd=='text':return self.page.keyboard.insert_text(arg)
        if cmd=='enter':return self.page.keyboard.press('Enter')
        if cmd=='up':return
        raise AssertionError(cmd)

class SubmitTests(unittest.TestCase):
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
        self.addCleanup(self.page.close)
        self.page.route('**/*',lambda route:route.abort())
        self.page.set_content(PAGE)
        self.sender=Embedded(PageHost(self.page))

    def test_delayed_open_and_dry_run(self):
        self.page.evaluate('window.wait=1200')
        self.sender.run('小明','[续火花]',True)
        self.assertEqual(self.page.evaluate('clicks'),0)
        self.assertTrue(self.page.locator('#stickers').is_visible())

    def test_clicks_image_only_once_and_waits_for_own_record(self):
        self.sender.run('小明','[续火花]',False)
        self.assertEqual(self.page.evaluate('clicks'),1)
        self.assertEqual(self.page.locator('[data-message-server-id="101"]').count(),1)

    def test_empty_editor_and_unrelated_bubbles_are_not_proof(self):
        with patch('embedded.CONFIRM_TIMEOUT',.45,create=True):
            for case in ('ignored','other','wrong','old','pending'):
                with self.subTest(case=case):
                    self.page.set_content(PAGE)
                    self.page.evaluate('s=>window.scenario=s',case)
                    with self.assertRaisesRegex(RuntimeError,'未确认|未看到') as failure:
                        self.sender.run('小明','[续火花]',False)
                    self.assertNotIsInstance(failure.exception,BeforeSendError)
                    self.assertEqual(self.page.evaluate('clicks'),1)

    def test_draft_blocks_both_modes(self):
        self.page.evaluate("edit.innerText='未完成的草稿';chat.hidden=false")
        for message in ('[续火花]','自动文字'):
            for test in (True,False):
                with self.assertRaisesRegex(BeforeSendError,'草稿'):
                    self.sender.run('小明',message,test)
        self.assertEqual(self.page.evaluate('clicks'),0)
        self.assertEqual(self.page.locator('#edit').inner_text(),'未完成的草稿')

    def test_non_text_composer_drafts_stop_real_submits_and_still_allow_viewing(self):
        for html in ('<span data-reply-to="928">引用消息</span>',
                     '<section class="messageMsgInputattachmentPreview"><img width=30 height=30></section>',
                     '<div data-upload-state="uploading">正在上传</div>',
                     '<div data-e2e="quote-preview">已选择回复</div>'):
            with self.subTest(attachment=html):
                self.page.set_content(PAGE)
                self.page.evaluate("""html=>{
                   chat.hidden=false;
                   edit.insertAdjacentHTML('beforebegin',html);
                   window.typed=0; edit.oninput=()=>typed++;
                }""",html)
                for message in ('[续火花]','自动文字'):
                    with self.assertRaisesRegex(BeforeSendError,'草稿'):
                        self.sender.run('小明',message,False)
                self.assertEqual(self.page.evaluate('[clicks,typed,stickers.hidden]'),[0,0,True])
                self.sender.open_conversation('小明')
                self.page.evaluate('edit.previousElementSibling.remove()')
                self.sender.run('小明','正常定位',True)

    def test_toolbar_and_hidden_previews_do_not_lock_empty_composer(self):
        self.page.evaluate("""()=>{
          chat.hidden=false;
          edit.insertAdjacentHTML('beforebegin','<img class="avatar"><div class="replyPreview"></div>'+
            '<div class="filePreview" hidden>已删除的附件</div><div role=toolbar><img class="imagePreview"></div>');
          messages.insertAdjacentHTML('afterbegin','<img class="imagePreview">');
        }""")
        self.sender.run('小明','[续火花]',False)
        self.assertEqual(self.page.evaluate('clicks'),1)

    def test_reply_beside_nested_input_is_not_lost(self):
        self.page.evaluate("""()=>{
          chat.hidden=false;
          const wrapper=document.createElement('div');
          wrapper.className='messageMsgInputcontainer';edit.before(wrapper);wrapper.append(edit);
          wrapper.insertAdjacentHTML('afterend','<div class="replyPreview">正在回复</div>');
        }""")
        with self.assertRaisesRegex(BeforeSendError,'草稿'):
            self.sender.run('小明','自动文字',False)
        self.assertEqual(self.page.evaluate('clicks'),0)

    def test_late_restoration_on_focus_stops_before_writing(self):
        self.page.evaluate("""()=>{
          chat.hidden=false;window.typed=0;
          edit.oninput=()=>typed++;
          edit.onfocus=()=>setTimeout(()=>edit.innerText='晚到的草稿',25);
        }""")
        with self.assertRaisesRegex(BeforeSendError,'草稿'):
            self.sender.run('小明','自动文字',False)
        self.assertEqual(self.page.evaluate('[typed,clicks,edit.innerText]'),[0,0,'晚到的草稿'])

    def test_replacement_editor_and_lost_focus_stop_before_typing(self):
        for action in ('edit.blur()', 'const next=edit.cloneNode(true);edit.replaceWith(next);next.focus()'):
            with self.subTest(action=action):
                self.page.set_content(PAGE)
                self.page.evaluate("""()=>{
                  chat.hidden=false;window.typed=0;
                  document.addEventListener('input',()=>typed++,true);
                  edit.onfocus=()=>setTimeout(()=>{"""+action+"""},15);
                }""")
                with self.assertRaisesRegex(BeforeSendError,'焦点'):
                    self.sender.run('小明','自动文字',False)
                self.assertEqual(self.page.evaluate('[typed,clicks]'),[0,0])

    def test_attachment_added_after_typing_stops_before_enter(self):
        self.page.evaluate("""()=>{
           chat.hidden=false;
           edit.oninput=()=>edit.insertAdjacentHTML('afterend','<span data-attachment-id="98">文件</span>');
           edit.onkeydown=e=>{if(e.key==='Enter')clicks++};
        }""")
        with self.assertRaisesRegex(BeforeSendError,'草稿'):
            self.sender.run('小明','自动文字',False)
        self.assertEqual(self.page.evaluate('[clicks,!!document.querySelector("[data-attachment-id]")]'),[0,True])

    def test_wrong_header_blocks_send(self):
        self.page.evaluate("document.querySelector('.StackLayoutStackChatHeadertitle').innerText='另一位'")
        with patch('embedded.OPEN_TIMEOUT',.6,create=True),self.assertRaises(BeforeSendError):
            self.sender.run('小明','[续火花]',False)
        self.assertEqual(self.page.evaluate('clicks'),0)

    def test_next_job_exits_old_chat_before_locating_target(self):
        self.page.evaluate("""()=>{
            const old=chat.cloneNode(true);old.id='lastChat';old.hidden=false;
            old.querySelector('.StackLayoutStackChatHeadertitle').innerText='上位好友';
            const back=document.createElement('button');
            back.className='StackLayoutStackTitleBarbackBtn';
            back.onclick=()=>{old.classList.add('StackLayoutStackLayoutV2stackLayerLeaving');setTimeout(()=>old.remove(),220)};
            old.append(back);chat.after(old);
        }""")
        self.sender.run('小明','[续火花]',True)
        self.assertTrue(self.page.locator('#chat').is_visible())
        self.assertEqual(self.page.locator('#lastChat').count(),0)
        self.assertEqual(self.page.evaluate('clicks'),0)

    def test_two_targets_with_same_name_stop_before_click(self):
        self.page.evaluate("""()=>{
            const row=document.querySelector('.conversationConversationItemwrapper');
            row.after(row.cloneNode(true))
        }""")
        with self.assertRaisesRegex(BeforeSendError,'同名'):
            self.sender.run('小明','[续火花]',False)
        self.assertEqual(self.page.evaluate('clicks'),0)

    def test_no_silent_submit_if_chat_changes_after_opening_sticker_panel(self):
        self.page.evaluate("""()=>{
            document.querySelector('.messageMsgInputiconAction').onclick=()=>{
                stickers.hidden=false;
                document.querySelector('.StackLayoutStackChatHeadertitle').innerText='其他人';
            }
        }""")
        with self.assertRaises(BeforeSendError):
            self.sender.run('小明','[续火花]',False)
        self.assertEqual(self.page.evaluate('clicks'),0)

    def test_text_confirmation(self):
        self.page.evaluate("""()=>{
          edit.onkeydown=e=>{
            if(e.key!=='Enter')return;
            e.preventDefault();window.clicks++;
            const value=edit.innerText;edit.innerText='';
            bubble('102',true,'none');
            document.querySelector('[data-message-server-id="102"] [data-e2e="msg-item-content"]').innerText=value;
          }
        }""")
        self.sender.run('小明','本地验证',False)
        self.assertEqual(self.page.evaluate('clicks'),1)

if __name__=='__main__':unittest.main()
