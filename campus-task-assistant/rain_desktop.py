"""Windows mini widget and detail window for the Rain Classroom reader."""
import json
import ttkbootstrap as tb
from rain_scope import choose, scope, CATALOG
import os
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk, simpledialog, messagebox
from datetime import datetime,timedelta,timezone
from store import Store

ROOT=Path(__file__).resolve().parent
DB=Path(os.environ["LOCALAPPDATA"])/"CampusTasks"/"tasks.sqlite"
UPSTREAM=Path(os.environ.get("CAMPUS_UPSTREAM",r"D:\1Codex\2026-11-03\qq-mooc-windows-aurabot-snowluma-deepseek\work"))/"yuketang-mcp"

class Assistant:
    def __init__(self):
        self.root=tb.Window(themename='flatly')
        self.root.option_add('*Font',('Microsoft YaHei UI',10))
        self.root.title("雨课堂小助手")
        self.root.attributes("-topmost",True)
        self.root.geometry(f"345x105+{max(0,self.root.winfo_screenwidth()-350)}+90")
        self.db=Store(DB)
        self.status=tk.StringVar(value="长江雨课堂")
        ttk.Label(self.root,textvariable=self.status,padding=10,font=("Microsoft YaHei UI",13,"bold")).pack()
        ttk.Button(self.root,text="打开我的雨课堂事项",command=self.open).pack(fill="x",padx=10)
        self.window=tk.Toplevel(self.root)
        self.window.title("雨课堂小助手 · 事项详情")
        self.window.geometry("900x630")
        self.window.protocol("WM_DELETE_WINDOW",self.window.withdraw)
        top=ttk.Frame(self.window,padding=10);top.pack(fill="x")
        self.view=tk.StringVar(value="未完成")
        for name in ("未完成","待确认","已完成"):
            ttk.Radiobutton(top,text=name,variable=self.view,value=name,command=self.refresh).pack(side="left")
        ttk.Button(top,text="课程范围",command=lambda:choose(self.window,self.refresh)).pack(side="right",padx=4)
        self.sync_btn=ttk.Button(top,text="同步所选课程",command=self.sync)
        self.sync_btn.pack(side="right")
        ttk.Button(top,text="扫码登录",command=lambda:self.launch("platform_login.py","ykt")).pack(side="right")
        self.table=ttk.Treeview(self.window,columns=("course","title","due"),show="headings",selectmode="browse",height=10)
        for k,h,w in (("course","课程",160),("title","事项",340),("due","截止",210)):
            self.table.heading(k,text=h);self.table.column(k,width=w)
        self.table.pack(fill="both",expand=True,padx=10)
        self.table.bind("<<TreeviewSelect>>",lambda _:self.detail())
        self.text=tk.Text(self.window,relief="flat",background="#f5f6f8",font=("Microsoft YaHei UI",11),height=9,wrap="word",padx=8,pady=5)
        self.text.pack(fill="both",expand=True,padx=10,pady=6)
        bar=ttk.Frame(self.window,padding=6);bar.pack(fill="x")
        for label,fn in (("标记完成",lambda:self.edit("done")),("恢复待办",lambda:self.edit("pending")),("确认截止时间",self.confirm)):
            ttk.Button(bar,text=label,command=fn).pack(side="left",padx=3)
        self.refresh()

        from rain_home import Home
        self.home=Home(self)

    def launch(self,*args):
        return subprocess.Popen([sys.executable,*args],cwd=ROOT,creationflags=subprocess.CREATE_NO_WINDOW,env={**os.environ,"PYTHONUTF8":"1"})

    def open(self):
        self.refresh();self.window.deiconify();self.window.lift()

    def refresh(self):
        term,selected=scope(json.loads(CATALOG.read_text(encoding="utf8")))
        rows=[r for r in self.db.tasks() if r["platform"]=="雨课堂" and "/".join(r["source_id"].split("/")[1:3]) in selected]
        self.rows={str(r["id"]):r for r in rows}
        self.status.set(f"雨课堂  {term}   ·   {sum(r['status'] in ('pending','review') for r in rows)} 项未完成")
        self.table.delete(*self.table.get_children())
        for r in sorted(rows,key=lambda r:(not bool(r.get("due")),r.get("due") or "",r["course"])):
            if r["status"] in {"未完成":("pending","review"),"待确认":("review",),"已完成":("done",)}[self.view.get()]:
                self.table.insert("","end",iid=str(r["id"]),values=(r["course"],r["title"],r.get("due") or r.get("due_raw") or "待核对"))
        ids=self.table.get_children()
        if ids:self.table.selection_set(ids[0])
        self.detail()
        if hasattr(self,"home"):self.home.draw()

    def selected(self):
        ids=self.table.selection()
        return self.rows.get(ids[0]) if ids else None

    def detail(self):
        r=self.selected()
        self.text.configure(state="normal");self.text.delete("1.0","end")
        if r:self.text.insert("end",r["evidence"])
        self.text.configure(state="disabled")

    def edit(self,status):
        r=self.selected()
        if r:self.db.edit(r["id"],{"status":status});self.refresh()

    def confirm(self):
        r=self.selected()
        if not r:return
        value=simpledialog.askstring("核对截止时间","北京时间，例如 2026-11-20 18:00",parent=self.window)
        if not value:return
        try:due=datetime.strptime(value,"%Y-%m-%d %H:%M").replace(tzinfo=timezone(timedelta(hours=8)))
        except ValueError:return messagebox.showerror("日期格式","请填写年-月-日 时:分",parent=self.window)
        self.db.confirm(r["id"],{"due":due.isoformat(),"review_note":"本人在雨课堂桌面助手核对"});self.refresh()

    def sync(self):
        task=self.launch("sync_all.py","ykt","--selected","--upstream",str(UPSTREAM),"--credentials",str(Path.home()/".yuketang-mcp"),"--region","changjiang","--db",str(DB))
        self.sync_btn.configure(state="disabled",text="正在同步…")
        def check():
            if task.poll() is None:self.root.after(1000,check);return
            self.refresh();self.sync_btn.configure(state="normal",text="同步所选课程")
            if task.returncode:messagebox.showwarning("同步未完成","部分课程读取失败，请检查登录状态。",parent=self.window)
        check()

if __name__=="__main__":
    Assistant().root.mainloop()
