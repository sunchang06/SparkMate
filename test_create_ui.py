"""Offline creation form. No production UI, account, scheduler or database."""
import os
from pathlib import Path
import unittest

from playwright.sync_api import sync_playwright
from test_presets import BLUE_POSTER, POSTER, PREVIEW_GIF


UI = Path(__file__).resolve().parent/'ui'


def sample():
    def text(s):return {'type':'text','text':s}
    fire={'type':'sticker','id':'builtin:fire','name':'续火花','group':''}
    presets=[
        ('日常续火花',[text('来续火花啦！'),fire,text('今天也要开心呀')]),
        ('早安问候',[text('早上好'),text('今天有空吗')]),
        ('晚安好梦',[text('明天见'),dict(fire,id='retired')]),
        ('只发火花',[fire]),
        ('午间提醒',[text('记得吃午饭')]),
        ('周末计划',[text('周末好'),dict(fire,id='unsynced',name='微笑'),text('有空吗'),fire])
    ]
    return {'friends':[{'name':'日落以前'},{'name':'小熊同学'},{'name':'熊猫'},{'name':'同名','ambiguous':True}],
            'recent':[{'name':'日落以前'},{'name':'其他会话'}], 'jobs':[], 'loggedIn':True, 'busy':False,
            'catalog':{'items':[{'id':'retired','available':False}], 'complete':False},
            'presets':[dict(id='p'+str(i),title=t,items=items,version=1,usage=0) for i,(t,items) in enumerate(presets)]}


class CreateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw=sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        cls.browser=cls.pw.chromium.launch(channel='msedge',headless=True)
        cls.addClassCleanup(cls.browser.close)
        css='\n'.join((UI/name).read_text(encoding='utf8') for name in ('base.css','create.css','presets.css'))
        scripts='\n;\n'.join((UI/name).read_text(encoding='utf8') for name in ('common.js','create.js','presets.js'))
        cls.html=("<!doctype html><html lang=zh-CN><meta charset=utf-8><style>"+css+
                  "</style><body><div class='appbox A'><aside class=side></aside><main class=main id=page></main></div>"
                  "<script>const bridgeKey='mock';window.sent=[];window.chrome.webview={postMessage:o=>sent.push(o)};"
                  "window.navigate=n=>window.destination=n;"+scripts+"</script></body></html>")

    def setUp(self):
        self.page=self.browser.new_page(viewport={'width':1360,'height':860})
        self.addCleanup(self.page.close)
        self.page.route('**/*',lambda route:route.abort())
        self.page.set_content(self.html)
        self.page.evaluate("""d=>{window.data=d;window.seed={preset:'p0',names:['日落以前','小熊同学'],
            mode:'自动发送',hm:'20:30'};renderCreate(page,d,seed)}""",sample())
        self.page.set_default_timeout(1700)

    def action(self,name):
        return self.page.locator('[data-ct="'+name+'"]').first

    def test_preview_refresh_and_submit_only_once(self):
        p=self.page
        self.assertEqual(p.locator('.ct-total').inner_text(),'每天共 6 条')
        self.assertEqual(p.locator('.ct-message').count(),3)
        p.locator('#ct-preview-name').select_option('小熊同学')
        p.locator('#ct-time').fill('09:36')
        p.locator('#ct-query').fill('午间')
        p.locator('[data-id=p4]').click()
        p.evaluate('renderCreate(page,data,null)')
        self.assertEqual(p.locator('#ct-time').input_value(),'09:36')
        self.assertEqual(p.locator('#ct-preview-name').input_value(),'小熊同学')
        self.assertEqual(p.locator('#ct-query').input_value(),'午间')
        self.action('save').click()
        self.assertTrue(self.action('save').is_disabled())
        self.assertEqual(p.evaluate('sent'),[{'key':'mock','action':'saveJobs','payload':{
            'names':['日落以前','小熊同学'],'hm':'09:36','mode':'自动发送','preset':'p4','version':1}}])
        p.evaluate("createFailed('该时间已有任务')")
        self.assertTrue(self.action('save').is_enabled())
        self.assertIn('已有任务',p.locator('.ct-notice').inner_text())

    def test_native_sticker_thumbnail_increment_animation_and_restore(self):
        p=self.page
        self.assertTrue(p.locator('.ct-sticker-item .sm-image-state').is_visible())
        self.assertIn('续火花',p.locator('.ct-sticker-item').inner_text())
        p.evaluate("""src=>{
          data.catalog.revision=1;
          data.catalog.items.push({id:'dy-fire',name:'续火花',group:'示例',animated:true,image:src,available:true});
          renderCreate(page,data,null);
        }""",POSTER)
        img=p.locator('img.ct-sticker')
        self.assertEqual(img.get_attribute('src'),POSTER)
        p.locator('#ct-time').fill('09:36')
        self.action('choose').click()
        p.locator('#ct-people-query').fill('熊')
        p.evaluate("""src=>{
          data.catalog.items[1].image=src;data.catalog.revision++;
          renderCreate(page,data,null);
        }""",BLUE_POSTER)
        self.assertEqual(img.get_attribute('src'),BLUE_POSTER)
        self.assertTrue(p.locator('.ct-dialog').is_visible())
        self.assertEqual(p.locator('#ct-people-query').input_value(),'熊')
        self.assertEqual(p.locator('#ct-time').input_value(),'09:36')
        self.action('dismiss').click()
        img.hover()
        p.wait_for_function('sent.length===1')
        self.assertEqual(p.evaluate('sent[0]'),{'key':'mock','action':'stickerPreview','payload':{'id':'dy-fire'}})
        p.evaluate("src=>showStickerPreview({id:'dy-fire',src})",PREVIEW_GIF)
        self.assertEqual(img.get_attribute('src'),PREVIEW_GIF)
        p.mouse.move(0,0)
        self.assertEqual(img.get_attribute('src'),BLUE_POSTER)

    def test_picker_stages_selection_across_query_and_snapshot(self):
        p=self.page
        self.action('choose').click()
        self.assertTrue(p.locator('[data-person=同名]').is_disabled())
        p.locator('#ct-people-query').fill('熊')
        self.action('all').click()
        p.locator('#ct-people-query').fill('其他')
        p.locator('[data-person=其他会话]').check()
        p.evaluate('renderCreate(page,data,null)')
        self.assertEqual(p.locator('.ct-count').inner_text(),'已选 4 人')
        self.action('confirm').click()
        self.assertEqual(self.action('save').inner_text(),'创建 4 项任务')
        self.action('choose').click()
        self.action('clear').click()
        p.keyboard.press('Escape')
        self.assertEqual(self.action('save').inner_text(),'创建 4 项任务')
        self.assertFalse(p.evaluate('sent.length'))

    def test_disabled_and_unknown_stickers_stale_preset_and_conflict(self):
        p=self.page
        self.assertTrue(p.locator('[data-id=p2]').is_disabled())
        p.locator('[data-id=p5]').click()
        self.assertTrue(self.action('save').is_enabled())
        self.assertIn('尚未同步',p.locator('.ct-notice').inner_text())
        p.evaluate("data.presets[5].version++;renderCreate(page,data,null)")
        self.assertTrue(self.action('save').is_disabled())
        p.locator('[data-id=p5]').click()
        self.assertTrue(self.action('save').is_enabled())
        p.evaluate("data.jobs.push({name:'日落以前',hm:'20:30'});renderCreate(page,data,null)")
        self.assertTrue(self.action('save').is_disabled())
        p.locator('#ct-time').fill('20:31')
        self.assertTrue(self.action('save').is_enabled())
        p.evaluate("data.recent.push({name:'日落以前'});renderCreate(page,data,null)")
        self.assertTrue(self.action('save').is_disabled())

    def test_small_and_normal_windows_and_long_content(self):
        p=self.page
        p.evaluate("""()=>{data.presets[0].title='长标题'.repeat(50);data.presets[0].items[0].text='长消息'.repeat(100);
                       renderCreate(page,data,null)}""")
        for width,height in ((1360,860),(1090,650),(960,600)):
            p.set_viewport_size({'width':width,'height':height})
            self.assertTrue(p.evaluate("""()=>['body','.ct-layout','.ct-time','.ct-targets','.ct-cards','.ct-scene']
              .every(s=>{const e=document.querySelector(s);return e.scrollWidth<=e.clientWidth+1})"""),(width,height))
        p.evaluate("renderCreate(page,data,{names:['日落以前']})")
        self.assertEqual(p.locator('[data-mode][aria-pressed=true]').inner_text(),'仅提醒')
        self.assertEqual(p.locator('#ct-query').input_value(),'')
