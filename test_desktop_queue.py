"""Run the production scheduler with a synthetic clock, in-memory jobs and a fake platform."""
from collections import deque
from datetime import datetime, date
import queue
import threading
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch
import sqlite3

import desktop
from desktop import Desktop
from friends import Friends, Snapshot
from main import options
import task_service as svc
import presets
import logbook


class QueueTests(TestCase):
    def setUp(self):
        self.a=a=Desktop.__new__(Desktop)
        a.started=desktop.time.monotonic()
        a.startup_marks=set()
        self.now=datetime.now().replace(second=0,microsecond=0)
        a.db=svc.initialize(':memory:')
        a.cache=desktop.LocalCache('.',True)
        a.watch=desktop.live_watch.Timers()
        self.addCleanup(a.cache.close)
        a.friends_stamp=a.recent_stamp=a.next_capture=a.probe_attempts=0
        a.force_refresh=False
        self.addCleanup(a.db.close)
        a.core=Mock()
        a.core.poll.return_value=True
        a.login=SimpleNamespace(visible=False,needs_reset=False)
        a.session=Mock(applied=False)
        a.active=a.pending=None
        a.home=None
        a.friends=Friends(['甲','乙'])
        a.recent=['乙','甲']
        a.details={}
        a.catalog={'items':[],'complete':False}
        a.waiting=deque()
        a.cancel=threading.Event()
        a.results=queue.SimpleQueue()
        a.group_photos=desktop.GroupPhotos(a.results)
        a.pending_photos={}
        self.addCleanup(a.group_photos.close)
        a.ready=a.changed=True
        a.offline=a.closing=a.stowed=a.remembered=False
        a.state='in'
        a.next_timer=a.next_probe=a.next_health=a.next_deep=a.defer_until=0
        a.chat=a.last_chat=a.last_sync=''
        a.root=Mock()
        a.shell=Mock()
        a.web=Mock(chat_mode=False)
        a.native=Mock()
        a.emit=Mock()
        a.note=Mock()
        a.run=Mock()
        a.park=Mock()
        a.attach=Mock()
        a.confirm=Mock(return_value=True)
        self.job=('id-1','抖音','甲',self.now.strftime('%H:%M'),'[续火花]','自动发送')
        with a.db:a.db.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?)',self.job)

    def status(self):
        return svc.schedule(self.a.db,self.now)[0]['status']

    def test_only_deltas_move_their_own_refresh_deadlines(self):
        a=self.a
        a.cache.bind('A',False)
        a.friends_stamp=a.recent_stamp=desktop.time.time()
        a.plan_sync()
        a.next_probe=desktop.time.monotonic()+17
        before=a.next_deep
        a.apply_changes(a.cache.generation,{'directory':{'recent':[{'name':'乙','unread':True,'time':'12:23'}]}})
        self.assertTrue(a.details['乙']['unread'])
        self.assertEqual(before,a.next_deep)
        self.assertEqual(a.cache.contacts()[0].details['乙']['time'],'12:23')
        a.apply_changes(a.cache.generation,{'rosterChanged':True})
        self.assertLess(a.next_probe,desktop.time.monotonic()+1)
        self.assertTrue(a.watch.friends_dirty)
        a.monitor(desktop.time.monotonic()+2)
        op,fn=a.run.call_args.args
        self.assertEqual(op,'probe')
        with patch('desktop.contact_cache.account_key',return_value='A'),patch('desktop.probe',return_value=('in',None)) as read:
            fn(Mock())
            self.assertTrue(read.call_args.kwargs['refresh_friends'])

    def test_verified_header_updates_left_list_and_disk_without_another_scan(self):
        a=self.a
        a.cache.bind('A',False)
        a.chat='甲'
        a.checked=a.sync_note=''
        a.friends_stamp=a.recent_stamp=17
        a.finish('open',('甲','重燃中 1/3'),None)
        self.assertEqual(a.snapshot()['recent'][1]['streak'],'重燃中 1/3')
        self.assertEqual(a.cache.contacts()[0].details['甲']['streak'],'重燃中 1/3')
        a.changed=False
        a.finish('health',('ready','灰色火花'),None)
        self.assertFalse(a.changed)
        a.finish('health',('ready','重燃中 2/3'),None)
        self.assertTrue(a.changed)
        self.assertEqual(a.snapshot()['recent'][1]['streak'],'重燃中 2/3')
        self.assertEqual(a.cache.contacts()[1],17)
        a.finish('health',('ready','火花 11 天'),None)
        self.assertEqual(a.cache.contacts()[0].details['甲']['streak'],'火花 11 天')
        a.update_streak('乙','重燃中 1/3')
        self.assertNotIn('乙',a.details)
        a.run.assert_not_called()

    def test_watch_never_opens_a_conversation_and_yields_to_an_interactive_action(self):
        a=self.a
        a.cache.bind('A',False)
        a.watch.picker_visible=True
        a.last_chat='甲'
        a.poll_idle(10)
        op,fn=a.run.call_args.args
        self.assertEqual(op,'watch')
        dy=Mock()
        dy.evaluate.return_value='pending'
        with patch('desktop.live_watch.sample',return_value={'sidebar':True}),patch('desktop.contact_cache.account_key',return_value='A'):
            a.finish(op,fn(dy),None)
        dy.open_conversation.assert_not_called()
        a.active='watch'
        a.request('open',{'name':'乙'})
        self.assertTrue(a.cancel.is_set())
        self.assertEqual(a.pending,('open',{'name':'乙'}))

    def test_late_patch_cannot_restore_cleared_or_switched_cache(self):
        a=self.a
        a.cache.bind('A',False)
        epoch=a.cache.generation
        a.cache.bind('B',False)
        a.apply_changes(epoch,{'directory':{'recent':[{'name':'旧对象'}]},'rosterChanged':True})
        self.assertFalse(a.watch.friends_dirty)
        self.assertNotIn('旧对象',a.recent)

    def test_group_thumbnail_finishes_before_roster_and_is_scoped_to_cache(self):
        from test_group_icons import icon,URL
        a=self.a
        a.cache.bind('A',False)
        epoch=a.cache.generation
        with patch('sticker_media._download',return_value=icon()) as fetch:
            a.finish('groupSource',('群聊',epoch,URL),None)
            a.finish(*a.results.get(timeout=2))
            self.assertNotIn('群聊',a.details)
            a.apply_changes(epoch,{'directory':{'recent':[{'name':'群聊','group':True}]}})
            photo=a.details['群聊']['avatar']
            self.assertTrue(photo.startswith('iVBOR'))
            self.assertEqual(a.cache.contacts()[0].details['群聊']['avatar'],photo)
            self.assertNotIn(URL,str(a.details))
            a.finish('groupSource',('群聊',epoch,URL+'-rotated'),None)
            self.assertEqual(fetch.call_count,1)

    def test_due_claim_and_verified_group(self):
        a=self.a
        a.scheduler(self.now,1)
        self.assertEqual(self.status(),'执行中')
        kind,fn=a.run.call_args.args
        self.assertEqual(kind,'send')
        dy=Mock()
        result=fn(dy)
        while not a.results.empty():a.finish(*a.results.get_nowait())
        a.finish('send',result,None)
        self.assertEqual(self.status(),'已发出')
        dy.run.assert_called_once_with('甲','[续火花]',False)
        a.scheduler(self.now,3)
        self.assertEqual(a.run.call_count,1)
        report=logbook.query(a.db)
        self.assertEqual(report['groups'],1)
        self.assertEqual(report['rows'][0]['description'],'1 条已发出')

    def test_queue_waits_for_sign_in_then_sends(self):
        a=self.a
        a.login.visible=True
        a.state='out'
        a.scheduler(self.now,1)
        self.assertEqual(self.status(),'排队中')
        a.login.visible=False
        a.login.needs_reset=True
        a.state='in'
        a.scheduler(self.now,3)
        a.run.assert_not_called()
        a.login.needs_reset=False
        a.scheduler(self.now,5)
        self.assertEqual(self.status(),'执行中')
        self.assertEqual(a.run.call_count,1)

    def test_unavailable_session_does_not_send_after_timeout(self):
        a=self.a
        a.state='unknown'
        a.scheduler(self.now,1)
        a.scheduler(self.now,70)
        a.scheduler(self.now,71)
        self.assertEqual(self.status(),'未发出')
        a.run.assert_not_called()
        self.assertFalse(a.waiting)

    def test_edit_during_manual_queue_does_not_send_substitute(self):
        a=self.a
        a.active='probe'
        a.action('manual',{'id':'id-1'})
        op,p=a.pending
        a.active=a.pending=None
        with a.db:a.db.execute("UPDATE jobs SET msg='已变更'")
        with self.assertRaisesRegex(ValueError,'已取消'):a.begin(op,p)
        a.run.assert_not_called()

    def test_draft_wait_keeps_focus_and_does_not_touch_dy(self):
        a=self.a
        a.chat='乙'
        a.session.applied=True
        a.session.can_yield.return_value=False
        a.scheduler(self.now,1)
        _,fn=a.run.call_args.args
        dy=Mock()
        with self.assertRaisesRegex(desktop.BeforeSendError,'私信正在编辑'):fn(dy)
        with patch('desktop.time.monotonic',return_value=2):
            a.finish('send',None,'私信正在编辑')
        self.assertEqual(self.status(),'排队中')
        a.park.assert_not_called()
        a.session.release.assert_not_called()
        dy.run.assert_not_called()
        a.scheduler(self.now,2.5)
        self.assertEqual(a.run.call_count,1)

    def test_stowed_chat_preserves_draft_until_safe(self):
        a=self.a
        a.chat='乙'
        a.session_ready=True
        a.session.applied=True
        a.session.health.return_value='ready'
        a.session.can_yield.side_effect=[False,True]
        a.begin('stow',{})
        with patch('desktop.read_streak',return_value='5 天'):
            for stamp in (2,4):
                a.monitor(stamp)
                op,fn=a.run.call_args.args
                a.finish(op,fn(Mock()),None)
                if stamp==2:
                    self.assertEqual(a.chat,'乙')
                    a.session.release.assert_not_called()
        self.assertFalse(a.chat)
        a.session.release.assert_called_once()
        a.monitor(8)
        self.assertEqual(a.run.call_args.args[0],'probe')

    def test_migration_preserves_legacy_task_ids_and_history(self):
        a=self.a
        with a.db:
            a.db.execute('INSERT INTO history VALUES(?,?)',('id-1',date.today().isoformat()))
            a.db.execute("INSERT INTO prefs VALUES('抖音','[续火花]','早上好','表情不可用时备选')")
        presets.init(a.db)
        logbook.init(a.db)
        self.assertEqual(svc.lookup(a.db,['id-1'])[0],self.job)
        self.assertEqual(svc.content(self.job,options(a.db),date.today())[1],'早上好')
        a.scheduler(self.now,9)
        a.run.assert_not_called()

    def test_partial_catalog_never_marks_absence_as_removed(self):
        a=self.a
        a.catalog={'items':[{'id':'a','name':'旧表情','available':True}],'complete':True}
        a.finish('catalog',('甲',{'items':[{'id':'b','name':'上新'}],'complete':False}),None)
        self.assertEqual({i['id'] for i in a.catalog['items']},{'a','b'})
        a.finish('catalog',('甲',{'items':[{'id':'b','name':'上新'}],'complete':True}),None)
        self.assertEqual([i['id'] for i in a.catalog['items']],['b'])

    def test_warm_start_checks_identity_before_reusing_friends(self):
        a=self.a
        a.state='unknown'
        a.remembered=True
        a.cache.bind('account-a',True)
        now=desktop.time.time()
        a.cache.save_contacts(Friends(['小雨']),['小雨'],{'小雨':{'streak':'6 天后消失'}},now,now)
        a.cache.key=''
        a.monitor(1)
        _,inspect=a.run.call_args.args
        with patch('desktop.probe',return_value=('in',None)) as read, \
             patch('desktop.contact_cache.account_key',return_value='account-a'):
            a.finish('probe',inspect(Mock()),None)
            self.assertEqual(read.call_args.args[1:3],(False,False))
        self.assertEqual(a.friends,['小雨'])
        self.assertEqual(a.details['小雨']['streak'],'6 天后消失')
        self.assertIn('缓存',a.sync_note)
        self.assertGreater(a.next_deep,desktop.time.monotonic()+800)
        a.account_result('in',None,'account-b')
        self.assertEqual(a.friends,[])
        self.assertEqual(a.details,{})
        self.assertEqual(a.next_deep,0)

    def test_inbox_refresh_does_not_reopen_large_friend_picker(self):
        a=self.a
        a.cache.bind('account-a',True)
        a.friends_stamp=desktop.time.time()
        a.monitor(1)
        _,inspect=a.run.call_args.args
        with patch('desktop.probe',return_value=('in',Snapshot(['甲']))) as read, \
             patch('desktop.contact_cache.account_key',return_value='account-a'):
            a.finish('probe',inspect(Mock()),None)
            self.assertFalse(read.call_args.kwargs['refresh_friends'])
            self.assertEqual(a.friends,['甲','乙'])
            a.begin('refresh',{})
            a.monitor(5)
            a.run.call_args.args[1](Mock())
            self.assertTrue(read.call_args.kwargs['refresh_friends'])

    def test_signed_out_user_cannot_request_stale_chat(self):
        a=self.a
        a.cache.bind('account-a',True)
        a.state='out'
        a.saved_chat('甲')
        a.emit.assert_not_called()
        a.state='in'
        a.saved_chat('不存在')
        a.emit.assert_not_called()
        epoch=a.cache.generation
        a.cache.clear()
        with patch('desktop.chat_store.save') as save:
            a.finish('history',('甲',epoch,[{'id':'1','text':'test','mine':True}]),None)
            save.assert_not_called()

    def test_cached_profile_is_usable_after_restart_but_not_replacement(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as folder:
            home=Path(folder)
            (home/'WebView2').mkdir()
            c=desktop.LocalCache(home)
            c.bind('',True)
            first=c.key
            stamp=desktop.time.time()
            c.save_contacts(Friends(['模拟好友']),[],{},stamp,stamp)
            c.close()
            c=desktop.LocalCache(home)
            c.bind('',True)
            self.assertEqual(c.key,first)
            self.assertEqual(c.contacts()[0].friends,['模拟好友'])
            c.close()
            (home/'WebView2').rename(home/'previous')
            (home/'WebView2').mkdir()
            c=desktop.LocalCache(home)
            try:
                c.bind('',True)
                self.assertNotEqual(c.key,first)
                self.assertIsNone(c.contacts()[0])
            finally:c.close()

    def test_old_cache_refreshes_sidebar_once_while_keeping_friends(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as folder:
            c=desktop.LocalCache(folder)
            c.bind('A',False)
            c.save_contacts(Friends(['甲']),['甲'],{},80,90)
            c.db.execute('PRAGMA user_version=0')
            c.close()
            c=desktop.LocalCache(folder)
            c.bind('A',True)
            prior,stamp=c.contacts()
            self.assertEqual((list(prior.friends),prior.synced,stamp),(['甲'],80,0))
            c.save_contacts(prior.friends,prior.recent,{'甲':{'streak':'重燃中 1/3'}},80,100)
            c.close()
            c=desktop.LocalCache(folder)
            c.bind('A',True)
            try:
                after,stamp=c.contacts()
                self.assertEqual(stamp,100)
                self.assertEqual(after.details['甲']['streak'],'重燃中 1/3')
            finally:c.close()
