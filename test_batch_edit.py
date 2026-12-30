"""In-memory checks for batch job edits. No GUI, browser, or messaging clients."""
from datetime import date, timedelta
import sqlite3
import unittest

from batch_edit import apply_batch, preview_batch


TODAY = date.today().isoformat()
ROWS = [
    ('a', '抖音', '甲', '08:00', '旧消息甲', '提醒'),
    ('b', '抖音', '乙', '09:00', '旧消息乙', '自动发送'),
    ('c', '抖音', '甲', '10:00', '另一条', '暂停'),
    ('d', '抖音', '丙', '08:00', '第三条', '提醒'),
    ('e', '旧平台', '甲', '08:00', '历史消息', '提醒'),
    ('f', '抖音', '续火花', '11:00', '文字', '提醒'),
]


class BatchEditTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript("""
            create table jobs(id text primary key,app text,name text,hm text,msg text,mode text,
                              unique(app,name,hm));
            create table history(id text,day text,primary key(id,day));
            create table states(id text,day text,s text,primary key(id,day));
        """)
        with self.db:
            self.db.executemany('insert into jobs values(?,?,?,?,?,?)', ROWS)

    def rows(self):
        return [tuple(r) for r in self.db.execute('select * from jobs order by id')]

    def rejected(self, selected, pattern, **kwargs):
        original = self.rows()
        for method in (preview_batch, apply_batch):
            with self.assertRaisesRegex(ValueError, pattern) as error:
                method(self.db, selected, **kwargs)
            self.assertNotIn('旧消息', str(error.exception))
            self.assertNotIn('敏感消息', str(error.exception))
            self.assertEqual(self.rows(), original)

    def test_preview_dry_run_order_and_partial_update(self):
        selection = [ROWS[1], ROWS[0], ROWS[3]]
        kwargs = {'hm': '23:59', 'msg': '  新消息🌙  ', 'mode': '暂停'}
        changes = [(r, (*r[:3], '23:59', '新消息🌙', '暂停')) for r in selection]
        self.assertEqual(preview_batch(self.db, selection, **kwargs), changes)
        self.assertEqual(self.rows(), ROWS)
        self.assertFalse(self.db.in_transaction)
        self.assertEqual(apply_batch(self.db, selection, **kwargs), changes)
        self.assertFalse(self.db.in_transaction)
        self.assertEqual(self.rows(), [changes[1][1], changes[0][1], ROWS[2],
                                       changes[2][1], *ROWS[4:]])

    def test_unchanged_rows_are_not_written(self):
        before = self.db.total_changes
        expected = [(ROWS[1], (*ROWS[1][:-1], '提醒'))]
        self.assertEqual(apply_batch(self.db, ROWS[:2], mode='提醒'), expected)
        self.assertEqual(self.db.total_changes - before, 1)
        self.rejected(self.rows()[:2], '没有|未改变', mode='提醒')
        self.rejected(self.rows()[:2], '没有|至少|未改变')
        self.rejected([], '选择', mode='暂停')
        self.rejected([ROWS[0], ROWS[0]], '重复', mode='暂停')

    def test_invalid_inputs_and_reserved_name(self):
        for hm in ('24:00', '23:60', '8:06', '１２:００', '', 8):
            self.rejected(ROWS[:2], '时间', hm=hm)
        for mode in ('发送', '', False):
            self.rejected(ROWS[:2], '方式', mode=mode)
        for msg in ('', '  ', '\r敏感消息', '敏感消息\n', '敏感消息\t文字', '\0', 3, '甲\u2028乙'):
            self.rejected(ROWS[:2], '消息', msg=msg)
        for change in ({'msg': '[续火花]'}, {'msg': '文字'}, {'hm': '17:09'}, {'mode': '暂停'}):
            self.rejected([ROWS[0], ROWS[4]], '抖音', **change)
        self.rejected([ROWS[5]], '备注|重名|冲突', msg='[续火花]')
        self.assertEqual(len(apply_batch(self.db, ROWS[:2], msg='[续火花]', hm='00:00')), 2)

    def test_collisions_in_group_and_outside_selection(self):
        self.rejected([ROWS[0], ROWS[2]], '同一分钟', hm='12:00')
        self.rejected(ROWS[:2], '同一分钟', hm='10:00')
        self.rejected([ROWS[0], ROWS[2]], '同一分钟', hm='08:00')
        self.assertEqual(len(apply_batch(self.db, [ROWS[0], ROWS[1], ROWS[3]], hm='12:00')), 3)

    def test_stale_or_deleted_selection_and_late_collision(self):
        self.assertEqual(len(preview_batch(self.db, ROWS[:2], hm='12:00')), 2)
        with self.db:
            self.db.execute("update jobs set msg='敏感消息' where id='b'")
        self.rejected(ROWS[:2], '变化|变更|修改', hm='12:00')
        with self.db:
            self.db.execute("delete from jobs where id='b'")
        self.rejected(ROWS[:2], '删除|变化|不存在', hm='12:00')
        with self.db:
            self.db.execute("insert into jobs values('new','抖音','甲','12:00','敏感消息','提醒')")
        self.rejected([ROWS[0]], '同一分钟', hm='12:00')

    def test_running_and_queued_are_rechecked(self):
        preview_batch(self.db, ROWS[:2], mode='暂停')
        for state in ('执行中', '排队中'):
            with self.db:
                self.db.execute("insert or replace into states values('b',?,?)", (TODAY, state))
            self.rejected(ROWS[:2], '执行|排队', mode='暂停')

    def test_keeps_id_history_and_today_status(self):
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        history = [('a', TODAY), ('b', yesterday)]
        states = [('a', TODAY, '已发出'), ('b', yesterday, '执行中')]
        with self.db:
            self.db.executemany('insert into history values(?,?)', history)
            self.db.executemany('insert into states values(?,?,?)', states)
        apply_batch(self.db, ROWS[:2], hm='15:30', mode='自动发送')
        self.assertEqual(self.db.execute('select * from history order by id').fetchall(), history)
        self.assertEqual(self.db.execute('select * from states order by id').fetchall(), states)
        self.assertEqual(self.db.execute("insert or ignore into history values('a',?)", (TODAY,)).rowcount, 0)

    def test_mid_transaction_failure_rolls_back_only_batch(self):
        self.db.execute("""create trigger reject_second before update on jobs when old.id='b'
                           begin select raise(abort, '敏感消息'); end""")
        self.db.execute("insert into history values('a',?)", (TODAY,))
        with self.assertRaises(ValueError) as error:
            apply_batch(self.db, ROWS[:2], msg='敏感消息')
        self.assertNotIn('敏感消息', str(error.exception))
        self.assertEqual(self.rows(), ROWS)
        self.assertTrue(self.db.in_transaction)
        self.assertEqual(self.db.execute('select count(*) from history').fetchone()[0], 1)
        self.db.rollback()
        self.assertEqual(self.db.execute('select count(*) from history').fetchone()[0], 0)

    def test_caller_transaction_and_sqlite_rows(self):
        self.db.row_factory = sqlite3.Row
        self.db.execute('begin')
        expected = self.db.execute("select * from jobs where id='a'").fetchall()
        changed = apply_batch(self.db, expected, hm='07:00')
        self.assertEqual(changed, [(ROWS[0], (*ROWS[0][:3], '07:00', *ROWS[0][4:]))])
        self.assertTrue(self.db.in_transaction)
        self.db.rollback()
        self.assertEqual(self.rows(), ROWS)

    def test_two_connections_recheck_and_report_locks(self):
        uri = 'file:sparkmate_batch_offline?mode=memory&cache=shared'
        first = sqlite3.connect(uri, uri=True, timeout=0)
        second = sqlite3.connect(uri, uri=True, timeout=0)
        self.addCleanup(first.close)
        self.addCleanup(second.close)
        self.db.backup(first)
        preview_batch(first, ROWS[:2], msg='敏感消息')
        second.execute("update jobs set hm='15:08' where id='a'")
        with self.assertRaisesRegex(ValueError, '正在使用'):
            apply_batch(first, ROWS[:2], msg='敏感消息')
        self.assertFalse(first.in_transaction)
        second.commit()
        with self.assertRaisesRegex(ValueError, '已修改'):
            apply_batch(first, ROWS[:2], msg='敏感消息')
        self.assertEqual(first.execute("select * from jobs where id='b'").fetchone(), ROWS[1])


if __name__ == '__main__':
    unittest.main()
