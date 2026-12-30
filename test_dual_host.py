"""Two real WebView2 controllers, local HTML only, disposable test profiles."""
import json
import os
from pathlib import Path
import queue
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch

from browser import Browser, CHAT_SCALE
from test_browser_host import controller_state
from ui_shell import Shell


def offline_document(key):
    return """<!doctype html><meta charset=utf-8>
      <meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'">
      <title>Offline shell</title><body><script>
      window.onerror=(message)=>document.title=String(message);
      const key = """ + json.dumps(key) + """;
      const bridge = window.chrome.webview;
      bridge.addEventListener('message', e => {
        bridge.postMessage({key, action:'echo', payload:e.data});
      });
      bridge.postMessage({key:'not-the-shell-key', action:'ignore', payload:{}});
      bridge.postMessage({key, action:'ignore', payload:1});
      bridge.postMessage({key, action:'ready', payload:{local:location.href}});
      document.title='posted';
      </script></body>"""


@unittest.skipUnless(os.name == 'nt', 'Requires Windows WebView2')
class DualHostTests(unittest.TestCase):
    def test_two_way_bridge_and_parked_overlay(self):
        flags = ('--disable-background-networking --disable-component-update --disable-sync '
                 '--no-first-run --no-proxy-server --host-resolver-rules="MAP * ~NOTFOUND"')
        folder = Path(self.enterContext(tempfile.TemporaryDirectory(
            prefix='SparkMate-DualHost-',ignore_cleanup_errors=True)))
        self.enterContext(patch.dict(os.environ, {'WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS':flags}))
        self.enterContext(patch('ui_shell.document',side_effect=offline_document))
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        root.overrideredirect(True)
        root.attributes('-alpha',0.0)
        root.geometry('960x610+31000+31000')
        outer = tk.Frame(root)
        outer.pack(fill='both',expand=True)
        first = tk.Frame(root)
        first.place(x=0,y=0,width=320,height=200)
        clip = tk.Frame(root)
        clip.place(x=330,y=85,width=550,height=475)
        overlay = tk.Frame(clip)
        overlay.place(x=0,y=0,relwidth=1,relheight=1)
        root.deiconify()
        root.update_idletasks()

        shell = Shell(outer,folder/'LocalShell')
        chat = Browser(first,folder/'MockChat',mock=True)
        self.addCleanup(shell.close)
        self.addCleanup(chat.close)
        self.assertNotEqual(shell.folder,chat.folder)

        def wait(probe, caption, timeout=12):
            until = time.monotonic()+timeout
            while True:
                root.update()
                if shell.error or chat.error:
                    self.fail(f'{caption}: shell={shell.error!r}, chat={chat.error!r}')
                if probe():
                    return
                if time.monotonic()>=until:
                    self.fail(f'Timed out waiting for {caption}')
                time.sleep(.01)

        def command(host, kind, arg=''):
            # Drive Browser.poll on its creating STA, leaving the message pump
            # running for both WebView2 environments and asynchronous callbacks.
            result = queue.Queue()
            host.pending.put((kind,arg,result))
            wait(lambda:not result.empty(),kind)
            reply = result.get_nowait()
            if isinstance(reply,Exception):
                raise reply
            return json.loads(reply) if kind=='js' else reply

        def expect(action,payload):
            wait(lambda:not shell.commands.empty(),'shell bridge '+action)
            self.assertEqual(shell.commands.get_nowait(),(action,payload))

        def ping(sequence):
            payload = {'n':sequence,'text':'离线界面 🔥','nested':[True, None]}
            shell.emit('snapshot',payload)
            expect('echo',{'event':'snapshot','value':payload})

        self.assertEqual(command(shell,'start'),'ok')
        wait(lambda:command(shell,'js',"document.title==='posted'"),'offline script execution',5)
        expect('ready',{'local':'about:blank'})
        ping(1)
        self.assertEqual(command(chat,'start'),'ok')
        wait(lambda:command(chat,'js',"document.body?.innerText==='Local WebView'"),'mock document')
        self.assertTrue(command(chat,'js',"""(()=>{
          if(location.href!=='about:blank')return false;
          document.body.innerHTML='<textarea id="draft">草稿</textarea>';
          window.original=draft;
          window.chrome.webview.postMessage({action:'ignore',payload:{}});
          return true;
        })()"""))
        shell_id,chat_id = shell.web.value,chat.web.value
        self.assertNotEqual(shell_id,chat_id)
        self.assertEqual(controller_state(shell),(outer.winfo_id(),True,960,610,1.0,shell_id))
        chat.chat_mode = True
        chat.attach(overlay)
        expected = (overlay.winfo_id(),True,round(550*CHAT_SCALE),475,1.1,chat_id)
        wait(lambda:controller_state(chat)==expected,'attach over shell')
        for i, x in enumerate((0,1,0),start=2):
            overlay.place(relx=x,x=0,y=0,relwidth=1,relheight=1)
            wait(lambda:overlay.winfo_x()==x*clip.winfo_width(),'overlay position')
            self.assertTrue(overlay.winfo_ismapped())
            self.assertEqual(controller_state(chat),expected)
            self.assertTrue(command(chat,'js',"original===draft && draft.value==='草稿'"))
            ping(i)
            self.assertEqual(controller_state(shell),(outer.winfo_id(),True,960,610,1.0,shell_id))
        chat.chat_mode = False
        chat.attach(first)
        wait(lambda:controller_state(chat)==(first.winfo_id(),True,320,200,.85,chat_id),'restore mock host')
        clip.place_forget()
        ping(5)
        self.assertTrue(command(chat,'js',"original===draft && draft.value==='草稿'"))
        self.assertTrue(shell.commands.empty())


if __name__ == '__main__':
    unittest.main()
