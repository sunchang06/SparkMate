"""Integration tests for the task list. No network, user files or messaging."""
import base64
import os
from pathlib import Path
from threading import Event
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch

import main
from friends import Friends, Snapshot
from task_ui import Portraits, TaskTable
from test_friend_picker import descendants


def image_data(root, color):
    photo = tk.PhotoImage(master=root, width=36, height=36)
    photo.put(color, to=(0, 0, 36, 36))
    return base64.b64encode(root.tk.call(photo, 'data', '-format', 'png')).decode('ascii')


class TaskUITests(unittest.TestCase):
    def test_portraits_are_scoped_and_replaced(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        portraits = Portraits(root)
        one, two = image_data(root, '#679812'), image_data(root, '#010203')
        portraits.update(Friends(['甲', '乙', '乙', '丙'],
                                 avatars={'甲': one, '乙': two, '丙': 'invalid', '丁': two}))
        for name in ('乙', '丙', '丁'):
            self.assertIs(portraits.get('抖音', name), portraits.fallback)
        self.assertIs(portraits.get('旧平台', '甲'), portraits.fallback)
        self.assertEqual(portraits.get('抖音', '甲').get(18, 18), (103, 152, 18))
        portraits.update(Friends(['甲', '乙'], avatars={'甲': one, '乙': two}))
        group = portraits.group('抖音', ['甲', '乙', '丙', '丁'])
        self.assertEqual(group.width(), 78)
        self.assertEqual(group.get(15, 18), (103, 152, 18))
        self.assertEqual(group.get(36, 18), (1, 2, 3))
        self.assertEqual(group.get(60, 18), portraits.fallback.get(18, 18))
        portraits.update(Friends(['甲'], avatars={'甲': two}))
        self.assertEqual(portraits.row_icon('抖音', '甲', True).get(63, 18), (1, 2, 3))
        self.assertNotIn(one, portraits.decoded)
        portraits.update(None)
        self.assertIs(portraits.get('抖音', '甲'), portraits.fallback)
        self.assertFalse(portraits.decoded or portraits.strip)

    def test_filter_click_save_and_single_edit(self):
        db = main.connect(':memory:')
        self.addCleanup(db.close)
        jobs = [('a', '抖音', '甲', '08:10', '文案甲', '提醒'),
                ('b', '抖音', '乙', '08:20', '文案乙', '提醒'),
                ('c', '抖音', '丙', '08:30', '文案丙', '自动发送'),
                ('d', '旧平台', '甲', '08:40', '文案丁', '提醒')]
        db.executemany('insert into jobs values (?,?,?,?,?,?)', jobs)
        db.commit()
        pics, errors, finished = {}, [], []
        ready = Event()
        original = tk.Tk.mainloop

        def probe(*args):
            ready.wait(4)
            return 'in', Snapshot([], Friends(list(pics), 2, avatars=pics))

        def loop(root):
            root.geometry('1090x650')
            pics.update({'甲': image_data(root, '#123456'), '乙': image_data(root, '#abcdef')})
            ready.set()
            tree = next(w for w in descendants(root) if isinstance(w, TaskTable))

            def button(label, parent=root):
                return next(w for w in descendants(parent) if isinstance(w, (tk.Button, tk.Checkbutton))
                            and w.winfo_ismapped() and w.cget('text') == label)

            def press(label, parent=root):
                button(label, parent).invoke()
                root.update()

            def click(key):
                _, y, _, h = tree.bbox(key)
                for action in ('<ButtonPress-1>', '<ButtonRelease-1>'):
                    tree.event_generate(action, x=22, y=y+h//2)
                root.update()

            def fail(kind, exc, trace):
                errors.append(exc.with_traceback(trace))
                root.quit()

            def check():
                root.update_idletasks()
                if not tree.portraits.by_name or not tree.winfo_ismapped():
                    root.after(100, check)
                    return
                self.assertEqual(tree.get_children(), ('a','b','c'))
                visible={w.cget('text') for w in descendants(root) if isinstance(w,tk.Button) and w.winfo_ismapped()}
                self.assertTrue({'查看消息','刷新好友和会话'} <= visible)
                self.assertFalse({'打开微信','微信','抖音浏览器','登录抖音'} & visible)
                self.assertEqual(button('批量编辑')['state'], 'disabled')
                for key, color in [('a', (18, 52, 86)), ('b', (171, 205, 239)),
                                   ('c', tree.portraits.fallback.get(18, 18))]:
                    self.assertEqual(tree.tk.call(tree.item(key, 'image')[0], 'get', 63, 18), color)
                click('a')
                click('b')
                self.assertEqual(tree.selection(), ('a', 'b'))
                for label in ('编辑', '查看消息', '立即发送一次', '删除任务', '测试定位（不发送）'):
                    self.assertEqual(button(label)['state'], 'disabled')
                press('批量编辑')
                dialog = root.grab_current()
                previews = next(w for w in descendants(dialog) if isinstance(w, ttk.Treeview))
                self.assertEqual(previews.photos, [tree.portraits.get('抖音', n) for n in ('甲','乙')])
                tree.portraits.update(None)
                dialog.refresh_photos()
                self.assertEqual(previews.photos, [tree.portraits.fallback] * 2)
                tree.portraits.update(Friends(list(pics), 2, avatars=pics))
                tree.redraw_icons()
                dialog.refresh_photos()
                self.assertEqual(previews.photos, [tree.portraits.get('抖音', n) for n in ('甲','乙')])
                self.assertEqual(tree.selection(), ('a', 'b'))
                press('取消', dialog)
                self.assertEqual(db.execute('select * from jobs order by id').fetchall(), jobs)
                press('全选')
                self.assertEqual(len(tree.selection()), 3)
                search = next(w for w in descendants(root) if type(w) == ttk.Entry and w.winfo_ismapped())
                mode = next(w for w in descendants(root) if isinstance(w, ttk.Combobox) and w.winfo_ismapped())
                search.insert(0, '抖音')
                mode.set('提醒')
                root.update()
                self.assertEqual(tree.selection(), ('a','b'))
                press('取消全选')
                self.assertFalse(tree.selection())
                press('全选')
                self.assertEqual(tree.selection(), ('a','b'))
                press('批量编辑')
                dialog = root.grab_current()
                press('执行方式', dialog)
                next(w for w in descendants(dialog) if isinstance(w, ttk.Combobox)).set('暂停')
                press('应用修改', dialog)
                self.assertFalse(tree.get_children() or tree.selection())
                expected = [(*j[:-1], '暂停') for j in jobs[:2]] + jobs[2:]
                self.assertEqual(db.execute('select * from jobs order by id').fetchall(), expected)
                mode.set('全部方式')
                search.delete(0, 'end')
                root.update()
                tree.selection_set('b')
                root.update()
                press('编辑')
                self.assertEqual(tree.selection(), ('b',))
                self.assertTrue(any(isinstance(w, tk.Label) and w.winfo_ismapped()
                                    and getattr(w, 'photo', None) is tree.portraits.get('抖音', '乙')
                                    for w in descendants(root)))
                self.assertEqual(button('保存修改')['state'], 'normal')
                click('a')
                self.assertEqual(button('保存修改')['state'], 'disabled')
                self.assertGreater(tree.winfo_height(), 120)
                finished.append(True)
                root.quit()
            root.report_callback_exception = fail
            root.after(700, check)
            root.after(5500, root.quit)
            original(root)
            for timer in root.tk.splitlist(root.tk.call('after', 'info')):
                root.after_cancel(timer)
            root.destroy()

        with patch.dict(os.environ, {'SPARKMATE_SMOKE': '0', 'SPARKMATE_WEB_TEST': '0'}), patch.object(main, 'connect', return_value=db), \
                patch.object(main, 'Browser'), patch.object(main, 'Embedded') as embedded, \
                patch.object(main, 'probe', probe), \
                patch.object(main, 'due', return_value=[]), patch.object(tk.Tk, 'mainloop', loop), \
                patch('tkinter.messagebox.askyesno', return_value=True) as confirm, \
                patch('tkinter.messagebox.showwarning') as warning:
            main.main(Path('offline-test-only'))
        if errors:
            raise errors[0]
        self.assertTrue(finished)
        confirm.assert_called_once()
        warning.assert_not_called()
        embedded.return_value.run.assert_not_called()


if __name__ == '__main__':
    unittest.main()
