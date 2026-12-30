"""Offline only. The fake page owns the click counter and server receipts."""
import base64
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from playwright.sync_api import sync_playwright

from adapters import MissingSticker
from embedded import BeforeSendError, Embedded
from native_chat import NativeSession
from sticker_catalog import merge_visible, read_catalog, read_visible, send_sticker
from test_douyin_send import PageHost, PAGE


GROUPS = r"""()=>{
 chat.hidden=false;
 messages.style.height='160px';
 const icon=document.querySelector('.messageMsgInputiconAction');
 icon.onclick=()=>{stickers.hidden=!stickers.hidden};
 window.switches=0;window.writes=0;window.selected=[];
 for(const type of ['beforeinput','input','keydown','submit'])window.addEventListener(type,()=>writes++,true);
 document.querySelector('.conversationConversationItemwrapper').onmousedown=()=>switches++;
 stickers.innerHTML='<div class="componentsemojitabPanel" id="grid" style="height:100px;overflow:auto"></div>'+
   '<div class="componentsemojitabBar" role="tablist"><button role=tab>热门</button>'+
   '<button role=tab>我的收藏</button><button role=tab>上新限定</button></div>';
 const canvas=document.createElement('canvas');canvas.width=canvas.height=24;
 const ctx=canvas.getContext('2d');
 window.render=(i)=>{
   grid.innerHTML='';grid.scrollTop=0;
   grid.dataset.total=i===0?'2':'1';
   const names=[['同名','同名'],['珍藏'],['夏日限定']][i];
   names.forEach((name,index)=>{
     const tile=document.createElement('div');
     tile.className='emojiEmojiItememojiItem';tile.dataset.stickerId='entry-'+i+'-'+index;
     ctx.fillStyle=['#FB4010','#FEC400','#42C800'][i];ctx.fillRect(0,0,24,24);
     tile.innerHTML='<div class="emojiEmojiItemimgBox"><img width=32 height=32 src="'+canvas.toDataURL()+'"></div>'+
       '<div class="emojiEmojiItememojiItemDesc">'+name+'</div>'+
       (i===2?'<span class="badge">上新</span><span class="badge">限定</span>':'');
     tile.onclick=()=>{
       clicks++;selected.push(tile.dataset.stickerId);stickers.hidden=true;
       if(scenario==='sent'||scenario==='wrong-id'){
         bubble('101',true,'other');
         const img=messages.querySelector('img');
         img.dataset.stickerId=scenario==='sent'?tile.dataset.stickerId:'other';
         img.src=tile.querySelector('img').src;
       }
     };
     grid.append(tile);
   });
 };
 const tabs=[...stickers.querySelectorAll('[role=tab]')];
 tabs.forEach((button,i)=>button.onclick=()=>{
   tabs.forEach(b=>b.setAttribute('aria-selected',String(b===button)));
   grid.setAttribute('aria-busy','true');
   setTimeout(()=>{render(i);grid.removeAttribute('aria-busy')},45);
 });
 tabs[0].setAttribute('aria-selected','true');render(0);
}"""


class StickerCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        cls.browser = cls.pw.chromium.launch(channel='msedge', headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page()
        self.addCleanup(self.page.close)
        self.page.route('**/*', lambda route: route.abort())
        self.page.set_content(PAGE)
        self.dy = Embedded(PageHost(self.page))
        self.page.evaluate('chat.hidden=false')

    def test_requires_current_chat_and_never_opens_a_person(self):
        self.page.evaluate(GROUPS)
        for change in ('chat.hidden=true', 'chat.hidden=false', 'edit.innerText="草稿"'):
            self.page.evaluate(change)
            result = read_catalog(self.dy, '其他人' if change=='chat.hidden=false' else '小明')
            self.assertFalse(result['complete'])
            self.assertEqual(result['items'], [])
            self.assertIn('error', result)
            self.assertEqual(self.page.evaluate('[switches,writes,clicks,stickers.hidden]'), [0,0,0,True])

    def test_passive_read_never_opens_or_alters_the_picker(self):
        self.page.evaluate(GROUPS)
        self.assertIsNone(read_visible(self.dy, '小明'))
        self.page.evaluate('stickers.hidden=false;grid.scrollTop=6')
        pos = self.page.evaluate('grid.scrollTop')
        first = read_visible(self.dy, '小明')
        self.assertEqual(first['group'], '热门')
        self.assertEqual(len(first['items']), 2)
        self.assertIsNone(read_visible(self.dy, '其他人'))
        self.page.evaluate('grid.setAttribute("aria-busy","true")')
        self.assertIsNone(read_visible(self.dy, '小明'))
        self.page.evaluate('grid.removeAttribute("aria-busy");edit.innerText="草稿"')
        self.assertIsNone(read_visible(self.dy, '小明'))
        self.assertEqual(self.page.evaluate('[switches,writes,clicks,stickers.hidden,grid.scrollTop,edit.innerText]'),
                         [0,0,0,False,pos,'草稿'])

    def test_live_delta_reuses_pixels_and_resolves_available_items(self):
        self.page.evaluate(GROUPS)
        self.page.evaluate('stickers.hidden=false')
        first = read_visible(self.dy, '小明')
        old = merge_visible(first, {})
        old['items'].append(dict(old['items'][0], id='other', group='我的收藏'))
        unchanged = read_visible(self.dy, '小明', old)
        self.assertTrue(all(not i['_media'] and not i['image'] for i in unchanged['items']))
        self.assertIsNone(merge_visible(unchanged, old))
        self.page.evaluate("""()=>{
          grid.firstElementChild.dataset.available='false';
          grid.firstElementChild.insertAdjacentHTML('beforeend','<span class="badge">限定</span>');
          const tile=grid.lastElementChild.cloneNode(true);
          tile.dataset.stickerId='new-id';
          tile.querySelector('.emojiEmojiItememojiItemDesc').innerText='新的表情';
          grid.append(tile);grid.dataset.total=3;
        }""")
        delta = merge_visible(read_visible(self.dy, '小明', old), old)
        self.assertTrue(delta['partial'])
        self.assertFalse(delta['complete'])
        self.assertEqual([i['name'] for i in delta['items']], ['同名','新的表情'])
        self.assertFalse(delta['items'][0]['available'])
        self.assertEqual(delta['items'][0]['tags'], ['限定'])
        self.assertNotIn('_media', delta['items'][0])
        self.assertTrue(delta['items'][1]['_media'].startswith('data:image/png'))
        self.assertEqual(self.page.evaluate('[switches,writes,clicks]'), [0,0,0])

    def test_visible_group_needs_exact_count_for_removal_and_detects_replacement(self):
        self.page.evaluate(GROUPS)
        self.page.evaluate('stickers.hidden=false')
        old = read_visible(self.dy, '小明')
        old['items'].append(dict(old['items'][0], id='other', group='我的收藏'))
        self.page.evaluate('grid.lastElementChild.remove()')
        self.assertIsNone(merge_visible(read_visible(self.dy, '小明', old), old))
        self.page.evaluate('grid.dataset.total="1"')
        delta = merge_visible(read_visible(self.dy, '小明', old), old)
        self.assertEqual([i['id'] for i in delta['items']], [old['items'][1]['id']])
        self.assertFalse(delta['items'][0]['available'])
        self.page.evaluate("""async()=>{
          const c=document.createElement('canvas');c.width=24;c.height=24;
          const img=grid.querySelector('img');img.src=c.toDataURL();await img.decode();
        }""")
        delta = merge_visible(read_visible(self.dy, '小明', old), old)
        self.assertNotEqual(delta['items'][0]['assetKey'],old['items'][0]['assetKey'])
        self.assertTrue(delta['items'][0]['_media'].startswith('data:image/png'))
        self.assertEqual(self.page.evaluate('[switches,writes,clicks]'), [0,0,0])

    def test_full_refresh_does_not_reencode_unchanged_media(self):
        self.page.evaluate(GROUPS)
        old = read_catalog(self.dy, '小明')
        self.assertTrue(old['complete'])
        old['items'][0]['assetKey'] = 'old-digest'
        result = read_catalog(self.dy, '小明', catalog=old)
        self.assertTrue(result['complete'])
        self.assertEqual(len(result['items']),4)
        self.assertTrue(result['items'][0]['_media'])
        self.assertTrue(all(not i['_media'] and not i['image'] for i in result['items'][1:]))
        self.assertEqual(self.page.evaluate('[switches,writes,clicks,stickers.hidden]'), [0,0,0,True])

    def test_cooperative_cancel_drops_partial_rows_and_restores_panel(self):
        self.page.evaluate(GROUPS)
        for cancel in (lambda: True, lambda: self.page.evaluate('!stickers.hidden'),
                       lambda: self.page.evaluate('!!stickers.querySelectorAll("button")[1].matches("[aria-selected=true]")')):
            result = read_catalog(self.dy, '小明', cancel=cancel)
            self.assertEqual(result, {'cancelled':True,'complete':False,'items':[]})
            self.assertEqual(self.page.evaluate('[switches,writes,clicks,stickers.hidden]'), [0,0,0,True])
            self.assertEqual(self.page.locator('button[aria-selected=true]').inner_text(), '热门')

    def test_cross_origin_canvas_keeps_the_sticker_source_only(self):
        # This route serves bytes from the test page itself. No external host
        # receives the request, and there is deliberately no CORS response.
        png = self.page.evaluate("""()=>{
          const c=document.createElement('canvas');c.width=c.height=30;
          c.getContext('2d').fillRect(0,0,30,30);
          return c.toDataURL().split(',')[1];
        }""")
        self.page.route('https://stickers.invalid/**',lambda route:route.fulfill(
            status=200,content_type='image/png',body=base64.b64decode(png)))
        self.page.evaluate("""async()=>{
          stickers.hidden=false;
          const item=stickers.querySelector('.emojiEmojiItememojiItem'),img=item.querySelector('img');
          item.insertAdjacentHTML('afterbegin','<div class="badge"><img src="https://stickers.invalid/badge.png"></div>');
          img.src='https://stickers.invalid/ember.webp?fmt=webp#unused';
          await img.decode();
          window.invalidCanvas=false;
          const c=document.createElement('canvas');c.getContext('2d').drawImage(img,0,0);
          try{c.toDataURL()}catch{window.invalidCanvas=true}
        }""")
        self.assertTrue(self.page.evaluate('invalidCanvas'))
        item=read_catalog(self.dy,'小明')['items'][0]
        self.assertEqual(item['image'],'')
        self.assertEqual(item['_media'],'https://stickers.invalid/ember.webp?fmt=webp')
        self.assertEqual(self.page.evaluate('clicks'),0)

    def test_lazy_spacer_yields_to_animation_and_preserves_original_group(self):
        self.page.evaluate("""async()=>{
          stickers.hidden=false;
          const img=stickers.querySelector('img'),c=document.createElement('canvas');
          c.width=c.height=1;
          img.src=c.toDataURL();
          img.dataset.src='https://stickers.invalid/poster.png';
          img.dataset.gifSrc='//stickers.invalid/animation.gif';
          stickers.firstElementChild.dataset.group='抖音限定';
          await img.decode();
        }""")
        item=read_catalog(self.dy,'小明')['items'][0]
        self.assertEqual(item['_media'],'https://stickers.invalid/animation.gif')
        self.assertEqual(item['group'],'抖音限定')
        self.assertEqual(item['image'],'')
        self.assertEqual(self.page.evaluate('clicks'),0)

    def test_lazy_batch_recovers_sources_without_touching_a_chat(self):
        self.page.evaluate("""()=>{
          stickers.hidden=false;
          const box=stickers.firstElementChild, original=box.firstElementChild;
          for(let i=1;i<88;i++)box.append(original.cloneNode(true));
          for(const [i,el] of [...box.children].entries()){
            el.dataset.stickerId='s'+i;
            el.querySelector('img').removeAttribute('src');
          }
          box.dataset.total='88';
          setTimeout(()=>[...box.children].forEach((el,i)=>{
            el.querySelector('img').dataset.original='https://stickers.invalid/native-'+i+'.webp';
          }),240);
        }""")
        result=read_catalog(self.dy,'小明')
        self.assertEqual(len(result['items']),88)
        self.assertTrue(all(item['_media']==f'https://stickers.invalid/native-{i}.webp'
                            for i,item in enumerate(result['items'])))
        self.assertTrue(result['complete'])
        self.assertEqual(self.page.evaluate('clicks'),0)

    def test_private_media_never_exports_credentials_or_unrelated_sources(self):
        self.page.evaluate("""()=>{
          stickers.hidden=false;
          const box=stickers.firstElementChild, original=box.firstElementChild;
          const bad=['https://alice:password@stickers.invalid/emoji.gif','http://stickers.invalid/item.gif',
            'https://stickers.invalid/item.webp?access_token=sensitive','https://stickers.invalid/item.webp?sessionid=test',
            'https://stickers.invalid/loading.png','data:image/svg+xml;base64,PHN2Zz4=', 'blob:https://stickers.invalid/id'];
          for(const [i,src] of bad.entries()){
            const el=original.cloneNode(true);
            el.dataset.stickerId='safe-'+i;
            el.querySelector('img').src=src;
            box.append(el);
          }
          original.remove();
        }""")
        result=read_catalog(self.dy,'小明')
        self.assertEqual(len(result['items']),7)
        self.assertTrue(all(item['_media']=='' for item in result['items']))
        self.assertEqual(self.page.evaluate('clicks'),0)

    def test_group_images_badges_and_restore_live_chat(self):
        self.page.evaluate(GROUPS)
        session = NativeSession()
        session.open(self.dy, '小明')
        self.addCleanup(session.release, self.dy)
        result = read_catalog(self.dy, '小明')
        self.assertTrue(result['complete'],result.get('error'))
        rows = result['items']
        self.assertEqual([it['group'] for it in rows], ['热门','热门','我的收藏','上新限定'])
        self.assertEqual(len({it['id'] for it in rows}),4)
        self.assertEqual(rows[-1]['tags'], ['上新','限定'])
        self.assertTrue(all(it['image'].startswith('data:image/png;base64,') for it in rows))
        self.assertTrue(all(it['_media'].startswith('data:image/png;base64,') for it in rows))
        self.assertEqual(self.page.evaluate('[switches,writes,clicks,stickers.hidden]'), [0,0,0,True])
        self.assertEqual(self.page.locator('button[aria-selected=true]').inner_text(),'热门')
        self.assertEqual(session.health(self.dy),'ready')

    def test_unnamed_personal_sticker_uses_opaque_stable_key(self):
        self.page.evaluate("""()=>{stickers.hidden=false;
          const tile=document.querySelector('.emojiEmojiItememojiItem');
          tile.dataset.stickerId='custom-12345';
          tile.dataset.e2e='favorite-sticker';tile.className='';
          tile.querySelector('.emojiEmojiItememojiItemDesc')?.remove();
          for(const el of [tile,tile.querySelector('img')]){
            for(const attr of ['title','alt','aria-label','data-sticker-name','data-emoji-name'])
              el.removeAttribute(attr);
          }
        }""")
        item=read_catalog(self.dy,'小明')['items'][0]
        self.assertTrue(item['name'].startswith('自定义表情 '))
        self.assertNotIn('custom-12345',str(item))
        send_sticker(self.dy,'小明',item,test=True)
        self.assertEqual(self.page.evaluate('clicks'),0)

    def test_two_equal_names_require_specific_id_and_group(self):
        self.page.evaluate(GROUPS)
        result = read_catalog(self.dy, '小明')
        item = result['items'][1]
        send_sticker(self.dy,'小明',item,test=True)
        self.assertEqual(self.page.evaluate('[clicks,writes]'),[0,0])
        for bad in ({**item,'id':'wrong'}, {**item,'name':'不一样'}, {**item,'group':'上新限定'}):
            with self.assertRaises((MissingSticker,BeforeSendError)):
                send_sticker(self.dy,'小明',bad)
        self.assertEqual(self.page.evaluate('clicks'),0)
        send_sticker(self.dy,'小明',item)
        self.assertEqual(self.page.evaluate('selected'),['entry-0-1'])

    def test_switches_to_selected_group_and_accepts_only_its_own_new_record(self):
        self.page.evaluate(GROUPS)
        item = read_catalog(self.dy,'小明')['items'][-1]
        send_sticker(self.dy,'小明',item)
        self.assertEqual(self.page.evaluate('selected'),['entry-2-0'])

    def test_missing_proof_does_not_establish_removals_and_explicit_disabled_is_preserved(self):
        self.page.evaluate("""()=>{stickers.hidden=false;
          document.querySelector('.emojiEmojiItememojiItem').setAttribute('aria-disabled','true');
        }""")
        result = read_catalog(self.dy,'小明')
        self.assertFalse(result['complete'])
        self.assertFalse(result['items'][0]['available'])
        self.assertFalse(self.page.evaluate('stickers.hidden'))
        with self.assertRaises(MissingSticker):
            send_sticker(self.dy,'小明',result['items'][0])
        self.assertEqual(self.page.evaluate('clicks'),0)

    def test_duplicate_id_and_late_attachment_stop_before_click(self):
        item = read_catalog(self.dy,'小明')['items'][0]
        self.page.evaluate("""()=>{const el=document.querySelector('.emojiEmojiItememojiItem');
          el.after(el.cloneNode(true));}""")
        with self.assertRaisesRegex(BeforeSendError,'不唯一'):
            send_sticker(self.dy,'小明',item)
        self.page.evaluate("document.querySelectorAll('.emojiEmojiItememojiItem')[1].remove()")
        original = self.dy.evaluate
        def late(script, *args):
            if len(args)>1 and args[1]=='submit':
                self.page.evaluate('''edit.insertAdjacentHTML('beforebegin','<i data-reply-to="501">正在回复</i>')''')
            return original(script,*args)
        with patch.object(self.dy,'evaluate',side_effect=late), self.assertRaisesRegex(BeforeSendError,'草稿'):
            send_sticker(self.dy,'小明',item)
        self.assertEqual(self.page.evaluate('clicks'),0)

    def test_wrong_receipt_even_with_same_pixels_never_retries(self):
        self.page.evaluate(GROUPS)
        item = read_catalog(self.dy,'小明')['items'][0]
        self.page.evaluate("window.scenario='wrong-id'")
        with patch('embedded.CONFIRM_TIMEOUT',.35), self.assertRaisesRegex(RuntimeError,'未确认') as failure:
            send_sticker(self.dy,'小明',item)
        self.assertNotIsInstance(failure.exception,(BeforeSendError,MissingSticker))
        self.assertEqual(self.page.evaluate('clicks'),1)

    def test_changed_title_during_submission_cannot_verify_or_retry(self):
        item = read_catalog(self.dy,'小明')['items'][0]
        self.page.evaluate("""()=>{document.querySelector('.emojiEmojiItemimgBox').onclick=()=>{
          clicks++;document.querySelector('.StackLayoutStackChatHeadertitle').innerText='另一个人';}}""")
        with self.assertRaisesRegex(RuntimeError,'回执') as failure:
            send_sticker(self.dy,'小明',item)
        self.assertNotIsInstance(failure.exception,(BeforeSendError,MissingSticker))
        self.assertEqual(self.page.evaluate('clicks'),1)

    def test_spinner_partial_scroll_and_recycled_rows(self):
        self.page.evaluate("""()=>{
          stickers.hidden=false;
          const grid=stickers.firstElementChild, tile=grid.firstElementChild;
          grid.style='height:74px;overflow-y:auto';grid.dataset.total='3';
          tile.style='height:260px';
          window.movements=0;
          const repaint=()=>{
            movements++;
            const i=Math.min(2,Math.floor(grid.scrollTop/80));
            tile.dataset.stickerId='item-'+i;
            tile.querySelector('.emojiEmojiItememojiItemDesc').innerText='表情 '+i;
          };
          grid.onscroll=repaint;repaint();
        }""")
        result = read_catalog(self.dy,'小明')
        self.assertTrue(result['complete'],result)
        self.assertEqual([i['name'] for i in result['items']],['表情 0','表情 1','表情 2'])
        self.assertEqual(self.page.evaluate('[stickers.firstElementChild.scrollTop,clicks]'),[0,0])
        self.page.evaluate("stickers.firstElementChild.dataset.total='4'")
        self.assertFalse(read_catalog(self.dy,'小明')['complete'])


if __name__ == '__main__':
    unittest.main()
