"""Exercise the packaged update and announcement UI with an offline bridge."""
import unittest

from playwright.sync_api import sync_playwright

from ui_shell import document


class ReleaseUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(channel='msedge', headless=True)
        cls.addClassCleanup(cls.browser.close)
        cls.html = document('offline').replace('const bridgeKey=', """
            window.calls=[];
            window.chrome.webview={
              postMessage({action,payload}){
                if(action.startsWith('release'))calls.push([action,payload]);
              },
              addEventListener(kind,receive){
                window.update=value=>receive({data:{event:'snapshot',value}});
              }
            };
            const bridgeKey=""", 1)

    def setUp(self):
        p = self.page = self.browser.new_page(viewport={'width': 1100, 'height': 720})
        self.addCleanup(p.close)
        self.errors = []
        p.on('pageerror', lambda error: self.errors.append(str(error)))
        p.route('**/*', lambda route: route.abort())
        p.set_default_timeout(2500)
        p.set_content(self.html)
        self.feed = dict(
            version='1.0.0', source='https://example.invalid/feed.json',
            defaultSource='https://official.invalid/feed.json',
            auto=True, busy=False, checked='', error='', status='发现新版本',
            update=dict(version='1.2.0', title='测试更新', date='2026-01-02',
                        notes='修复 <b>显示</b>', url='https://example.invalid/', ignored=False),
            notices=[dict(title='测试公告', date='2026-01-01', id='test',
                          body='只有文字 <img src=x> & 换行', read=False)],
            unread=1)
        p.evaluate('data=>update(data)', dict(
            account='out', loggedIn=False, offline=True, friends=[], recent=[], jobs=[],
            chat='', ready=False, catalog={'items': []}, presets=[], release=self.feed))

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def refresh(self, **changes):
        self.feed.update(changes)
        self.page.evaluate('release=>update({release})', self.feed)

    def calls(self):
        return self.page.evaluate('calls.splice(0)')

    def test_news_is_plain_text_and_read_once(self):
        p = self.page
        news = p.locator('.rel-news')
        self.assertIn('测试公告', news.inner_text())
        self.assertTrue(news.locator('[aria-label=未读]').is_visible())
        news.click()
        self.assertEqual(self.calls(), [['releaseRead', {'id': None}]])
        self.assertEqual(p.locator('dialog article p').text_content(), self.feed['notices'][0]['body'])
        self.assertEqual(p.locator('dialog img').count(), 0)
        self.feed['notices'][0]['read'] = True
        self.refresh(unread=0)
        p.locator('dialog footer [data-rel=close]').click()
        self.assertEqual(news.locator('[aria-label=未读]').count(), 0)
        news.click()
        self.assertEqual(self.calls(), [])
        p.keyboard.press('Escape')
        self.assertFalse(p.locator('dialog[open]').is_visible())

    def test_ignore_only_suppresses_home_hint_and_open_uses_version(self):
        p = self.page
        banner = p.locator('.rel-new')
        self.assertIn('1.2.0', banner.inner_text())
        banner.click()
        self.assertEqual(p.locator('dialog article p').text_content(), '修复 <b>显示</b>')
        p.locator('[data-rel=ignore]').click()
        self.assertEqual(self.calls(), [['releaseIgnore', {'version': '1.2.0'}]])
        self.feed['update']['ignored'] = True
        self.refresh()
        self.assertFalse(banner.is_visible())
        p.locator('.nav[data-key=settings]').click()
        p.locator('.rel-settings [data-rel=version]').click()
        p.locator('dialog[open] [data-rel=open]').click()
        self.assertEqual(self.calls(), [['releaseOpen', {'version': '1.2.0'}]])

    def test_check_and_settings_keep_dirty_address_during_refresh(self):
        p = self.page
        p.locator('.nav[data-key=settings]').click()
        check = p.locator('[data-rel=check]')
        auto = p.locator('.rel-auto')
        check.click()
        self.assertEqual(self.calls(), [['releaseCheck', {}]])
        self.refresh(busy=True)
        self.assertTrue(check.is_disabled() and auto.is_disabled())
        self.assertIn('正在检查', p.locator('.rel-result').inner_text())
        self.refresh(busy=False, error='连接失败')
        self.assertIn('连接失败', p.locator('.rel-result').inner_text())
        auto.uncheck()
        self.assertEqual(self.calls(), [['releaseSettings', {'url': self.feed['source'], 'auto': False}]])
        self.refresh(auto=False)
        p.locator('.rel-settings summary').click()
        address = p.locator('.rel-source')
        url = 'https://custom.invalid/releases.json'
        address.fill(url)
        self.refresh(error='', update=None, status='已是最新版本')
        self.assertEqual(address.input_value(), url)
        self.assertEqual(p.locator('[data-rel=version]').count(), 0)
        p.locator('[data-rel=save]').click()
        self.assertEqual(self.calls(), [['releaseSettings', {'url': url, 'auto': False}]])
        self.refresh(source=url)
        p.locator('[data-rel=default]').click()
        self.assertEqual(address.input_value(), self.feed['defaultSource'])
        self.assertEqual(self.calls(), [])


if __name__ == '__main__':
    unittest.main()
