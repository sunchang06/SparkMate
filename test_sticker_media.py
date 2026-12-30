"""Synthetic image bytes, disposable SQLite files, and no network access."""
import io
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch
from urllib.request import Request

from PIL import Image, features

from local_cache import LocalCache
import sticker_media as media


SOURCE = 'https://images.douyinpic.com/stickers/456.gif?x-expires=123&x-signature=unit-only'
FIRST = (240, 45, 54, 255)
SECOND = (10, 146, 103, 255)


def raster(fmt='PNG', animated=False, first=FIRST, size=(160, 96)):
    """Real encoded files, not renamed PNGs or hard-coded file headers."""
    output = io.BytesIO()
    opts = {'lossless':True} if fmt == 'WEBP' else {}
    if animated:
        opts.update(save_all=True, append_images=[Image.new('RGBA', size, SECOND)],
                    duration=[90, 170], loop=0)
    Image.new('RGBA', size, first).save(output, format=fmt, **opts)
    return output.getvalue()


def source(src=SOURCE, key='s1', image='', title='测试图'):
    return {'complete':True,'items':[
        {'id':key,'group':'测试分组','name':title,'tags':['限定'],
         'available':True,'image':image,'_media':src}]}


def still_colour(raw):
    with Image.open(io.BytesIO(raw)) as img:
        return img.convert('RGBA').getpixel((img.width//2,img.height//2))


class MediaTests(unittest.TestCase):
    def setUp(self):
        self.no_network = self.enterContext(patch.object(
            media,'build_opener',side_effect=AssertionError('network access is disabled')))
        self.addCleanup(self.no_network.assert_not_called)
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='SparkMate-TestImages-')))
        self.cache = self.open_cache()
        self.cache.bind('synthetic-A',False)

    def open_cache(self):
        cache = LocalCache(self.folder)
        self.assertTrue(cache.persistent)
        self.addCleanup(cache.close)
        return cache

    def drain(self, catalog, cache=None, timeout=4):
        cache = cache or self.cache
        end = time.monotonic()+timeout
        updates = []
        while cache.loader.pending:
            if time.monotonic() > end:
                self.fail('Offline image batch did not complete')
            batch = cache.images(catalog)
            if batch:
                updates.append(batch)
            else:
                time.sleep(.005)
        return updates

    def assert_private(self, *objects):
        for value in objects:
            text = json.dumps(value,ensure_ascii=False)
            self.assertNotIn('_media',text)
            self.assertNotIn('x-signature',text)
            self.assertNotIn('douyinpic.com',text)
        for file in self.folder.glob('cache.db*'):
            if not file.is_file():
                continue
            raw = file.read_bytes()
            for private in (b'_media', b'x-signature', b'douyinpic.com', b'unit-only'):
                self.assertNotIn(private,raw,file.name)

    def check_frames(self, fmt):
        raw = raster(fmt,animated=True)
        result = media.prepare(raw)
        self.assertIsNotNone(result)
        thumb,kind,original = result
        self.assertEqual(original,raw)
        self.assertEqual(kind,fmt.lower())
        with Image.open(io.BytesIO(thumb)) as img:
            self.assertEqual(img.format,'PNG')
            self.assertEqual(img.n_frames,1)
            self.assertEqual(img.size,(112,67))
        self.assertEqual(still_colour(thumb),FIRST)
        media.save_pixels(self.cache.db,self.cache.key,[('s1',result)])
        content = media.preview(self.cache.db,self.cache.key,'s1')
        self.assertTrue(content.startswith(f'data:image/{fmt.lower()};base64,'))
        self.assertEqual(media.decode_uri(content),raw)
        with Image.open(io.BytesIO(media.decode_uri(content))) as img:
            self.assertTrue(img.is_animated)
            self.assertEqual(img.n_frames,2)
            for index,colour in enumerate((FIRST,SECOND)):
                img.seek(index)
                self.assertEqual(img.convert('RGBA').getpixel((12,12)),colour)
                if img.info.get('duration') is not None:
                    self.assertEqual(img.info['duration'],(90,170)[index])

    def test_gif_static_thumbnail_and_animated_original(self):
        self.check_frames('GIF')

    def test_apng_static_thumbnail_and_animated_original(self):
        self.check_frames('PNG')

    @unittest.skipUnless(features.check('webp'),'Installed Pillow has no WebP support')
    def test_webp_static_thumbnail_and_animated_original(self):
        self.check_frames('WEBP')

    def test_static_png_and_invalid_or_excessive_inputs(self):
        raw = raster('PNG')
        thumb,kind,original = media.prepare(raw)
        self.assertEqual((kind,original),('',b''))
        self.assertEqual(still_colour(thumb),FIRST)
        for invalid in (b'', b'broken', b'<svg onload="ignored"/>', raster(size=(1,1)),
                        raster(size=(3001,8)), b'x'*(media.MAX_ORIGINAL+1)):
            self.assertIsNone(media.prepare(invalid))
        for bad in ('data:image/svg+xml;base64,PHN2Zz4=', 'data:image/png;base64,%%%',
                    'data:text/plain;base64,dGVzdA==', None, SOURCE):
            self.assertEqual(media.decode_uri(bad),b'')
        media.save_pixels(self.cache.db,self.cache.key,[('s1',(thumb,kind,original))])
        self.assertEqual(media.preview(self.cache.db,self.cache.key,'s1'),'')

    def test_domain_and_redirect_checks_never_open_a_socket(self):
        for src in (SOURCE, 'https://douyinpic.com/a.webp', 'https://img.byteimg.com:443/a.png'):
            self.assertTrue(media.allowed(src),src)
        invalid = ('http://img.douyinpic.com/a.png','https://douyinpic.com.evil.invalid/img',
                   'https://notdouyinpic.com/a.png','https://img.douyinpic.com@bad.invalid/a.png',
                   'https://bad.invalid@img.douyinpic.com/a.png','https://127.0.0.1/sticker',
                   'https://img.douyinpic.com:444/a.png','https://img.douyinpic.com\\@bad.invalid',
                   'file:///sample.png','https://img.douyinpic.com/a\nheader','javascript:alert(1)')
        for src in invalid:
            self.assertFalse(media.allowed(src),src)
            self.assertEqual(media._download(src),b'')
            with self.assertRaises(ValueError):
                media._Redirect().redirect_request(Request(SOURCE),None,302,'Found',{},src)

    def test_incremental_updates_omit_sources_and_restore_after_reopen(self):
        image = raster('GIF',animated=True)
        web = Mock()
        web.cached_image.return_value = image
        catalog = source()
        media.save_catalog(self.cache.db,self.cache.key,catalog)
        self.assert_private(self.cache.catalog())
        self.cache.start_catalog(catalog,{},web)
        self.assert_private(catalog)
        updates = self.drain(catalog)
        web.cached_image.assert_called_once_with(SOURCE)
        self.assertEqual(len(updates),1)
        self.assertFalse(updates[0]['loading'])
        change = updates[0]['changes']['s1']
        self.assertEqual(still_colour(media.decode_uri(change['image'])),FIRST)
        self.assertTrue(change['animated'])
        self.assertNotIn(media.uri('gif',image),json.dumps(updates))
        second = self.open_cache()
        second.bind('synthetic-A',True)
        restored = second.catalog()
        self.assertTrue(restored['fresh'])
        self.assertEqual(restored['items'][0]['image'],change['image'])
        self.assertTrue(restored['items'][0]['animated'])
        self.assert_private(catalog,updates,restored)
        self.assertEqual(media.decode_uri(media.preview(second.db,second.key,'s1')),image)

    def test_eighty_eight_items_update_in_bounded_batches_and_keep_order(self):
        raw = media.uri('png',raster(size=(32,32)))
        ids = [f'emoji-{i}' for i in range(88)]
        catalog = {'items':[source(raw,key=k)['items'][0] for k in ids],'complete':True}
        self.cache.start_catalog(catalog,{},None)
        self.assert_private(catalog)
        updates = self.drain(catalog)
        self.assertGreater(len(updates),1)
        self.assertTrue(all(0 < len(batch['changes']) <= 20 for batch in updates))
        self.assertTrue(all(batch['loading'] for batch in updates[:-1]))
        self.assertFalse(updates[-1]['loading'])
        self.assertEqual([batch['revision'] for batch in updates],list(range(2,len(updates)+2)))
        self.assertCountEqual([key for batch in updates for key in batch['changes']],ids)
        restored = self.cache.catalog()
        self.assertEqual([row['id'] for row in restored['items']],ids)
        self.assertTrue(all(row.get('image') and not row.get('animated') for row in restored['items']))
        self.assert_private(catalog,updates,restored)

    def test_restart_restores_88_posters_and_22_animated_originals_without_network(self):
        rows = []
        for n in range(88):
            animated = n%4 == 0
            fmt = 'GIF' if animated else 'PNG'
            raw = raster(fmt,animated,first=(n+9,45,54,255))
            item = source(media.uri(fmt.lower(),raw),key=f'key-{n}')['items'][0]
            rows.append(dict(item,assetKey=f'asset-{n}',group='A' if n%2 else 'B'))
        catalog = {'complete':True,'items':rows}
        self.cache.start_catalog(catalog,{},None)
        self.drain(catalog,timeout=10)
        self.cache.close()
        reopened = self.open_cache()
        reopened.bind('synthetic-A',True)
        restored = reopened.catalog()
        self.assertTrue(restored['fresh'] and restored['complete'])
        self.assertEqual(len(restored['items']),88)
        self.assertEqual(reopened.loader.pending,0)
        for n,item in enumerate(restored['items']):
            self.assertEqual(item['id'],f'key-{n}')
            self.assertEqual(item['assetKey'],f'asset-{n}')
            self.assertEqual(item['group'],'A' if n%2 else 'B')
            thumb = media.decode_uri(item['image'])
            self.assertEqual(still_colour(thumb),(n+9,45,54,255))
            with Image.open(io.BytesIO(thumb)) as img:
                self.assertEqual(img.n_frames,1)
            raw = media.decode_uri(media.preview(reopened.db,reopened.key,item['id']))
            self.assertEqual(item['animated'],n%4==0)
            self.assertEqual(bool(raw),item['animated'])
            if raw:
                with Image.open(io.BytesIO(raw)) as img:
                    self.assertEqual(img.n_frames,2)
                    self.assertEqual(img.info['duration'],90)
                    img.seek(1)
                    self.assertEqual(img.info['duration'],170)
        self.assert_private(restored)

    def test_live_replacement_of_animation_by_static_survives_restart(self):
        original = source(media.uri('gif',raster('GIF',animated=True)))
        original['items'][0]['assetKey'] = 'old'
        other = source(media.uri('png',raster()),key='other')['items'][0]
        original['items'].append(dict(other,assetKey='unchanged'))
        self.cache.start_catalog(original,{},None)
        self.drain(original)
        self.assertTrue(media.preview(self.cache.db,self.cache.key,'s1'))
        changed = dict(source(media.uri('png',raster(first=SECOND))),partial=True,complete=False)
        changed['items'][0]['assetKey'] = 'replaced'
        self.cache.start_catalog(changed,original,None)
        self.assertFalse(changed['items'][0].get('animated'))
        self.assertFalse(changed['items'][0].get('image'))
        self.assertEqual(media.preview(self.cache.db,self.cache.key,'s1'),'')
        self.assertFalse(self.cache.catalog()['items'][0].get('image'))
        self.drain(changed)
        self.cache.close()
        reopened = self.open_cache()
        reopened.bind('synthetic-A',True)
        restored = reopened.catalog()
        self.assertEqual(restored['synced'],original['synced'])
        self.assertTrue(restored['complete'] and restored['fresh'])
        self.assertEqual([v['assetKey'] for v in restored['items']],['replaced','unchanged'])
        self.assertEqual([still_colour(media.decode_uri(v['image'])) for v in restored['items']],[SECOND,FIRST])
        self.assertFalse(restored['items'][0]['animated'])
        self.assertEqual(media.preview(reopened.db,reopened.key,'s1'),'')
        self.assert_private(restored)

    def test_late_concurrent_downloads_for_one_id_never_replace_latest_pixels(self):
        # Keep two downloads alive until version three has reached disk. Other
        # ids must still finish when the visible group refreshes mid-batch.
        first,second,release = threading.Event(),threading.Event(),threading.Event()
        self.addCleanup(release.set)
        old_gif = raster('GIF',animated=True)
        def delayed(src):
            (first if src==SOURCE else second).set()
            release.wait(5)
            return old_gif
        web = Mock()
        web.cached_image.side_effect = delayed
        initial = source()
        initial['items'][0]['assetKey'] = 'v1'
        for key in ('unrelated-1','unrelated-2'):
            initial['items'].append(source(media.uri('png',raster()),key=key)['items'][0])
        self.cache.start_catalog(initial,{},web)
        self.assertTrue(first.wait(2))
        other = dict(source(SOURCE.replace('456.gif','789.gif')),partial=True,complete=False)
        other['items'][0]['assetKey'] = 'v2'
        self.cache.start_catalog(other,initial,web)
        self.assertTrue(second.wait(2))
        newest = dict(source(media.uri('png',raster(first=SECOND))),partial=True,complete=False)
        newest['items'][0]['assetKey'] = 'v3'
        self.cache.start_catalog(newest,other,web)
        deadline = time.monotonic()+2
        while not newest['items'][0].get('image') and time.monotonic()<deadline:
            self.cache.images(newest)
            time.sleep(.005)
        self.assertEqual(still_colour(media.decode_uri(newest['items'][0]['image'])),SECOND)
        release.set()
        self.drain(newest)
        self.assertEqual(web.cached_image.call_count,2)
        self.assertEqual(self.cache.loader.pending,0)
        for result in (newest,self.cache.catalog()):
            self.assertEqual(result['items'][0]['assetKey'],'v3')
            self.assertEqual([still_colour(media.decode_uri(v['image'])) for v in result['items']],
                             [SECOND,FIRST,FIRST])
            self.assertFalse(result['items'][0]['animated'])
        self.assertEqual(media.preview(self.cache.db,self.cache.key,'s1'),'')
        self.assert_private(newest,self.cache.catalog())

    def test_unloaded_replacement_also_invalidates_inflight_old_pixels(self):
        started,release = threading.Event(),threading.Event()
        self.addCleanup(release.set)
        def delayed(src):
            started.set()
            release.wait(3)
            return raster('GIF',animated=True)
        web = Mock()
        web.cached_image.side_effect = delayed
        old = source()
        old['items'][0]['assetKey'] = 'former-image'
        self.cache.start_catalog(old,{},web)
        self.assertTrue(started.wait(2))
        unloaded = dict(source(''),partial=True,complete=False)
        unloaded['items'][0]['assetKey'] = 'new-but-not-yet-loaded'
        self.cache.start_catalog(unloaded,old,web)
        release.set()
        self.drain(unloaded)
        for catalog in (unloaded,self.cache.catalog()):
            self.assertFalse(catalog['fresh'])
            self.assertFalse(catalog['items'][0].get('image'))
            self.assertFalse(catalog['items'][0].get('animated'))
        self.assertEqual(media.preview(self.cache.db,self.cache.key,'s1'),'')
        loaded = dict(source(media.uri('png',raster(first=SECOND))),partial=True,complete=False)
        loaded['items'][0]['assetKey'] = 'new-but-not-yet-loaded'
        self.cache.start_catalog(loaded,unloaded,None)
        self.drain(loaded)
        restored = self.cache.catalog()
        self.assertEqual(still_colour(media.decode_uri(restored['items'][0]['image'])),SECOND)
        self.assertFalse(restored['items'][0]['animated'])
        self.assert_private(restored)

    def test_first_passive_group_never_claims_entire_catalog_after_restart(self):
        partial = dict(source(media.uri('png',raster())),partial=True,complete=False)
        self.cache.start_catalog(partial,{},None)
        self.drain(partial)
        self.cache.close()
        reopened = self.open_cache()
        reopened.bind('synthetic-A',True)
        restored = reopened.catalog()
        self.assertTrue(restored['partialOnly'])
        self.assertFalse(restored['fresh'] or restored['complete'])
        self.assertEqual(still_colour(media.decode_uri(restored['items'][0]['image'])),FIRST)

    def test_cache_miss_uses_local_download_stub_and_rejects_untrusted_downloads(self):
        web = Mock()
        web.cached_image.side_effect = RuntimeError('renderer cache miss')
        catalog = source()
        catalog['items'].append(source('https://not-douyinpic.com/unsafe.gif',key='untrusted')['items'][0])
        with patch.object(media,'_download',return_value=raster('GIF',animated=True)) as fetch:
            self.cache.start_catalog(catalog,{},web)
            self.drain(catalog)
        web.cached_image.assert_called_once_with(SOURCE)
        fetch.assert_called_once_with(SOURCE)
        self.assertTrue(catalog['items'][0]['animated'])
        self.assertFalse(catalog['items'][1].get('image'))
        self.assert_private(catalog,self.cache.catalog())

    def test_data_uri_repeat_partial_catalog_and_cache_isolation(self):
        primary = source(media.uri('gif',raster('GIF',animated=True)))
        self.cache.start_catalog(primary,{},None)
        self.drain(primary)
        first = self.cache.catalog()
        partial = source(media.uri('png',raster(first=SECOND)),key='s2')
        partial['complete'] = False
        self.cache.start_catalog(partial,first,None)
        self.drain(partial)
        self.assertEqual({r['id'] for r in partial['items']},{'s1','s2'})
        self.assertTrue(media.preview(self.cache.db,self.cache.key,'s1'))
        self.cache.bind('synthetic-B',False)
        self.assertIsNone(self.cache.catalog())
        self.assertEqual(media.preview(self.cache.db,self.cache.key,'s1'),'')
        other = source(media.uri('png',raster(first=SECOND)))
        self.cache.start_catalog(other,{},None)
        self.drain(other)
        self.assertEqual(still_colour(media.decode_uri(self.cache.catalog()['items'][0]['image'])),SECOND)
        self.cache.unbind(erase=True)
        self.assertIsNone(media.load_catalog(self.cache.db,'synthetic-B'))
        self.cache.bind('synthetic-A',True)
        self.assertTrue(media.preview(self.cache.db,self.cache.key,'s1'))
        self.assert_private(self.cache.catalog())

    def test_inflight_old_account_must_not_overwrite_new_account_with_same_id(self):
        blocked,release,finished = threading.Event(),threading.Event(),threading.Event()
        old_raw = raster('GIF',animated=True)
        def delayed(src):
            blocked.set()
            release.wait(3)
            finished.set()
            return old_raw
        self.addCleanup(release.set)
        web = Mock()
        web.cached_image.side_effect = delayed
        old = source()
        self.cache.start_catalog(old,{},web)
        self.assertTrue(blocked.wait(2))
        oldgen = self.cache.loader.generation
        self.cache.bind('synthetic-B',False)
        current = source(media.uri('png',raster(first=SECOND)))
        self.cache.start_catalog(current,{},None)
        release.set()
        self.assertTrue(finished.wait(2))
        # Also cover a result posted immediately before reset but dequeued later.
        self.cache.loader.results.put((oldgen,'s1',media.prepare(old_raw)))
        self.drain(current)
        self.assertIsNone(self.cache.images(current))
        self.assertFalse(current['items'][0]['animated'])
        self.assertEqual(still_colour(media.decode_uri(current['items'][0]['image'])),SECOND)
        self.assertEqual(media.preview(self.cache.db,self.cache.key,'s1'),'')
        self.assert_private(old,current,self.cache.catalog())

    def test_missing_download_still_persists_valid_canvas_fallback(self):
        fallback = media.uri('png',raster())
        catalog = source(image=fallback)
        web = Mock()
        web.cached_image.return_value = b''
        with patch.object(media,'_download',return_value=b''):
            self.cache.start_catalog(catalog,{},web)
            self.drain(catalog)
        restored = self.cache.catalog()
        self.assertTrue(restored['items'][0].get('image'),'Canvas PNG was discarded on a source cache miss')
        self.assertEqual(still_colour(media.decode_uri(restored['items'][0].get('image',''))),FIRST)
        self.assert_private(catalog,restored)

    def test_repeat_public_thumbnail_never_downgrades_cached_animation(self):
        raw = raster('GIF',animated=True)
        result = source(media.uri('gif',raw))
        self.cache.start_catalog(result,{},None)
        self.drain(result)
        copy = self.cache.catalog()
        self.cache.start_catalog(copy,result,None)
        self.drain(copy)
        self.assertTrue(copy['items'][0]['animated'])
        self.assertEqual(media.decode_uri(media.preview(self.cache.db,self.cache.key,'s1')),raw)

    def test_images_missing_after_all_readers_fail_are_not_fresh(self):
        catalog = source()
        with patch.object(media,'_download',return_value=b''):
            self.cache.start_catalog(catalog,{},None)
            self.drain(catalog)
        self.assertFalse(self.cache.catalog()['fresh'])
        self.assertFalse(catalog['fresh'])

    def test_stale_catalog_and_pixels_expire_independently(self):
        now = time.time()
        with patch.object(media.time,'time',return_value=now):
            item = source(media.uri('gif',raster('GIF',animated=True)))
            self.cache.start_catalog(item,{},None)
            self.drain(item)
        with patch.object(media.time,'time',return_value=now+media.CATALOG_TTL+1):
            stale = self.cache.catalog()
            self.assertFalse(stale['fresh'])
            self.assertFalse(stale['complete'])
            self.assertTrue(media.preview(self.cache.db,self.cache.key,'s1'))
        with patch.object(media.time,'time',return_value=now+media.IMAGE_TTL+1):
            media.init(self.cache.db)
            self.assertEqual(media.preview(self.cache.db,self.cache.key,'s1'),'')
            self.assertFalse(self.cache.catalog()['fresh'])

    def test_image_budget_evicts_oldest_items_first(self):
        pair = media.prepare(raster('GIF',animated=True))
        one = len(pair[0])+len(pair[2])
        with patch.object(media,'MAX_CACHE',int(one*2.5)):
            for i in range(3):
                with patch.object(media.time,'time',return_value=1000+i):
                    media.save_pixels(self.cache.db,self.cache.key,[(f's{i}',pair)])
        self.assertFalse(media.preview(self.cache.db,self.cache.key,'s0'))
        self.assertTrue(media.preview(self.cache.db,self.cache.key,'s1'))
        self.assertTrue(media.preview(self.cache.db,self.cache.key,'s2'))


if __name__ == '__main__':
    unittest.main()
