import unittest, tempfile,datetime
from pathlib import Path
from main import connect,due
class Tests(unittest.TestCase):
    def test_queue(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'test.db'
            now=datetime.datetime(2026,12,14,8,5)
            db=connect(path)
            with db:
                for n,m in enumerate(['提醒','自动发送','暂停','自动发送']):
                    db.execute('insert into jobs values(?,?,?,?,?,?)',(str(n),'抖音','测试'+str(n),'08:05','你好',m))
            self.assertFalse(list(due(db,now-datetime.timedelta(minutes=1))))
            self.assertEqual(next(due(db,now))[0],'0')
            db.close()
            db=connect(path)
            self.assertEqual(len(list(due(db,now))),2)
            self.assertFalse(list(due(db,now)))
            self.assertEqual(len(list(due(db,now+datetime.timedelta(days=1)))),3)
            db.close()
if __name__=='__main__':unittest.main()
