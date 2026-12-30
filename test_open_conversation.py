"""Local-only message viewer tests. Block the network, typing and submit keys."""
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from playwright.sync_api import sync_playwright

from embedded import Embedded, BeforeSendError
from test_douyin_send import PAGE


class ReadOnlyHost:
    mock = True

    def __init__(self, page):
        self.page = page

    def request(self, command, arg=''):
        if command != 'js':
            raise AssertionError('The message viewer requested ' + command)
        return self.page.evaluate(arg)


class ConversationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        cls.browser = cls.pw.chromium.launch(channel='msedge', headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page()
        self.addCleanup(self.page.close)
        self.page.route('**/*', lambda route: route.abort())
        self.page.set_content(PAGE)
        self.page.evaluate("""()=>{
            window.openings=0;window.writes=0;
            document.addEventListener('mousedown',e=>{
              if(e.target.closest('.conversationConversationItemtitle'))openings++;
            },true);
            for(const event of ['input','keydown','focusin','beforeinput']){
              document.addEventListener(event,()=>writes++,true);
            }
            document.addEventListener('click',e=>{
              if(e.target.closest('.messageMsgInputinputAction,.componentsemojiemojiPanel'))writes++;
            },true);
        }""")
        self.viewer = Embedded(ReadOnlyHost(self.page))

    def tearDown(self):
        self.assertEqual(self.page.evaluate('[writes,clicks,stickers.hidden]'), [0, 0, True])

    def test_opens_once_and_keeps_current_draft(self):
        self.page.evaluate("window.wait=350")
        self.viewer.open_conversation('小明')
        self.assertTrue(self.page.locator('#chat').is_visible())
        self.page.evaluate("edit.innerText='我还没有写完'")
        self.viewer.open_conversation('小明')
        self.assertEqual(self.page.evaluate('openings'), 1)
        self.assertEqual(self.page.locator('#edit').inner_text(), '我还没有写完')

    def test_read_only_chat_without_editor(self):
        self.page.evaluate("edit.remove()")
        self.viewer.open_conversation('小明')
        self.assertTrue(self.page.locator('#messages').is_visible())

    def test_current_title_without_sidebar_does_not_toggle_private_messages(self):
        self.page.evaluate("""()=>{
            chat.hidden=false;edit.remove();
            document.querySelector('.conversationConversationListwrapper').remove();
            const tab=document.createElement('button');
            tab.innerText='私信';tab.onclick=()=>{writes++;chat.hidden=true};
            document.body.append(tab);
        }""")
        self.viewer.open_conversation('小明')
        self.assertTrue(self.page.locator('#chat').is_visible())

    def test_expired_login_never_clicks_a_person(self):
        self.page.evaluate("document.body.insertAdjacentHTML('beforeend','<button data-e2e=login-button>登录</button>')")
        with self.assertRaisesRegex(BeforeSendError, '登录'):
            self.viewer.open_conversation('小明')
        self.assertEqual(self.page.evaluate('openings'), 0)

    def test_existing_draft_blocks_leaving_other_chat(self):
        self.page.evaluate("""()=>{
            chat.hidden=false;edit.innerText='留在原处';
            document.querySelector('.StackLayoutStackChatHeadertitle').innerText='另一位';
        }""")
        with self.assertRaisesRegex(BeforeSendError, '草稿'):
            self.viewer.open_conversation('小明')
        self.assertEqual(self.page.evaluate('[openings,edit.innerText]'), [0, '留在原处'])

    def test_duplicate_titles_never_clicked(self):
        self.page.evaluate("""()=>{
            const row=document.querySelector('.conversationConversationItemwrapper');
            row.after(row.cloneNode(true));
        }""")
        with self.assertRaisesRegex(BeforeSendError, '同名'):
            self.viewer.open_conversation('小明')
        self.assertEqual(self.page.evaluate('openings'), 0)

    def test_missing_target_never_opens_contact_chooser(self):
        with patch('friends.read_friends', side_effect=AssertionError('unexpected selector')) as lookup:
            with self.assertRaisesRegex(BeforeSendError, '未找到'):
                self.viewer.open_conversation('未联系过')
            lookup.assert_not_called()
        self.assertEqual(self.page.evaluate('openings'), 0)

    def test_collapsed_list_after_back_is_reopened_before_selecting(self):
        self.page.evaluate("""()=>{
            const list=document.querySelector('.conversationConversationListwrapper');
            const old=chat.cloneNode(true);old.hidden=false;old.id='prior';
            old.querySelector('.StackLayoutStackChatHeadertitle').innerText='上一位';
            const back=document.createElement('button');back.className='StackLayoutStackTitleBarbackBtn';
            back.onclick=()=>{old.remove();list.style.display='none'};
            old.append(back);chat.after(old);
            const entry=document.createElement('button');entry.dataset.e2e='im-entry';
            window.reopens=0;
            entry.onclick=()=>{reopens++;list.style.display='block'};
            document.body.append(entry)
        }""")
        self.viewer.open_conversation('小明')
        self.assertEqual(self.page.evaluate('[openings,reopens,chat.hidden]'),[1,1,False])

    def test_superseded_search_does_not_select_another_person(self):
        self.viewer.cancel_search=lambda:True
        with self.assertRaisesRegex(BeforeSendError,'已切换'):
            self.viewer.open_conversation('其他人')
        self.assertEqual(self.page.evaluate('openings'),0)

    def test_wrong_header_and_blank_target_fail_closed(self):
        with self.assertRaises(BeforeSendError):
            self.viewer.open_conversation('  ')
        self.assertEqual(self.page.evaluate('openings'), 0)
        self.page.evaluate("document.querySelector('.StackLayoutStackChatHeadertitle').innerText='其他人'")
        with patch('embedded.OPEN_TIMEOUT', .33), self.assertRaisesRegex(BeforeSendError, '标题'):
            self.viewer.open_conversation('小明')
        self.assertEqual(self.page.evaluate('openings'), 1)

    def test_only_title_can_select_a_legacy_row(self):
        self.page.evaluate("""()=>{
          document.querySelector('.imContainer').className='legacy';
          document.querySelector('.conversationConversationListwrapper').className='conversation-list';
          const row=document.querySelector('.conversationConversationItemwrapper');
          row.className='conversation-item';
          row.innerHTML='<span class="nickname">别人</span><div>小明</div>';
          row.onmousedown=()=>{writes++};
        }""")
        with self.assertRaisesRegex(BeforeSendError, '未找到'):
            self.viewer.open_conversation('小明')


if __name__ == '__main__':
    unittest.main()
