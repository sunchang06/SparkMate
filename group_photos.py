"""Off-gate group thumbnails. No signed URL reaches the cache, UI or logs."""
from hashlib import sha256
from queue import Queue, Empty
from threading import Thread
from time import monotonic
from urllib.parse import urlsplit
import conversations
import sticker_media


class GroupPhotos:
    def __init__(self,results):
        self.results=results
        self.jobs=Queue(maxsize=128)
        self.workers=[]
        self.current={}
        self.closed=False

    def enqueue(self,name,src,epoch,known=None):
        if self.closed or not sticker_media.allowed(src) or not isinstance(name,str):return
        key=sha256(urlsplit(src).path.encode('utf-8')).hexdigest()
        if known and known.get('avatar') and known.get('iconKey')==key:return
        old=self.current.get(name)
        if old and old[:2]==(epoch,key) and old[2]>monotonic():return
        if self.jobs.full():return
        self.current[name]=(epoch,key,monotonic()+30)
        self.jobs.put_nowait((name,epoch,key,src))
        if len(self.workers)<2:
            t=Thread(target=self._work,daemon=True,name='sparkmate-group-image')
            self.workers.append(t)
            t.start()

    def _work(self):
        while True:
            item=self.jobs.get()
            if item is None or self.closed:return
            name,epoch,key,src=item
            if self.current.get(name,())[:2]!=(epoch,key):continue
            photo=conversations.download_group_avatar(src)
            if photo and not self.closed:
                self.results.put(('groupPhoto',(name,epoch,key,photo),None))
            del item,src

    def clear(self):
        self.current.clear()
        while not self.jobs.empty():
            try:self.jobs.get_nowait()
            except Empty:break

    def close(self):
        self.closed=True
        self.clear()
        for _ in self.workers:self.jobs.put(None)
