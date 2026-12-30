"""Integration test for receipt, view, refresh and task isolation. In-memory only."""
import gc
import os
from pathlib import Path
import tkinter as tk
import unittest
from unittest.mock import Mock, patch
from threading import Event

import main
from friends import Friends, Snapshot
from login_view import LoginWindow
from messages_ui import Inbox
from streak_status import HEADER
from native_chat import MOUNT, RELEASE, STATE, CAN_YIELD
from task_ui import TaskTable
from test_friend_picker import descendants


class DesktopFlow(unittest.TestCase):
    def setUp(self):
        # Collect previous Tk interpreters on the Tk thread, before any mock worker starts.
        gc.collect()
        self.db=main.connect(':memory:')
        self.addCleanup(self.db.close)
        self.jobs=[('a','抖音','测试甲','17:00','[续火花]','提醒'),
                   ('b','抖音','测试乙','17:40','[续火花]','提醒')]
        with self.db:self.db.executemany('insert into jobs values(?,?,?,?,?,?)',self.jobs)
        self.fake=Mock()
        self.events=[]
        self.health='ready'
        self.allow_schedule=True
        self.outcome='ready'
        self.early_close=None
        self.host=Mock(chat_mode=False)
        def evaluate(script,*args):
            if script==MOUNT:
                self.events.append(('mount',args[0]))
                if self.early_close:self.early_close.wait(4)
                return self.outcome
            if script==RELEASE:
                self.events.append(('release',None))
                return True
            if script==STATE:return self.health
            if script==CAN_YIELD:return self.allow_schedule
            if script==HEADER:return {'valid':True,'days':'63','tone':'灰色'}
            return True
        self.fake.evaluate.side_effect=evaluate
        self.fake.run.side_effect=lambda name,*a:self.events.append(('send',name))
        self.due=Mock(return_value=[])

    def run_flow(self, sequence, check):
        self.enterContext(patch.dict(os.environ,{'SPARKMATE_SMOKE':'0','SPARKMATE_WEB_TEST':'0'}))
        self.enterContext(patch.object(main,'connect',return_value=self.db))
        self.enterContext(patch.object(main,'Embedded',return_value=self.fake))
        self.enterContext(patch.object(main,'Browser',return_value=self.host))
        self.enterContext(patch.object(main,'due',self.due))
        self.enterContext(patch.object(main,'probe',side_effect=check))
        self.enterContext(patch('tkinter.messagebox.askyesno',return_value=True))
        original=tk.Tk.mainloop
        errors=[]
        finished=[]
        def loop(root):
            root.geometry('1090x650')
            def failure(kind,exc,trace):
                errors.append(exc.with_traceback(trace))
                root.quit()
            root.report_callback_exception=failure
            def button(text):
                return next((w for w in descendants(root) if isinstance(w,tk.Button)
                             and w.winfo_ismapped() and w.cget('text')==text),None)
            def press(text):
                b=button(text)
                self.assertIsNotNone(b,text)
                self.assertEqual(b['state'],'normal')
                b.invoke()
                root.update()
            flow=sequence(root,button,press)
            def advance():
                try:
                    next(flow)
                    root.after(75,advance)
                except StopIteration:
                    finished.append(True)
                    root.quit()
            root.after(120,advance)
            root.after(10500,root.quit)
            original(root)
            for timer in root.tk.splitlist(root.tk.call('after','info')):root.after_cancel(timer)
            root.destroy()
        with patch.object(tk.Tk,'mainloop',loop):
            main.main(Path('offline-only'))
        if errors:raise errors[0]
        self.assertTrue(finished,'UI did not finish the expected flow')
        self.assertEqual(self.db.execute('select * from jobs order by id').fetchall(),self.jobs)
        self.assertFalse(self.db.execute('select * from history').fetchall())

    @staticmethod
    def ready(*args):
        return 'in', Snapshot(['测试甲','测试乙'],Friends(['测试甲','测试乙'],2))

    def test_native_view_uses_receipt_target_and_does_not_send_again(self):
        def sequence(root,button,press):
            press('续火花')
            tree=next(w for w in descendants(root) if isinstance(w,TaskTable))
            tree.selection_set('a')
            yield
            press('立即发送一次')
            while not button('查看这次会话'):yield
            self.assertFalse(self.host.chat_mode)
            tree.selection_set('b')
            yield
            press('查看这次会话')
            win=next(w for w in descendants(root) if isinstance(w,LoginWindow))
            panel=next(w for w in descendants(root) if isinstance(w,Inbox))
            self.assertEqual(panel.selected,'测试甲')
            while not self.host.chat_mode:yield
            self.assertTrue(panel.web.winfo_ismapped())
            self.host.attach.assert_called_with(panel.web)
            self.assertFalse(win.winfo_ismapped())
            self.assertFalse(win.bar.winfo_ismapped())
            self.assertFalse(win.visible)
            self.assertEqual(self.events,[('send','测试甲'),('mount','测试甲')])
            self.fake.open_conversation.assert_called_once_with('测试甲')
            press('关闭会话')
            self.host.attach.assert_called_with(win.frame)
            self.assertFalse(self.host.chat_mode)
            self.assertFalse(win.winfo_ismapped())
            self.outcome='mismatch'
            panel.choose(panel.filtered.index('测试乙'))
            self.assertEqual(panel.selected,'测试乙')
            while not button('重试'):yield
            self.assertFalse(win.frame.winfo_ismapped())
            self.assertFalse(self.host.chat_mode)
            self.assertIn(('release',None),self.events)
            self.outcome='ready'
            press('重试')
            while not panel.web.winfo_ismapped():yield
            self.health='changed'
            while not button('重试'):yield
            self.assertFalse(panel.web.winfo_ismapped())
            press('关闭会话')
        self.run_flow(sequence,self.ready)
        self.fake.run.assert_called_once_with('测试甲','[续火花]',False)
        self.assertEqual(self.db.execute('select id,s from states').fetchall(),[('a','已发出')])

    def test_close_while_loading_does_not_reopen_window(self):
        self.early_close=Event()
        def sequence(root,button,press):
            win=next(w for w in descendants(root) if isinstance(w,LoginWindow))
            tree=next(w for w in descendants(root) if isinstance(w,TaskTable))
            tree.selection_set('a')
            yield
            press('查看消息')
            while not self.events:yield
            press('关闭会话')
            self.early_close.set()
            while len(self.events)<2:yield
            for _ in range(12):yield
            self.assertFalse(self.host.chat_mode)
            self.assertFalse(win.winfo_ismapped())
            self.assertFalse(win.frame.winfo_ismapped())
            self.assertEqual(self.events,[('mount','测试甲'),('release',None)])
        self.run_flow(sequence,self.ready)
        self.fake.run.assert_not_called()

    def test_scheduled_job_dismisses_view_before_switching_recipients(self):
        self.jobs[1]=(*self.jobs[1][:-1],'自动发送')
        with self.db:self.db.execute("update jobs set mode='自动发送' where id='b'")
        def sequence(root,button,press):
            win=next(w for w in descendants(root) if isinstance(w,Inbox))
            tree=next(w for w in descendants(root) if isinstance(w,TaskTable))
            tree.selection_set('a')
            yield
            press('查看消息')
            while not self.host.chat_mode:yield
            self.due.side_effect=iter([[self.jobs[1]]]+[[]]*30)
            while not self.db.execute("select 1 from states where id='b' and s='已发出'").fetchone():yield
            self.assertFalse(win.web.winfo_ismapped())
            self.assertFalse(self.host.chat_mode)
            self.assertEqual(self.events,[('mount','测试甲'),('release',None),('send','测试乙')])
        self.run_flow(sequence,self.ready)
        self.fake.run.assert_called_once_with('测试乙','[续火花]',False)

    def check_draft_scheduling(self,expire):
        self.jobs[1]=(*self.jobs[1][:-1],'自动发送')
        with self.db:self.db.execute("update jobs set mode='自动发送' where id='b'")
        self.allow_schedule=False
        def sequence(root,button,press):
            win=next(w for w in descendants(root) if isinstance(w,Inbox))
            tree=next(w for w in descendants(root) if isinstance(w,TaskTable))
            tree.selection_set('a')
            yield
            press('查看消息')
            while not self.host.chat_mode:yield
            self.due.side_effect=iter([[self.jobs[1]]]+[[]]*60)
            while not win.notice.winfo_ismapped():yield
            self.assertTrue(win.winfo_ismapped())
            self.fake.run.assert_not_called()
            if expire:
                self.enterContext(patch.object(main,'DRAFT_WAIT_SECONDS',0))
                while not self.db.execute("select 1 from states where s='未发出'").fetchone():yield
                self.assertTrue(win.winfo_ismapped())
                self.fake.run.assert_not_called()
                self.assertEqual(self.events,[('mount','测试甲')])
                press('关闭会话')
            else:
                self.allow_schedule=True
                while not self.db.execute("select 1 from states where s='已发出'").fetchone():yield
                self.assertEqual(self.events,[('mount','测试甲'),('release',None),('send','测试乙')])
        self.run_flow(sequence,self.ready)

    def test_draft_timeout_never_sends_or_hides_chat(self):
        self.check_draft_scheduling(True)

    def test_schedule_resumes_when_user_finishes_draft(self):
        self.check_draft_scheduling(False)

    def test_inbox_has_non_task_chats_and_live_streak_then_prefills_new_task(self):
        def check(*args):
            return 'in',Snapshot(['陌生会话','测试甲','测试乙'],Friends(['测试甲','测试乙'],2),
                                 details={'陌生会话':{'time':'08:24','preview':'一条摘要','streak':'42'}})
        def sequence(root,button,press):
            press('续火花')
            press('消息会话')
            panel=next(w for w in descendants(root) if isinstance(w,Inbox))
            while len(panel.filtered)!=3:yield
            self.assertIsNone(panel.current)
            self.fake.open_conversation.assert_not_called()
            self.assertEqual(panel.filtered[0],'陌生会话')
            panel.query.set('陌生')
            self.assertEqual(panel.filtered,['陌生会话'])
            panel.canvas.event_generate('<Button-1>',x=27,y=30)
            while not panel.web.winfo_ismapped():yield
            self.assertEqual(panel.selected,'陌生会话')
            self.assertEqual(panel.badge.cget('text'),'火花 42 天')
            while '63' not in panel.badge.cget('text'):yield
            press('火花详情')
            self.assertIn('灰色火花',panel.info_title.cget('text'))
            self.assertIn('没有',panel.info_text.cget('text'))
            self.assertGreater(panel.web.winfo_width(),420)
            self.assertGreater(panel.web.winfo_height(),250)
            press('为此人建任务')
            self.assertFalse(panel.winfo_ismapped())
            self.assertTrue(any(isinstance(w,tk.ttk.Entry) and w.winfo_ismapped() and
                                w.get()=='陌生会话' for w in descendants(root)))
        self.run_flow(sequence,check)
        self.fake.open_conversation.assert_called_once_with('陌生会话')
        self.fake.run.assert_not_called()
        self.assertFalse(self.db.execute("select 1 from logs where event like '%一条摘要%'").fetchone())

    def test_switch_from_open_chat_keeps_the_webview_mapped_and_clipped(self):
        def sequence(root,button,press):
            press('消息会话')
            panel=next(w for w in descendants(root) if isinstance(w,Inbox))
            while not panel.filtered:yield
            panel.choose(0)
            while not panel.current.showing:yield
            width=panel.web.winfo_width()
            self.assertTrue(panel.web.winfo_ismapped())
            self.assertEqual(panel.web.winfo_x(),0)
            self.early_close=Event()
            panel.choose(1)
            while len(self.events)<3:yield
            self.assertTrue(panel.web.winfo_ismapped())
            self.assertTrue(self.host.chat_mode)
            self.assertEqual(panel.web.winfo_width(),width)
            self.assertGreaterEqual(panel.web.winfo_x(),panel.stage.winfo_width())
            self.assertFalse(panel.current.showing)
            self.assertEqual(self.host.attach.call_count,1)
            self.early_close.set()
            while not panel.current.showing:yield
            self.assertEqual(panel.web.winfo_x(),0)
            self.assertEqual(panel.selected,'测试乙')
            self.assertEqual(self.host.attach.call_count,1)
            press('关闭会话')
            self.assertFalse(panel.web.winfo_ismapped())
            self.assertFalse(self.host.chat_mode)
            panel.choose(0)
            self.assertTrue(panel.current.parked)
            while not panel.current.showing:yield
            self.assertEqual(panel.web.winfo_x(),0)
            self.assertEqual(panel.selected,'测试甲')
        self.run_flow(sequence,self.ready)
        self.fake.run.assert_not_called()

    def test_fast_switch_never_reveals_obsolete_recipient(self):
        self.early_close=Event()
        def sequence(root,button,press):
            press('消息会话')
            panel=next(w for w in descendants(root) if isinstance(w,Inbox))
            while not panel.filtered:yield
            panel.choose(0)
            while not self.events:yield
            panel.choose(1)
            self.early_close.set()
            while not panel.web.winfo_ismapped():yield
            self.assertEqual(panel.selected,'测试乙')
            self.assertEqual(self.events,[('mount','测试甲'),('release',None),('mount','测试乙')])
            self.assertEqual(sum(call.args==(panel.web,) for call in self.host.attach.call_args_list),1)
            press('定时任务')
            self.assertFalse(panel.web.winfo_ismapped())
        self.run_flow(sequence,self.ready)
        self.fake.run.assert_not_called()

    def test_login_panel_opens_only_when_requested_and_hides_after_confirmation(self):
        signed=Event()
        def check(*args):
            return self.ready() if signed.is_set() else ('out',None)
        def sequence(root,button,press):
            win=next(w for w in descendants(root) if isinstance(w,LoginWindow))
            self.assertFalse(win.winfo_ismapped())
            while not any(isinstance(w,tk.Label) and '未登录' in str(w.cget('text')) for w in descendants(root)):yield
            press('登录抖音')
            self.assertTrue(win.visible)
            self.assertFalse(win.frame.winfo_ismapped())
            while not win.frame.winfo_ismapped():yield
            signed.set()
            while win.visible or button('登录抖音'):yield
            self.assertFalse(win.frame.winfo_ismapped())
            while not any(isinstance(w,tk.Label) and '好友 2/2' in str(w.cget('text')) for w in descendants(root)):yield
            self.assertFalse(win.winfo_ismapped())
        with patch.object(main,'login_step',side_effect=lambda dy:'in' if signed.is_set() else 'login_ready'):
            self.run_flow(sequence,check)
        self.fake.run.assert_not_called()
        self.fake.open_conversation.assert_not_called()
