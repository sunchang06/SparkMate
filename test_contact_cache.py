"""Offline snapshots and synthetic top-nav markup. No persistent browser profile."""
import base64
import os
from pathlib import Path
import sqlite3
import struct
import unittest
from unittest.mock import Mock
import zlib

import contact_cache as cache
from friends import Friends


def png(color=63, side=36, metadata=False):
    def chunk(kind, body):
        return (struct.pack('>I', len(body)) + kind + body +
                struct.pack('>I', zlib.crc32(kind + body)))
    raw = b'\x89PNG\r\n\x1a\n'
    raw += chunk(b'IHDR', struct.pack('>IIBBBBB', side, side, 8, 6, 0, 0, 0))
    if metadata:
        raw += chunk(b'tEXt', b'Comment\x00not-a-contact')
    raw += chunk(b'IDAT', zlib.compress((b'\0' + bytes([color]) * 4 * side) * side))
    return base64.b64encode(raw + chunk(b'IEND', b'')).decode('ascii')


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        cache.init(self.db)
        cache.init(self.db)

    def test_roundtrip_order_privacy_and_invalid_details(self):
        roster = Friends(['小雨', '星⭐', '小雨'], total=3, reason='ignore-this-reason',
                         avatars={'星⭐': png(metadata=True), '小雨': png(11)})
        details = {'星⭐': {'time':'昨天 18:24','preview':'private-preview',
                            'streak':'可恢复 · 64 天','cookie':'private-cookie'},
                   '会话': {'avatar':png(25), 'time':'12/31', 'preview':'another-preview'},
                   '小雨': {'streak':'1', 'time':'09:22', 'avatar':png(19)},
                   '空白': {'time':'another-secret', 'streak':'https://example.invalid'},
                   '移除': {'streak':'5'}}
        recent = ['会话','小雨','星⭐','空白']
        self.assertTrue(cache.save(self.db, 'scope-secret', roster, recent, details, 123.45))
        result = cache.load(self.db, 'scope-secret')
        self.assertIsInstance(result.friends, Friends)
        self.assertEqual(result.friends, roster)
        self.assertEqual(result.friends.total, 3)
        self.assertEqual(result.friends.avatars, {'星⭐':png()})
        self.assertEqual(result.recent, recent)
        self.assertEqual(result.synced, 123.45)
        self.assertEqual(result.details, {'会话':{'time':'12/31','avatar':png(25)},
            '星⭐':{'time':'昨天 18:24','streak':'可恢复 · 64 天','avatar':png()}})
        dump = '\n'.join(self.db.iterdump())
        for unexpected in ('scope-secret','private-preview','another-preview','private-cookie',
                           'another-secret','ignore-this-reason','https://','移除'):
            self.assertNotIn(unexpected, dump)
        self.assertIn('preview', details['星⭐'])

    def test_last_good_photo_uses_only_uninterrupted_unique_matches(self):
        roster = Friends(['甲','乙','丙'], avatars={n:png(i) for i,n in enumerate('甲乙丙')})
        self.assertTrue(cache.save(self.db, 'one', roster, ['甲','乙'], {}))
        second = Friends(['甲','乙'], avatars={'甲':'', '乙':png(side=37)})
        self.assertTrue(cache.save(self.db, 'one', second, ['甲','乙','丙'], {}))
        result = cache.load(self.db, 'one')
        self.assertEqual(result.friends.avatars, {'甲':png(0),'乙':png(1)})
        self.assertNotIn('丙', result.details)
        cache.save(self.db, 'one', second, ['甲','甲','乙'], {'乙':{'avatar':png(99)}})
        result = cache.load(self.db, 'one')
        self.assertEqual(result.recent, ['甲','甲','乙'])
        self.assertEqual(result.friends.avatars, {'乙':png(99)})
        self.assertNotIn('甲', result.details)
        cache.save(self.db, 'one', ['甲'], [], {})
        self.assertEqual(cache.load(self.db, 'one').friends.avatars, {})
        cache.save(self.db, 'one', ['甲','乙'], [], {})
        self.assertEqual(cache.load(self.db, 'one').friends.avatars, {})

    def test_streak_expiry_countdowns(self):
        details = {'甲':{'streak':'3 天后消失'}, '乙':{'streak':'6天后消失'}}
        self.assertTrue(cache.save(self.db, 'k', [], list(details), details))
        self.assertEqual(cache.load(self.db, 'k').details, details)

    def test_rekindling_is_scoped_and_only_safe_fractions_are_cached(self):
        values=['重燃中 1/3','重燃中2／3','恢复中 0 / 3','重燃中 4/3','重燃中 1/0','1/3','聊天记录 1/3']
        names=[str(i) for i in range(len(values))]
        self.assertTrue(cache.save(self.db,'k',[],names,{n:{'streak':v} for n,v in zip(names,values)}))
        self.assertEqual(cache.load(self.db,'k').details,
                         {'0':{'streak':'重燃中 1/3'},'1':{'streak':'重燃中 2/3'},'2':{'streak':'恢复中 0/3'}})

    def test_scope_isolation_empty_and_clear(self):
        self.assertFalse(cache.save(self.db, ' ', ['甲'], [], {}))
        self.assertIsNone(cache.load(self.db, ''))
        cache.save(self.db, 'A', Friends(['甲'], avatars={'甲':png()}), [], {})
        self.assertIsNone(cache.load(self.db, 'B'))
        cache.save(self.db, 'B', ['甲'], [], {})
        self.assertEqual(cache.load(self.db, 'B').friends.avatars, {})
        cache.clear(self.db, '')
        self.assertIsNotNone(cache.load(self.db, 'A'))
        cache.clear(self.db, 'A')
        self.assertIsNone(cache.load(self.db, 'A'))
        self.assertTrue(cache.save(self.db, 'B', [], [], {}, 0))
        self.assertEqual(cache.load(self.db, 'B').synced, 0)
        self.assertEqual(cache.load(self.db, 'B').friends, [])
        cache.clear(self.db)
        self.assertIsNone(cache.load(self.db, 'B'))
        self.assertEqual(self.db.execute('SELECT count(*) FROM contact_photos').fetchone()[0], 0)

    def test_invalid_rows_and_schema_versions_fail_closed(self):
        self.assertFalse(cache.save(self.db, 'k', None, [], {}))
        self.assertFalse(cache.save(self.db, 'k', [], [], {}, float('nan')))
        self.assertFalse(cache.save(self.db, 'k', ['bad\nrow'], [], {}))
        cache.save(self.db, 'k', Friends(['甲'], avatars={'甲':png()}), [], {})
        self.db.execute('UPDATE contact_cache SET version=99')
        self.assertIsNone(cache.load(self.db, 'k'))
        cache.save(self.db, 'k', ['甲'], [], {})
        self.assertEqual(cache.load(self.db, 'k').friends.avatars, {})
        for bad in ('{', 'null', '[]', '{"friends":false,"recent":[],"details":{}}'):
            self.db.execute('UPDATE contact_cache SET payload=?', (bad,))
            self.assertIsNone(cache.load(self.db, 'k'))
        for bad in [png()[:-5]+'AAAAA','invalid',png(1,72),'x'*70000, None]:
            cache.save(self.db, 'k', Friends(['甲'], avatars={'甲':bad}), [], {})
            self.assertEqual(cache.load(self.db, 'k').friends.avatars, {})
        cache.save(self.db, 'k', Friends(['甲'], avatars={'甲':png()}), [], {})
        self.db.execute("UPDATE contact_photos SET png=x'89504e47'")
        self.assertEqual(cache.load(self.db, 'k').friends.avatars, {})

    def test_host_transaction_not_committed_and_write_failure_atomic(self):
        cache.save(self.db, 'k', Friends(['甲'], avatars={'甲':png()}), [], {})
        self.assertFalse(self.db.in_transaction)
        self.db.execute('BEGIN')
        cache.clear(self.db, 'k')
        self.assertTrue(self.db.in_transaction)
        self.db.rollback()
        self.db.execute('''CREATE TRIGGER reject_insert BEFORE INSERT ON contact_cache
                        BEGIN SELECT RAISE(ABORT, 'test failure'); END''')
        self.assertFalse(cache.save(self.db, 'k', ['乙'], [], {}))
        self.assertEqual(cache.load(self.db, 'k').friends.avatars, {'甲':png()})

    def test_unavailable_webview(self):
        dy = Mock()
        dy.evaluate.side_effect = RuntimeError('not ready')
        self.assertEqual(cache.account_key(dy), '')


class AccountKeyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(channel='msedge', headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        from embedded import Embedded
        from test_open_conversation import ReadOnlyHost
        self.page = self.browser.new_page()
        self.addCleanup(self.page.close)
        self.page.route('**/*', lambda route: route.abort())
        self.dy = Embedded(ReadOnlyHost(self.page))

    def key(self, markup):
        self.page.set_content(markup)
        before = self.page.content()
        key = cache.account_key(self.dy)
        self.assertEqual(self.page.content(), before)
        return key

    def test_only_unambiguous_visible_self_link(self):
        a = '<header><a href="/user/MS4w-abc?x=1" data-e2e="user-avatar">测试</a></header>'
        b = '<a href="https://www.douyin.com/user/MS4w-abc/#view"><b data-e2e="top-user-avatar">头像</b></a>'
        key = self.key(a)
        self.assertRegex(key, r'^dy-user-v1:[0-9a-f]{64}$')
        self.assertEqual(self.key(b), key)
        self.assertEqual(self.key(a + b), key)
        self.assertNotEqual(self.key(a.replace('MS4w-abc','other123')), key)
        self.assertEqual(self.key(a + b.replace('MS4w-abc','other123')), '')
        self.assertEqual(self.key(a + '<button data-e2e="login-button">登录</button>'), '')
        self.assertEqual(self.key(a.replace('MS4w-abc', 'self')), '')
        self.assertEqual(self.key(a.replace('/user/', 'https://wrong.invalid/user/')), '')
        for start in ('<article>', '<div class="imContainer">','<div hidden>',
                      '<div aria-hidden="true">','<div style="opacity:0">',
                      '<div style="position:absolute;left:-900px">'):
            self.assertEqual(self.key(start + a + '</div>'), '')

    def test_profile_and_chat_links_do_not_identify_the_owner(self):
        self.assertEqual(self.key('''<header><a href="/user/unknown">作者主页</a></header>
             <a data-e2e="user-avatar" href="/user/other">别人的头像</a>
             <div class="conversation-item"><nav><a href="/user/other">我</a></nav></div>'''), '')
        self.assertTrue(self.key('<nav><a href="/user/abc123">我的主页</a></nav>'))


if __name__ == '__main__':
    unittest.main()
