"""A flat image list with the multi-select Listbox interface used by the picker."""
import base64
import binascii
from math import sqrt
import tkinter as tk
from tkinter import ttk


def decode_avatar(master, data):
    """Decode only the small PNG thumbnails returned by the embedded page."""
    if not isinstance(data, str) or not data or len(data) > 65536:
        return None
    core=getattr(master._root(),'spark_core',None)
    raw=core.pixels.get(data) if core else None
    if raw:
        try:
            from PIL import Image, ImageTk
            return ImageTk.PhotoImage(Image.frombytes('RGBA',(36,36),raw),master=master)
        except (ImportError, RuntimeError, ValueError, tk.TclError):
            pass  # Tk can decode the original PNG if Pillow is unavailable.
    try:
        png = base64.b64decode(data, validate=True)
        if not png.startswith(b'\x89PNG\r\n\x1a\n\0\0\0\rIHDR\0\0\0$\0\0\0$'):
            return None
        return tk.PhotoImage(master=master, data=png, format='png')
    except (ValueError, binascii.Error, tk.TclError):
        return None


def _placeholder(master):
    """One shared 36 px transparent icon, drawn with Tk's native image API."""
    image = tk.PhotoImage(master=master, width=36, height=36)
    for y in range(36):
        dy = y - 17.5
        outer = round(18 - sqrt(18**2 - dy**2))
        image.put('#e1edf1', to=(outer, y, 36 - outer, y + 1))
        if 7 <= y < 19:
            edge = round(18 - sqrt(6**2 - (y - 12.5)**2))
        elif 21 <= y < 31:
            edge = max(outer + 2, round(18 - sqrt(11**2 - (y - 31.5)**2)))
        else:
            continue
        image.put('#67909e', to=(edge, y, 36 - edge, y + 1))
    return image


class AvatarList(ttk.Treeview):
    def __init__(self, parent):
        style = ttk.Style(parent)
        style.configure('AvatarList.Treeview', rowheight=48, font=('Microsoft YaHei UI', 11),
                        background='white', fieldbackground='white', foreground='#19384a',
                        borderwidth=0, relief='flat')
        style.map('AvatarList.Treeview', background=[('selected', '#11766e')],
                  foreground=[('selected', 'white')])
        super().__init__(parent, columns=('check',), show='tree', height=6, takefocus=True,
                         style='AvatarList.Treeview', selectmode='none')
        self.column('#0', width=270, minwidth=85)
        self.column('check', width=52, minwidth=52, stretch=False, anchor='center')
        self._rows = []
        self._images = {}
        self._placeholder = _placeholder(self)
        self._cleanup = None
        self.bind('<Button-1>', self._click)
        self.bind('<space>', self._space)
        self.bind('<Up>', lambda e: self._move(-1))
        self.bind('<Down>', lambda e: self._move(1))

    def _photo(self, data):
        if not isinstance(data, str) or not data or len(data) > 65536:
            return None
        if data not in self._images:
            photo = decode_avatar(self, data)
            if photo is None:return None
            self._images[data] = photo
        return data

    def size(self):
        return len(self._rows)

    def _index(self, value):
        return self.size() - 1 if value == 'end' else int(value)

    def _range(self, first, last):
        lo = self._index(first)
        hi = self._index(last) if last is not None else lo
        return slice(max(0, lo), max(0, hi + 1))

    def get(self, first, last=None):
        rows = self._rows[self._range(first, last)]
        if last is None:
            return rows[0][1] if rows else ''
        return tuple(row[1] for row in rows)

    def insert(self, index, text, avatar=None):
        key = self._photo(avatar)
        pos = self.size() if index == 'end' else max(0, min(int(index), self.size()))
        iid = super().insert('', 'end' if pos == self.size() else pos, text='   ' + text,
                             image=self._images.get(key, self._placeholder))
        self._rows.insert(pos, (iid, text, key))
        return iid

    def delete(self, first, last=None):
        span = self._range(first, last)
        rows = self._rows[span]
        if not rows:
            return
        super().delete(*(row[0] for row in rows))
        del self._rows[span]
        # fill() deletes and repopulates synchronously. Reuse the decoded photos
        # during that pass and release every unused reference at the next idle.
        if self._cleanup is None:
            self._cleanup = self.after_idle(self._prune)

    def _prune(self):
        self._cleanup = None
        live = {row[2] for row in self._rows}
        for key in self._images.keys() - live:
            del self._images[key]

    def destroy(self):
        if self._cleanup is not None:
            self.after_cancel(self._cleanup)
        super().destroy()
        self._rows.clear()
        self._images.clear()
        self._placeholder = None

    def curselection(self):
        selected = set(self.selection())
        return tuple(i for i, row in enumerate(self._rows) if row[0] in selected)

    def _mark(self, ids, checked):
        if not ids:
            return
        (self.selection_add if checked else self.selection_remove)(*ids)
        for iid in ids:
            self.set(iid, 'check', '✓' if checked else '')

    def selection_set(self, first, last=None):
        self._mark([row[0] for row in self._rows[self._range(first, last)]], True)

    def selection_clear(self, first, last=None):
        self._mark([row[0] for row in self._rows[self._range(first, last)]], False)

    def _toggle(self, iid):
        self.focus(iid)
        self._mark([iid], iid not in self.selection())
        self.event_generate('<<ListboxSelect>>')

    def _click(self, event):
        self.focus_set()
        iid = self.identify_row(event.y)
        if iid:
            self._toggle(iid)
        return 'break'

    def _space(self, event):
        if self._rows:
            self._toggle(self.focus() or self._rows[0][0])
        return 'break'

    def _move(self, step):
        if self._rows:
            focused = self.focus()
            index = self.index(focused) + step if focused else 0
            iid = self._rows[max(0, min(index, self.size() - 1))][0]
            self.focus(iid)
            self.see(iid)
        return 'break'
