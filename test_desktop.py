"""Exercise the full application with disposable profiles and a memory-only task store."""
from collections import Counter
from datetime import datetime
import json
import os
from pathlib import Path
import queue
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch
from desktop import Desktop
import logbook
import presets
import task_service as svc


class DesktopBridge(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {'WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS':
            '--disable-background-networking --disable-component-update --disable-sync '
            '--no-first-run --no-proxy-server --host-resolver-rules="MAP * ~NOTFOUND"'}))
        self.root=tk.Tk()
        self.root.attributes('-alpha',0)
        self.root.overrideredirect(True)
        home=Path(self.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=True)))
        self.app=Desktop(self.root,home,offline=True)
        self.addCleanup(self.app.close,True)
        self.enterContext(patch('desktop.messagebox.showerror',side_effect=AssertionError))
        self.root.geometry('1360x860+31000+31000')
        self.root.update_idletasks()
        self.wait(lambda:self.app.ready)
        self.app.friends=['橘子汽水','小满','北辰']
        self.app.recent=self.app.friends[:]
        self.app.state='in'
        self.app.publish()
        self.wait(lambda:self.js("!!document.querySelector('.watch')"))

    def wait(self,fn,timeout=10):
        until=time.monotonic()+timeout
        while time.monotonic()<until:
            self.root.update()
            if self.app.shell.error:self.fail(self.app.shell.error)
            if fn():return
            time.sleep(.012)
        self.fail('offline UI timed out')

    def js(self,expr):
        out=queue.Queue()
        self.app.shell.pending.put(('js',expr,out))
        self.wait(lambda:not out.empty())
        r=out.get()
        if isinstance(r,Exception):raise r
        return json.loads(r)

    def click(self,selector):
        self.assertTrue(self.js("(()=>{const e=document.querySelector("+json.dumps(selector)+");if(!e||e.disabled)return false;e.click();return true})()"),selector)

    def test_offline_end_to_end(self):
        self.assertTrue(self.js("document.body.innerText.includes('已登录')"))
        self.click('[data-key=presets]')
        self.click('[data-pr=create]')
        self.js("send('savePreset',{title:'问候组',items:[{type:'text',text:'早安'},{type:'text',text:'今天也要开心'}]})")
        self.wait(lambda:len(presets.list_all(self.app.db))==2)
        self.wait(lambda:self.js("document.body.innerText.includes('问候组')"))
        self.click('[data-key=tasks]')
        self.click('[data-act=create]')
        self.click('[data-ct=choose]')
        self.click('[data-ct=all]')
        self.click('[data-ct=confirm]')
        self.js("(()=>{const el=document.querySelector('#ct-time');el.value='21:15';el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}))})()")
        self.click('[data-ct=save]')
        self.wait(lambda:len(svc.schedule(self.app.db))==3)
        self.wait(lambda:self.js("document.querySelectorAll('.trow').length===3"))
        self.assertEqual({j['hm'] for j in svc.schedule(self.app.db)},{'21:15'})
        self.click('[data-act=all]')
        self.click('.footer [data-act=edit]')
        self.click('[data-field=hm]')
        self.js("(()=>{const el=document.querySelector('[data-mod=hm]');el.value='21:56';el.dispatchEvent(new Event('input',{bubbles:true}))})()")
        self.click('[data-act=apply]')
        self.wait(lambda:{j['hm'] for j in svc.schedule(self.app.db)}=={'21:56'})
        self.wait(lambda:self.js("!document.querySelector('.editbody')"))
        self.click('[data-act=toggle]')
        self.assertEqual(self.js("document.querySelectorAll('.conv').length"),3)
        self.click('.conv')
        self.wait(lambda:self.js("document.body.innerText.includes('离线预览不连接抖音')"))
        self.click('[data-key=logs]')
        self.wait(lambda:self.js("!!document.querySelector('[data-log=export]')"))
        self.click('[data-key=settings]')
        self.assertTrue(self.js("!!document.querySelector('#pref-primary')"))
        self.assertFalse(self.app.logged_error)
        self.assertEqual(self.app.db.execute('SELECT COUNT(*) FROM history').fetchone()[0],0)
        self.assertFalse(self.app.web.busy)
        self.assertFalse(self.app.core.running)

    def test_encrypted_history_is_shown_only_for_requested_chat(self):
        import chat_store
        a=self.app
        a.cache.bind('offline-test',False)
        a.publish()
        sample=[{'id':'51','text':'会议改到下午 <b>三点</b>','mine':False,'time':'10:25'},
                {'id':'52','text':'好的','mine':True,'time':'10:27'}]
        self.assertTrue(chat_store.save(a.cache.db,a.cache.key,'橘子汽水',sample))
        self.click('[data-key=tasks]')
        self.click('[data-act=toggle]')
        self.click('.conv')
        self.wait(lambda:self.js("document.querySelectorAll('.hc-line').length===2"))
        self.assertEqual(self.js("document.querySelector('.hc-bubble').innerText"),sample[0]['text'])
        self.assertEqual(self.js("document.querySelectorAll('.hc-bubble b').length"),0)
        self.click('[data-act=history]')
        self.wait(lambda:self.js("!!document.querySelector('[data-act=live]')"))
        self.click('[data-act=list]')
        self.click('.conv[data-key=小满]')
        a.emit('chatCache',{'name':'橘子汽水','rows':sample})
        self.wait(lambda:self.js("document.body.innerText.includes('离线预览不连接抖音')"))
        self.assertFalse(self.js("document.body.innerText.includes('会议改到下午')"))
        self.assertFalse(a.web.busy)
        self.assertFalse(a.logged_error)

    def test_picker_thumbnail_and_hover_over_real_webview_bridge(self):
        import sticker_media
        try:from test_sticker_media import raster
        except ImportError:self.skipTest('Pillow required for raster fixture')
        a=self.app
        a.cache.bind('offline-test',False)
        source={'complete':True,'items':[{'id':'gif-1','name':'动态示例','group':'我的表情','available':True,
                  '_media':sticker_media.uri('gif',raster('GIF',animated=True))}]}
        a.finish('catalog',('橘子汽水',source),None)
        self.wait(lambda:not a.cache.loader.pending)
        self.assertNotIn('_media',a.snapshot()['catalog']['items'][0])
        self.click('[data-key=presets]')
        self.click('[data-pr=create]')
        self.click('[data-pr=addSticker]')
        self.wait(lambda:self.js("!!document.querySelector('[data-preview-id=gif-1] img')?.naturalWidth"))
        self.js("window.box=document.querySelector('[data-preview-id=gif-1]');box.dispatchEvent(new PointerEvent('pointerover',{bubbles:true}));box.dispatchEvent(new MouseEvent('mouseover',{bubbles:true}))")
        self.wait(lambda:self.js("box.querySelector('img').src.startsWith('data:image/gif;')"),4)
        self.js("box.dispatchEvent(new PointerEvent('pointerout',{bubbles:true}));box.dispatchEvent(new MouseEvent('mouseout',{bubbles:true}))")
        self.wait(lambda:self.js("box.querySelector('img').src.startsWith('data:image/png;')"),3)
        self.assertFalse(a.web.busy)
        self.assertFalse(a.logged_error)


if __name__=='__main__':unittest.main()
