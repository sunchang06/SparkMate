"""Dialog checks use only in-memory jobs and generated Tk photos."""
import sqlite3
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import Mock, patch

from batch_dialog import open_batch_dialog


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


class BatchDialogTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.geometry('860x620+50+20')
        self.addCleanup(self.root.destroy)
        ttk.Style(self.root).theme_use('clam')
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.execute('create table jobs (id text primary key,app text,name text,'
                        'hm text,msg text,mode text,unique(app,name,hm))')
        self.jobs = [('a', '抖音', '示例甲', '08:00', '早安', '提醒'),
                     ('b', '抖音', '示例乙', '10:00', '问好', '暂停'),
                     ('c', '抖音', '示例丙', '16:00', '你好', '提醒')]
        self.db.executemany('insert into jobs values (?,?,?,?,?,?)', self.jobs)
        self.db.commit()
        self.root.update()
        self.busy = Mock(return_value=False)
        self.saved = Mock()
        self.ask = self.enterContext(patch('batch_dialog.messagebox.askyesno', return_value=True))
        self.warn = self.enterContext(patch('batch_dialog.messagebox.showwarning'))

    def show(self, jobs=None):
        self.photos = []
        def avatar(app, name):
            photo = tk.PhotoImage(master=self.root, width=36, height=36)
            photo.put('#219685', to=(0, 0, 36, 36))
            self.photos.append((app, name, str(photo)))
            return photo
        self.win = open_batch_dialog(self.root, self.db, jobs or self.jobs[:2],
                                     self.busy, self.saved, avatar)
        self.root.update()
        self.controls = {w.cget('text'): w for w in descendants(self.win)
                         if isinstance(w, (tk.Checkbutton, tk.Button))}
        self.hm, self.msg = [w for w in descendants(self.win) if type(w) == ttk.Entry]
        self.mode = next(w for w in descendants(self.win) if isinstance(w, ttk.Combobox))

    def jobs_now(self):
        return self.db.execute('select * from jobs order by id').fetchall()

    def press(self, label):
        self.controls[label].invoke()
        self.root.update()

    def test_preview_scroll_and_cancel(self):
        sample = [(str(i), '抖音', '示例'+str(i), '11:00', '内容', '提醒') for i in range(35)]
        self.show(sample)
        table = next(w for w in descendants(self.win) if isinstance(w, ttk.Treeview))
        self.assertEqual(tuple(table['columns']), ('hm', 'mode'))
        self.assertEqual(table.item(table.get_children()[0], 'values'), ('11:00', '提醒'))
        self.assertEqual([table.item(k, 'image')[0] for k in table.get_children()],
                         [img for _, _, img in self.photos])
        self.assertLess(table.yview()[1], 1)
        self.win.geometry('610x450')
        self.root.update()
        self.assertGreater(table.winfo_height(), 72)
        self.assertTrue(self.controls['应用修改'].winfo_ismapped())
        for widget in (self.hm, self.msg, self.mode):
            self.assertTrue(widget.instate(['disabled']))
        self.press('取消')
        self.assertEqual(self.jobs_now(), self.jobs)
        self.saved.assert_not_called()

    def test_only_enabled_fields_and_confirmation(self):
        self.show()
        self.press('发送时间')
        self.hm.insert(0, '19:20')
        self.press('消息内容')
        self.msg.insert(0, '不应保存')
        self.press('消息内容')
        self.press('执行方式')
        self.mode.set('自动发送')
        self.ask.return_value = False
        self.press('应用修改')
        confirm = self.ask.call_args.args[1]
        for phrase in ('2 条任务', '19:20', '自动发送', '当前分钟'):
            self.assertIn(phrase, confirm)
        self.assertNotIn('不应保存', confirm)
        self.assertEqual(self.jobs_now(), self.jobs)
        self.ask.return_value = True
        self.press('应用修改')
        expected = [(*j[:3], '19:20', j[4], '自动发送') for j in self.jobs[:2]]
        self.assertEqual(self.jobs_now(), expected + self.jobs[2:])
        self.saved.assert_called_once_with(list(zip(self.jobs[:2], expected)))
        self.assertFalse(self.win.winfo_exists())

    def test_busy_during_confirmation_blocks_sticker_change(self):
        self.show()
        self.press('续火花表情')
        self.assertEqual(self.msg.get(), '[续火花]')
        self.busy.side_effect = [False, True]
        self.press('应用修改')
        self.warn.assert_called_once()
        self.assertEqual(self.jobs_now(), self.jobs)
        self.saved.assert_not_called()

    def test_invalid_values(self):
        self.show(self.jobs)
        self.assertIn('续火花表情', self.controls)
        self.press('应用修改')
        self.press('发送时间')
        self.hm.insert(0, '29:61')
        self.press('应用修改')
        self.assertEqual(self.warn.call_count, 2)
        self.ask.assert_not_called()
        self.assertEqual(self.jobs_now(), self.jobs)

    def test_legacy_rows_never_enter_preview(self):
        jobs = [self.jobs[0], ('legacy', '旧平台', '示例', '10:00', '你好', '提醒')]
        self.assertIsNone(open_batch_dialog(self.root, self.db, jobs, self.busy, self.saved, None))
        self.warn.assert_called_once()
        self.saved.assert_not_called()
        self.assertEqual(self.jobs_now(), self.jobs)
        self.saved.assert_not_called()


if __name__ == '__main__':
    unittest.main()
