"""群务台和本机 MOOC 读取进程之间的控制接口。"""
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Lock
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
EXTENSION = ROOT / "vendor/mooc-reminder-1.2.2/MOOC_reminder"
_command_lock = Lock()


def read(store, key, default=None):
    return json.loads(store.meta_get("mooc_" + key, json.dumps(default)))


def write(store, key, value):
    store.meta_set("mooc_" + key, json.dumps(value, ensure_ascii=False))


def status(store):
    state = read(store, "status", {})
    request = read(store, "request", {})
    now = time.time()
    live = now - state.get("heartbeat", 0) < (150 if state.get("refreshing") else 30)
    pending = bool(request and request["id"] != state.get("handled"))
    expired = pending and now - request["time"] > 180
    paused = read(store, "paused", False)
    busy = (pending and not expired) or (live and bool(state.get("refreshing")))
    installed = (EXTENSION / "manifest.json").is_file()
    if not installed:
        label = "读取组件尚未安装"
    elif paused:
        label = "正在停止…" if live else "已停止收集"
    elif busy:
        label = "正在连接或同步…"
    else:
        label = "读取组件运行中" if live else "读取组件已关闭"
    return dict(state, ok=True, live=live, busy=busy, paused=paused, label=label,
                error=("读取进程未响应，请重新连接。" if expired else state.get("error", "")),
                selected=read(store, "selected"), installed=installed)


def action(store, body):
    with _command_lock:
        state = status(store)
        name = body.get("action")
        if name == "select":
            selected = body.get("courses")
            known = {c["id"] for c in state.get("catalog", [])}
            if selected is not None and (not isinstance(selected, list) or
                    any(not isinstance(i, str) or i not in known for i in selected)):
                raise ValueError("课程目录已变化，请刷新设置页。")
            write(store, "selected", selected)
        elif name == "stop":
            write(store, "paused", True)
            write(store, "request", {})
        elif name in {"login", "sync"}:
            if not state["installed"]:
                raise ValueError("请先运行 tools/install-mooc.ps1 安装读取组件。")
            if state["paused"] and state["live"]:
                raise ValueError("正在关闭专用浏览器，请稍后再连接。")
            if state["busy"]:
                return state
            write(store, "paused", False)
            write(store, "request", {"id": uuid4().hex, "action": name, "time": time.time()})
            if not state["live"] or state["paused"]:
                try:
                    subprocess.Popen([sys.executable, str(ROOT / "mooc_sync.py")], cwd=ROOT,
                                     env={**os.environ, "NOTICEHUB_DATA_DIR": str(store.path.parent.resolve())},
                                     creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
                except OSError:
                    write(store, "request", {})
                    raise
        else:
            raise ValueError("未知的 MOOC 操作")
        return status(store)
