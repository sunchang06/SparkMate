"""Exercise sign-in and page masking on local synthetic pages only."""
from pathlib import Path
import os
import unittest
from playwright.sync_api import sync_playwright
from embedded import Embedded
from login_view import login_step, release_login
from test_open_conversation import ReadOnlyHost


class LoginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw=sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        cls.browser=cls.pw.chromium.launch(channel='msedge', headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page=self.browser.new_page()
        self.addCleanup(self.page.close)
        self.page.route('**/*',lambda route:route.abort())
        self.dy=Embedded(ReadOnlyHost(self.page))

    def test_only_official_form_visible_then_cleanup(self):
        self.page.set_content("""<header><button data-e2e=login-button onclick="panel.hidden=false">登录</button></header>
            <article id=feed>推荐视频</article>
            <section class=login-modal id=panel hidden style="width:420px;height:400px">
             <h3>扫码登录</h3><canvas width=180 height=180></canvas><input placeholder='输入验证码'>
            </section>""")
        self.assertEqual(login_step(self.dy),'login_wait')
        for _ in range(2):
            self.assertEqual(login_step(self.dy),'login_ready')
            self.assertFalse(self.page.locator('#feed').is_visible())
            self.assertTrue(self.page.locator('canvas').is_visible())
            self.assertTrue(self.page.locator('input').is_visible())
        self.page.evaluate("panel.remove();document.querySelector('header').innerHTML='<div data-e2e=user-avatar>个人</div>'")
        self.assertEqual(login_step(self.dy),'in')
        self.assertFalse(self.page.locator('#feed').is_visible())
        release_login(self.dy)
        self.assertTrue(self.page.locator('#feed').is_visible())
        self.assertEqual(self.page.locator('[data-sparkmate-login],[data-sparkmate-signin]').count(),0)

    def test_no_feed_or_click_inside_other_content(self):
        self.page.set_content("""<article id=feed><button onclick="document.title='wrong'">登录</button></article>""")
        self.assertEqual(login_step(self.dy),'unknown')
        self.assertFalse(self.page.locator('#feed').is_visible())
        self.assertEqual(self.page.title(),'')

    def test_secondary_verification_kept_for_sign_in(self):
        self.page.set_content("""<div class=login-panel style="width:400px;height:300px">手机号登录</div>
            <div class=captcha>请完成验证</div><nav>首页</nav>""")
        self.assertEqual(login_step(self.dy),'login_ready')
        self.assertTrue(self.page.locator('.captcha').is_visible())
        self.assertFalse(self.page.locator('nav').is_visible())

    def test_douyin_full_login_card_includes_header_and_terms(self):
        self.page.set_content("""<nav>首页</nav><div class=douyin_login_new_class>
            <article style="width:726px;height:483px"><div id=top>抖音登录</div>
            <div style="height:315px;width:726px"><h3>扫码登录</h3><input></div>
            <footer>用户协议</footer></article></div>""")
        self.assertEqual(login_step(self.dy),'login_ready')
        self.assertTrue(self.page.locator('#top').is_visible())
        self.assertTrue(self.page.locator('footer').is_visible())
        self.assertFalse(self.page.locator('nav').is_visible())
