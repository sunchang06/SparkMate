"""Synthetic-only fixtures for the local journal and its WebView controls."""
import csv
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

import logbook


def sample(db):
    base = datetime.now().replace(hour=12,minute=0,second=0,microsecond=0)
    for n in range(2):
        metadata = dict(batch='TEST-B',task='T'+str(n),name=('甲','乙')[n],preset='测试预设',
                        planned='12:00',trigger='自动发送')
        for i,(step,msg,status) in enumerate([
                ('任务开始','本地演示记录','记录'), ('第 1 条','表情核验','已发出'),
                ('第 2 条','提交输入','已提交'), ('发送核验','未确认第 2 条','待核实'),
                ('任务结束','演示执行结束','待核实')]):
            extra = dict(index=2,message='测试文案') if i in (2,3) else {}
            logbook.record(db,'任务执行',msg,step=step,status=status,**metadata,**extra,
                           at=base+timedelta(seconds=10*n+i))
    for i in range(13):
        logbook.record(db,'登录检测','已登录',status='正常',duration_ms=100+i,
                       at=base+timedelta(minutes=5+i))
    logbook.record(db,'系统运行','纯文字 <button> 不执行 & 100% _',details={'token':'FAKE','avatar':'blob'},
                   at=base-timedelta(seconds=1))


class JournalTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        logbook.init(self.db)
        sample(self.db)

    def test_import_is_idempotent_preserves_legacy_and_marks_missing_year(self):
        now=datetime.now().strftime('%m-%d %H:%M:%S')
        with self.db:
            self.db.execute('insert into logs values(?,?)',(now,'旧版 · 待核实'))
            self.db.execute('insert into logs values(?,?)',('???','时间缺失'))
        logbook.init(self.db)
        logbook.init(self.db)
        result=logbook.query(self.db,{'range':'all','group':False,'merge':False,'size':50})
        self.assertEqual(result['total'],26)
        self.assertEqual(self.db.execute('select count(*) from logs').fetchone()[0],26)
        row=logbook.query(self.db,{'q':'旧版 ·'})['rows'][0]
        self.assertEqual(row['status'],'待核实')
        detail=logbook.query(self.db,{'detail':row['id']})['detail']
        self.assertEqual(detail['details']['旧版时间'],now)
        self.assertIn('年份说明',detail['details'])
        self.assertEqual(logbook.query(self.db,{'q':'时间缺失'})['total'],0)

    def test_batch_nested_events_and_detail_keep_actual_results(self):
        r=logbook.query(self.db)
        self.assertEqual((r['total'],r['groups']), (24,3))
        repeat,batch,single=r['rows']
        self.assertEqual((repeat['mode'],repeat['count'],repeat['interval'],repeat['avg']),('repeat',13,60,106))
        self.assertEqual(len(repeat['events']),6)
        repeated=logbook.query(self.db,{'limits':{repeat['key']:13}})['rows'][0]
        self.assertEqual(len(repeated['events']),13)
        self.assertEqual((batch['mode'],batch['count'],batch['status']),('batch',10,'待核实'))
        self.assertEqual(batch['description'],'2 条已发出，2 条待核实')
        self.assertEqual([b['name'] for b in batch['branches']],['甲','乙'])
        self.assertEqual(single['mode'],'single')
        detail=logbook.query(self.db,{'detail':batch['branches'][0]['events'][3]['id']})['detail']
        self.assertEqual(len(detail['trace']),5)
        self.assertTrue(all(x['name']=='甲' for x in detail['trace']))
        self.assertEqual(detail['messages'][-1]['status'],'待核实')
        self.assertNotIn('FAKE',json.dumps(logbook.query(self.db,{'detail':single['id']})))

    def test_exact_search_time_sort_and_page_boundaries(self):
        for term,expected in [('T0',5),('乙',5),('测试预设',10),('100% _',1),("x' OR 1=1",0)]:
            self.assertEqual(logbook.query(self.db,{'q':term})['total'],expected)
        date=datetime.now().date()
        p={'start':f'{date}T12:00:01','end':f'{date}T12:00:03','kind':'任务执行',
           'asc':True,'group':False,'merge':False}
        result=logbook.query(self.db,p)
        self.assertEqual([r['step'] for r in result['rows']],['第 1 条','第 2 条','发送核验'])
        self.assertEqual(logbook.query(self.db,{**p,'status':'已提交'})['total'],1)
        with self.assertRaises(ValueError):
            logbook.query(self.db,{'start':f'{date}T12:40','end':f'{date}T12:20'})
        page=logbook.query(self.db,{'merge':False,'group':False,'size':10,'page':90})
        self.assertEqual((page['pages'],page['params']['page'],len(page['rows'])),(3,3,4))

    def test_local_transaction_boundaries_and_rollback(self):
        self.assertFalse(self.db.in_transaction)
        self.db.execute('BEGIN')
        logbook.record(self.db,'系统运行','尚未提交')
        self.db.rollback()
        self.assertEqual(logbook.query(self.db)['total'],24)
        with self.assertRaises(ValueError):
            logbook.record(self.db,'系统运行','不应保留',duration_ms=float('nan'))
        self.assertEqual(self.db.execute('select count(*) from logs').fetchone()[0],24)

    def test_export_includes_all_matching_original_rows_and_safe_spreadsheet_text(self):
        logbook.record(self.db,'登录检测','=1+2',name='@xxx')
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'test.csv'
            n=logbook.export(self.db,{'kind':'登录检测','size':10,'page':2},path)
            self.assertEqual(n,14)
            with path.open(encoding='utf-8-sig',newline='') as f:
                rows=list(csv.DictReader(f))
            self.assertEqual(len(rows),14)
            self.assertIn(("'=1+2","'@xxx"),[(r['日志内容'],r['发送对象']) for r in rows])


class LogPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        cls.pw=sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        cls.browser=cls.pw.chromium.launch(channel='msedge',headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        logbook.init(self.db)
        sample(self.db)
        self.page=page=self.browser.new_page(viewport={'width':1320,'height':850})
        self.addCleanup(page.close)
        self.errors=[]
        page.on('pageerror',lambda error:self.errors.append(str(error)))
        page.route('**/*',lambda route:route.abort())
        page.set_default_timeout(3500)
        ui=Path(__file__).parent/'ui'
        page.set_content("""<style>*{box-sizing:border-box}body{margin:0;font:14px 'Microsoft YaHei UI'}
          #page{display:flex;height:100vh;flex-direction:column;padding:0 29px 26px;margin-left:202px}
          .spread,.mainhead,.inline,.btn,.center{display:flex;align-items:center}
          .spread,.mainhead{justify-content:space-between}.inline{gap:12px}.grow{flex:1}
          .panel{border:1px solid #ddd;border-radius:16px}.btn{height:39px}h1,h2{margin:0}
          :root{--border:#e8eaee;--line:#eef0f3;--fg:#242833;--red:#ee5026;--orange:#fa572b;
          --btnborder:#e1e4e9;--sub:#687287;--font:'Microsoft YaHei UI';--soft:#f7f8fa}
          </style><div id="page"></div><script>
          const I=(k,s)=>'<svg width="'+s+'" height="'+s+'"></svg>';
          const esc=v=>String(v).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
          const avatar=n=>'<div class="avatar">'+esc(n)+'</div>';
          window.outbox=[];
          const send=(a,p)=>outbox.push([a,p||{}]);
          Object.defineProperty(navigator,'clipboard',{value:{writeText:async t=>{window.copied=t;}}});
          </script>""")
        page.add_style_tag(path=ui/'logs.css')
        page.add_script_tag(path=ui/'logs.js')
        page.evaluate("renderLogs(document.querySelector('#page'),null)")
        self.respond()

    def respond(self):
        action,payload=self.page.evaluate('outbox.shift()')
        self.assertEqual(action,'logs')
        result=logbook.query(self.db,payload)
        self.page.evaluate("d=>renderLogs(document.querySelector('#page'),d)",result)
        return result

    def test_expand_filter_detail_chat_and_export(self):
        p=self.page
        self.assertEqual(p.locator('.litem').count(),3)
        self.assertEqual(p.locator('.ldesc button').count(),0)
        p.locator('.litem').first.click()
        self.assertEqual(p.locator('.rdeck').count(),1)
        p.locator('[data-log=more]').click()
        self.respond()
        self.assertEqual(p.locator('.repeated [data-log=detail]').count(),13)
        p.locator('.litem').first.click()
        p.locator('.litem').nth(1).click()
        self.assertEqual(p.locator('.branch').count(),2)
        p.locator('.branchheader').nth(1).click()
        p.locator('.branchbody .ev').nth(3).click()
        self.respond()
        self.assertIn('未确认第 2 条',p.locator('.errbox').inner_text())
        self.assertEqual(p.locator('.dtrace').count(),5)
        p.locator('[data-log=copy]').click()
        self.assertIn('未确认第 2 条',p.evaluate('window.copied'))
        self.assertIn('LOG-',p.evaluate('window.copied'))
        p.locator('[data-log=chat]').click()
        self.assertEqual(p.evaluate('outbox.shift()'),['chat',{'name':'乙'}])
        p.locator('[name=q]').fill('乙')
        p.locator('[name=kind]').select_option(label='任务执行')
        p.locator('button[type=submit]').click()
        self.assertEqual(self.respond()['total'],5)
        for k in ['group','merge','sort']:
            p.locator('[data-log='+k+']').first.click()
            self.respond()
        self.assertEqual(p.locator('.flatlist .ev').count(),5)
        self.assertEqual(p.locator('.flatlist mark').count(),5)
        p.locator('[data-log=export]').click()
        action,params=p.evaluate('outbox.shift()')
        self.assertEqual((action,params['kind'],params['q']),('logsExport','任务执行','乙'))
        p.locator('.flatlist .ev').first.click()
        self.respond()
        p.keyboard.press('Escape')
        self.assertFalse(p.locator('.detailtray').count())
        self.assertFalse(self.errors)

    def test_time_filters_paging_and_responsive_layout(self):
        p=self.page
        for w,h in [(1440,900),(1220,740),(1080,650)]:
            p.set_viewport_size({'width':w,'height':h})
            self.assertTrue(p.evaluate("""() => [...document.querySelectorAll('.lfilters,.ltitle,.lfoot,.lcols,.litem')]
                .every(e=>e.scrollWidth<=e.clientWidth+2)"""))
        p.locator('[data-log=date]').click()
        p.locator('[data-range=yesterday]').click()
        p.locator('button[type=submit]').click()
        self.assertEqual(self.respond()['total'],0)
        p.locator('[data-log=allTime]').click()
        self.assertEqual(self.respond()['total'],24)
        p.locator('[data-log=date]').click()
        today=datetime.now().date()
        p.locator('[name=start]').fill(f'{today}T12:00:00')
        p.locator('[name=end]').fill(f'{today}T12:00:04')
        p.locator('[data-log=setDate]').click()
        p.locator('button[type=submit]').click()
        self.assertEqual(self.respond()['total'],5)
        p.locator('[data-log=reset]').click()
        self.respond()
        p.locator('[data-log=merge]').click()
        self.respond()
        p.locator('select[name=size]').select_option('10')
        self.assertEqual(self.respond()['pages'],2)
        p.locator('[data-log=next]').click()
        self.assertEqual(self.respond()['params']['page'],2)
        self.assertFalse(self.errors)


if __name__=='__main__':
    unittest.main()
