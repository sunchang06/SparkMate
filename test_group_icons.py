"""No sign-in or remote requests. Synthetic group icons are served in memory."""
import base64
import io
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import conversations
import live_directory
from contact_cache import _thumbnail
from test_friend_sync import LocalPageTests

try:
    from PIL import Image
except ImportError:
    Image = None

URL = 'https://mock.douyinpic.com/example.png?test=synthetic'


def icon():
    out = io.BytesIO()
    Image.new('RGB', (144,144), 'coral').save(out, 'PNG')
    return out.getvalue()


class GroupResourceTests(unittest.TestCase):
    def test_invalid_ambiguous_and_cancelled_never_escape(self):
        submit = Mock()
        host = SimpleNamespace(queue_group_avatar=submit)
        rows = [{'name':'A','_groupAvatar':URL,'group':True},
                {'name':'A','_groupAvatar':URL,'group':True},
                {'name':'B','_groupAvatar':'http://127.0.0.1/icon','group':True},
                {'name':'C','_groupAvatar':URL,'group':False}]
        conversations.resolve_group_avatars(host, rows)
        self.assertNotIn('_groupAvatar', str(rows))
        submit.assert_not_called()
        rows = [{'name':'新群','_groupAvatar':URL,'group':True}]
        conversations.resolve_group_avatars(host, rows, lambda:True)
        self.assertNotIn('_groupAvatar', str(rows))
        submit.assert_not_called()
        with patch('sticker_media._download') as fetch:
            self.assertFalse(conversations.download_group_avatar('https://douyinpic.com.example.net/t'))
            fetch.assert_not_called()

    @unittest.skipUnless(Image, 'requires Pillow')
    def test_worker_pixels_are_bounded_and_circular(self):
        with patch('sticker_media._download', return_value=icon()) as fetch:
            raw = _thumbnail(conversations.download_group_avatar(URL))
            fetch.assert_called_once_with(URL)
        with Image.open(io.BytesIO(raw)) as result:
            self.assertEqual(result.size, (36,36))
            self.assertEqual(result.getpixel((0,0))[3], 0)
            self.assertEqual(result.getpixel((18,18))[3], 255)
        self.assertEqual(conversations._group_icon(b'not an image'), '')
        self.assertEqual(conversations._group_icon(b'x' * (5*1024*1024+1)), '')


@unittest.skipUnless(Image, 'requires Pillow')
class GroupBrowserTests(LocalPageTests):
    def put_icon(self, src):
        self.page.set_content(f"""<div class="conversationConversationListwrapper">
        <div class="conversationConversationItemwrapper">
          <img class=commonConversationIconnoDrag width=50 height=50 src="{src}">
          <span class=conversationConversationItemtitle>模拟群</span>
          <span class=preview><img class=commonConversationIconnoDrag width=50 height=50 src="{src}"></span>
        </div></div>""")
        self.page.evaluate("document.images[0].decode()")

    def test_visible_group_icons_from_canvas(self):
        self.put_icon('data:image/png;base64,' + base64.b64encode(icon()).decode('ascii'))
        rows = conversations.scan(self.dy)
        self.assertTrue(rows.details['模拟群']['group'])
        self.assertTrue(_thumbnail(rows.details['模拟群']['avatar']))
        live = self.dy.evaluate(live_directory.SAMPLE, 1)
        self.assertTrue(_thumbnail(live['recent'][0]['avatar']))
        self.assertNotIn('_groupAvatar', str(live))

    def test_cross_origin_worker_handoff_and_renderer_fallback(self):
        self.page.route('https://mock.douyinpic.com/**', lambda route:
                        route.fulfill(status=200, content_type='image/png', body=icon()))
        self.put_icon(URL)
        self.dy.queue_group_avatar = Mock()
        details = conversations.scan(self.dy).details
        self.dy.queue_group_avatar.assert_called_once_with('模拟群',URL)
        self.assertNotIn(URL, str(details))
        self.assertNotIn('_groupAvatar', str(details))
        del self.dy.queue_group_avatar
        self.dy.host.cached_image = Mock(return_value=icon())
        live = self.dy.evaluate(live_directory.SAMPLE, 2)
        conversations.resolve_group_avatars(self.dy, live['recent'])
        self.dy.host.cached_image.assert_called_once_with(URL)
        self.assertTrue(_thumbnail(live['recent'][0]['avatar']))
        self.assertNotIn(URL, str(live))
        self.assertNotIn('_groupAvatar', str(live))

    def test_group_scrolled_out_of_virtual_list_queues_once(self):
        self.page.route('https://mock.douyinpic.com/**', lambda route:
                        route.fulfill(status=200, content_type='image/png', body=icon()))
        self.page.set_content("""<div class=conversation-list style="width:260px;height:192px;overflow:auto">
          <div id=spacer style="height:768px;position:relative"></div></div>
          <script>
          const viewport=spacer.parentElement;
          function paint(){
            const start=Math.floor(viewport.scrollTop/64);
            spacer.innerHTML=Array.from({length:Math.min(5,12-start)},(_,k)=>{
              const i=start+k;
              const image=i===5?'<img class=commonConversationIconnoDrag src="__URL__" width=50 height=50>':'';
              return '<div data-index="'+i+'" style="position:absolute;top:'+i*64+'px;height:64px">'+
                '<div class=conversation-item>'+image+'<span class=nickname>条目'+i+'</span></div></div>';
            }).join('');
          }
          viewport.onscroll=paint;paint();
          </script>""".replace('__URL__',URL))
        self.dy.queue_group_avatar = Mock()
        result = conversations.scan(self.dy)
        self.assertEqual(len(result), 12)
        self.assertTrue(result.details['条目5']['group'])
        self.dy.queue_group_avatar.assert_called_once_with('条目5',URL)
        self.assertNotIn(URL, str(result.details))
