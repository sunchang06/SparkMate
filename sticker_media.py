"""Bounded, account-specific image cache for Douyin's native sticker picker.

Remote picture sources live only in the background reader. The local UI
receives static raster thumbnails and a single original on demand.
"""
import base64
import hashlib
import io
import json
import queue
import re
import threading
import time
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.parse import urlsplit

MAX_ORIGINAL = 5 * 1024 * 1024
MAX_CACHE = 96 * 1024 * 1024
CATALOG_TTL = 6 * 3600
IMAGE_TTL = 7 * 86400
CDNS = ('douyinpic.com','douyincdn.com','douyinstatic.com','byteimg.com','bytecdn.cn',
        'ibytedtos.com','bytegoofy.com','bytescm.com','douyin.com','zjcdn.com',
        'pstatp.com','bytednsdoc.com','byteicdn.com','bytedance.com','bytedance.net',
        'byted-static.com','tos-cn-beijing.volces.com','bytedancecdn.com','bytedanceapi.com')
_DATA = re.compile(r'data:image/(?:gif|webp|png|jpeg|jpg|avif);base64,([A-Za-z0-9+/]+=*)',re.I)


def allowed(src):
    if not isinstance(src,str) or len(src)>8192 or any(ord(c)<=32 for c in src) or '\\' in src:return False
    try:
        u=urlsplit(src)
        return (u.scheme=='https' and not u.username and not u.password and u.port in (None,443)
                and bool(u.hostname) and any(u.hostname==s or u.hostname.endswith('.'+s) for s in CDNS))
    except ValueError:return False


class _Redirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not allowed(newurl):raise ValueError('图片跳转地址不可用')
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def _download(src):
    if not allowed(src):return b''
    # No cookies, account headers or browser storage. Restrict every redirect.
    req=Request(src,headers={'Referer':'https://www.douyin.com/',
        'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36',
        'Accept':'image/webp,image/apng,image/*'})
    with build_opener(_Redirect).open(req,timeout=5) as response:
        if int(response.headers.get('Content-Length',0))>MAX_ORIGINAL:return b''
        raw=response.read(MAX_ORIGINAL+1)
    return raw if len(raw)<=MAX_ORIGINAL else b''


def decode_uri(value):
    if not isinstance(value,str) or len(value)>MAX_ORIGINAL*1.4:return b''
    match=_DATA.fullmatch(value)
    if not match:return b''
    try:return base64.b64decode(match[1],validate=True)
    except ValueError:return b''


def uri(fmt,raw):
    return 'data:image/'+fmt+';base64,'+base64.b64encode(raw).decode('ascii') if raw else ''


def prepare(raw):
    """Make a still first frame; retain original timing/alpha for animated files."""
    if not raw or len(raw)>MAX_ORIGINAL:return None
    try:
        from PIL import Image
        with Image.open(io.BytesIO(raw),formats=['PNG','JPEG','GIF','WEBP','AVIF']) as im:
            if min(im.size)<2 or max(im.size)>3000 or im.width*im.height>4_000_000:return None
            fmt=im.format.lower()
            animated=bool(getattr(im,'is_animated',False)) and fmt in ('png','gif','webp','avif')
            im.seek(0)
            still=im.convert('RGBA')
            still.thumbnail((112,112),Image.Resampling.LANCZOS)
            buf=io.BytesIO()
            still.save(buf,'PNG')
            return buf.getvalue(),fmt if animated else '',raw if animated else b''
    except (OSError,ValueError,KeyError,EOFError,ImportError,TypeError):return None


def _scope(key):
    return hashlib.sha256(key.encode()).hexdigest()


def init(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS sticker_lists(
          scope TEXT PRIMARY KEY,synced REAL NOT NULL,metadata TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sticker_pixels(
          scope TEXT,id TEXT,stamp REAL,thumb BLOB,fmt TEXT,original BLOB,
          PRIMARY KEY(scope,id));
    ''')
    with db:
        db.execute('DELETE FROM sticker_pixels WHERE stamp<?',(time.time()-IMAGE_TTL,))
        db.execute('DELETE FROM sticker_lists WHERE synced<?',(time.time()-30*86400,))


def public_item(item):
    return {k:item[k] for k in ('id','name','group','available','tags','assetKey') if k in item}


def save_catalog(db,key,source,stamp=None):
    if not key or not source.get('items') or source.get('error'):return
    body={'complete':bool(source.get('complete')),'partialOnly':bool(source.get('partialOnly')),
          'items':[public_item(i) for i in source['items']]}
    with db:
        db.execute('INSERT OR REPLACE INTO sticker_lists VALUES(?,?,?)',(_scope(key),stamp or time.time(),
            json.dumps(body,separators=(',',':'),ensure_ascii=False)))


def load_catalog(db,key):
    if not key:return None
    scope=_scope(key)
    row=db.execute('SELECT synced,metadata FROM sticker_lists WHERE scope=?',(scope,)).fetchone()
    if not row:return None
    try:
        ts,body=row[0],json.loads(row[1])
        source={'complete':bool(body['complete']),'partialOnly':bool(body.get('partialOnly')),
                'items':[public_item(i) for i in body['items']],
                'updated':time.strftime('%m-%d %H:%M',time.localtime(ts)), 'synced':ts,'revision':1}
        known={i['id']:i for i in source['items']}
        for i,thumb,fmt in db.execute('SELECT id,thumb,fmt FROM sticker_pixels WHERE scope=?',(scope,)):
            if i in known:known[i].update(image=uri('png',thumb),animated=bool(fmt))
        source['fresh']=not source['partialOnly'] and 0<=time.time()-ts<CATALOG_TTL and all(i.get('image') for i in known.values() if i.get('available',True))
        if not source['fresh']:source['complete']=False
        return source
    except (ValueError,KeyError,TypeError,OverflowError,AttributeError):return None


def save_pixels(db,key,items):
    if not key or not items:return
    scope=_scope(key)
    with db:
        db.executemany('INSERT OR REPLACE INTO sticker_pixels VALUES(?,?,?,?,?,?)',
            [(scope,idx,time.time(),*result) for idx,result in items if result])
        size=db.execute('SELECT coalesce(sum(length(original)+length(thumb)),0) FROM sticker_pixels').fetchone()[0]
        if size>MAX_CACHE:
            for rowid,amount in db.execute('SELECT rowid,length(original)+length(thumb) FROM sticker_pixels ORDER BY stamp').fetchall():
                db.execute('DELETE FROM sticker_pixels WHERE rowid=?',(rowid,))
                size-=amount
                if size<MAX_CACHE*.9:break


def invalidate(db,key,ids):
    if key and ids:
        scope=_scope(key)
        with db:
            db.executemany('DELETE FROM sticker_pixels WHERE scope=? AND id=?',((scope,i) for i in ids))


def preview(db,key,idx):
    if not key or not isinstance(idx,str):return ''
    row=db.execute('SELECT fmt,original FROM sticker_pixels WHERE scope=? AND id=?',(_scope(key),idx)).fetchone()
    if not row or row[0] not in ('png','gif','webp','avif') or len(row[1])>MAX_ORIGINAL:return ''
    return uri(*row)


def clear(db,key=None):
    with db:
        for table in ('sticker_lists','sticker_pixels'):
            if key is None:db.execute('DELETE FROM '+table)
            elif key:db.execute('DELETE FROM '+table+' WHERE scope=?',(_scope(key),))


class Loader:
    """The WebView gate is released before thumbnail work begins."""
    def __init__(self):
        self.generation=0
        self.results=queue.SimpleQueue()
        self.pending=0
        self.jobs=queue.Queue()
        self.workers=[]
        self.closed=False
        self.versions={}

    def reset(self):
        self.generation+=1
        self.versions.clear()
        self.pending=0
        for q in (self.jobs,self.results):
            while not q.empty():
                try:q.get_nowait()
                except queue.Empty:break

    def close(self):
        self.closed=True
        self.reset()
        for _ in self.workers:self.jobs.put(None)

    def start(self,items,web=None,*,append=False,replaced=()):
        if not append:self.reset()
        if self.closed:return
        for idx in replaced:self.versions[idx]=self.versions.get(idx,0)+1
        tasks=[]
        for item in items:
            src=item.pop('_media','')
            if not src and (not item.get('image') or item.get('animated')):continue
            idx=item['id']
            version=self.versions[idx]=self.versions.get(idx,0)+1
            tasks.append((self.generation,(idx,version),src,item.get('image',''),web))
        self.pending+=len(tasks)
        while len(self.workers)<min(len(tasks),5):
            t=threading.Thread(target=self._worker,daemon=True,name='sparkmate-sticker-media')
            self.workers.append(t)
            t.start()
        for task in tasks:self.jobs.put(task)

    def _worker(self):
        while True:
            task=self.jobs.get()
            if task is None:return
            gen,idx,src,fallback,web=task
            if gen!=self.generation:continue
            result=None
            try:
                if src.startswith('data:'):result=prepare(decode_uri(src))
                elif allowed(src):
                    if web:
                        try:
                            raw=web.cached_image(src)
                            if raw:result=prepare(raw)
                        except Exception:pass
                    if not result and gen==self.generation:result=prepare(_download(src))
            except Exception:pass
            if not result and fallback:
                try:result=prepare(decode_uri(fallback))
                except Exception:pass
            if gen==self.generation:self.results.put((gen,idx,result))

    def poll(self,limit=20):
        updates=[]
        while len(updates)<limit:
            try:gen,idx,result=self.results.get_nowait()
            except queue.Empty:break
            if gen!=self.generation:continue
            self.pending=max(0,self.pending-1)
            identity,version=idx
            # An older request may finish after a replacement with the same id.
            updates.append((identity,result if self.versions.get(identity)==version else None))
        return updates
