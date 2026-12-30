"""Native, offline WebView2 reparenting check with a disposable profile.

No global input, external web pages, login sessions or user data are used.
"""
import ctypes as C
import os
from pathlib import Path
import queue
import tempfile
import threading
import time
import tkinter as tk
import unittest
from unittest.mock import patch

from browser import Browser, P, I, RECT, CHAT_SCALE, call


def controller_state(host):
    """Read the native COM values, not Browser's layout caches."""
    parent, visible, bounds, zoom = P(), I(), RECT(), C.c_double()
    for slot, value in ((21, parent), (3, visible), (5, bounds), (7, zoom)):
        call(host.ctrl, slot, [C.POINTER(type(value))], C.byref(value))
    return (parent.value, bool(visible.value), bounds.right - bounds.left,
            bounds.bottom - bounds.top, round(zoom.value, 2), host.web.value)


@unittest.skipUnless(os.name == 'nt', 'Windows WebView2 required')
class BrowserHostTests(unittest.TestCase):
    def test_switch_frames_while_creating_and_after_navigation(self):
        args = ('--disable-background-networking --disable-component-update --disable-sync '
                '--no-first-run --no-proxy-server --host-resolver-rules="MAP * ~NOTFOUND"')
        self.enterContext(patch.dict(os.environ, {'WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS': args}))
        folder = self.enterContext(tempfile.TemporaryDirectory(
            prefix='SparkMate-Host-', ignore_cleanup_errors=True))
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        login = tk.Toplevel(root)
        login.withdraw()
        for wnd, size in ((root, '850x580'), (login, '680x480')):
            wnd.overrideredirect(True)
            wnd.attributes('-alpha', 0.0)
            wnd.geometry(size + '+31000+31000')
        first = tk.Frame(login)
        first.pack(fill='both', expand=True)
        second = tk.Frame(root, width=395)
        second.pack(side='right', fill='y')
        root.deiconify()
        login.deiconify()
        root.update_idletasks()

        host = Browser(first, Path(folder) / 'OfflineView', mock=True)
        self.addCleanup(host.close)
        host.attach(second)
        self.assertIs(host.f, second)
        host.attach(first)
        self.assertIsNone(host.ctrl)
        def switch_while_starting():
            if host.parent_hwnd is None:
                root.after(2,switch_while_starting)
                return
            # Always reparent from a Tk event, never from a COM callback.
            host.chat_mode = True
            host.attach(second)
        root.after(5,switch_while_starting)
        errors, finished = [], []
        def ui(fn):
            result = queue.Queue()
            def call_and_answer():
                try:
                    result.put((True, fn()))
                except Exception as exc:
                    result.put((False, exc))
            root.after(0, call_and_answer)
            ok, val = result.get(timeout=6)
            if not ok:
                raise val
            return val

        def eventually(probe, timeout=6):
            end = time.monotonic() + timeout
            while not probe():
                if time.monotonic() > end:
                    self.fail('Timed out waiting for local WebView2 state')
                time.sleep(.05)

        def verify(frame, chat, mapped=True):
            def inspect():
                if host.error:
                    raise RuntimeError(host.error)
                w, h = frame.winfo_width(), frame.winfo_height()
                dim = (round(w*CHAT_SCALE) if chat else w, h) if mapped else (1000, 640)
                actual = controller_state(host)
                expected = (frame.winfo_id(), mapped, *dim, 1.1 if chat else .85, web)
                return actual == expected
            eventually(lambda: ui(inspect))

        def move(frame, chat):
            host.chat_mode = chat
            host.attach(frame)
            parent, visible, *_ = controller_state(host)
            self.assertEqual(parent, frame.winfo_id())
            self.assertFalse(visible)
            self.assertIsNone(host.dim)

        def validate():
            nonlocal web
            try:
                with self.assertRaisesRegex(RuntimeError, '主线程'):
                    host.attach(first)
                host.request('start')
                js = lambda script: host.request('js', script)
                eventually(lambda: js("document.body?.innerText === 'Local WebView'"))
                web = ui(lambda: host.web.value)
                self.assertTrue(web)
                verify(second, True)
                self.assertTrue(js("""(() => {
                   const csp=document.createElement('meta');
                   csp.httpEquiv='Content-Security-Policy';
                   csp.content="default-src 'none'";
                   document.head.append(csp);
                   document.body.innerHTML='<textarea id="edit"></textarea>';
                   window.saved=edit;
                   window.edits=0;
                   edit.oninput=()=>window.edits++;
                   edit.focus();
                   return location.href==='about:blank' && document.activeElement===edit;
                })()"""))
                host.request('text', '离线测试')
                self.assertEqual(js('edit.value'), '离线测试')
                ui(lambda: move(first, False))
                verify(first, False)
                self.assertTrue(js("window.saved===edit && edit.value==='离线测试'"))
                ui(login.withdraw)
                verify(first, False, False)
                ui(lambda: move(second, True))
                verify(second, True)
                ui(lambda: second.configure(width=432))
                eventually(lambda: ui(lambda: second.winfo_width()==432))
                verify(second, True)
                js('edit.focus();edit.setSelectionRange(edit.value.length,edit.value.length);true')
                host.request('text', '继续')
                self.assertEqual(js('[saved===edit,edit.value,edits]'), [True,'离线测试继续',2])
                ui(lambda: move(first, False))
                verify(first, False, False)
                ui(second.destroy)
                ui(login.deiconify)
                verify(first, False)
                self.assertTrue(js('saved===edit'))
                finished.append(True)
            except Exception as exc:
                errors.append(exc)
            finally:
                root.after(0,root.quit)

        web = None
        root.after(10, lambda: threading.Thread(target=validate,daemon=True).start())
        timeout = root.after(45000, root.quit)
        root.mainloop()
        root.after_cancel(timeout)
        if errors:
            raise errors[0]
        self.assertTrue(finished, 'native controller test timed out')


if __name__ == '__main__':
    unittest.main()
