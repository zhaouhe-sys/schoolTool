"""Independent task persistence; no platform credentials or network access."""
from contextlib import nullcontext
import json
import sqlite3
from datetime import datetime, timezone

PLATFORMS = {"QQ": "QQ", "qq": "QQ", "学习通": "学习通", "雨课堂": "雨课堂", "模拟": "模拟"}

def now():
    return datetime.now(timezone.utc).isoformat()

def instant(value):
    parsed = datetime.fromisoformat(value)
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed

def platform_name(value):
    """Normalise platform spelling so gateway and manual imports share rows."""
    key = str(value or "").strip()
    if key.lower() == "qq":
        return "QQ"
    return PLATFORMS.get(key, key)

class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS tasks (
          id INTEGER PRIMARY KEY, platform TEXT, course TEXT, source_id TEXT,
          payload TEXT NOT NULL, overrides TEXT NOT NULL DEFAULT '{}',
          updated TEXT, UNIQUE(platform,course,source_id));
        CREATE TABLE IF NOT EXISTS history (
          task_id INTEGER, time TEXT, kind TEXT, payload TEXT);
        CREATE TABLE IF NOT EXISTS sync (
          source TEXT PRIMARY KEY, success TEXT, error TEXT);
        CREATE TABLE IF NOT EXISTS events (
          group_id TEXT, source_id TEXT, published TEXT, payload TEXT,
          received TEXT, processed INTEGER NOT NULL DEFAULT 0,
          PRIMARY KEY(group_id, source_id));
        ''')
        # Old gateway rows used a lower-case platform; merge them into QQ.
        try:
            with self.db:
                self.db.execute("UPDATE tasks SET platform='QQ' WHERE platform='qq'")
        except sqlite3.IntegrityError:
            pass

    def event(self, event):
        for key in ('group','source','published','text'):
            if not isinstance(event.get(key), str):
                raise ValueError('Invalid event')
        if not event['group'] or not event['source']:
            raise ValueError('Missing event identity')
        if datetime.fromisoformat(event['published']).tzinfo is None:
            raise ValueError('Missing timezone')
        with self.db:
            self.db.execute('INSERT OR IGNORE INTO events VALUES(?,?,?,?,?,0)',
              (event['group'],event['source'],event['published'],json.dumps(event,ensure_ascii=False),now()))
        row=self.db.execute('SELECT processed FROM events WHERE group_id=? AND source_id=?',
          (event['group'],event['source'])).fetchone()
        return {'processed':bool(row[0])}

    def processed(self, group, source):
        with self.db:
            cursor=self.db.execute('UPDATE events SET processed=1 WHERE group_id=? AND source_id=?',(group,source))
            if not cursor.rowcount:
                raise KeyError(source)

    def ingest(self, item, atomic_batch=False):
        for key in ('platform','course','source_id','title','evidence'):
            if not isinstance(item.get(key), str) or not item[key].strip():
                raise ValueError('Missing field: '+key)
        item = dict(item)
        item['platform'] = platform_name(item['platform'])
        if item.get('due'):
            due = datetime.fromisoformat(item['due'])
            if due.tzinfo is None:
                raise ValueError('Deadline requires timezone')
        item.setdefault('status', 'pending' if item.get('due') else 'review')
        if item['status'] not in ('pending','review','done','ignored'):
            raise ValueError('Invalid status')
        payload = json.dumps(item, ensure_ascii=False, sort_keys=True)
        key = tuple(item[k] for k in ('platform','course','source_id'))
        with (nullcontext() if atomic_batch else self.db):
            old = self.db.execute('SELECT * FROM tasks WHERE platform=? AND course=? AND source_id=?',key).fetchone()
            if old:
                if old['payload'] == payload:
                    return old['id']
                # Replaying an older notice must not roll the task back.
                prior = json.loads(old['payload'])
                if prior.get('published') and item.get('published') \
                        and instant(item['published']) < instant(prior['published']):
                    self.db.execute('INSERT INTO history VALUES(?,?,?,?)',
                      (old['id'], now(), 'stale-source-ignored',
                       json.dumps({'ignored_published': item['published']}, ensure_ascii=False)))
                    return old['id']
                overrides = json.loads(old["overrides"])
                if item.get("conflict") or ("due" in overrides and prior.get("due") != item.get("due")):
                    if overrides.get("status") not in ("done", "ignored"):
                        overrides["status"] = "review"
                    overrides.update(conflict="截止时间需要核对", due=None)
                    self.db.execute("UPDATE tasks SET overrides=? WHERE id=?", (json.dumps(overrides), old["id"]))
            self.db.execute('''INSERT INTO tasks(platform,course,source_id,payload,updated)
              VALUES(?,?,?,?,?) ON CONFLICT(platform,course,source_id)
              DO UPDATE SET payload=excluded.payload,updated=excluded.updated''',(*key,payload,now()))
            task = self.db.execute('SELECT id FROM tasks WHERE platform=? AND course=? AND source_id=?',key).fetchone()[0]
            self.db.execute('INSERT INTO history VALUES(?,?,?,?)',(task,now(),'source',payload))
            return task

    def edit(self, task_id, changes, kind='manual'):
        allowed = {'due','status','audience','conflict','requirements','submission',
                   'reminders_closed','review_note'}
        if set(changes)-allowed:
            raise ValueError('Unsupported edit')
        if 'status' in changes and changes['status'] not in ('pending','review','done','ignored'):
            raise ValueError('Invalid status')
        if changes.get('due') and datetime.fromisoformat(changes['due']).tzinfo is None:
            raise ValueError('Deadline requires timezone')
        with self.db:
            row = self.db.execute('SELECT overrides FROM tasks WHERE id=?',(task_id,)).fetchone()
            if not row:
                raise KeyError(task_id)
            overrides = json.loads(row[0]); overrides.update(changes)
            self.db.execute('UPDATE tasks SET overrides=?,updated=? WHERE id=?',(json.dumps(overrides),now(),task_id))
            self.db.execute('INSERT INTO history VALUES(?,?,?,?)',(task_id,now(),kind,json.dumps(changes,ensure_ascii=False)))

    def confirm(self, task_id, changes):
        """Human confirmation of a deadline or applicability.

        A confirmed precise deadline moves the task from review to pending; the
        confirmation itself is kept in history with its note.
        """
        if not changes.get('review_note'):
            raise ValueError('Confirmation requires a note')
        payload = dict(changes)
        if payload.get('due'):
            payload['status'] = 'pending'
            payload['conflict'] = None
        self.edit(task_id, payload, kind='confirm')

    def tasks(self):
        result=[]
        for row in self.db.execute('SELECT * FROM tasks ORDER BY id'):
            source=json.loads(row['payload']); effective=dict(source)
            effective.update(json.loads(row['overrides']))
            result.append(dict(effective,id=row['id'],source_values=source,updated=row['updated']))
        return result

    def sync_result(self, source, error=None):
        with self.db:
            self.db.execute('''INSERT INTO sync VALUES(?,?,?) ON CONFLICT(source)
            DO UPDATE SET success=COALESCE(excluded.success,sync.success),error=excluded.error''',
            (source,None if error else now(),error))
