import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from mooc_sync import sync_items
from noticehub.mooc_source import action, status, write
from noticehub.store import Store


class MoocSyncTest(unittest.TestCase):
    def test_refresh_only_writes_changed_records(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder) / "trial.sqlite3")
            items = [dict(uid="1", title="模拟作业一"), dict(uid="2", title="模拟作业二")]
            previous = sync_items(store, items)
            with patch.object(store, "sync_platform_work", wraps=store.sync_platform_work) as write_task:
                sync_items(store, [items[0], dict(items[1], title="新要求")], previous=previous)
                self.assertEqual(write_task.call_count, 1)
                self.assertEqual(write_task.call_args.args[0]["work_title"], "新要求")

    def test_course_scope_preserves_older_tasks_and_offline_state(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder) / "trial.sqlite3")
            write(store, "status", {"catalog": [{"id": "A", "name": "课程 A"}], "last_sync": "last"})
            choices = action(store, {"action": "select", "courses": ["A"]})["selected"]
            items = [dict(uid=i, courseId=i, title=i) for i in ("A", "B")]
            sync_items(store, items, choices)
            self.assertEqual([t["summary"] for t in store.list_tasks()], ["A"])
            sync_items(store, items, [])
            self.assertEqual(len(store.list_tasks()), 1)
            with self.assertRaises(ValueError):
                action(store, {"action": "select", "courses": ["unknown"]})
            self.assertTrue(action(store, {"action": "stop"})["paused"])
            self.assertFalse(status(store)["live"])
            self.assertEqual(status(store)["last_sync"], "last")

    def test_peer_review_deadline_is_identified(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder) / "trial.sqlite3")
            sync_items(store, [dict(uid="peer", title="模拟作业", hwPhase="peerreview",
                                    deadline="2026-12-03T14:00:00Z")])
            task, = store.list_tasks()
            self.assertEqual(task["status"], "candidate")
            self.assertIn("互评阶段截止：2026-12-03T22:00:00", task["evidence"])

    def test_source_identity_review_and_user_override(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder) / "trial.sqlite3")
            item = dict(uid="course1_term2_exam", title="模拟测验", courseName="模拟课",
                        type="exam", deadline="2026-12-06T03:00:00Z",
                        autoDetectedCompleted=True, checkedOff=True)
            sync_items(store, [item, item])
            task, = store.list_tasks()
            self.assertEqual((task["source"], task["deadline"], task["status"]),
                             ("mooc", "2026-12-06T11:00:00", "candidate"))
            store.apply_task_action(task["id"], "dismiss")
            sync_items(store, [dict(item, manuallyCheckedOff=True)])
            sync_items(store, [])
            self.assertEqual(store.get_task(task["id"])["status"], "dismissed")
