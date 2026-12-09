"""Open official sign-in pages in an isolated local Edge session."""
import json
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlparse
from datetime import datetime, timezone
from playwright.sync_api import sync_playwright

def login(platform):
    root=Path(os.environ["LOCALAPPDATA"])/"CampusTasks"
    host="changjiang.yuketang.cn"
    url={"xxt":"https://i.chaoxing.com/base","ykt":"https://"+host}[platform]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="msedge",headless=False)
        context=browser.new_context()
        page=context.new_page()
        page.goto(url,wait_until="commit")
        for _ in range(360):
            if page.is_closed():return
            jar={c["name"]:c["value"] for c in context.cookies(url)}
            if platform=="xxt" and jar.get("_uid") and jar.get("uf"):
                dest=root/"xxt"/"session_cookies.json"
                data=jar
            elif platform=="ykt" and jar.get("sessionid") and urlparse(page.url).hostname==host:
                res=context.request.get(url+"/v2/api/web/courses/list?identity=2")
                if not res.ok or not isinstance(res.json().get("data",{}).get("list"),list):
                    time.sleep(2)
                    continue
                dest=Path.home()/".yuketang-mcp"/"session.changjiang.json"
                data=dict(region="changjiang",sessionid=jar["sessionid"],savedAt=datetime.now(timezone.utc).isoformat())
            else:
                time.sleep(2)
                continue
            dest.parent.mkdir(parents=True,exist_ok=True)
            tmp=dest.with_suffix(".pending")
            tmp.write_text(json.dumps(data),encoding="utf8")
            tmp.replace(dest)
            return

if __name__=="__main__":
    login(sys.argv[1])
