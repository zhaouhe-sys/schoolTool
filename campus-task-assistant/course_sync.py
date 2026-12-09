"""Manual read-only course sync. Credentials remain with the upstream clients."""
import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit
from store import Store
from announcements import announcement_rows

BJ = timezone(timedelta(hours=8))
ROOT = Path(__file__).resolve().parent
PINS = {"xxt":"74b843ad4a3439a6ee5ba33f6a3288d9be6ed990",
        "ykt":"1e161eb5d9fcc5d36e416fbbfa3de59418252eb8"}

def clock(raw):
    if not raw:
        return None
    if isinstance(raw, (int, float)):
        return datetime.fromtimestamp(raw / 1000, BJ).isoformat()
    if not re.search(r"\d{1,2}:\d{2}", raw):
        return None
    try:
        value = datetime.fromisoformat(raw.strip().replace("/", "-"))
        return (value if value.tzinfo else value.replace(tzinfo=BJ)).isoformat()
    except ValueError:
        return None

def rain_rows(data, region):
    course = data["course"]
    scope = f"{region}/{course['classroomId']}/{course['courseId']}"
    yield from announcement_rows(data.get("announcements", []), course["name"], scope, clock)
    for kind, records in (("activity",data["activities"]),("leaf",data["leaves"])):
        for item in records:
            if kind == "activity":
                if item["type"] not in (5,19):
                    continue
                key, title = item["id"], item["title"]
                raw, published = None, clock(item["createTime"])
            else:
                if item["leafType"] not in (5,6,19):
                    continue
                key, title = item["leafId"], item["name"]
                raw, published = item["scoreDeadline"], None
            if not key:
                raise ValueError("missing platform id")
            yield dict(platform="雨课堂",course=course["name"],source_id=f"{scope}/{kind}/{key}",
                       title=title,evidence=f"{course['name']} / {kind} {key} / {title}",
                       published=published,due=clock(raw),due_raw=str(raw or ""),
                       platform_status=item.get("status",item.get("finished")),
                       status="review" if not raw else "pending")

def xxt_read(args):
    sys.path.insert(0,str(args.upstream.resolve()))
    from xuexitong_mcp.client import ChaoxingClient
    client=ChaoxingClient(config_dir=str(args.credentials.resolve()))
    if not client.ensure_login().ok:
        raise PermissionError()
    courses=client.fetch_courses(refresh=True)
    if args.list:
        return [{k:c[k] for k in ("name","clazzid","courseid")} for c in courses]
    course=next((c for c in courses if str(c["clazzid"])==args.classroom and str(c["courseid"])==args.course),None)
    if course is None:
        raise LookupError()
    rows=[]
    for item in client.fetch_homework(course,refresh=True)["items"]:
        params={k.lower():v for k,v in parse_qsl(urlsplit(item["url"]).query)}
        key=params.get("workid") or params.get("homeworkid")
        if not key:
            raise ValueError("missing stable homework id")
        detail=client.fetch_homework_detail(course,item["index"])
        raw=detail.get("deadline")
        due=clock(raw)
        status=item["status"]
        rows.append(dict(platform="学习通",course=course["name"],source_id=f"{args.course}/{args.classroom}/{key}",
                         title=item["title"],evidence=f"{item['title']} / {status} / {raw or '截止未知'}",
                         due=due,due_raw=raw,platform_status=status,
                         status="done" if status in {"已完成","待批阅","已批阅","已提交","已批改"} else ("pending" if due else "review")))
    return rows

def main():
    p=argparse.ArgumentParser()
    p.add_argument("platform",choices=PINS)
    p.add_argument("--upstream",type=Path,required=True)
    p.add_argument("--credentials",type=Path,required=True)
    p.add_argument("--db",type=Path,default=ROOT/"local.sqlite")
    p.add_argument("--node",default="node")
    p.add_argument("--region",default="standard",choices=["standard","hetang","changjiang","huanghe"])
    p.add_argument("--list",action="store_true")
    p.add_argument("--classroom")
    p.add_argument("--course")
    a=p.parse_args()
    if not a.list and not (a.classroom and a.course):
        p.error("同步须指定 --classroom 和 --course")
    db=None if a.list else Store(a.db)
    source="/".join(filter(None,[a.platform,a.region if a.platform=="ykt" else None,a.classroom,a.course]))
    try:
        rev=subprocess.check_output(["git","-C",str(a.upstream),"rev-parse","HEAD"],text=True,stderr=subprocess.DEVNULL).strip()
        if rev!=PINS[a.platform]:
            raise ValueError("unexpected revision")
        if a.platform=="xxt":
            rows=xxt_read(a)
        else:
            cmd=[a.node,"--experimental-transform-types",str(ROOT/"rain-reader.mjs"),str(a.upstream),a.region]
            if not a.list:
                cmd += [a.classroom,a.course]
            result=subprocess.run(cmd,env={**os.environ,"YKT_STATE_DIR":str(a.credentials.resolve())},capture_output=True,timeout=180)
            if result.returncode==2:
                raise PermissionError()
            result.check_returncode()
            data=json.loads(result.stdout)
            rows=data if a.list else list(rain_rows(data,a.region))
        if a.list:
            print(json.dumps(rows,ensure_ascii=False,indent=2))
        else:
            with db.db:
                db.db.execute('BEGIN IMMEDIATE')
                for row in rows:
                    db.ingest(row, atomic_batch=True)
            db.sync_result(source)
            print(f"读取 {len(rows)} 条来源记录")
    except Exception as exc:
        error="登录失效或尚未登录" if isinstance(exc,PermissionError) else f"读取失败（{type(exc).__name__}），请核对依赖、课程和区域"
        if db:
            db.sync_result(source,error)
        print(error,file=sys.stderr)
        return 1
    finally:
        if db:
            db.db.close()
    return 0

if __name__=="__main__":
    sys.exit(main())

