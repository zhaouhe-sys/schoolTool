import tempfile
import unittest
from pathlib import Path
from store import Store

class PersistenceTests(unittest.TestCase):
    def test_lifecycle(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'test.sqlite'
            db=Store(path)
            item=dict(platform='mock',course='模拟课程',source_id='1',title='模拟作业',evidence='模拟原文')
            task=db.ingest(item)
            self.assertEqual(task,db.ingest(item))
            self.assertEqual(db.tasks()[0]['status'],'review')
            db.edit(task,dict(status='done'))
            db.ingest(dict(item,title='修改要求',due='2026-11-05T18:00:00+08:00'))
            self.assertEqual(db.tasks()[0]['status'],'done')
            db.ingest(dict(item,course='另一门课'))
            self.assertEqual(len(db.tasks()),2)
            db.sync_result('mock'); db.sync_result('mock','登录失效')
            self.assertEqual(len(db.tasks()),2)
            db.db.close()
            db=Store(path)
            self.assertEqual(db.tasks()[0]['status'],'done')
            self.assertEqual(db.db.execute('SELECT count(*) FROM history').fetchone()[0],4)
            db.db.close()

if __name__=='__main__': unittest.main()
