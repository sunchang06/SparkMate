"""No network. Exercise actual observers, sealed group headers and draft protection."""
from unittest.mock import patch
import chat_capture
from embedded import SCRIPT
from native_chat import NativeSession
from streak_status import read_streak
from test_friend_sync import LocalPageTests
from test_native_chat import PAGE
from live_watch import sample, back_to_list


class ObserverTests(LocalPageTests):
    def mount(self,group=False):
        self.page.set_content(PAGE)
        self.page.evaluate("""group=>{
            edit.innerText='';
            messages.innerHTML='<div data-message-server-id="18" data-from-me="false">第一条</div>';
            if(group){
              chat.hidden=true;
              contact.insertAdjacentHTML('afterbegin','<img class=commonConversationIconnoDrag>');
              contact.querySelector('.conversationConversationItemtitle').textContent='项目群(一)';
              contact.onmousedown=()=>{heading.textContent='项目群(一)(10)';chat.hidden=false};
            }
        }""",group)
        self.name='项目群(一)' if group else '小明'
        self.s=NativeSession()
        self.s.open(self.dy,self.name)

    def poll(self):
        return sample(self.dy,11,self.name)

    def test_verified_group_reuses_exact_sidebar_name_and_handles_count_on_heading_only(self):
        self.mount(True)
        self.assertEqual(self.s.health(self.dy),'ready')
        self.assertEqual(self.dy.evaluate(SCRIPT,'viewReady',self.name),'ready')
        self.assertEqual(self.dy.evaluate(SCRIPT,'ready',self.name),'pending')
        self.assertEqual(chat_capture.capture(self.dy,self.name)[0]['text'],'第一条')
        self.page.evaluate("heading.insertAdjacentHTML('afterend','<span data-e2e=streak>631</span>')")
        self.assertIn('631',read_streak(self.dy,self.name))
        self.assertTrue(self.poll()['messages'])
        self.page.evaluate("messages.firstChild.dataset.recalled='true'")
        self.assertEqual(self.poll()['removed'],['18'])
        self.page.evaluate("heading.innerText='项目群(二)(10)'")
        self.assertNotEqual(self.s.health(self.dy),'ready')
        self.assertEqual(chat_capture.capture(self.dy,self.name),[])
        self.assertEqual(self.page.evaluate('sent'),[])

    def test_not_a_suffix_wildcard(self):
        self.page.set_content(PAGE)
        self.page.evaluate("heading.textContent='小明(10)'")
        self.assertEqual(self.dy.evaluate(SCRIPT,'viewReady','小明'),'pending')
        self.page.evaluate("window[Symbol.for('sparkmate.selectedGroup')]={name:'小明',at:performance.now()}; contact.querySelector('div').textContent='小明(10)'")
        self.assertEqual(self.dy.evaluate(SCRIPT,'viewReady','小明'),'pending')
        self.page.evaluate("heading.textContent='小明(10)好友'")
        self.assertEqual(self.dy.evaluate(SCRIPT,'viewReady','小明'),'pending')

    def test_only_released_and_empty_conversation_can_return_to_sidebar(self):
        self.mount(True)
        self.page.evaluate("""()=>{
          heading.insertAdjacentHTML('beforebegin','<button class="StackLayoutStackTitleBarbackBtn">返回</button>');
          window.backs=0;heading.previousElementSibling.onclick=()=>backs++;
        }""")
        self.assertFalse(back_to_list(self.dy,self.name))
        self.s.release(self.dy)
        self.assertFalse(back_to_list(self.dy,'不匹配'))
        self.page.evaluate("edit.innerText='保留草稿'")
        self.assertFalse(back_to_list(self.dy,self.name))
        self.page.evaluate("edit.innerText=''")
        self.assertTrue(back_to_list(self.dy,self.name))
        self.assertEqual(self.page.evaluate('backs'),1)

    def test_panel_events_only_and_no_scroll_deletes(self):
        self.mount()
        self.assertTrue(self.poll()['messages'])
        self.assertFalse(self.poll()['messages'])
        self.page.evaluate("edit.innerText='这段属于草稿'")
        self.assertFalse(self.poll()['messages'])
        self.page.evaluate("messages.firstChild.innerText='改过的消息'")
        self.assertTrue(self.poll()['messages'])
        self.assertFalse(self.poll()['messages'])
        self.page.evaluate("messages.firstChild.remove()")
        result=self.poll()
        self.assertTrue(result['messages'])
        self.assertEqual(result['removed'],[])
        self.page.evaluate("emoji.click()")
        self.assertTrue(self.poll()['stickers'])
        self.assertFalse(self.poll()['stickers'])
        self.page.evaluate("picker.firstElementChild.dataset.emojiId='new'")
        self.assertTrue(self.poll()['stickers'])
        self.assertEqual(self.page.evaluate('sent'),[])
        self.s.release(self.dy)
        self.assertFalse(self.poll()['messages'])
        self.assertEqual(self.page.evaluate('edit.innerText'),'这段属于草稿')
