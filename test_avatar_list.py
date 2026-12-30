"""Offline UI tests with synthetic local Tk images. No browser, DB, or accounts."""
import base64
import gc
import tkinter as tk
from tkinter import ttk
import unittest

from avatar_list import AvatarList


class AvatarListTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.root.geometry('420x250+10+10')
        ttk.Style(self.root).theme_use('clam')
        self.box = AvatarList(self.root)
        self.bar = ttk.Scrollbar(self.root, command=self.box.yview)
        self.box.configure(yscrollcommand=self.bar.set)
        self.bar.pack(side='right', fill='y')
        self.box.pack(fill='both', expand=True)
        self.root.update()

    def picture(self, color):
        image = tk.PhotoImage(master=self.root, width=36, height=36)
        image.put(color, to=(0, 0, 36, 36))
        png = self.root.tk.call(image, 'data', '-format', 'png')
        return base64.b64encode(png).decode('ascii')

    def row_image(self, index):
        item = self.box.get_children()[index]
        return str(self.box.item(item, 'image')[0])

    def test_avatar_and_fallback_survive_redraw(self):
        avatar = self.picture('#11766e')
        self.box.insert('end', '测试甲', avatar=avatar)
        self.box.insert('end', '测试乙', avatar)
        self.box.insert('end', '测试丙')
        self.box.insert('end', '测试丁', 'bad data')
        self.root.update()
        gc.collect()
        photo, duplicate, placeholder, invalid = map(self.row_image, range(4))
        self.assertEqual(photo, duplicate)
        self.assertEqual(placeholder, invalid)
        self.assertNotEqual(photo, placeholder)
        for key in (photo, placeholder):
            self.assertEqual(self.root.tk.call('image', 'width', key), 36)
            self.assertEqual(self.root.tk.call('image', 'height', key), 36)
        self.assertTrue(self.root.tk.call(placeholder, 'transparency', 'get', 0, 0))
        self.assertFalse(self.root.tk.call(placeholder, 'transparency', 'get', 18, 18))
        self.assertEqual(self.box.bbox(self.box.get_children()[0])[3], 48)
        self.assertEqual(self.box.get(0, 'end'), ('测试甲', '测试乙', '测试丙', '测试丁'))

    def test_listbox_api_and_multiselect(self):
        self.assertEqual(self.box.get(0, 'end'), ())
        self.box.selection_clear(0, 'end')
        self.box.delete(0, 'end')
        for text in ('甲', '乙', '丙'):
            self.box.insert('end', text)
        self.box.selection_set('end')
        self.box.selection_set(0)
        self.assertEqual(self.box.curselection(), (0, 2))
        self.assertEqual(self.box.get(1), '乙')
        self.box.selection_clear(0)
        self.assertEqual(self.box.curselection(), (2,))
        self.box.selection_clear(0, 'end')
        self.assertEqual(self.box.curselection(), ())
        self.box.delete(0, 'end')
        self.assertEqual(self.box.size(), 0)

    def test_click_space_and_return(self):
        events = []
        self.box.bind('<<ListboxSelect>>', lambda e: events.append(e.widget.curselection()))
        self.box.bind('<Return>', lambda e: events.append('confirm'))
        for i in range(3):
            self.box.insert('end', '对象' + str(i))
        self.root.update()
        for i in (0, 1, 0):
            _, y, _, h = self.box.bbox(self.box.get_children()[i])
            self.box.event_generate('<ButtonPress-1>', x=35, y=y + h // 2)
            self.box.event_generate('<ButtonRelease-1>', x=35, y=y + h // 2)
            self.root.update()
        self.assertEqual(events, [(0,), (0, 1), (1,)])
        self.box.focus_force()
        self.root.update()
        for key in ('<space>', '<Down>', '<space>', '<Return>'):
            self.box.event_generate(key)
            self.root.update()
        self.assertEqual(events[3:], [(0, 1), (0,), 'confirm'])

    def test_scroll_redraw_and_release(self):
        avatar = self.picture('#c4746a')
        existing = set(self.root.image_names())
        for _ in range(3):
            self.box.delete(0, 'end')
            for i in range(500):
                self.box.insert('end', '对象' + str(i), avatar)
            self.root.update()
            self.assertEqual(len(set(self.root.image_names()) - existing), 1)
            self.box.yview_moveto(.5)
            self.root.update()
            self.assertAlmostEqual(self.box.yview()[0], .5, places=2)
            self.assertEqual(self.box.yview(), self.bar.get())
        self.box.delete(0, 'end')
        self.root.update()
        gc.collect()
        self.assertEqual(set(self.root.image_names()), existing)


if __name__ == '__main__':
    unittest.main()
