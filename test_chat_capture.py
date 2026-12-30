"""Read only anonymous DOM fixtures, with outbound requests blocked."""
import os
from pathlib import Path
import unittest
from unittest.mock import Mock

from playwright.sync_api import sync_playwright

from chat_capture import capture
from embedded import Embedded
from native_chat import NativeSession
from test_native_chat import PAGE
from test_open_conversation import ReadOnlyHost


class CaptureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(channel='msedge', headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page()
        self.addCleanup(self.page.close)
        self.page.route('**/*', lambda route: route.abort())
        self.page.set_content(PAGE)
        self.dy = Embedded(ReadOnlyHost(self.page))
        self.session = NativeSession()
        self.session.open(self.dy, '小明')
        self.page.evaluate("""()=>{
            messages.replaceChildren();
            window.bubble=(id,mine,content,attrs='')=>{
              const row=document.createElement('div');
              row.className='messageMessageBoxmessageBox';
              row.dataset.messageServerId=id;
              row.innerHTML='<span class="nickname">姓名不缓存</span>'+
                '<time>18:24</time><div class="messageMessageBoxcontentBox '+
                (mine?'messageMessageBoxisFromMe':'')+'" '+attrs+'>'+
                '<div data-e2e="msg-item-content">'+content+'</div></div>';
              messages.prepend(row);
              return row;
            };
            window.events=[];
        }""")

    def snapshot(self):
        before = self.page.evaluate("""()=>[document.documentElement.outerHTML, messages.scrollTop,
            document.activeElement.id,edit.innerHTML,events.slice(),sent.slice()]""")
        result = capture(self.dy, '小明')
        after = self.page.evaluate("""()=>[document.documentElement.outerHTML,messages.scrollTop,
            document.activeElement.id,edit.innerHTML,events.slice(),sent.slice()]""")
        self.assertEqual(before, after)
        return result

    def test_sorted_direction_and_only_body(self):
        self.page.evaluate("""()=>{
          bubble('7654321054321000001',false,'第一行<br>第二行');
          bubble('7654321054321000002',true,'收到<span hidden>隐藏文字</span>'+
            '<span class="senderName">不应保存的名字</span>'+
            '<span contenteditable="true">未发出的文字</span>'+
            '<span class="quoted">之前的消息</span>'+
            '<a href="https://example.invalid">https://example.invalid</a>');
          messages.insertAdjacentHTML('beforeend','<div data-message-server-id="7654321054321000003">'+
              '<div data-from-me="false"><div class="MessageBoxContentactiveClickArea">明天见</div></div></div>');
        }""")
        self.assertEqual(self.snapshot(), [
            dict(id='7654321054321000001',mine=False,text='第一行\n第二行',kind='text',time='18:24'),
            dict(id='7654321054321000002',mine=True,text='收到[链接]',kind='text',time='18:24'),
            dict(id='7654321054321000003',mine=False,text='明天见',kind='text',time='')])

    def test_reject_pending_incomplete_repeated_and_unknown(self):
        self.page.evaluate("""()=>{
            for(const id of ['','0','-1','temp71','7','7'])bubble(id,true,'未知');
            bubble('8',true,'等待中').dataset.sendStatus='pending';
            bubble('9',true,'失败').classList.add('sendFailIcon');
            bubble('10',false,'隐藏').hidden=true;
            bubble('11',true,'矛盾','data-from-me="false"');
            bubble('12',false,'不可见').style.opacity='0';
            bubble('13',false,'被引用').classList.add('conversation-preview');
            messages.insertAdjacentHTML('afterbegin','<div data-message-server-id="20">'+
              '<div class="MessageBoxContentactiveClickArea">方向未知</div></div>');
            edit.insertAdjacentHTML('afterbegin','<div data-message-server-id="25" data-from-me="true">草稿</div>');
            contact.insertAdjacentHTML('afterbegin','<div data-message-server-id="26" data-from-me="true">别的列表</div>');
            bubble('30',true,'保留');
        }""")
        self.assertEqual([item['id'] for item in self.snapshot()], ['30'])

    def test_latest_eighty_even_when_dom_order_reversed(self):
        self.page.evaluate("""()=>{
          for(let i=1;i<111;i++)bubble(String(i),i%2,'测试 '+i);
          messages.scrollTop=114;
        }""")
        self.assertEqual([int(m['id']) for m in self.snapshot()], list(range(31,111)))
        self.page.evaluate("()=>{messages.replaceChildren(...[...messages.children].reverse())}")
        self.assertEqual([int(m['id']) for m in self.snapshot()], list(range(31,111)))

    def test_stickers_and_images_are_local_and_bounded(self):
        self.page.evaluate("""async ()=>{
          const c=document.createElement('canvas');c.width=256;c.height=128;
          c.getContext('2d').fillRect(0,0,256,128);
          const src=c.toDataURL();
          const art=cl=>'<img width="48" height="24" class="'+cl+'" src="'+src+'">';
          bubble('1',true,art('MessageItemEmojiimage'));
          bubble('2',false,art('MessageItemImageimage'));
          bubble('3',false,art('commonIMAvataravatarContainer'));
          bubble('4',true,'<img class="MessageItemEmojiimage" width="40" height="40" alt="续火花">');
          await Promise.all([...messages.querySelectorAll('img[src]')].map(img=>img.decode()));
        }""")
        rows = self.snapshot()
        self.assertEqual([(r['kind'],r['text']) for r in rows],
                         [('sticker','[表情]'),('photo','[图片]'),('sticker','[续火花]')])
        for row in rows[:2]:
            self.assertTrue(row['image'].startswith('data:image/png;base64,'))
            self.assertLessEqual(len(row['image']), 32768)
        self.assertNotIn('image', rows[-1])

    def test_wrong_name_expired_or_unmounted(self):
        self.page.evaluate("()=>{bubble('100',true,'测试')}")
        self.assertEqual(capture(self.dy, '另一人'), [])
        self.assertTrue(self.snapshot())
        self.session.release(self.dy)
        self.assertEqual(self.snapshot(), [])
        self.session.open(self.dy, '小明')
        self.page.evaluate("()=>{heading.textContent='新会话'}")
        self.assertEqual(self.snapshot(), [])

    def test_expired_session(self):
        self.page.evaluate("""()=>{
            bubble('1',false,'不保存');
            document.body.insertAdjacentHTML('beforeend','<button data-e2e="login-button">登录</button>');
        }""")
        self.assertEqual(self.snapshot(), [])

    def test_webview_failure_and_untrusted_shapes(self):
        dy = Mock()
        dy.evaluate.side_effect = RuntimeError('未加载')
        self.assertEqual(capture(dy,'匿名'), [])
        dy.evaluate.side_effect = None
        dy.evaluate.return_value = [
            {'id':'1','mine':None,'text':'无方向'},
            {'id':'2','mine':True,'text':'https://example.invalid','name':'多余字段',
             'image':'https://example.invalid','kind':'sticker'},
            {'id':'3','mine':True,'text':'重复ID'},
            {'id':'3','mine':True,'text':'重复ID'}]
        self.assertEqual(capture(dy,'匿名'), [
            dict(id='2',mine=True,text='[链接]',kind='sticker',time='')])


if __name__ == '__main__':
    unittest.main()
