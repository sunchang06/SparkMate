"""Exercise the bundled Go worker over its actual pipes, using no app data."""
import base64
import datetime as dt
import queue
import struct
import time
import tkinter as tk
import unittest
import zlib

from main import connect, due
from runtime_core import RuntimeCore, BINARY
from avatar_list import decode_avatar


def thumbnail(index):
    def chunk(kind, body):
        return struct.pack('>I',len(body))+kind+body+struct.pack('>I',zlib.crc32(kind+body))
    pixel=bytes([index % 256,index // 256,86,255])
    raw=(b'\0'+pixel*36)*36
    png=(b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>2I5B',36,36,8,6,0,0,0))+
         chunk(b'IDAT',zlib.compress(raw))+chunk(b'IEND',b''))
    return base64.b64encode(png).decode(),pixel*1296


class CoreTests(unittest.TestCase):
    def start(self):
        core=RuntimeCore()
        self.addCleanup(core.close)
        self.assertTrue(core.ready.wait(4),'bundled Go worker did not start')
        return core

    def test_parallel_photos_and_one_due_batch(self):
        core=self.start()
        now=dt.datetime.now()
        # Include the next minute too, so the test also works at hh:mm:59.
        plan=[(str(i),now.strftime('%H:%M')) for i in range(30)]
        plan.append(('next',(now+dt.timedelta(minutes=1)).strftime('%H:%M')))
        images=dict(thumbnail(i) for i in range(257))
        core.prepare(list(images)+list(images)+['invalid'])
        core.load_schedule(plan)
        core.load_schedule(plan)
        self.assertEqual(core.generation,1)
        self.assertEqual(len(core.pending),5)
        deadline=time.monotonic()+5
        got_due=False
        captured=[]
        while time.monotonic()<deadline:
            try:ev=core.events.get(timeout=.05)
            except queue.Empty:continue
            if ev['event']=='due':
                got_due=True
                at=dt.datetime.strptime(ev['at'],'%Y-%m-%d %H:%M')
                expected=[k for k,v in plan if v==at.strftime('%H:%M')]
                self.assertEqual(ev['ids'],expected)
                self.assertEqual(ev['generation'],1)
            captured.append(ev)
            if got_due and sum(v['event']=='photos' for v in captured)==5:break
        for ev in captured:core.events.put(ev)
        core.poll(now)
        self.assertTrue(got_due)
        self.assertFalse(core.ongoing)
        self.assertEqual(dict(core.pixels),images)
        root=tk.Tk()
        root.withdraw()
        try:
            root.spark_core=core
            pic=decode_avatar(root,thumbnail(256)[0])
            self.assertEqual(root.tk.call(str(pic),'get',18,18),(0,1,86))
            del pic
        finally:root.destroy()
        process=core.process
        core.close()
        self.assertEqual(process.poll(),0)
        self.assertFalse(core.pixels)

    def test_stale_or_lost_event_and_duplicate_claims(self):
        core=RuntimeCore(enabled=False)
        core.ready.set()
        core.plan=(('j','08:15'),)
        core.generation=3
        db=connect(':memory:')
        self.addCleanup(db.close)
        with db:db.execute("insert into jobs values('j','抖音','测试','08:15','测试','自动发送')")
        now=dt.datetime(2026,5,15,8,15,10)
        event={'event':'due','at':'2026-05-15 08:15','generation':3,'ids':['j']}
        core.events.put(dict(event,generation=2))
        core.events.put(dict(event,at='2026-05-14 08:15'))
        self.assertFalse(core.poll(now))
        core.check_after=0
        self.assertTrue(core.poll(now))
        self.assertEqual(len(list(due(db,now))),1)
        core.events.put(event)
        self.assertTrue(core.poll(now))
        self.assertFalse(list(due(db,now)))
        self.assertFalse(core.poll(now))

    def test_reset_discards_late_photos(self):
        core=self.start()
        image=thumbnail(52)[0]
        core.prepare([image])
        serial=core.serial
        core.reset_photos()
        core.events.put({'event':'photos','id':serial,'items':[base64.b64encode(thumbnail(52)[1]).decode()]})
        core.poll(dt.datetime.now())
        self.assertFalse(core.pixels)
        self.assertFalse(core.pending)

    def test_unavailable_and_exited_worker_fall_back(self):
        offline=RuntimeCore(binary=BINARY.with_name('nonexistent-for-test.exe'))
        self.assertFalse(offline.running)
        self.assertTrue(offline.poll(dt.datetime.now()))
        offline.close()
        core=self.start()
        core.process.terminate()
        self.assertTrue(core.stopped.wait(3))
        self.assertTrue(core.poll(dt.datetime.now()))
        self.assertFalse(core.running)
