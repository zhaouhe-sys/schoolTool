"""Human-reviewed notice import. Fields are confirmed by the operator in the form.

One notice may require several separate actions; each becomes its own task and
keeps a pointer to the same original text. The gateway path sends the same
structure with ``actions`` as a list, so manual and automatic imports share the
same rules.
"""
import hashlib
import json
from datetime import datetime, timedelta, timezone

BJ = timezone(timedelta(hours=8))
PLATFORMS = {"QQ", "学习通", "雨课堂", "模拟"}


def instant(value):
    parsed = datetime.fromisoformat(value)
    return parsed.replace(tzinfo=BJ) if parsed.tzinfo is None else parsed.astimezone(BJ)


def split_actions(value):
    """Accept a list from the gateway or newline-separated text from the form."""
    if isinstance(value, (list, tuple)):
        lines = [str(item) for item in value]
    else:
        lines = str(value or "").splitlines()
    return [line.strip() for line in lines if line.strip()]


def _existing(store, platform, course, identity):
    return store.db.execute(
        "SELECT id,payload FROM tasks WHERE platform=? AND course=? AND source_id=?",
        (platform, course, identity)).fetchone()


def _same_source(prior, source):
    for item in prior.get("sources", []):
        if item.get("source_id") == source.get("source_id") \
                and item.get("published") == source.get("published") \
                and item.get("evidence") == source.get("evidence"):
            return True
    return False


def import_notice(store, form):
    with store.db:
        store.db.execute('BEGIN IMMEDIATE')
        return _import_notice(store, form)


def _import_notice(store, form):
    from store import platform_name
    platform = platform_name(form.get("platform"))
    course, evidence, published = [str(form[key]).strip() for key in ("course", "evidence", "published")]
    if platform not in PLATFORMS or not all((course, evidence, published)):
        raise ValueError("invalid source")
    stamp = instant(published).isoformat()
    identity = str(form.get("native_id", "")).strip() or hashlib.sha256((stamp + "\n" + evidence).encode()).hexdigest()
    actions = split_actions(form.get("actions", ""))
    if form.get('applies') in {'no', 'chat'}:
        return []
    if not actions:
        raise ValueError("missing actions")
    relation = form.get("relation", "new")
    target = form.get("target", "")
    if relation not in {"new", "support", "change", "conflict"} or (relation != "new" and (not target or len(actions) != 1)):
        raise ValueError("invalid relation")
    raw = str(form.get("due_raw", "")).strip()
    due = instant(form["due"]).isoformat() if form.get("due") else None
    if form.get("due") and "T" not in str(form["due"]):
        raise ValueError("time required")
    source = dict(platform=platform, course=course, source_id=identity,
                  evidence=evidence, published=stamp, due_raw=raw, due=due)
    ids = []
    for index, title in enumerate(actions, 1):
        item = dict(source, title=title, requirements=title,
                    submission=form.get("submission", ""), audience=form.get("audience", ""),
                    simulated=platform == "模拟", sources=[source],
                    source_id=f"{identity}/{index}" if len(actions) > 1 else identity,
                    status="pending" if due and form.get("applies") == "yes" else "review",
                    applies=form.get("applies", "unknown"))
        if relation != "new":
            row = store.db.execute("SELECT payload FROM tasks WHERE id=?", (int(target),)).fetchone()
            if not row:
                raise ValueError("missing target")
            current = json.loads(row[0])
            sources = current.get("sources", [dict(current)])
            if any(s.get("source_id") == source["source_id"]
                   and s.get("published") == source["published"] for s in sources):
                return [int(target)]
            if current["course"] != course:
                raise ValueError("different course")
            item = dict(current, sources=[*sources, source])
            latest = max((instant(s["published"]) for s in sources if s.get("published")),
                         default=instant(stamp))
            if relation == "change" and instant(stamp) >= latest:
                item.update(due=due, due_raw=raw, status="pending" if due else "review",
                            conflict=None)
            elif relation == "conflict" or (relation == "support" and due and current.get("due") != due):
                item.update(due=None, status="review", conflict="截止时间需要核对")
        else:
            existing = _existing(store, platform, course, item["source_id"])
            if existing and _same_source(json.loads(existing["payload"]), source):
                ids.append(existing["id"])
                continue
        ids.append(store.ingest(item, atomic_batch=True))
    return ids
