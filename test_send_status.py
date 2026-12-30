"""Offline task-result checks. All messaging and browser entry points are fakes."""
import os
from pathlib import Path
import queue
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import Mock, patch

import main
from embedded import BeforeSendError


JOB = ('offline', '抖音', '测试对象', '08:30', '[续火花]', '自动发送')


class WorkerResults(unittest.TestCase):
    def execute(self, errors, action='send', backup='', job=JOB):
        tasks, results = queue.Queue(), queue.Queue()
        tasks.put((action, job, backup))
        tasks.put(('exit', None, ''))
        fake = Mock()
        fake.run.side_effect = errors
        with patch.object(main, 'Embedded', return_value=fake):
            main.worker(tasks, results, None, host=object())
        result = results.get_nowait()
        self.assertTrue(results.empty())
        return result, fake

    def test_pre_submit_and_uncertain_errors(self):
        for error, outcome in [(BeforeSendError('无法定位'), '未发出'),
                               (main.MissingSticker('没有表情'), '未发出'),
                               (RuntimeError('未看到新气泡'), '待核实'),
                               (RuntimeError(), '待核实')]:
            with self.subTest(outcome=outcome, error=error):
                (job, detail, bad, state), fake = self.execute([error])
                self.assertEqual(job, JOB)
                self.assertEqual(state, outcome)
                self.assertTrue(bad)
                self.assertTrue(detail)
                self.assertEqual(fake.run.call_count, 1)

    def test_success_and_fallback(self):
        for errors, expected in [([None], '已发出'),
                                 ([main.MissingSticker(), None], '已发出'),
                                 ([main.MissingSticker(), BeforeSendError('有草稿')], '未发出'),
                                 ([main.MissingSticker(), RuntimeError('等待超时')], '待核实'),
                                 ([RuntimeError('等待超时')], '待核实')]:
            with self.subTest(errors=errors):
                (_, text, bad, state), fake = self.execute(errors, backup='备选')
                self.assertEqual(state, expected)
                self.assertEqual(bad, expected != '已发出')
                self.assertEqual(len(errors), fake.run.call_count)
                self.assertNotIn('已送达', text)
                if len(errors) == 2:
                    fake.run.assert_called_with(JOB[2], '备选', False)

    def test_locate_and_legacy_guard(self):
        for err, outcome in [(None, '定位通过'), (RuntimeError('无法定位'), '定位失败')]:
            (_, _, _, state), fake = self.execute([err], action='test')
            self.assertEqual(state, outcome)
            fake.run.assert_called_once_with(JOB[2], JOB[4], True)
        other = (JOB[0], '旧平台', *JOB[2:])
        (_, _, bad, state), fake = self.execute([], job=other)
        self.assertIsNone(state)
        self.assertTrue(bad)
        fake.run.assert_not_called()
        fake.open.assert_not_called()


def descendants(parent):
    for child in parent.winfo_children():
        yield child
        yield from descendants(child)


class ResultDisplay(unittest.TestCase):
    def test_manual_feedback_and_task_state(self):
        db = main.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('insert into jobs values(?,?,?,?,?,?)', JOB)
        db.commit()
        fake = Mock()
        fake.run.side_effect = [BeforeSendError('未找到会话'), BeforeSendError('输入框被占用'),
                                RuntimeError('等待超时'), None]
        original = tk.Tk.mainloop
        seen, errors = [], []

        def loop(root):
            root.geometry('1110x710')
            def press(label):
                next(w for w in descendants(root) if isinstance(w, tk.Button)
                     and w.winfo_ismapped() and str(w.cget('text')).strip().endswith(label)).invoke()
                root.update_idletasks()

            def step():
                try:
                    if not seen:
                        press('续火花')
                        tree = next(w for w in descendants(root) if isinstance(w, ttk.Treeview))
                        tree.selection_set(JOB[0])
                        root.update()  # Let <<TreeviewSelect>> enable the single-task controls.
                        press('测试定位（不发送）')
                        seen.append('start')
                    else:
                        labels = [str(w.cget('text')) for w in descendants(root)
                                  if isinstance(w, tk.Label) and w.winfo_ismapped()]
                        outcome, reason = [('定位失败', '未找到会话'), ('未发出', '输入框被占用'),
                                           ('待核实', '等待超时'), ('已发出', '')][len(seen) - 1]
                        if any(outcome in text and reason in text for text in labels):
                            log = db.execute('select event from logs where event like ? order by rowid desc limit 1',
                                             ('%测试对象%',)).fetchone()[0]
                            self.assertIn(outcome, log)
                            self.assertIn(reason, log)
                            record = db.execute('select s from states where id=?', (JOB[0],)).fetchone()
                            self.assertEqual(record, None if outcome == '定位失败' else (outcome,))
                            tree = next(w for w in descendants(root) if isinstance(w, ttk.Treeview))
                            self.assertGreater(tree.winfo_height(), 80)
                            if record:
                                self.assertEqual(tree.item(JOB[0], 'values')[-1], outcome)
                            seen.append(outcome)
                            if outcome == '已发出':
                                root.quit()
                                return
                            press('立即发送一次')
                    root.after(80, step)
                except Exception as exc:
                    errors.append(exc)
                    root.quit()
            root.after(180, step)
            root.after(8500, root.quit)
            original(root)
            for timer in root.tk.splitlist(root.tk.call('after', 'info')):
                root.after_cancel(timer)
            root.destroy()

        with patch.dict(os.environ, {'SPARKMATE_SMOKE': '0', 'SPARKMATE_WEB_TEST': '0'}), \
                patch.object(main, 'connect', return_value=db), \
                patch.object(main, 'Browser'), patch.object(main, 'Embedded', return_value=fake), \
                patch.object(main, 'probe', return_value=('in', None)), \
                patch.object(main, 'due', return_value=[]), \
                patch('tkinter.messagebox.askyesno', return_value=True), \
                patch.object(tk.Tk, 'mainloop', loop):
            main.main(Path('offline-test-only'))
        if errors:
            raise errors[0]
        self.assertEqual(seen, ['start', '定位失败', '未发出', '待核实', '已发出'])
        self.assertEqual(db.execute('select * from jobs').fetchall(), [JOB])


if __name__ == '__main__':
    unittest.main()
