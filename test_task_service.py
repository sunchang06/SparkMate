"""Service contract checks: in-memory SQLite and simulated sends only."""
from datetime import date, datetime, timedelta
import unittest
from unittest.mock import Mock, call, patch

import main
import presets
import task_service as service
from adapters import MissingSticker
from embedded import BeforeSendError


FIRE = {'type': 'sticker', 'name': '续火花', 'id': 'builtin:fire', 'group': ''}
STICKER = {'type': 'sticker', 'name': '测试表情', 'id': 'dy-test', 'group': '示例分组'}
LEGACY = ('old', '抖音', '示例甲', '08:00', '[续火花]', '自动发送')
NOW = datetime(2026, 2, 3, 8, 0)


def text(value):
    return {'type': 'text', 'text': value}


class Tasks(unittest.TestCase):
    def setUp(self):
        self.db = service.initialize(':memory:')
        self.addCleanup(self.db.close)
        self.people = ['示例甲','示例乙','示例丙']
        self.recent = ['示例甲','最近会话']
        self.fire = next(p for p in presets.list_all(self.db) if p['items'][0].get('id') == FIRE['id'])
        self.key = presets.save(self.db, {'title':'文字组合','items':[text('第一条'),text('第二条')]})

    def submit(self, payload, catalog=None):
        return service.save_jobs(self.db, payload, self.people, self.recent, catalog or {})

    def create(self, **values):
        return self.submit({'names':self.people[:2], 'hm':'08:00', 'mode':'自动发送',
                            'preset':self.key, 'version':1, **values})

    def rows(self):
        return self.db.execute('SELECT * FROM jobs ORDER BY id').fetchall()

    def insert(self, *jobs):
        with self.db:
            self.db.executemany('INSERT INTO jobs VALUES(?,?,?,?,?,?)', jobs)

    def test_legacy_rotation_preserved_and_snapshot_does_not_inherit_fallback(self):
        pref = ('[续火花]', '备选一|备选二', '每日轮换')
        result = [service.content(LEGACY, pref, NOW.date()+timedelta(days=n)) for n in range(3)]
        self.assertCountEqual([p['items'][0] for p,_ in result], [FIRE,text('备选一'),text('备选二')])
        self.assertTrue(all(not backup for _,backup in result))
        fallback = (*pref[:2], '表情不可用时备选')
        legacy,backup = service.content(LEGACY,fallback,NOW.date())
        self.assertEqual((legacy['items'],backup), ([FIRE],'备选一'))
        current = (*LEGACY[:4],presets.encode(self.fire),LEGACY[5])
        p,backup = service.content(current,fallback,NOW.date())
        self.assertEqual((p['items'],backup), ([FIRE],''))
        self.assertEqual(service.content(current,pref,NOW.date())[0], p)

    def test_schedule_legacy_corruption_foreign_app_and_day_boundaries(self):
        self.insert(LEGACY,('foreign','旧平台','示例甲','08:00','历史','自动发送'),
                    ('paused','抖音','示例乙','09:10','历史','暂停'),
                    ('bad','抖音','示例丙','07:50',presets.PREFIX+'{','自动发送'))
        before = self.rows()
        jobs = {row['id']:row for row in service.schedule(self.db,NOW)}
        self.assertEqual(set(jobs), {'old','paused','bad'})
        self.assertEqual((jobs['bad']['status'],jobs['bad']['items']), ('预设异常',[]))
        self.assertEqual(jobs['old']['items'],[FIRE])
        self.assertEqual(jobs['old']['status'],'等待')
        self.assertEqual(jobs['paused']['category'],'已暂停')
        self.assertEqual(self.rows(), before)
        self.assertEqual(next(j for j in service.schedule(self.db,NOW+timedelta(minutes=1))
                              if j['id']=='old')['status'],'已错过')
        with self.assertRaises(ValueError):
            service.content(service.lookup(self.db,['bad'])[0],service.options(self.db),NOW.date())

    def test_new_tasks_require_real_preset_valid_people_and_time(self):
        for values in ({'preset':None,'msg':'随手写的文字'}, {'preset':'不存在'}, {'version':99},
                       {'mode':'未知'}, {'hm':'24:00'}, {'hm':'08:60'}, {'hm':'8:00'}, {'hm':'0８:0５'},
                       {'names':[]}, {'names':['示例乙','不存在']}, {'names':['  ']}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                self.create(**values)
            self.assertEqual(self.rows(), [])
        self.recent.extend(['示例乙','示例乙'])
        with self.assertRaises(ValueError):
            self.create(names=['示例甲','示例乙'])
        self.assertEqual(self.rows(), [])

    def test_deduplicate_selection_and_rollback_whole_second_submit(self):
        result = self.create(names=['示例甲','最近会话','示例甲'])
        self.assertEqual(len(result),2)
        jobs = service.lookup(self.db,result)
        self.assertEqual([j[2] for j in jobs],['示例甲','最近会话'])
        self.assertEqual(presets.decode(jobs[0][4])['items'],[text('第一条'),text('第二条')])
        before = self.rows()
        with self.assertRaises(ValueError):
            self.create(names=['示例丙','示例甲'])
        self.assertEqual(self.rows(), before)

    def test_due_once_per_day_and_edit_does_not_reset_history(self):
        ids = self.create()
        self.create(names=['示例丙'], mode='暂停')
        self.assertCountEqual([j[0] for j in main.due(self.db,NOW)],ids)
        self.assertEqual(list(main.due(self.db,NOW)),[])
        self.submit({'ids':ids,'hm':'08:10','preset':self.fire['id']})
        later = NOW + timedelta(minutes=10)
        self.assertEqual(list(main.due(self.db,later)),[])
        self.assertCountEqual([j[0] for j in main.due(self.db,later+timedelta(days=1))],ids)
        self.assertEqual([day['count'] for day in service.trend(self.db,NOW.date()+timedelta(days=1))],
                         [0,0,0,0,0,2,2])

    def test_batch_keeps_untouched_legacy_data_and_rejects_busy_or_stale_ids(self):
        self.insert(LEGACY)
        new = self.create(names=['示例乙'])[0]
        ids = ['old',new]
        self.assertEqual(self.submit({'ids':ids,'mode':'提醒'}),ids)
        self.assertEqual(service.lookup(self.db,['old'])[0][4], '[续火花]')
        before = self.rows()
        for keys in (['old','old'],['old','removed']):
            with self.assertRaises(ValueError):
                self.submit({'ids':keys,'mode':'暂停'})
        for status in ('排队中','执行中'):
            with self.db:
                self.db.execute('INSERT OR REPLACE INTO states VALUES(?,?,?)',
                                (new,date.today().isoformat(),status))
            with self.assertRaises(ValueError):
                self.submit({'ids':ids,'mode':'暂停'})
        self.assertEqual(self.rows(), before)

    def test_batch_time_collision_and_explicit_preset_replacement(self):
        self.insert(LEGACY)
        ids = self.create(hm='13:20')
        before = self.rows()
        with self.assertRaises(ValueError):
            self.submit({'ids':ids[::-1],'hm':'08:00'})
        self.assertEqual(self.rows(),before)
        changed = self.submit({'ids':ids,'preset':self.fire['id'],'mode':'暂停'})
        self.assertCountEqual(changed,ids)
        for job in service.lookup(self.db,ids):
            self.assertEqual(job[3], '13:20')
            self.assertEqual(job[5], '暂停')
            self.assertEqual(presets.decode(job[4])['items'],[FIRE])
        self.assertEqual(service.lookup(self.db,['old'])[0],LEGACY)

    def test_explicitly_unavailable_stickers_and_ambiguous_builtin(self):
        key = presets.save(self.db, {'title':'动态','items':[STICKER]})
        disabled = {**STICKER,'available':False}
        with self.assertRaises(ValueError):
            service.preset_for(self.db,key,{'items':[disabled]})
        # Dynamic names are not enough to redirect a saved task to another id.
        other = {**STICKER,'id':'dy-different','available':True}
        with self.assertRaises(ValueError):
            service.preset_for(self.db,key,{'items':[disabled,other]})
        with self.assertRaises(ValueError):
            service.preset_for(self.db,key,{'items':[other], 'complete':True})
        self.assertEqual(service.preset_for(self.db,key,{'items':[], 'complete':False})['id'],key)
        fire = {**FIRE,'id':'dy-different','available':False}
        with self.assertRaises(ValueError):
            service.preset_for(self.db,self.fire['id'],{'items':[fire]})
        self.assertEqual(service.preset_for(self.db,self.fire['id'],{
            'items':[fire,{**fire,'id':'dy-second','available':True}]})['id'],self.fire['id'])
        self.assertEqual(service.preset_for(self.db,self.fire['id'],{'items':[]})['id'],self.fire['id'])
        self.people.append('续火花')
        with self.assertRaises(ValueError):
            self.create(names=['续火花'],preset=self.fire['id'])
        self.assertEqual(self.rows(),[])


class Delivery(unittest.TestCase):
    def run_group(self, items, errors=(), *, backup='', test=False, sticker_error=None):
        self.dy = Mock()
        self.record = Mock()
        self.steps = []
        outcomes = iter(errors)
        def run(name,message,dry):
            self.steps.append((name,message,dry))
            error = next(outcomes,None)
            if error:
                raise error
        def dynamic(dy,name,item,test):
            self.assertIs(dy,self.dy)
            self.steps.append((name,item['id'],test))
            if sticker_error:
                raise sticker_error
        self.dy.run.side_effect = run
        with patch.object(service,'send_sticker',side_effect=dynamic):
            return service.deliver(self.dy,LEGACY,{'items':items},backup,test,self.record)

    def test_order_native_sticker_dynamic_sticker_text_and_dry_run(self):
        for dry in (False,True):
            result,detail,messages = self.run_group([text('先'),FIRE,STICKER,text('后')],test=dry)
            self.assertEqual(self.steps,[(LEGACY[2],m,dry) for m in ('先','[续火花]',STICKER['id'],'后')])
            self.assertEqual(result,'定位通过' if dry else '已发出')
            self.assertEqual([m['status'] for m in messages],[result]*4)
            self.assertTrue(all(m['time'] for m in messages))
            self.assertEqual([c.kwargs['index'] for c in self.record.call_args_list],[1,2,3,4])
            self.assertNotIn('已送达',detail)

    def test_empty_preset_cannot_be_reported_as_sent(self):
        with self.assertRaises(ValueError):
            self.run_group([])
        self.assertEqual(self.steps,[])

    def test_stop_on_ambiguous_receipt_no_retry_or_fallback(self):
        result,detail,messages = self.run_group([text('第一条'),FIRE,STICKER,text('最后')],
                                              [None,RuntimeError('无回执\n仅供内部')],backup='备选')
        self.assertEqual(result,'待核实')
        self.assertEqual(detail,'无回执')
        self.assertEqual([m['status'] for m in messages],['已发出','待核实','已跳过','已跳过'])
        self.assertEqual([m[1] for m in self.steps],['第一条','[续火花]'])
        self.assertEqual(self.record.call_args_list[1].kwargs['code'],'RECEIPT_UNCONFIRMED')
        self.assertEqual([c.kwargs['status'] for c in self.record.call_args_list[-2:]],['已跳过']*2)

    def test_missing_before_first_send_vs_partial_success(self):
        result,_,messages = self.run_group([FIRE,text('后续')],[MissingSticker('不可用')])
        self.assertEqual(result,'未发出')
        self.assertEqual([m['status'] for m in messages],['未发出','已跳过'])
        self.assertEqual(len(self.steps),1)
        for error in (BeforeSendError('目标已切换'),MissingSticker('不可用')):
            result,_,messages = self.run_group([text('开头'),STICKER,FIRE],backup='备选',sticker_error=error)
            self.assertEqual(result,'部分发出')
            self.assertEqual([m['status'] for m in messages],['已发出','未发出','已跳过'])
            self.assertEqual([m[1] for m in self.steps],['开头',STICKER['id']])

    def test_old_fallback_only_on_missing_native_sticker(self):
        result,_,messages = self.run_group([FIRE],[MissingSticker('无此表情'),None],backup='原备选')
        self.assertEqual(result,'已发出')
        self.assertEqual(self.dy.run.call_args_list,
                         [call(LEGACY[2],'[续火花]',False),call(LEGACY[2],'原备选',False)])
        self.assertEqual(messages[0]['text'],'原备选')
        for error,status in ((BeforeSendError('有草稿'),'未发出'), (RuntimeError('未确认'),'待核实')):
            result,_,_ = self.run_group([FIRE],[error],backup='原备选')
            self.assertEqual(result,status)
            self.assertEqual(len(self.steps),1)
            result,_,_ = self.run_group([FIRE],[MissingSticker('无此表情'),error],backup='原备选')
            self.assertEqual(result,status)
            self.assertEqual(len(self.steps),2)

    def test_failed_dry_run_stops_without_changing_to_actual_send(self):
        result,_,messages = self.run_group([text('文字'),STICKER,FIRE],test=True,sticker_error=RuntimeError('检查失败'))
        self.assertEqual(result,'定位失败')
        self.assertEqual([m['status'] for m in messages],['定位通过','定位失败','已跳过'])
        self.assertTrue(all(t[2] for t in self.steps))
        self.assertEqual(len(self.steps),2)


if __name__ == '__main__':
    unittest.main()
