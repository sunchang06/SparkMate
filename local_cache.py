"""Disposable local cache, separate from jobs, execution history and login profiles."""
from pathlib import Path
import sqlite3
import time
from uuid import uuid4

import contact_cache
import chat_store
import sticker_media

FRIEND_TTL=6*3600
RECENT_TTL=15*60


def _open(path):
    db=sqlite3.connect(path,timeout=.35)
    try:
        db.executescript('''
            PRAGMA secure_delete=ON;
            CREATE TABLE IF NOT EXISTS binding(id INTEGER PRIMARY KEY,profile TEXT,key TEXT);
            CREATE TABLE IF NOT EXISTS recent_stamp(key TEXT PRIMARY KEY,stamp REAL);
        ''')
        contact_cache.init(db)
        chat_store.init(db)
        sticker_media.init(db)
        # Older snapshots silently dropped recovery fractions. Refresh just
        # the sidebar once, keeping all warm contacts and images available.
        if db.execute('PRAGMA user_version').fetchone()[0]==0:
            with db:
                db.execute('UPDATE recent_stamp SET stamp=0')
                db.execute('PRAGMA user_version=1')
        return db
    except Exception:
        db.close()
        raise


class LocalCache:
    def __init__(self,home,offline=False):
        self.home=Path(home)
        self.key=''
        self.persistent=not offline
        try:self.db=_open(':memory:' if offline else self.home/'cache.db')
        except sqlite3.Error:
            self.db=_open(':memory:')
            self.persistent=False
        self.loader=sticker_media.Loader()
        self.generation=0

    def _profile(self):
        # With no visible account id, a continuing verified session can reuse its
        # own data. A replaced WebView profile, sign-out or expiry breaks that link.
        try:
            stat=(self.home/'WebView2').stat()
            return str((stat.st_dev,stat.st_ino,getattr(stat,'st_birthtime_ns',stat.st_ctime_ns)))
        except OSError:return ''

    def bind(self,identity,remembered):
        if self.key and (not identity or identity==self.key):return False
        profile=self._profile()
        saved=self.db.execute('SELECT profile,key FROM binding WHERE id=1').fetchone()
        if not identity and remembered and profile and saved and saved[0]==profile:
            identity=saved[1]
        scope=identity or 'session-'+uuid4().hex
        if scope==self.key:return False
        self.generation+=1
        self.loader.reset()
        self.key=scope
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO binding VALUES(1,?,?)',(profile,scope))
        return True

    def unbind(self,erase=False):
        prev=self.key
        if not prev:
            row=self.db.execute('SELECT key FROM binding WHERE id=1').fetchone()
            prev=row[0] if row else ''
        self.key=''
        self.generation+=1
        self.loader.reset()
        with self.db:self.db.execute('DELETE FROM binding')
        if prev and (erase or prev.startswith('session-')):self.clear(prev)

    def clear(self,key=None):
        self.generation+=1
        self.loader.reset()
        chat_store.clear(self.db,key)
        contact_cache.clear(self.db,key)
        sticker_media.clear(self.db,key)
        with self.db:
            if key:self.db.execute('DELETE FROM recent_stamp WHERE key=?',(key,))
            else:self.db.execute('DELETE FROM recent_stamp')

    def contacts(self):
        info=contact_cache.load(self.db,self.key)
        row=self.db.execute('SELECT stamp FROM recent_stamp WHERE key=?',(self.key,)).fetchone()
        return info,row[0] if row else 0

    def save_contacts(self,friends,recent,details,friends_stamp,recent_stamp):
        if not self.key:return
        if contact_cache.save(self.db,self.key,friends,recent,details,friends_stamp):
            with self.db:self.db.execute('INSERT OR REPLACE INTO recent_stamp VALUES(?,?)',(self.key,recent_stamp))

    def catalog(self):
        return sticker_media.load_catalog(self.db,self.key)

    def start_catalog(self,source,old,web):
        """Strip private sources before a snapshot crosses the local shell bridge."""
        previous={i['id']:i for i in old.get('items',[])}
        partial=source.pop('partial',False)
        replaced={i['id'] for i in source['items'] if i['id'] in previous and i.get('assetKey')
                  and previous[i['id']].get('assetKey') and previous[i['id']]['assetKey']!=i['assetKey']}
        sticker_media.invalidate(self.db,self.key,replaced)
        self.loader.start(source['items'],web,append=partial,replaced=replaced)
        for row in source['items']:
            saved=previous.get(row['id'])
            if not saved or row['id'] in replaced:continue
            if not row.get('image'):row['image']=saved.get('image','')
            if 'animated' in saved:row['animated']=saved['animated']
        if partial:
            # Preserve tab order and full-sync age across a change in one visible group.
            updated={i['id']:i for i in source['items']}
            source['items']=[updated.pop(k,v) for k,v in previous.items()]+list(updated.values())
            source['complete']=bool(old.get('complete'))
            source['partialOnly']=not old.get('synced') or bool(old.get('partialOnly'))
        elif not source['complete']:
            ids={r['id'] for r in source['items']}
            source['items'].extend(v for i,v in previous.items() if i not in ids)
        stamp=old.get('synced',0) if partial or source.get('error') else time.time()
        ready=self.loader.pending or all(r.get('image') for r in source['items'] if r.get('available',True))
        source.update(synced=stamp,fresh=bool(ready and not source.get('error') and not source.get('partialOnly')),
                      revision=old.get('revision',0)+1)
        sticker_media.save_catalog(self.db,self.key,source,stamp)

    def images(self,catalog):
        updates=self.loader.poll()
        if not updates:return None
        changes={}
        accepted=[]
        idx={i['id']:i for i in catalog['items']}
        for identity,pair in updates:
            item=idx.get(identity)
            if not item or not pair:continue
            if item.get('animated') and not pair[1]:continue
            accepted.append((identity,pair))
            item.update(image=sticker_media.uri('png',pair[0]),animated=bool(pair[1]))
            changes[identity]={'image':item['image'],'animated':item['animated']}
        sticker_media.save_pixels(self.db,self.key,accepted)
        if not self.loader.pending and any(not i.get('image') for i in idx.values() if i.get('available',True)):
            catalog['fresh']=False
        catalog['revision']=catalog.get('revision',0)+1
        return dict(changes=changes,revision=catalog['revision'],loading=bool(self.loader.pending))

    def close(self):
        self.loader.close()
        self.db.close()
