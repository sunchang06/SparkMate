"""Anonymous local pages only. Never open the app profile or a live conversation."""
import os
from pathlib import Path
import unittest
from playwright.sync_api import sync_playwright
from embedded import Embedded
from native_chat import NativeSession
from test_open_conversation import ReadOnlyHost
from test_native_chat import PAGE
from streak_status import read_streak

class HeaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw=sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        cls.browser=cls.pw.chromium.launch(channel='msedge',headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page=self.browser.new_page()
        self.addCleanup(self.page.close)
        self.page.route('**/*',lambda route:route.abort())
        self.page.set_content(PAGE)
        self.page.evaluate("""()=>{
            heading.outerHTML='<div style="height:40px"><span id="heading" class="StackLayoutStackChatHeadertitle">小明</span>'+
                '<span id="fire" class="commonStreakcontainer"><i class="commonStreakgrayIcon"></i>'+
                '<span class="commonStreaknormalText">63</span></span></div>';
            messages.insertAdjacentHTML('afterbegin','<span data-e2e="streak" title="可恢复">120天</span>');
        }""")
        self.dy=Embedded(ReadOnlyHost(self.page))
        self.session=NativeSession()
        self.session.open(self.dy,'小明')

    def test_streak_badge_and_current_state_change(self):
        self.assertEqual(read_streak(self.dy,'小明'),'灰色火花 · 63 天')
        self.page.evaluate("fire.innerHTML='<span title=\"已点亮\">64</span>'")
        self.assertEqual(read_streak(self.dy,'小明'),'已点亮 · 64 天')
        self.page.evaluate("fire.innerHTML='<span title=\"可恢复\">64</span>'")
        self.assertEqual(read_streak(self.dy,'小明'),'可恢复 · 64 天')
        self.page.evaluate("fire.hidden=true")
        self.assertEqual(read_streak(self.dy,'小明'),'')
        self.assertEqual(self.page.evaluate('sent'),[])

    def test_no_other_person_or_bubble_as_streak(self):
        self.assertIsNone(read_streak(self.dy,'另一人'))
        self.page.evaluate("fire.remove()")
        self.assertEqual(read_streak(self.dy,'小明'),'')
        self.page.evaluate("heading.textContent='另一人'")
        self.assertIsNone(read_streak(self.dy,'小明'))
        self.assertEqual(self.page.evaluate('sent'),[])

    def test_rekindling_progress_overrides_gray_icon_and_nested_numbers(self):
        self.page.evaluate("""()=>{
            fire.className='commonStreakstreakContainer';
            fire.innerHTML='<i class="commonStreakgrayIcon"></i><span class="commonStreaknormalText commonStreaklabelText">重燃中 1/3</span>';
        }""")
        self.assertEqual(read_streak(self.dy,'小明'),'重燃中 1/3')
        self.page.evaluate("fire.innerHTML='<span>重燃中</span><span>2</span> ／ <span>3</span>'")
        self.assertEqual(read_streak(self.dy,'小明'),'重燃中 2/3')
        self.page.evaluate("fire.innerHTML='<span aria-label=\"重燃中 1/3\">🔥</span>'")
        self.assertEqual(read_streak(self.dy,'小明'),'重燃中 1/3')
        self.page.evaluate("fire.innerHTML='<span>已恢复</span>'")
        self.assertEqual(read_streak(self.dy,'小明'),'已恢复')
        self.page.evaluate("fire.remove();messages.innerHTML='<span class=commonStreaklabelText>重燃中 1/3</span>'")
        self.assertEqual(read_streak(self.dy,'小明'),'')
        self.assertEqual(self.page.evaluate('sent'),[])
