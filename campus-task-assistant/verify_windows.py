"""Windows acceptance smoke test using a disposable profile, database and test token."""
import argparse
from backup import backup
import os
import secrets
import socket
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright
from test_trial import FORM

ROOT=Path(__file__).resolve().parent

def main(old_db=None):
    with tempfile.TemporaryDirectory() as temporary, sync_playwright() as driver:
        path=Path(temporary)/"trial.sqlite"
        if old_db:
            backup(old_db,path)
        token=secrets.token_hex(24)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port=sock.getsockname()[1]
        url=f"http://127.0.0.1:{port}"
        browser=driver.chromium.launch(channel="msedge")
        page=browser.new_page(viewport={"width":390,"height":844})
        for first in (True,False):
            process=subprocess.Popen(["powershell","-NoProfile","-ExecutionPolicy","Bypass","-File",str(ROOT/"start.ps1"),"-Database",str(path),"-Port",str(port)],env={**os.environ,"CAMPUS_TOKEN":token},stdout=subprocess.DEVNULL)
            try:
                for attempt in range(100):
                    try:
                        with urllib.request.urlopen(url,timeout=1):break
                    except OSError:time.sleep(.1)
                page.goto(url)
                page.locator("#load").click()
                if old_db:
                    if first:
                        card=page.locator("article").filter(has_text="实践访谈提纲").first
                        card.locator("summary").click()
                        card.locator("details pre").wait_for()
                        card.get_by_role("button",name="完成",exact=True).click()
                    page.locator("#view").select_option("done")
                    page.locator("article").filter(has_text="实践访谈提纲").first.wait_for()
                    print("QQ historical test notice visible as done", "before restart" if first else "after restart")
                    continue
                if first:
                    page.get_by_text("手工录入或关联通知",exact=True).click()
                    for key,value in FORM.items():
                        field=page.locator(f'[name="{key}"]')
                        if key in ("applies","platform"):field.select_option(value)
                        else:field.fill(value)
                    page.get_by_role("button",name="保存到待办").click()
                    card=page.locator("article")
                    card.get_by_text("原始同步值与修改依据").click()
                    card.get_by_text("学习通第三次作业",exact=False).last.wait_for()
                    card.get_by_role("button",name="完成",exact=True).click()
                page.locator("#view").select_option("done")
                page.locator("article").get_by_text("交自控实验报告",exact=False).first.wait_for()
                print("completed task visible", "before restart" if first else "after restart")
            finally:
                subprocess.run(["taskkill","/PID",str(process.pid),"/T","/F"],stdout=subprocess.DEVNULL)
                process.wait()
        browser.close()

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--old-db",type=Path)
    main(parser.parse_args().old_db)
