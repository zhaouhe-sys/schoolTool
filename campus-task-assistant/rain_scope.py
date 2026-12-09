import json
import os
import re
import unicodedata
from pathlib import Path
import tkinter as tk
from tkinter import ttk,filedialog,messagebox

DATA=Path(os.environ["LOCALAPPDATA"])/"CampusTasks"
CATALOG=DATA/"rain-catalog.json"
PREF=DATA/"rain-scope.json"

def key(c):
    return str(c["classroomId"])+"/"+str(c["courseId"])

def scope(courses):
    term=max((int(c.get("term") or 0) for c in courses),default=0)
    default={key(c) for c in courses if c.get("term")==term}
    if PREF.exists():
        pref=json.loads(PREF.read_text(encoding="utf8"))
        return pref["term"],set(pref["selected"])
    return term,default

def excel_cells(path):
    if path.lower().endswith(".xls"):
        import xlrd
        book=xlrd.open_workbook(path)
        return [str(v.value) for sheet in book.sheets() for i in range(sheet.nrows) for v in sheet.row(i) if v.ctype==1]
    import openpyxl
    book=openpyxl.load_workbook(path,read_only=True,data_only=True)
    try:return [v for sheet in book for row in sheet.values for v in row if isinstance(v,str)]
    finally:book.close()

def norm(v):
    return re.sub(r"\s+","",unicodedata.normalize("NFKC",v)).casefold()

def choose(parent,done):
    courses=json.loads(CATALOG.read_text(encoding="utf8"))
    term,selected=scope(courses)
    win=tk.Toplevel(parent);win.title("课程范围");win.geometry("570x610")
    box=ttk.Frame(win,padding=18);box.pack(fill="both",expand=True)
    ttk.Label(box,text="选择本学期课程",font=("Microsoft YaHei UI",16,"bold")).pack(anchor="w")
    termvar=tk.StringVar(value=str(term))
    picker=ttk.Combobox(box,textvariable=termvar,values=sorted({str(c["term"]) for c in courses},reverse=True),state="readonly")
    picker.pack(fill="x",pady=8)
    info=tk.StringVar()
    ttk.Label(box,textvariable=info).pack(anchor="w")
    table=ttk.Treeview(box,columns=("on","name","term"),show="headings")
    for col,label,width in [("on","选用",54),("name","课程",300),("term","学期",85)]:
        table.heading(col,text=label);table.column(col,width=width)
    table.pack(fill="both",expand=True,pady=8)
    def draw():
        table.delete(*table.get_children())
        for c in sorted(courses,key=lambda x:(str(x["term"])!=termvar.get(),x["name"])):
            k=key(c);table.insert("","end",iid=k,values=("✓" if k in selected else "—",c["name"],c["term"]))
        info.set(f"已选 {len(selected)} 个课程班 · 点击一行可加入或移除")
    def toggle(e):
        k=table.identify_row(e.y)
        if k:
            selected.symmetric_difference_update({k})
            table.set(k,"on","✓" if k in selected else "—")
            info.set(f"已选 {len(selected)} 个课程班 · 点击一行可加入或移除")
    def by_term(_):
        selected.clear();selected.update(key(c) for c in courses if str(c["term"])==termvar.get());draw()
    def match():
        path=filedialog.askopenfilename(parent=win,filetypes=[("Excel课表","*.xlsx *.xls")])
        if not path:return
        try:cells=list(map(norm,excel_cells(path)))
        except Exception as exc:return messagebox.showerror("读取课表失败",str(exc),parent=win)
        hits={key(c) for c in courses if str(c["term"])==termvar.get() and any(norm(c["name"]) in cell for cell in cells)}
        if not hits:return messagebox.showinfo("未匹配到课程","请检查学期，或手动点选课程。",parent=win)
        selected.clear();selected.update(hits);draw()
    def save():
        PREF.write_text(json.dumps(dict(term=int(termvar.get()),selected=sorted(selected))),encoding="utf8")
        done();win.destroy()
    table.bind("<ButtonRelease-1>",toggle);picker.bind("<<ComboboxSelected>>",by_term)
    ttk.Button(box,text="从 Excel 课表匹配",command=match).pack(side="left")
    ttk.Button(box,text="保存课程范围",command=save).pack(side="right")
    draw()
