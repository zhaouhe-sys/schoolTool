import unittest
from store import Store

class EventTests(unittest.TestCase):
    def test_dedup_and_processing(self):
        db=Store(':memory:')
        event=dict(group='mock-group',source='1',published='2026-11-03T10:00:00+08:00',text='模拟通知')
        self.assertFalse(db.event(event)['processed'])
        self.assertFalse(db.event(event)['processed'])
        self.assertEqual(db.db.execute('SELECT count(*) FROM events').fetchone()[0],1)
        db.processed('mock-group','1')
        self.assertTrue(db.event(event)['processed'])
        with self.assertRaises(KeyError):db.processed('mock-group','missing')
        db.db.close()
