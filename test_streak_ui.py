"""Exercise the real offline WebView shell with synthetic, partial bridge snapshots."""
import os
from pathlib import Path
import unittest

from playwright.sync_api import sync_playwright
from ui_shell import document


class StreakViews(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(channel='msedge', headless=True)
        cls.addClassCleanup(cls.browser.close)
        cls.html = document('offline').replace("const bridgeKey=", """
            window.chrome.webview={
              postMessage(){},
              addEventListener(kind, receive){
                window.update=value=>receive({data:{event:'snapshot',value}});
              }
            };
            const bridgeKey=""", 1)

    def setUp(self):
        p = self.page = self.browser.new_page(viewport={'width':1360,'height':850})
        self.addCleanup(p.close)
        p.route('**/*', lambda route: route.abort())
        p.set_default_timeout(2000)
        p.set_content(self.html)
        self.people = [{'name':'小明'}, {'name':'小雨','streak':'火花 9 天'}]
        p.evaluate('data=>update(data)',dict(
            account='in',loggedIn=True,offline=True,friends=[dict(name=row['name']) for row in self.people],
            recent=self.people,chat='',ready=False,catalog={'items':[]},presets=[],
            jobs=[dict(name=r['name'],id=str(i),hm='19:24',status='等待',category='待执行',
                       title='预设',mode='提醒',items=[dict(type='text',text='模拟')])
                  for i,r in enumerate(self.people)]))

    def update(self, value, **extra):
        self.people[0]['streak']=value
        self.page.evaluate('next=>update(next)',dict(recent=self.people,**extra))

    def test_live_update_task_table_chat_detail_drawer_and_filter(self):
        p=self.page
        p.locator('.nav[data-key=tasks]').click()
        target=p.locator('[data-task="0"]')
        self.assertEqual(target.locator('.subtle').inner_text(),'—')
        target.locator('.person').click()
        self.update('重燃中 1/3',chat='小明',ready=True)
        for scope in ('.narrow [data-task="0"] .person', '.chatmeta'):
            self.assertEqual(p.locator(scope+' .fstat.renew').inner_text(),'重燃中 1/3')
        self.assertEqual(p.locator('[data-task="1"] .fstat').inner_text(),'9 天')
        self.update('重燃中 2/3')
        self.assertEqual(target.locator('.fstat.renew').inner_text(),'重燃中 2/3')
        p.locator('[data-act=streak]').click()
        self.assertEqual(p.locator('#modal .fstat.renew').inner_text(),'重燃中 2/3')
        p.locator('#modal [data-act=cancel]').first.click()
        p.locator('[data-act=list]').click()
        filter_btn=p.locator('[data-act=cf][data-key="2"]')
        self.assertEqual(filter_btn.inner_text(),'重燃中 1')
        filter_btn.click()
        self.assertEqual(p.locator('.conv').count(),1)
        self.assertEqual(p.locator('.conv .fstat.renew').inner_text(),'重燃中 2/3')
        self.update('火花 11 天')
        self.assertEqual(filter_btn.inner_text(),'重燃中 0')
        self.assertEqual(p.locator('.conv').count(),0)
        p.locator('[data-act=collapse]').click()
        self.update('重燃中 1/3')
        self.assertEqual(target.locator('.fstat.renew').inner_text(),'重燃中 1/3')
        self.assertFalse(target.locator('.person .fstat').count())

    def test_home_and_rekindling_filter_agree_after_success(self):
        p=self.page
        self.update('重燃中 1/3')
        legend=p.locator('.h-key .spread').filter(has_text='重燃中').locator('b')
        self.assertEqual(legend.inner_text(),'1')
        self.update('已恢复')
        self.assertEqual(legend.inner_text(),'0')
        p.locator('.nav[data-key=tasks]').click()
        p.locator('[data-act=toggle]').click()
        self.assertEqual(p.locator('[data-act=cf][data-key="2"]').inner_text(),'重燃中 0')
        self.assertEqual(p.locator('.fstat.renew').count(),0)
        self.update('复燃中 2/3')
        self.assertEqual(p.locator('[data-act=cf][data-key="2"]').inner_text(),'重燃中 1')
        self.assertEqual(p.locator('.conv .fstat.renew').inner_text(),'复燃中 2/3')


if __name__ == '__main__':
    unittest.main()
