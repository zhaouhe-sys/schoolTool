"""Changjiang snapshots: stable identities, evidence versions, local edits preserved."""
from contextlib import closing
import argparse
import datetime as dt
import html
import json
import re
import sqlite3
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
TZ = dt.timezone(dt.timedelta(hours=8))

def timestamp(value):
    if not value or isinstance(value, bool):
        return ""
    try:
        if isinstance(value, (int, float)) or str(value).isdigit():
            number = float(value)
            if number <= 0: return ""
            parsed = dt.datetime.fromtimestamp(number / 1000 if number > 1e10 else number, TZ)
        else:
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(value)): return ""
            parsed = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            if parsed.tzinfo is None: parsed = parsed.replace(tzinfo=TZ)
        return parsed.astimezone(TZ).replace(tzinfo=None, microsecond=0).isoformat()
    except (ValueError, OverflowError, OSError):
        return ""

def publish_inbox(db, stamp, course=None):
    """Publish rain records through the existing inbox without changing manual marks."""
    db.execute(
        """INSERT OR IGNORE INTO inbox_marks
           (msg_id,verdict,reason,method,classified_at,task_id)
           SELECT m.msg_id,'notice','雨课堂平台记录','yuketang',?,t.id
           FROM messages m LEFT JOIN tasks t ON t.task_key=m.msg_id
           WHERE m.source='yuketang' AND (? IS NULL OR m.group_id=?)""",
        (stamp, course, course),
    )


def revision_order(previous, incoming):
    """Older updates are skipped; an undated change to requirements needs review."""
    if not previous:
        return 'accept'
    old_time, new_time = timestamp(previous.get('updated')), timestamp(incoming.get('updated'))
    if old_time and new_time and new_time < old_time:
        return 'stale'
    changed = any(previous.get(k) != incoming.get(k) for k in ('title','body','due','files'))
    return 'conflict' if changed and (not new_time or new_time == old_time) else 'accept'


def applied_snapshot(db, key):
    # A conflict appends to content but leaves the adopted source_text intact.
    pending = db.execute("SELECT 1 FROM messages WHERE msg_id=? AND content<>source_text", (key,)).fetchone()
    row = db.execute("SELECT payload FROM ykt_versions WHERE key=? ORDER BY rowid DESC LIMIT 1", (key,)).fetchone()
    if not row:
        return {}
    latest = json.loads(row[0])
    if not pending and timestamp(latest.get('updated')):
        return latest
    previous = {}
    for row in db.execute("SELECT payload FROM ykt_versions WHERE key=? ORDER BY rowid", (key,)):
        version = json.loads(row[0])
        if revision_order(previous, version) == 'accept':
            # A status-only observation with no revision time supplies no new ordering information.
            if not timestamp(version.get('updated')):
                version['updated'] = previous.get('updated')
            previous = version
    return previous


def sync(db, snapshot):
    stamp = timestamp(dt.datetime.now(TZ).isoformat())
    prefix = f"ykt:changjiang:{snapshot['account']}:{snapshot['classroomId']}:{snapshot['courseId']}"
    group = "长江雨课堂 · " + snapshot["name"]
    count = 0
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS ykt_versions(key TEXT, payload TEXT, observed TEXT)")
        db.execute("CREATE INDEX IF NOT EXISTS ykt_versions_key ON ykt_versions(key)")
        db.execute("CREATE TABLE IF NOT EXISTS ykt_course_sync(prefix TEXT PRIMARY KEY, last_success TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS ykt_delivery(key TEXT PRIMARY KEY, eligible INTEGER NOT NULL)")
        baseline = not db.execute("SELECT 1 FROM ykt_course_sync WHERE prefix=?", (prefix,)).fetchone()
        for r in snapshot["records"]:
            if not r.get("id"): raise ValueError("缺少原生ID，整门课未写入")
            key = f"{prefix}:{r['kind']}:{r['id']}"
            payload = json.dumps(r, ensure_ascii=False, sort_keys=True)
            if db.execute("SELECT 1 FROM ykt_versions WHERE key=? AND payload=?", (key,payload)).fetchone(): continue
            previous = applied_snapshot(db, key)
            revision = revision_order(previous, r)
            if revision == 'stale': continue
            body = html.unescape(re.sub("<[^>]+>", " ", r.get("body", ""))).strip()
            due = timestamp(r.get("due"))
            url = str(r.get('url') or '')
            if not url.startswith('https://changjiang.yuketang.cn/v2/web/'):
                url = 'https://changjiang.yuketang.cn/v2/web/index'
            source = f"{url} | 班级 {snapshot['classroomId']} | {r['kind']} {r['id']}"
            attachments = [
                f"附件：{file['name']}\n{file['text']}" if file.get('text') else
                f"附件内容未解析：{file['name']}（{file.get('reason') or '原因未知'}）"
                for file in r.get('attachments', [])
            ] or ["附件内容未解析："+str(name) for name in r.get('files', [])]
            text = "\n".join(filter(None, [r['title'], body, "来源："+source,
                "截止原值："+str(r.get('due') or '未提供'), "平台状态："+str(r.get('state') or '未知'),
                *attachments]))
            db.execute("INSERT INTO ykt_versions VALUES(?,?,?)", (key,payload,stamp))
            current = db.execute("SELECT id,deadline,status FROM tasks WHERE task_key=?", (key,)).fetchone()
            if revision == 'conflict':
                if current:
                    db.execute("INSERT INTO task_events(task_id,event,detail,created_at) VALUES(?,'source_conflict',?,?)", (current[0],json.dumps({'reason':'源更新时间未知或相同，请核对后修改','new':r},ensure_ascii=False),stamp))
                # Keep original evidence and expose the conflicting snapshot in the inbox.
                db.execute("UPDATE messages SET content=content||? WHERE msg_id=?", ('\n【待核对变更 '+stamp+'】\n'+text,key))
                count += 1
                continue
            db.execute("""INSERT INTO messages(msg_id,source,event,group_id,group_name,ts,received_at,content,source_text)
              VALUES(?,'yuketang',?,?,?,?,?,?,?) ON CONFLICT(msg_id) DO UPDATE SET content=excluded.content,source_text=excluded.source_text,ts=excluded.ts""",
              (key,r['kind'],prefix,group,timestamp(r.get('ts')),stamp,text,text))
            # Never send course data through the QQ source-group digest path.
            db.execute("INSERT OR IGNORE INTO processed VALUES(?,NULL,?)", (key,stamp))
            actionable = r['kind'] != 'notice' or re.search(r'提交|交.{0,6}报告|课收|预习要求|请.{0,10}填写', '\n'.join([body, *attachments]))
            if actionable or current:
                manual = False
                if current:
                    events = db.execute("SELECT detail FROM task_events WHERE task_id=? AND event='corrected'", (current[0],)).fetchall()
                    manual = any(json.loads(e[0]).get('type') == 'deadline' for e in events)
                effective_due = current[1] if manual else due
                db.execute("""INSERT INTO tasks(task_key,summary,action,category,deadline,groups,evidence,status,source,created_at,updated_at)
                VALUES(?,?,?,'action',?,?,?,?,'yuketang',?,?) ON CONFLICT(task_key) DO UPDATE SET
                summary=excluded.summary,action=excluded.action,deadline=excluded.deadline,evidence=excluded.evidence,updated_at=excluded.updated_at""",
                (key,r['title'],body[:500],effective_due,json.dumps([group],ensure_ascii=False),text,'open' if due else 'candidate',stamp,stamp))
                task_id = db.execute("SELECT id FROM tasks WHERE task_key=?", (key,)).fetchone()[0]
                db.execute("INSERT INTO task_events(task_id,event,detail,created_at) VALUES(?,'source_sync',?,?)", (task_id,json.dumps({'previous':previous,'new':r,'manual_deadline_preserved':manual},ensure_ascii=False),stamp))
                if current and current[1] != effective_due:
                    db.execute("UPDATE tasks SET last_reminded_at='',remind_count=0 WHERE id=?", (task_id,))
            db.execute("INSERT INTO ykt_delivery VALUES(?,?) ON CONFLICT(key) DO UPDATE SET eligible=excluded.eligible", (key,int(not baseline)))
            count += 1
        publish_inbox(db, stamp, prefix)
        db.execute("INSERT INTO ykt_course_sync VALUES(?,?) ON CONFLICT(prefix) DO UPDATE SET last_success=excluded.last_success", (prefix,stamp))
    return count

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--upstream', type=Path, required=True)
    parser.add_argument('--db', type=Path, default=HERE/'data/digest.sqlite3')
    parser.add_argument('--classroom', action='append', default=[])
    args = parser.parse_args()
    command = ['node','--disable-warning=ExperimentalWarning','--experimental-transform-types',str(HERE/'tools/ykt-read.mjs'),str(args.upstream.resolve())]
    if not args.classroom: subprocess.run(command,check=True)
    else:
        if not args.db.is_file(): parser.error('请先启动群务台初始化数据库')
        with closing(sqlite3.connect(args.db,timeout=20)) as db:
            for classroom in args.classroom:
                response = subprocess.check_output([*command,classroom],timeout=180)
                print('新增或更新',sync(db,json.loads(response)))
