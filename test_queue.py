"""Douyin schedules and legacy data isolation, using only an in-memory DB."""
import datetime
import unittest

from main import connect, due
from accounts import batch_add, login_label


class QueueTests(unittest.TestCase):
    def test_schedule_and_duplicates(self):
        db = connect(':memory:')
        self.addCleanup(db.close)
        now = datetime.datetime(2026, 12, 14, 8, 15)
        targets = ['甲', '乙', '丙', '乙']
        for count in (3, 0):
            added = batch_add(db, '抖音', targets, '08:15', '[续火花]', '自动发送')
            self.assertEqual(len(added), count)
        self.assertEqual(len(list(due(db, now))), 3)
        self.assertFalse(list(due(db, now)))

    def test_legacy_task_remains_untouched(self):
        db = connect(':memory:')
        self.addCleanup(db.close)
        with self.assertRaises(ValueError):
            batch_add(db, '旧平台', ['甲'], '08:15', '测试', '提醒')
        legacy = ('old', '旧平台', '甲', '08:15', '旧消息', '自动发送')
        with db:
            db.execute('insert into jobs values(?,?,?,?,?,?)', legacy)
        self.assertFalse(list(due(db, datetime.datetime(2026, 12, 14, 8, 15))))
        self.assertEqual(db.execute('select * from jobs').fetchall(), [legacy])
        self.assertEqual(db.execute('select * from history').fetchall(), [])

    def test_login_expiry(self):
        self.assertNotEqual(login_label('out', True), login_label('out', False))
        self.assertEqual(login_label('unknown', True), '状态待确认')


if __name__ == '__main__':
    unittest.main()
