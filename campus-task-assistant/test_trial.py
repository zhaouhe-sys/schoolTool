import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from notices import import_notice, BJ
from reminders import deliver
from store import Store

FORM=dict(platform="模拟",course="自控",audience="自动化七班",applies="yes",actions="交自控实验报告",submission="学习通第三次作业",
          evidence="自动化七班同学请在11月12日18:00前将自控实验报告上传至学习通第三次作业",published="2026-11-09T09:00",
          due_raw="11月12日18:00前",due="2026-11-12T18:00",native_id="notice1")

class TrialTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/"test.db"
        self.db=Store(self.path)
    def tearDown(self):
        self.db.db.close()
        self.tmp.cleanup()
    def test_notice_lifecycle(self):
        task,=import_notice(self.db,FORM)
        supporting=dict(FORM,platform="学习通",native_id="work9",relation="support",target=task)
        import_notice(self.db,supporting)
        import_notice(self.db,dict(FORM,course="另一门课"))
        changed=dict(FORM,target=task,relation="change",native_id="notice2",evidence="第三次自控实验报告截止改为11月13日20:00，提交入口不变",published="2026-11-10T09:00",due="2026-11-13T20:00",due_raw="11月13日20:00")
        import_notice(self.db,changed)
        import_notice(self.db,FORM)
        rows=self.db.tasks()
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[0]["due"],"2026-11-13T20:00:00+08:00")
        self.assertEqual(len(rows[0]["sources"]),3)
        import_notice(self.db,dict(changed,relation="conflict",native_id="conflict",due="2026-11-14T20:00"))
        self.assertEqual(self.db.tasks()[0]["status"],"review")
        self.assertIsNone(self.db.tasks()[0]["due"])
    def test_reminders(self):
        import_notice(self.db,FORM)
        config=dict(enabled=True,recipient="test",time="09:00")
        moment=datetime(2026,11,12,9,tzinfo=BJ)
        def run(i):
            db=Store(self.path)
            try:return deliver(db,config,moment,lambda tasks:None)
            finally:db.db.close()
        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(run,range(2)),["sent","already attempted"])
        self.assertEqual(deliver(self.db,dict(config,enabled=False),moment,None),"disabled")
        def timeout(tasks):raise TimeoutError()
        tomorrow=moment.replace(day=13)
        with self.assertRaises(TimeoutError):deliver(self.db,config,tomorrow,timeout)
        self.assertEqual(deliver(self.db,config,tomorrow,None),"already attempted")
    def test_split_and_date_precision(self):
        ids=import_notice(self.db,dict(FORM,actions="交报告\n填报名表",due="",due_raw="11月12日"))
        self.assertEqual(len(set(ids)),2)
        self.assertTrue(all(t["due"] is None and t["status"]=="review" for t in self.db.tasks()))

    def test_concurrent_notice_replay_and_exclusion(self):
        def run(i):
            db=Store(self.path)
            try:return import_notice(db,FORM)
            finally:db.db.close()
        with ThreadPoolExecutor(2) as pool:
            ids=list(pool.map(run,range(4)))
        self.assertEqual(len(set(x[0] for x in ids)),1)
        for flag in ("no","chat"):
            self.assertEqual(import_notice(self.db,dict(FORM,applies=flag)),[])
        self.assertEqual(len(self.db.tasks()),1)

    def test_failed_batch_restarts_from_committed_rows(self):
        first=import_notice(self.db,FORM)
        row=dict(platform="学习通",course="自控",source_id="class/work",title="试验",evidence="模拟数据")
        with self.assertRaises(ValueError):
            with self.db.db:
                self.db.db.execute("BEGIN IMMEDIATE")
                self.db.ingest(row,atomic_batch=True)
                self.db.ingest({},atomic_batch=True)
        self.assertEqual([r["id"] for r in self.db.tasks()],first)
        self.db.ingest(row)
        self.db.ingest(row)
        self.assertEqual(len(self.db.tasks()),2)
    def test_reschedule_conflict_and_confirmation(self):
        from reminders import plan, dispatch
        task,=import_notice(self.db,FORM)
        cfg=dict(enabled=True,recipient="test",lead_minutes=60)
        moment=datetime(2026,11,12,17,tzinfo=BJ)
        plan(self.db,cfg,moment)
        self.db.edit(task,{"due":"2026-11-12T19:00:00+08:00"})
        import_notice(self.db,dict(FORM,target=task,relation="change",native_id="later",published="2026-11-10T09:00",due="2026-11-13T20:00"))
        self.assertEqual(self.db.tasks()[0]["status"],"review")
        self.assertEqual(dispatch(self.db,moment,self.fail),0)
        self.db.confirm(task,dict(due="2026-11-13T20:00:00+08:00",review_note="核对原通知"))
        plan(self.db,cfg,moment)
        seen=[]
        self.assertEqual(dispatch(self.db,moment.replace(day=13,hour=19),seen.append),1)
        self.assertEqual(seen[0]["task_id"],task)
