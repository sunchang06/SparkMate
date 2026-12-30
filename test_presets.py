"""Preset migrations, snapshot isolation and a local-only editor exercise."""
from datetime import date
import os
from pathlib import Path
import sqlite3
import unittest

import presets


def text(value):
    return {'type': 'text', 'text': value}


STICKER = {'type': 'sticker', 'id': 'dy-example', 'name': '示例表情', 'group': '我的表情'}
# Two equal-length 6x6 solid-color PNGs and the same two frames as a GIF.
POSTER = ('data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAYAAAAGCAIAAABvrngfAAAAFElEQVR4nGP83+DA'
          'gAqY0PhUFgIAx20By3fORnoAAAAASUVORK5CYII=')
BLUE_POSTER = ('data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAYAAAAGCAIAAABvrngfAAAAFElEQVR4nGM0mvCL'
               'ARUwofGpLAQAxJYByBk/KFcAAAAASUVORK5CYII=')
PREVIEW_GIF = ('data:image/gif;base64,R0lGODlhBgAGAIEAAP+AQAAAAAAAAAAAACH/C05FVFNDQVBFMi4wAwEAAAAh+QQADAAA'
               'ACwAAAAABgAGAAAIDAABCBxIsKDBgwgDAgAh+QQBDAABACwAAAAABgAGAIEykPoAAAAAAAAAAAAIDAABCBxIsKDBgwgDAgA7')


class PresetStore(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript("""
          CREATE TABLE jobs(id TEXT PRIMARY KEY,app TEXT,name TEXT,hm TEXT,msg TEXT,mode TEXT);
          CREATE TABLE states(id TEXT,day TEXT,s TEXT);
          CREATE TABLE prefs(app TEXT PRIMARY KEY,first TEXT,alt TEXT,policy TEXT);
          CREATE TABLE texts(body TEXT PRIMARY KEY);
          INSERT INTO jobs VALUES('old','抖音','旧任务','11:00','[续火花]','自动发送');
          INSERT INTO prefs VALUES('抖音','主消息','备选一|备选二','每日轮换');
          INSERT INTO texts VALUES('备选一'),('收藏的文字'),('[续火花]');
        """)
        presets.init(self.db)

    def add(self):
        key = presets.save(self.db, {'title': '测试组合', 'items': [text('早安'),STICKER,text('午安')]})
        return next(p for p in presets.list_all(self.db) if p['id'] == key)

    def link(self, p, key, app='抖音'):
        self.db.execute("INSERT INTO jobs VALUES(?,?,?,'08:30',?,'自动发送')",
                        (key,app,key,presets.encode(p)))

    def message(self, key):
        return self.db.execute('SELECT msg FROM jobs WHERE id=?', (key,)).fetchone()[0]

    def test_import_is_one_time_and_non_destructive(self):
        before = presets.list_all(self.db)
        self.assertEqual(len(before), 5)
        self.assertEqual({p['items'][0].get('text') for p in before},
                         {None, '主消息', '备选一', '备选二', '收藏的文字'})
        self.assertEqual([p['items'][0]['id'] for p in before if p['items'][0]['type']=='sticker'],
                         ['builtin:fire'])
        presets.init(self.db)
        self.assertEqual(before, presets.list_all(self.db))
        for p in before:
            presets.delete(self.db, p['id'])
        presets.init(self.db)
        self.assertEqual(presets.list_all(self.db), [])
        self.assertEqual(self.message('old'), '[续火花]')
        self.assertEqual(self.db.execute('SELECT * FROM prefs').fetchone(),
                         ('抖音','主消息','备选一|备选二','每日轮换'))
        self.assertEqual(self.db.execute('SELECT count(*) FROM texts').fetchone()[0],3)

    def test_minimal_db_and_outer_transaction(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        presets.init(db)
        self.assertEqual(len(presets.list_all(db)), 1)
        self.assertFalse(db.in_transaction)
        db.execute('BEGIN')
        presets.save(db, {'title':'临时','items':[text('单条')]})
        db.rollback()
        self.assertEqual(len(presets.list_all(db)), 1)

    def test_snapshot_has_no_preview_or_account_fields(self):
        p = self.add()
        p['items'][1].update(image='data:image/png;base64,AA==', available=False)
        value = presets.encode(p)
        self.assertNotIn('image', value)
        self.assertNotIn('usage', value)
        self.assertEqual(presets.decode(value)['items'], [text('早安'),STICKER,text('午安')])
        self.assertIsNone(presets.decode('旧消息'))
        self.assertIsNone(presets.decode('[续火花]'))
        for broken in ('', '{}', '{', 'null', '[]'):
            with self.assertRaises(ValueError):
                presets.decode(presets.PREFIX + broken)

    def test_save_keeps_snapshot_unless_sync_and_delete_preserves_jobs(self):
        p = self.add()
        self.link(p, 'a')
        self.link(p, 'b')
        self.link(p, 'foreign', '其他')
        before = self.message('a')
        presets.save(self.db, {**p, 'title':'新名称', 'items':[text('修改一次')]})
        latest = presets.list_all(self.db)[0]
        self.assertEqual((latest['usage'],latest['version']), (2,2))
        self.assertEqual(self.message('a'), before)
        with self.assertRaises(ValueError):
            presets.save(self.db, p)
        presets.save(self.db, {**latest, 'items':[text('更新所有任务')], 'sync':True})
        value = self.message('a')
        self.assertEqual(value, self.message('b'))
        self.assertEqual(presets.decode(value)['items'], [text('更新所有任务')])
        self.assertEqual(self.message('foreign'), before)
        self.assertEqual(self.message('old'), '[续火花]')
        presets.delete(self.db,p['id'])
        self.assertEqual(self.message('a'), value)
        self.assertFalse(any(v['id'] == p['id'] for v in presets.list_all(self.db)))
        with self.assertRaises(ValueError):
            presets.save(self.db, latest)

    def test_busy_link_rolls_back_all_modifications(self):
        p = self.add()
        for uid in ('a','b'):
            self.link(p, uid)
        self.db.execute("INSERT INTO states VALUES('b',?,'排队中')", (date.today().isoformat(),))
        with self.assertRaises(ValueError):
            presets.save(self.db, {**p, 'items':[text('不应落库')], 'sync':True})
        self.assertEqual(presets.list_all(self.db)[0]['version'],1)
        self.assertEqual(self.message('a'),presets.encode(p))
        self.assertEqual(self.message('b'),presets.encode(p))
        self.assertEqual(self.db.execute('SELECT count(*) FROM states').fetchone()[0],1)

    def test_invalid_input_is_rejected_without_partial_write(self):
        before = presets.list_all(self.db)
        for items in ([], ['x'], [None], [text(' \t')], [text('换\n行')], [text('[续火花]')],
                      [{**STICKER,'group':''}], [{**STICKER,'id':'builtin:fire'}],
                      [{'type':'unsupported'}], [text('x' * (1024*1024))]):
            with self.assertRaises(ValueError):
                presets.save(self.db, {'title':'用例','items':items})
        with self.assertRaises(ValueError):
            presets.save(self.db, {'title':'用例','items':[text('测试')],'sync':'false'})
        self.assertEqual(before,presets.list_all(self.db))


class PresetPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        runtime = sync_playwright().start()
        cls.addClassCleanup(runtime.stop)
        cls.browser = runtime.chromium.launch(channel='msedge', headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        page = self.page = self.browser.new_page(viewport={'width':1080,'height':740})
        self.addCleanup(page.close)
        page.set_default_timeout(3000)
        page.route('**/*', lambda route: route.abort())
        page.set_content("""<style>body{background:#f6f7f9;margin:0}
            #page{display:flex;flex-direction:column;height:100vh;box-sizing:border-box;padding:0 25px 22px}
            </style><main id="page"></main>""")
        ui = Path(__file__).resolve().parent / 'ui'
        page.add_style_tag(content=(ui/'presets.css').read_text('utf-8'))
        page.add_script_tag(content="""window.sent=[];window.send=(action,payload)=>sent.push({action,payload});
            window.toast=()=>{};window.I=()=>'<svg width="16" height="16"></svg>';
            window.esc=v=>{let el=document.createElement('span');el.textContent=v;return el.innerHTML};
            window.paint=()=>renderPresets(document.querySelector('#page'),window.sample)""")
        page.add_script_tag(content=(ui/'presets.js').read_text('utf-8'))
        page.evaluate("""data=>{window.sample=data;paint()}""", {
            'loggedIn':True, 'catalog':{'items':[{**STICKER,'available':True},
                {**STICKER,'id':'expired','name':'已过期','available':False}], 'complete':True},
            'presets':[{'id':'one','title':'组合','usage':1,'version':2,'items':[text('示例'),STICKER]},
                       {'id':'two','title':'待修改','usage':0,'version':1,'items':[{**STICKER,'id':'expired'}]}]})

    def press(self, key):
        self.page.locator('[data-pr="'+key+'"]').first.click()

    def test_cards_list_editor_sync_and_failure(self):
        page = self.page
        self.assertEqual(page.locator('.pr-card').count(),2)
        self.press('list')
        self.press('edit')
        page.locator('[data-field=title]').fill('修改后的名称')
        self.press('down')
        self.assertEqual(page.locator('.pr-editrow').first.locator('.pr-stickerfield').count(),1)
        page.evaluate("sample.catalogBusy=true;paint()")
        self.assertEqual(page.locator('[data-field=title]').input_value(),'修改后的名称')
        page.locator('[data-field=sync]').check()
        self.press('save')
        self.assertEqual(page.evaluate('sent.length'),0)
        self.press('confirm')
        payload = page.evaluate('sent.at(-1).payload')
        self.assertEqual(payload['items'],[STICKER,text('示例')])
        self.assertTrue(payload['sync'])
        self.assertEqual(payload['version'],2)
        page.evaluate("presetFailed('写入失败')")
        self.assertIn('写入失败',page.locator('[role=alert]').inner_text())
        self.press('saveAs')
        self.assertFalse(page.evaluate('sent.at(-1).payload.sync'))
        page.evaluate("presetSaved('one')")
        self.assertEqual(page.locator('.pr-row').count(),2)

    def test_sticker_picker_uses_only_real_dynamic_options(self):
        page = self.page
        self.press('create')
        page.locator('[data-field=title]').fill('动态表情')
        self.press('addSticker')
        self.assertEqual(page.evaluate('sent.at(-1).action'),'syncStickers')
        self.assertTrue(page.locator('.pr-choice[data-id=expired]').is_disabled())
        page.locator('.pr-choice[data-id="dy-example"]').click()
        self.press('applySticker')
        self.press('save')
        self.assertEqual(page.evaluate('sent.at(-1).payload.items'), [STICKER])
        self.assertFalse(page.evaluate("presetUnavailable({items:[{type:'sticker',id:'builtin:fire'}]},sample.catalog)"))
        self.assertFalse(page.evaluate("presetUnavailable({items:[{type:'sticker',id:'missing'}]},{items:[],complete:false})"))
        self.assertTrue(page.evaluate("presetUnavailable({items:[{type:'sticker',id:'missing'}]},sample.catalog)"))

    def test_search_and_escaped_content(self):
        page = self.page
        page.evaluate("""sample.presets[0].title='<img src=x onerror=alert(1)>';paint()""")
        self.assertEqual(page.locator('img').count(),0)
        page.locator('[data-field=query]').fill('待修改')
        self.assertEqual(page.locator('.pr-card').count(),1)
        self.press('replace')
        self.assertTrue(page.locator('[data-pr=applySticker]').is_disabled())
        self.assertEqual(page.locator('.pr-picker').count(),1)

    def posters(self):
        self.page.evaluate("""([orange,blue])=>{
          sample.catalog.fresh=true; sample.catalog.revision=1;
          Object.assign(sample.catalog.items[0],{image:orange,animated:true});
          sample.catalog.items.push({id:'real-fire',name:'续火花',group:'我的表情',image:blue,
                                     animated:true,available:true});
          sample.presets[0].items.push({type:'sticker',id:'builtin:fire',name:'续火花',group:''});
          paint();
        }""", [POSTER,BLUE_POSTER])

    def test_real_native_poster_in_editor_and_no_duplicate_picker_option(self):
        self.posters()
        p = self.page
        self.assertEqual(p.locator('.pr-card img').count(),0)
        self.press('edit')
        self.assertEqual(p.locator('.pr-stickerfield img').last.get_attribute('src'), BLUE_POSTER)
        self.assertEqual(p.locator('.pr-preview img').last.get_attribute('src'), BLUE_POSTER)
        self.assertIn('续火花',p.locator('.pr-preview').inner_text())
        p.locator('[data-pr=choose]').last.click()
        self.assertEqual(p.locator('.pr-choice',has_text='续火花').count(),1)
        self.assertEqual(p.locator('.pr-choice[aria-pressed=true]').get_attribute('data-id'),'real-fire')
        self.assertEqual(p.evaluate('sent.length'),0)
        self.press('refresh')
        self.assertEqual(p.evaluate('sent.at(-1).action'),'syncStickers')
        self.press('applySticker')
        self.press('save')
        self.assertEqual(p.evaluate('sent.at(-1).payload.items.at(-1).id'),'builtin:fire')

    def test_pointer_dwell_async_order_hover_cache_and_restoration(self):
        self.posters()
        p = self.page
        self.press('edit')
        self.press('addSticker')
        first = p.locator('.pr-choice[data-id=dy-example]')
        second = p.locator('.pr-choice[data-id=real-fire]')
        first.hover()
        p.mouse.move(0,0)
        p.wait_for_timeout(210)
        self.assertEqual(p.evaluate('sent.length'),0)
        first.hover()
        p.wait_for_function('sent.length===1')
        self.assertEqual(p.evaluate('sent[0]'),{'action':'stickerPreview','payload':{'id':'dy-example'}})
        second.hover()
        p.wait_for_function('sent.length===2')
        p.evaluate("src=>showStickerPreview({id:'dy-example',src})",PREVIEW_GIF)
        self.assertEqual(first.locator('img').get_attribute('src'),POSTER)
        self.assertEqual(second.locator('img').get_attribute('src'),BLUE_POSTER)
        p.evaluate("src=>showStickerPreview({id:'real-fire',src})",PREVIEW_GIF)
        self.assertEqual(second.locator('img').get_attribute('src'),PREVIEW_GIF)
        p.wait_for_function("document.querySelector('[data-id=real-fire] img').naturalWidth===6")
        p.mouse.move(0,0)
        self.assertEqual(second.locator('img').get_attribute('src'),BLUE_POSTER)
        first.hover()
        p.wait_for_function("document.querySelector('[data-id=dy-example] img').src.startsWith('data:image/gif')")
        self.assertEqual(p.evaluate('sent.length'),2)

    def test_incremental_thumbnails_preserve_draft_scroll_and_focus(self):
        self.posters()
        p = self.page
        p.evaluate("""()=>{
          for(let n=0;n<42;n++) sample.catalog.items.push({id:'s'+n,name:'示例'+n,group:'我的表情',available:true});
          sample.catalogBusy=true;paint();
        }""")
        self.press('edit')
        p.locator('[data-field=title]').fill('保留这份草稿')
        self.press('addSticker')
        self.assertTrue(p.locator('[data-id=s0] .sm-image-state').is_visible())
        p.evaluate("""()=>{
          window.oldField=document.querySelector('[data-field=stickerSearch]');
          oldField.focus(); document.querySelector('.pr-stickers').scrollTop=140;
        }""")
        p.evaluate("""([orange,blue])=>{
          sample.catalog.revision++;
          sample.catalog.items[0].image=blue;
          sample.catalog.items.find(i=>i.id==='s0').image=orange;paint();
        }""",[POSTER,BLUE_POSTER])
        self.assertEqual(p.locator('[data-id=s0] img').get_attribute('src'),POSTER)
        self.assertEqual(p.locator('[data-id=dy-example] img').get_attribute('src'),BLUE_POSTER)
        self.assertEqual(p.locator('[data-field=title]').input_value(),'保留这份草稿')
        self.assertTrue(p.evaluate("oldField===document.activeElement"))
        self.assertEqual(p.locator('.pr-stickers').evaluate('el=>el.scrollTop'),140)

    def test_preview_empty_and_external_sources_keep_the_poster(self):
        self.posters()
        p = self.page
        self.press('edit')
        one = p.locator('.pr-stickerfield img').first
        two = p.locator('.pr-stickerfield img').last
        one.hover()
        p.wait_for_function('sent.length===1')
        p.evaluate("showStickerPreview({id:'dy-example',src:''})")
        self.assertEqual(one.get_attribute('src'), POSTER)
        two.hover()
        p.wait_for_function('sent.length===2')
        p.evaluate("showStickerPreview({id:'real-fire',src:'https://invalid.example/remote.gif'})")
        self.assertEqual(two.get_attribute('src'), BLUE_POSTER)


if __name__ == '__main__':
    unittest.main()
