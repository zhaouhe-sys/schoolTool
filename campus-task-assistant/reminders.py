"""Reminder planning and delivery. Local receiver only unless a private chat
bridge is enabled; no platform credentials are stored here.

Two kinds of output are kept apart:
* the daily digest, one attempt per (day, recipient);
* per-task reminders planned from the confirmed deadline, cancelled whenever
  the task version changes (edit, completion, reschedule) or reminders close.
"""
import argparse
import hashlib
import json
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from notices import BJ
from store import Store, now

QUEUED, SENDING, SENT, UNKNOWN, FAILED, CANCELLED = (
    "queued", "sending", "sent", "unknown", "failed", "cancelled")

SCHEMA = """
CREATE TABLE IF NOT EXISTS deliveries(day TEXT,recipient TEXT,state TEXT,payload TEXT,PRIMARY KEY(day,recipient));
CREATE TABLE IF NOT EXISTS reminder_jobs (
  id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL, version TEXT NOT NULL,
  planned TEXT NOT NULL, due TEXT, recipient TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'queued', attempts INTEGER NOT NULL DEFAULT 0,
  result TEXT, created TEXT, updated TEXT,
  UNIQUE(task_id, version, planned, recipient));
CREATE TABLE IF NOT EXISTS outbox (
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL, chat TEXT NOT NULL,
  text TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'queued',
  created TEXT, result TEXT, updated TEXT);
"""


def schema(db):
    db.db.executescript(SCHEMA)
    with db.db:
        db.db.execute('BEGIN IMMEDIATE')
        columns = {row[1] for row in db.db.execute("PRAGMA table_info(deliveries)")}
        if "payload" not in columns:
            db.db.execute("ALTER TABLE deliveries ADD COLUMN payload TEXT")


def version(task):
    """Stable fingerprint of the fields that determine a reminder."""
    material = json.dumps({key: task.get(key) for key in (
        "id", "title", "due", "status", "audience", "submission")},
        sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(material.encode()).hexdigest()[:16]


def moment_of(value):
    parsed = datetime.fromisoformat(value)
    return parsed.astimezone(BJ) if parsed.tzinfo else parsed.replace(tzinfo=BJ)


def _cancel_stale(db, task, keep):
    """Cancel queued rows that no longer match the task's current version."""
    db.db.execute(
        "UPDATE reminder_jobs SET state=?, result=?, updated=? "
        "WHERE task_id=? AND state IN (?,?) AND version<>?",
        (CANCELLED, "任务已修改或完成，旧版本不再投递", now(),
         task["id"], QUEUED, SENDING, keep))


def plan(db, config, moment):
    """Bring the queue in line with the current task list.

    Returns the number of newly scheduled reminders.
    """
    schema(db)
    recipient = str(config.get("recipient", "test"))
    lead = int(config.get("lead_minutes", 60))
    scheduled = 0
    for task in db.tasks():
        stamp = version(task)
        _cancel_stale(db, task, stamp)
        effective = task.get("due") and task.get("status") == "pending" \
            and not task.get("reminders_closed")
        if not effective:
            db.db.execute(
                "UPDATE reminder_jobs SET state=?, result=?, updated=? "
                "WHERE task_id=? AND state IN (?,?)",
                (CANCELLED, "不满足提醒条件（未确认时间、已完成或已关闭）",
                 now(), task["id"], QUEUED, SENDING))
            continue
        due = moment_of(task["due"])
        planned = due - timedelta(minutes=lead)
        cursor = db.db.execute(
            "INSERT INTO reminder_jobs(task_id,version,planned,due,recipient,state,created,updated) "
            "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(task_id,version,planned,recipient) "
            "DO UPDATE SET state=excluded.state, updated=excluded.updated "
            "WHERE reminder_jobs.state IN (?,?)",
            (task["id"], stamp, planned.isoformat(), due.isoformat(), recipient,
             QUEUED, now(), moment.astimezone(BJ).isoformat(),
             CANCELLED, FAILED))
        scheduled += max(cursor.rowcount, 0)
    db.db.commit()
    return scheduled


def _message(job, task):
    return {
        "task_id": job["task_id"], "title": task.get("title") if task else None,
        "course": task.get("course") if task else None,
        "platform": task.get("platform") if task else None,
        "due": job["due"], "planned": job["planned"],
        "text": f"待办提醒：{task.get('title') if task else '任务'}，截止 {job['due']}"
                f"（{task.get('course') if task else ''}）。",
    }


def _claim(db, job_id):
    with db.db:
        cursor = db.db.execute(
            "UPDATE reminder_jobs SET state=?, attempts=attempts+1, updated=? "
            "WHERE id=? AND state=?", (SENDING, now(), job_id, QUEUED))
        return bool(cursor.rowcount)


def _settle(db, job_id, state, result=None):
    with db.db:
        db.db.execute(
            "UPDATE reminder_jobs SET state=?, result=?, updated=? WHERE id=?",
            (state, result, now(), job_id))


def dispatch(db, moment, receiver):
    """Deliver every reminder whose planned time has passed.

    A claim is taken before the receiver runs, so two concurrent rounds cannot
    both send the same job. Timeouts are recorded as unknown and never
    retried automatically.
    """
    sent = 0
    while True:
        row = db.db.execute(
            "SELECT * FROM reminder_jobs WHERE state=? AND planned<=? "
            "ORDER BY planned, id LIMIT 1",
            (QUEUED, moment.astimezone(BJ).isoformat())).fetchone()
        if not row:
            return sent
        if not _claim(db, row["id"]):
            continue
        try:
            task = next((t for t in db.tasks() if t["id"] == row["task_id"]), None)
            if not task or task["status"] != "pending" or task.get("reminders_closed") or version(task) != row["version"]:
                _settle(db,row["id"],CANCELLED)
                continue
            receiver(_message(row,task))
        except TimeoutError as exc:
            _settle(db, row["id"], UNKNOWN,
                    f"发送超时，投递结果待查：{exc}" or "发送超时")
        except Exception as exc:  # noqa: BLE001 - recorded for review
            _settle(db, row["id"], FAILED, f"{type(exc).__name__}: {exc}")
        else:
            _settle(db, row["id"], SENT)
            sent += 1


def close_reminders(db, task_id, reason="关闭提醒"):
    """Cancel queued reminders for one task; used by the page switch."""
    schema(db)
    with db.db:
        db.db.execute(
            "UPDATE reminder_jobs SET state=?, result=?, updated=? "
            "WHERE task_id=? AND state IN (?,?)",
            (CANCELLED, reason, now(), task_id, QUEUED, SENDING))


def jobs(db, limit=100):
    schema(db)
    return [dict(row) for row in db.db.execute(
        "SELECT * FROM reminder_jobs ORDER BY planned DESC, id DESC LIMIT ?", (limit,))]


def tick(db, config, moment, receiver, digest_receiver=None):
    """One scheduler round: replan, cancel stale rows, send what is due."""
    if not config.get("enabled"):
        return {"planned":0,"sent":0,"digest":"disabled"}
    plan(db, config, moment)
    sent = dispatch(db, moment, receiver)
    digest = deliver(db, config, moment, digest_receiver or receiver)
    return {"planned": None, "sent": sent, "digest": digest}


def deliver(db, config, moment, receiver):
    """Daily digest. One attempt per day and recipient."""
    schema(db)
    if not config.get("enabled"):
        return "disabled"
    moment = moment.astimezone(BJ)
    day = moment.date().isoformat()
    if moment.strftime("%H:%M") < config["time"]:
        return "early"
    recipient = config["recipient"]
    if recipient != "test":
        raise ValueError("Only the local test receiver is implemented")
    with db.db:
        db.db.execute("BEGIN IMMEDIATE")
        tasks = [{"id": t["id"], "title": t["title"], "due": t.get("due")}
                 for t in db.tasks()
                 if t["status"] == "pending" and t.get("due")]
        if not tasks:
            return "empty"
        payload = json.dumps(tasks, ensure_ascii=False, sort_keys=True)
        reserved = db.db.execute(
            "INSERT OR IGNORE INTO deliveries(day,recipient,state,payload) VALUES(?,?,?,?)",
            (day, recipient, "unknown", payload))
        if not reserved.rowcount:
            return "already attempted"
    receiver(tasks)
    with db.db:
        db.db.execute(
            "UPDATE deliveries SET state='sent' WHERE day=? AND recipient=?",
            (day, recipient))
    return "sent"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--loop", action="store_true",
                        help="按固定间隔持续调度；Ctrl+C 停止")
    parser.add_argument("--interval", type=int, default=60)
    parser.add_argument("--jobs", action="store_true", help="只列出当前提醒队列")
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8-sig"))
    db = Store(args.db)
    if args.jobs:
        for job in jobs(db):
            print(json.dumps(job, ensure_ascii=False))
        db.db.close()
        return 0

    def receiver(rows):
        print(json.dumps(rows, ensure_ascii=False), flush=True)

    try:
        while True:
            result = tick(db, config, datetime.now(BJ), receiver, receiver)
            print(json.dumps(result, ensure_ascii=False), flush=True)
            if not args.loop:
                return 0
            time.sleep(max(args.interval, 10))
    except KeyboardInterrupt:
        return 0
    finally:
        db.db.close()


if __name__ == "__main__":
    sys.exit(main())
