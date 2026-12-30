"""Go scheduler and image worker. No contact names, messages or credentials on IPC."""
import base64
from collections import OrderedDict
import json
import os
from pathlib import Path
import queue
import subprocess
import threading
import time

BINARY=Path(__file__).resolve().parent/'go_core'/'sparkcore.exe'


class RuntimeCore:
    def __init__(self, enabled=True, binary=BINARY):
        self.process=None
        self.ready=threading.Event()
        self.stopped=threading.Event()
        self.generation=0
        self.plan=None
        self.schedule=queue.Queue()
        self.to_decode=queue.Queue(maxsize=16)
        self.events=queue.Queue()
        self.wake=threading.Event()
        self.serial=0
        self.pending={}
        self.ongoing=set()
        self.pixels=OrderedDict()
        self.seen=None
        self.check_after=0.
        if not enabled:return
        try:
            self.process=subprocess.Popen([str(binary)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        except OSError:return
        self.reader=threading.Thread(target=self._read,daemon=True)
        self.writer=threading.Thread(target=self._write,daemon=True)
        self.reader.start()
        self.writer.start()

    @property
    def running(self):
        return self.ready.is_set() and not self.stopped.is_set()

    def _read(self):
        try:
            for raw in self.process.stdout:
                data=json.loads(raw)
                if data.get('event')=='ready':self.ready.set()
                else:self.events.put(data)
        except (ValueError,OSError,AttributeError):pass
        finally:
            self.stopped.set()
            self.wake.set()

    def _write(self):
        try:
            while not self.stopped.is_set():
                self.wake.wait()
                self.wake.clear()
                while not self.stopped.is_set():
                    try:req=self.schedule.get_nowait()
                    except queue.Empty:
                        try:req=self.to_decode.get_nowait()
                        except queue.Empty:break
                    self.process.stdin.write(json.dumps(req,separators=(',',':')).encode()+b'\n')
                    self.process.stdin.flush()
        except (OSError,ValueError):pass
        finally:
            self.stopped.set()
            try:self.process.stdin.close()
            except OSError:pass

    def load_schedule(self, pairs):
        if not self.process or self.stopped.is_set():return
        plan=tuple(pairs)
        if self.plan==plan:return
        self.plan=plan
        self.generation+=1
        self.seen=None
        self.schedule.put({'op':'schedule','generation':self.generation,
                           'jobs':[{'id':key,'hm':hm} for key,hm in plan]})
        self.wake.set()

    def prepare(self, images):
        if not self.process or self.stopped.is_set():return
        unique=list(dict.fromkeys(v for v in images if isinstance(v,str) and 0<len(v)<=65536
                                   and v not in self.pixels and v not in self.ongoing))
        for i in range(0,len(unique),64):
            if len(self.pending)>=16:break
            batch=unique[i:i+64]
            self.serial+=1
            self.pending[self.serial]=batch
            self.ongoing.update(batch)
            self.to_decode.put_nowait({'op':'photos','id':self.serial,'items':batch})
            self.wake.set()

    def reset_photos(self):
        self.pixels.clear()
        self.ongoing.clear()
        self.pending.clear()
        while not self.to_decode.empty():
            try:self.to_decode.get_nowait()
            except queue.Empty:break

    def poll(self, now):
        """Return whether the DB needs a due check. Only SQLite can claim a job."""
        key=now.strftime('%Y-%m-%d %H:%M')
        matched=False
        for _ in range(24):
            try:ev=self.events.get_nowait()
            except queue.Empty:break
            if ev.get('event')=='due' and ev.get('generation')==self.generation and ev.get('at')==key:
                matched=bool(ev.get('ids')) or matched
            if ev.get('event')=='photos':
                batch=self.pending.pop(ev.get('id'),[])
                self.ongoing.difference_update(batch)
                for src,value in zip(batch,ev.get('items') or ()):
                    if not isinstance(value,str) or len(value)!=6912:continue
                    try:raw=base64.b64decode(value,validate=True)
                    except ValueError:continue
                    if len(raw)==5184:
                        self.pixels[src]=raw
                        if len(self.pixels)>1000:self.pixels.popitem(last=False)
        if not self.running or self.plan is None:return True
        if self.seen!=key:
            self.seen=key
            self.check_after=time.monotonic()+1.5
        if matched:
            self.check_after=float('inf')
            return True
        # Handle lost pipe notifications and a late start near a minute boundary.
        if time.monotonic()>=self.check_after or now.second>=58:
            if self.check_after!=float('inf'):
                self.check_after=float('inf')
                return True
        return False

    def close(self):
        self.reset_photos()
        if not self.process:return
        self.stopped.set()
        self.wake.set()
        self.writer.join(.45)
        try:self.process.wait(timeout=.65)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            self.process.wait(timeout=2)
        self.reader.join(.5)
        self.process.stdout.close()
        self.process=None
