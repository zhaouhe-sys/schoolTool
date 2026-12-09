import copy
import json
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from noticehub.store import Store
from noticehub.ics import render_calendar
from noticehub.rain_source import RainSource
from rain_sync import sync, timestamp

class RainTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name)/'data.sqlite3')
        self.db = sqlite3.connect(self.store.path)
        self.snap = dict(account='anonymous',classroomId='class1',courseId='course1',name='模拟课程',records=[dict(kind='leaf',id='hw1',title='模拟作业',due='2026-11-20T18:00:00+08:00',updated='2026-11-18T12:00:00+08:00')])
    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()
    def test_dedup_revision_manual_and_restart(self):
        self.assertEqual(sync(self.db,self.snap),1)
        self.assertEqual(sync(self.db,self.snap),0)
        self.db.execute("UPDATE tasks SET status='done'")
        self.db.commit()
        newer=copy.deepcopy(self.snap)
        newer['records'][0].update(due='2026-11-21T20:00:00+08:00',updated='2026-11-19T12:00:00+08:00')
        sync(self.db,newer)
        sync(self.db,self.snap)
        row=self.db.execute('SELECT id,status,deadline FROM tasks').fetchone()
        self.assertEqual(row[1:],('done','2026-11-21T20:00:00'))
        calendar=render_calendar(self.store.list_tasks(statuses=('done',)))
        self.assertEqual(calendar.count('BEGIN:VEVENT'),1)
        self.assertNotIn('20261120T180000',calendar)
        self.assertIn('20261121T200000',calendar)
        self.assertTrue(self.store.apply_task_correction(row[0],'deadline',value='2026-11-22T10:00:00'))
        newer['records'][0].update(due='2026-11-23T20:00:00+08:00',updated='2026-11-20T12:00:00+08:00')
        sync(self.db,newer)
        reopened=Store(self.store.path)
        self.assertEqual(reopened.list_tasks(statuses=('done',))[0]['deadline'],'2026-11-22T10:00:00')
        self.assertEqual(self.db.execute('SELECT count(*) FROM tasks').fetchone()[0],1)
    def test_date_only_notice_and_course_isolation(self):
        self.snap['records']=[dict(kind='notice',id='n1',title='系统通知',body='欢迎使用本课程'),dict(kind='notice',id='n2',title='实验',body='请看附件',attachments=[dict(name='要求.doc',text='请提交实验报告')]),dict(kind='leaf',id='h1',title='作业',due='2026-11-20')]
        sync(self.db,self.snap)
        self.assertEqual(self.db.execute('SELECT count(*) FROM messages').fetchone()[0],3)
        inbox = self.store.inbox_items(q='附件：要求.doc')
        self.assertEqual(len(inbox), 1)
        self.assertIn('请提交实验报告', inbox[0]['content'])
        self.assertIsNotNone(inbox[0]['task_id'])
        self.assertEqual(self.db.execute("SELECT count(*) FROM tasks WHERE status='candidate' AND deadline='' ").fetchone()[0],2)
        self.snap['classroomId']='class2'
        sync(self.db,self.snap)
        self.assertEqual(self.db.execute('SELECT count(*) FROM tasks').fetchone()[0],4)
        self.assertEqual(timestamp('2026-11-20T10:00:00Z'),'2026-11-20T18:00:00')
    def test_transaction_rollback_and_unknown_revision(self):
        invalid=copy.deepcopy(self.snap)
        invalid['records'].append(dict(kind='leaf',title='无ID'))
        with self.assertRaises(ValueError):sync(self.db,invalid)
        self.assertEqual(self.db.execute('SELECT count(*) FROM messages').fetchone()[0],0)
        sync(self.db,self.snap)
        self.snap['records'][0].update(updated=None,due='2026-11-22T18:00:00')
        sync(self.db,self.snap)
        self.assertEqual(self.db.execute('SELECT deadline FROM tasks').fetchone()[0],'2026-11-20T18:00:00')
        self.assertIn('待核对',self.db.execute('SELECT content FROM messages').fetchone()[0])
        self.snap['records'][0]['state']='平台进度更新'
        sync(self.db,self.snap)
        self.assertEqual(self.db.execute('SELECT deadline FROM tasks').fetchone()[0],'2026-11-20T18:00:00')
        self.assertEqual(self.db.execute("SELECT count(*) FROM task_events WHERE event='source_conflict'").fetchone()[0],2)
    def test_baseline_disable_and_new_reminder(self):
        reader=RainSource(self.store)
        reader.config.update(enabled=True,account='anonymous',courses=['class1'])
        sync(self.db,self.snap)
        task=self.store.list_open_tasks()[0]
        self.assertFalse(reader.may_remind(task))
        self.snap['records'][0].update(updated='2026-11-19T12:00:00+08:00',due='2026-11-22T18:00:00')
        sync(self.db,self.snap)
        self.assertTrue(reader.may_remind(task))
        reader.config['enabled']=False
        self.assertFalse(reader.may_remind(task))
    def test_expired_session_stops_after_first_course(self):
        reader=RainSource(self.store)
        reader.config.update(account='anonymous',courses=['class1','class2'],enabled=True)
        reader.state['last_success']='2026-11-20T18:00:00'
        def expired(classroom):
            reader.state.update(category='auth',loggedIn=False)
            raise ValueError('登录已失效，请在设置页重新扫码')
        with patch.object(reader,'_read',side_effect=expired) as read:
            reader.request('sync')
            reader.worker.join(5)
        read.assert_called_once_with('class1')
        self.assertEqual(reader.state['last_success'],'2026-11-20T18:00:00')
        self.assertIn('重新扫码',reader.state['error'])
        self.assertFalse(reader.config['enabled'])
        self.assertEqual(reader.config['courses'],['class1','class2'])

    def test_single_worker_partial_failure(self):
        reader=RainSource(self.store)
        reader.config.update(account='anonymous',courses=['bad','class1'])
        gate=threading.Event()
        def read(classroom):
            gate.wait(2)
            if classroom=='bad':raise ValueError('模拟第二页超时')
            return self.snap
        with patch.object(reader,'_read',side_effect=read):
            reader.request('sync')
            with self.assertRaises(ValueError):reader.request('sync')
            with self.assertRaisesRegex(ValueError,'正在执行操作'):
                reader.save({'courses':[]})
            self.assertEqual(reader.config['courses'],['bad','class1'])
            gate.set()
            reader.worker.join(5)
        self.assertFalse(reader.state['busy'])
        self.assertEqual(reader.state['failed_courses'],['bad'])
        self.assertIn('class1',reader.state['courses'])
        self.assertEqual(self.db.execute('SELECT count(*) FROM tasks').fetchone()[0],1)

if __name__=='__main__':unittest.main()
