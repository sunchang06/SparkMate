"""Controlled startup states only. No browser or account needed."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock,patch
from accounts import probe, startup_ready

class StartupTests(TestCase):
    def setUp(self):
        self.dy=Mock(host=SimpleNamespace(mock=False,request=Mock()))
        self.enterContext(patch('accounts.interrupted',return_value=False))
        self.cancel=lambda:False

    def test_wait_once_for_delayed_entry(self):
        self.dy.evaluate.side_effect=[RuntimeError(),False,True]
        self.assertTrue(startup_ready(self.dy,self.cancel))
        self.assertTrue(startup_ready(self.dy,self.cancel))
        self.assertEqual(self.dy.evaluate.call_count,3)
        self.dy.open.assert_called_once()

    def test_cancel_does_not_claim_ready(self):
        self.assertFalse(startup_ready(self.dy,lambda:True))
        self.assertFalse(getattr(self.dy.host,'_inbox_started',False))
        self.dy.evaluate.assert_not_called()

    def test_retry_at_most_once_before_first_panel(self):
        with patch('accounts.enter_messages',return_value='in'):
            self.dy.evaluate.return_value=True
            for _ in range(3):probe(self.dy,True,True,self.cancel)
        self.dy.host.request.assert_called_once_with('home')

    def test_never_reload_a_draft_or_established_session(self):
        with patch('accounts.enter_messages',return_value='in'):
            self.dy.evaluate.side_effect=[True,False]
            probe(self.dy,True,True,self.cancel)
            self.dy.host._inbox_seen=True
            probe(self.dy,True,True,self.cancel)
        self.dy.host.request.assert_not_called()

    def test_first_sidebar_is_published_before_friends_and_reused(self):
        from friends import Snapshot,Friends
        sidebar=Snapshot(['示例甲','示例乙'],details={'示例甲':{'streak':'6'}})
        self.dy.evaluate.return_value=True
        def roster(*args):
            self.dy.publish_recent.assert_called_once_with(sidebar)
            return Friends(['示例甲'])
        with patch('accounts.enter_messages',return_value='panel'), \
             patch('conversations.scan',return_value=sidebar) as scan, \
             patch('accounts.read_friends',side_effect=roster):
            state,data=probe(self.dy,True,True,self.cancel)
        self.assertEqual(state,'in')
        self.assertEqual(data,sidebar)
        self.assertEqual(data.details,sidebar.details)
        scan.assert_called_once()
