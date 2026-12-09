"""从专用浏览器中读取 MOOC Reminder 的本地事项缓存。"""
from argparse import Namespace
from datetime import datetime, timedelta, timezone
import logging
import os
import time
from urllib.parse import urlsplit

from main import acquire_lock
from noticehub.bootstrap.cli import load_settings
from noticehub.store import Store
from noticehub.mooc_source import EXTENSION, ROOT, read, write

COURSES = "https://www.icourse163.org/home.htm#/home/course"
BEIJING = timezone(timedelta(hours=8))


def course_link(value):
    url = urlsplit(value or "")
    return value if url.scheme == "https" and url.netloc == "www.icourse163.org" else ""


def sync_items(store, items, selected=None, previous=None):
    stamp = datetime.now(BEIJING).replace(tzinfo=None, microsecond=0).isoformat()
    current = {}
    for item in items:
        if selected is not None and str(item.get("courseId") or "") not in selected:
            continue
        if not item.get("uid") or not item.get("title") or item.get("courseType") == "manual":
            continue
        uid = item["uid"]
        current[uid] = item
        if previous and previous.get(uid) == item:
            continue
        raw = item.get("deadline") or ""
        try:
            point = datetime.fromisoformat(raw)
            due = point.astimezone(BEIJING).replace(tzinfo=None, microsecond=0).isoformat() if point.tzinfo else ""
        except (ValueError, TypeError):
            due = ""
        peer_review = item.get("hwPhase") == "peerreview"
        review = item.get("type") == "exam" or peer_review
        manual = bool(item.get("manuallyCheckedOff") and item.get("checkedOff"))
        done = manual or (not review and bool(item.get("autoDetectedCompleted") and item.get("checkedOff")))
        status = "扩展内已勾选" if manual else "平台已完成" if done else "完成情况待核对" if review else "未完成"
        group = "中国大学 MOOC · " + (item.get("courseName") or item.get("courseId") or "课程")
        deadline_label = "互评阶段截止：" if peer_review else "截止："
        body = "\n".join(filter(None, [group, item["title"], status, deadline_label + (due or "待核对"), course_link(item.get("pageUrl"))]))
        store.sync_platform_work(dict(msg_id="mooc:" + str(item["uid"]), source="mooc", event="COURSE_WORK",
            ts=stamp, received_at=stamp, content=body, group_id=str(item.get("termId") or ""),
            group_name=group, work_title=item["title"], work_due=due, needs_review=review, work_submitted=done))
    return current


def run():
    from playwright.sync_api import Error as BrowserError, sync_playwright
    settings = load_settings(Namespace())
    lock = acquire_lock(settings.data_dir / "mooc-browser.lock")
    if lock is None:
        return
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(ROOT / "vendor/mooc-browser")
    store = Store(settings.data_dir / "digest.sqlite3")
    if read(store, "paused", False):
        lock.close()
        return
    state = read(store, "status", {})
    state["active_request"] = read(store, "request", {}).get("id")
    try:
        with sync_playwright() as pw:
            interactive = read(store, "request", {}).get("action") == "login"
            while not read(store, "paused", False):
                try:
                    next_mode = collect(pw, settings, store, state, interactive)
                except BrowserError as error:
                    if not interactive or "has been closed" not in str(error):
                        raise
                    next_mode = False
                if next_mode is None:
                    break
                interactive = next_mode
    except Exception:
        if not state.get("error"):
            state["error"] = "专用浏览器已关闭或连接中断。可在设置页重新连接。"
        raise
    finally:
        state.update(heartbeat=0, refreshing=False)
        state["handled"] = state.get("active_request", state.get("handled"))
        write(store, "status", state)
        lock.close()


def collect(pw, settings, store, state, interactive):
    bundled = ROOT / "vendor/mooc-cft-159/chrome-win64/chrome.exe"
    ctx = pw.chromium.launch_persistent_context(str(settings.data_dir / "mooc-profile"),
        channel="chromium", headless=not interactive, chromium_sandbox=True, no_viewport=True,
        executable_path=str(bundled) if bundled.is_file() else None,
        args=[f"--disable-extensions-except={EXTENSION}", f"--load-extension={EXTENSION}"])
    worker = next(iter(ctx.service_workers), None) or ctx.wait_for_event("serviceworker", timeout=30000)
    info = worker.evaluate("() => [chrome.runtime.getManifest().name, chrome.runtime.getManifest().version, chrome.runtime.getURL('src/popup/popup.html')]")
    if info[:2] != ["MOOC Reminder", "1.2.2"]:
        raise RuntimeError("未找到固定版本的 MOOC Reminder")
    desk = ctx.pages[0] if ctx.pages else ctx.new_page()
    popup = ctx.new_page()
    popup.goto(info[2])
    desk.bring_to_front()
    desk.goto(COURSES, wait_until="commit", timeout=60000)
    previous = None
    refresh_requested = False
    state.update(error="", heartbeat=time.time(), refreshing=False)
    saved = None
    while ctx.pages and not read(store, "paused", False):
        if popup.is_closed() or popup.url != info[2]:
            popup = ctx.new_page()
            popup.goto(info[2])
            if not desk.is_closed():
                desk.bring_to_front()
        cache = popup.evaluate("() => chrome.storage.local.get(['homework_items','last_sync','courses','api_status','sync_errors'])")
        items = cache.get("homework_items", [])
        selected = read(store, "selected")
        previous = sync_items(store, items, selected, previous)
        courses = cache.get("courses") or []
        catalog = {str(c["courseId"]): c.get("courseName") or str(c["courseId"])
                   for c in courses if c.get("courseId") and c.get("courseType") != "manual"}
        latest = cache.get("last_sync")
        if latest and latest != state.get("last_sync") and not state.get("refreshing"):
            state["error"] = ""
        api_status = cache.get("api_status") or {}
        if api_status.get("status") == "api_no_session" and api_status.get("checkedAt", "") > (latest or ""):
            state["error"] = "登录已失效，请打开官方登录页。"
        failures = cache.get("sync_errors") or []
        if failures and failures[-1].get("time", "") > (latest or "") and not state.get("error"):
            state["error"] = "扩展报告读取异常，请重新同步或检查登录状态。"
        state.update(courses=len(catalog), items=len(items),
                     catalog=[{"id": k, "name": v} for k, v in catalog.items()])
        if latest:
            state["last_sync"] = latest
        request = read(store, "request", {})
        command = request.get("action") if request.get("id") != state.get("handled") else None
        if command:
            state["active_request"] = request["id"]
        if command == "login":
            if not interactive:
                ctx.close()
                return True
            if desk.is_closed():
                desk = ctx.new_page()
            desk.goto(COURSES, wait_until="commit")
            desk.bring_to_front()
        elif command == "sync" or (courses and not refresh_requested):
            refresh_requested = True
            state.update(last_attempt=time.time(), heartbeat=time.time(), refreshing=True)
            write(store, "status", state)
            if not latest:
                link = next((c["pageUrl"] for c in courses if course_link(c.get("pageUrl"))), "")
                if link:
                    ctx.new_page().goto(link, wait_until="commit")
            result = popup.evaluate("() => chrome.runtime.sendMessage({type: 'TRIGGER_SCRAPE'})")
            state.update(refreshing=False, error="")
            if not result or not result.get("success"):
                state["error"] = str((result or {}).get("error") or "扩展未确认刷新")[:240]
            if command:
                state["handled"] = request["id"]
            # 下一次读到新缓存、完成入库后，再对网页公布刷新结果。
            continue
        if command:
            state["handled"] = request["id"]
        if state != saved or time.time() - state["heartbeat"] >= 12:
            state["heartbeat"] = time.time()
            write(store, "status", state)
            saved = state.copy()
        pause(ctx)
    ctx.close()
    # 用户关闭登录窗口后继续后台读取；网页的暂停开关由外层循环检查。
    return False if interactive else None


def pause(ctx):
    from playwright.sync_api import TimeoutError as BrowserTimeout
    try:
        ctx.wait_for_event("close", timeout=4000)
    except BrowserTimeout:
        pass


if __name__ == "__main__":
    try:
        run()
    except Exception as exc:
        logging.error("MOOC 连接结束：%s", type(exc).__name__)
        raise SystemExit(1)
