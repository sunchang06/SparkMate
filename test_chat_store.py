"""DPAPI and SQLite checks with synthetic rows and an isolated temporary database."""
from datetime import datetime, timedelta
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import chat_store as store


START = datetime(2026, 6, 15, 9, 18, 23)
ACCOUNT = 'test-only-account-hash-1'
NAME = '测试昵称_只存在于加密片段'
IMAGE = ('data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0l'
         'EQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=')


def row(mid, text='synthetic private message 🔥', **fields):
    return dict({'id':str(mid),'text':text,'time':'09:18','mine':True,'kind':'text'}, **fields)


class FailureTests(unittest.TestCase):
    def test_protection_unavailable_never_writes_plaintext(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        store.init(db)
        with patch.object(store,'_dpapi',side_effect=OSError('unavailable')):
            self.assertFalse(store.save(db,ACCOUNT,NAME,[row(1,image=IMAGE)]))
        self.assertEqual(db.execute('SELECT count(*) FROM chat_cache').fetchone()[0],0)
        self.assertEqual(store.load(db,ACCOUNT,NAME),{'name':NAME,'updated':'','rows':[]})

    def test_no_catch_all_bucket_for_unknown_account_or_missing_id(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        store.init(db)
        with patch.object(store,'_dpapi',side_effect=AssertionError('invalid capture encrypted')):
            for key, name, records in (('',NAME,[row(1)]),(' ',NAME,[row(2)]),(None,NAME,[row(3)]),
                                      (ACCOUNT,'',[row(4)]),(ACCOUNT,NAME,[row(''),row(0),{},None])):
                self.assertFalse(store.save(db,key,name,records))
        self.assertEqual(db.execute('SELECT count(*) FROM chat_cache').fetchone()[0],0)


@unittest.skipUnless(os.name=='nt','Windows DPAPI required')
class EncryptedCacheTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            blob = store._dpapi(b'isolated-test',b'test-context')
        except OSError as exc:
            raise unittest.SkipTest(f'Current Windows sandbox has no DPAPI profile ({exc.errno})') from exc
        if store._dpapi(blob,b'test-context',decrypt=True) != b'isolated-test':
            raise AssertionError('DPAPI failed to round-trip a synthetic sample')

    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        store.init(self.db)

    def save(self, records, at=START, name=NAME, key=ACCOUNT):
        return store.save(self.db,key,name,records,at)

    def get(self, at=START, name=NAME, key=ACCOUNT):
        return store.load(self.db,key,name,at)

    def test_explicit_recall_updates_only_one_thread_and_virtual_scroll_keeps_history(self):
        self.save([row(1),row(2)])
        self.save([row(1)],name='另一个会话')
        self.assertFalse(self.save([row(2)]))
        self.assertTrue(store.save(self.db,ACCOUNT,NAME,[row(1)],START,removed=['1']))
        self.assertEqual(self.get()['rows'],[row(2)])
        self.assertEqual(self.get(name='另一个会话')['rows'],[row(1)])
        self.assertTrue(store.save(self.db,ACCOUNT,NAME,[],START,removed=['2']))
        self.assertFalse(self.get()['rows'])

    def test_disk_contains_only_encrypted_rows_and_hashes(self):
        with tempfile.TemporaryDirectory(prefix='SparkMate-ChatStore-') as folder:
            file = Path(folder)/'isolated.sqlite3'
            records = [row('native-server-id-3987126599999',image=IMAGE,kind='sticker'),
                       row(2,'私信正文不可明文保存',mine=False)]
            db = sqlite3.connect(file)
            try:
                store.init(db)
                self.assertTrue(store.save(db,ACCOUNT,NAME,records))
                self.assertEqual(db.execute('SELECT typeof(payload) FROM chat_cache').fetchone()[0],'blob')
            finally:
                db.close()
            raw = file.read_bytes()
            for private in (ACCOUNT,NAME,IMAGE,records[0]['id'],records[0]['text'],records[1]['text']):
                self.assertNotIn(private.encode('utf-8'),raw)
            db = sqlite3.connect(file)
            try:
                store.init(db)
                self.assertEqual(store.load(db,ACCOUNT,NAME)['rows'],records)
            finally:
                db.close()

    def test_duplicate_screenshots_do_not_write_or_refresh_age(self):
        records = [row(1),row(2,image=IMAGE,kind='photo')]
        self.assertTrue(self.save(records))
        changes = self.db.total_changes
        self.assertFalse(self.save(records+records,START+timedelta(hours=5)))
        self.assertFalse(self.save([row(2,time='',kind='photo')],START+timedelta(days=25)))
        self.assertEqual(self.db.total_changes,changes)
        self.assertEqual(self.get()['updated'],'06-15 09:18:23')
        self.assertEqual(self.get()['rows'],records)
        self.assertFalse(self.get(START+timedelta(days=30))['rows'])

    def test_paging_and_limit_large_server_ids_identical_text_is_not_deduplicated(self):
        start = 18446744073709551900
        self.save([row(start+i) for i in range(150,230)])
        self.save([row(start+i) for i in range(80,165)])
        self.save([row(start+i) for i in range(0,80)])
        self.save([row(start+i) for i in range(225,240)])
        self.assertEqual([r['id'] for r in self.get()['rows']],[str(start+i) for i in range(40,240)])
        self.assertFalse(self.save([row(start+1)]))

    def test_opaque_id_overlap_and_late_thumbnail(self):
        self.save([row(i) for i in ('m-c','m-d','m-e')])
        self.save([row(i) for i in ('m-a','m-b','m-c')])
        self.save([row('m-c',image=IMAGE,kind='photo'),row('m-d'),row('m-e'),row('m-f')])
        records = self.get()['rows']
        self.assertEqual([r['id'] for r in records],['m-a','m-b','m-c','m-d','m-e','m-f'])
        self.assertEqual(records[2]['image'],IMAGE)

    def test_account_and_conversation_isolation_and_scoped_clear(self):
        self.save([row(1)])
        self.save([row(2)],key='other-account')
        self.save([row(3)],name='other-recipient')
        self.assertEqual(self.get(key='other-account')['rows'],[row(2)])
        self.assertEqual(self.get(name='other-recipient')['rows'],[row(3)])
        self.assertFalse(self.get(name='missing')['rows'])
        self.assertEqual(store.clear(self.db,''),0)
        self.assertEqual(store.clear(self.db,ACCOUNT),2)
        self.assertFalse(self.get()['rows'])
        self.assertEqual(self.get(key='other-account')['rows'],[row(2)])
        self.assertEqual(store.clear(self.db),1)

    def test_mixed_age_cache_pruned_even_when_another_chat_is_loaded(self):
        recent = START+timedelta(days=28)
        self.save([row(1)])
        self.save([row(1),row(2)],recent)
        self.save([row(3)],name='other-recipient')
        now = START+timedelta(days=31)
        self.get(now,name='unrelated')
        self.assertEqual(self.db.execute('SELECT count(*) FROM chat_cache').fetchone()[0],1)
        self.assertEqual(self.get(now)['rows'],[row(2)])
        self.assertEqual(self.get(now)['updated'],recent.strftime('%m-%d %H:%M:%S'))

    def test_corrupt_blobs_and_cross_chat_substitution_never_leak_content(self):
        self.save([row(1)])
        self.save([row(2)],name='second')
        self.db.execute('UPDATE chat_cache SET payload=(SELECT payload FROM chat_cache WHERE thread=?) '
                        'WHERE thread=?',(store._thread(ACCOUNT,NAME),store._thread(ACCOUNT,'second')))
        self.assertFalse(self.get(name='second')['rows'])
        self.db.execute('UPDATE chat_cache SET payload=?',(b'corrupt',))
        self.assertFalse(self.get()['rows'])
        self.assertTrue(self.save([row(3)]))
        self.assertEqual(self.get()['rows'],[row(3)])

    def test_transaction_ownership_and_data_uri_only(self):
        self.db.execute('BEGIN')
        self.save([row(1,image='https://example.invalid/secret',extra='unknown'),
                   row(2,image='data:image/svg+xml;base64,PHN2Zz4=')])
        self.assertEqual(self.get()['rows'],[row(1),row(2)])
        self.assertTrue(self.db.in_transaction)
        self.db.rollback()
        self.assertFalse(self.get()['rows'])


if __name__=='__main__':
    unittest.main()
