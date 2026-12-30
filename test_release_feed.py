"""Release metadata tests. Network responses and user data are isolated."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.request import Request

import release_feed as feed


URL = 'https://updates.example.org/download'
NEXT = '%d.0.0' % (feed.version_tuple(feed.VERSION)[0] + 1)


def sample():
    return dict(version=NEXT, url=URL, notes='新版本', notices=[
        dict(id='first', title='公告一', date='2026-01-01', body='公告内容'),
        dict(id='second', title='公告二', date='2026-12-02', body='新公告')])


class ReleaseFormat(unittest.TestCase):
    def test_numeric_versions_and_invalid_fields(self):
        self.assertGreater(feed.version_tuple('1.10.0'), feed.version_tuple('1.9.9'))
        for bad in ('', None, '1.2', '1.2.3.4', '1.000.2', 'v1.0.0', '1.0.1-beta'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                feed.version_tuple(bad)
        row = sample()['notices'][0]
        for invalid in ([], {'version': NEXT}, dict(sample(), url='http://example.org'),
                        dict(sample(), title='a' * 97), dict(sample(), notes='x\x00y'),
                        dict(sample(), notices=[row, row]), dict(sample(), notices=[None]),
                        dict(sample(), notices=[dict(row, id='../id')]),
                        dict(sample(), notices=[dict(row, date='2026-02-30')])):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                feed.clean_feed(invalid)

    def test_url_policy_for_sources_downloads_and_redirects(self):
        for value in ('http://127.0.0.1:8000/feed.json', 'http://[::1]/', 'http://localhost/'):
            self.assertEqual(feed.check_url(value, local=True), value)
            with self.assertRaises(ValueError):
                feed.check_url(value)
        for value in ('file:///x', 'javascript:alert(1)', 'http://example.org',
                      'https://name:password@example.org/', 'https://example.org/#x',
                      'https://example.org:99999/', 'https://example.org/\r\nx'):
            with self.subTest(url=value), self.assertRaises(ValueError):
                feed.check_url(value, local=True)
        with self.assertRaises(ValueError):
            feed.Redirect().redirect_request(Request(URL), None, 302, '', {}, 'http://localhost/')

    @patch.object(feed, 'build_opener')
    def test_http_read_limit_and_utf8_bom(self, opener):
        op = opener.return_value.open
        op.return_value = io.BytesIO(json.dumps(sample()).encode('utf-8-sig'))
        self.assertEqual(feed.fetch(URL), sample())
        self.assertEqual(op.call_args.kwargs['timeout'], 8)
        self.assertEqual(op.call_args.args[0].get_header('Accept'), 'application/json')
        op.return_value = io.BytesIO(b'{}' + b' ' * feed.LIMIT)
        with self.assertRaisesRegex(ValueError, '过大'):
            feed.fetch(URL)


class ReleaseState(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.fetch = self.enterContext(patch.object(feed, 'fetch', return_value=sample()))
        self.store = feed.ReleaseFeed(self.home)

    def test_clean_start_and_corrupt_cache(self):
        initial = self.store.snapshot()
        self.assertEqual(initial['source'], feed.DEFAULT_SOURCE)
        self.assertEqual(initial['version'], feed.VERSION)
        self.assertIsNone(initial['update'])
        self.assertTrue(initial['auto'])
        self.assertTrue(initial['notices'])
        self.store.path.write_text('{not JSON', encoding='utf-8')
        self.assertEqual(feed.ReleaseFeed(self.home).snapshot(), initial)
        for data in ({}, {'source':'', 'auto':False, 'payload':{}}, {'source':'', 'auto':None}):
            self.store.path.write_text(json.dumps(data), encoding='utf-8')
            self.assertEqual(feed.ReleaseFeed(self.home).snapshot(), initial)
        self.fetch.assert_not_called()

    def test_notice_order_content_changes_and_atomic_persistence(self):
        snapshot = self.store.check()
        self.assertEqual([n['id'] for n in snapshot['notices']], ['second', 'first'])
        self.assertEqual(snapshot['unread'], 2)
        self.store.mark_read('second')
        self.assertEqual(feed.ReleaseFeed(self.home).snapshot()['unread'], 1)
        self.store.mark_read(None)
        self.assertEqual(self.store.check()['unread'], 0)
        self.fetch.return_value['notices'][1]['body'] = '已修订'
        self.assertEqual(self.store.check()['unread'], 1)
        self.assertEqual(feed.ReleaseFeed(self.home).snapshot(), self.store.snapshot())
        self.assertFalse(self.store.path.with_suffix('.json.tmp').exists())

    def test_ignore_scope_and_download_recheck(self):
        self.store.check()
        self.assertEqual(self.store.download_url(NEXT), URL)
        with self.assertRaises(ValueError):
            self.store.ignore(feed.VERSION)
        self.store.ignore(NEXT)
        self.assertTrue(feed.ReleaseFeed(self.home).check()['update']['ignored'])
        self.assertFalse(self.store.check(manual=True)['update']['ignored'])
        self.fetch.return_value = dict(sample(), version=feed.VERSION)
        self.assertIsNone(self.store.check()['update'])
        with self.assertRaises(ValueError):
            self.store.download_url(NEXT)

    def test_malformed_or_unreachable_source_retains_last_good_snapshot(self):
        success = self.store.check()
        self.assertTrue(success['checked'])
        for exc, text in ((ValueError('bad JSON'), '格式'), (TimeoutError(), '网络')):
            self.fetch.side_effect = exc
            failed = self.store.check()
            self.assertIn(text, failed['error'])
            for key in ('update', 'notices', 'checked'):
                self.assertEqual(failed[key], success[key])
            self.assertEqual(feed.ReleaseFeed(self.home).snapshot(), success)
        self.fetch.side_effect = None
        self.assertFalse(self.store.check()['error'])

    def test_changed_source_discards_pending_result(self):
        changed = 'https://other.example.org/feed.json'

        def change_during_request(url):
            self.store.configure(changed, True)
            return sample()

        self.fetch.side_effect = change_during_request
        result = self.store.check()
        self.assertEqual(result['source'], changed)
        self.assertFalse(result['checked'])
        self.assertIsNone(result['update'])
        self.assertEqual(feed.ReleaseFeed(self.home).snapshot(), result)

    def test_manual_only_and_bundled_only(self):
        self.store.configure(URL, False)
        self.assertFalse(feed.ReleaseFeed(self.home).check()['auto'])
        self.fetch.assert_not_called()
        self.assertTrue(self.store.check(manual=True)['update'])
        self.fetch.assert_called_once_with(URL)
        self.store.configure('', True)
        self.assertIsNone(self.store.check(manual=True)['update'])
        self.fetch.assert_called_once()
        for url, auto in (('http://example.org', True), (None, False), (URL, 'false')):
            with self.assertRaises(ValueError):
                self.store.configure(url, auto)
        self.assertEqual(feed.ReleaseFeed(self.home).snapshot()['source'], '')


if __name__ == '__main__':
    unittest.main()
