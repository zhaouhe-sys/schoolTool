"""Compact Rain Classroom home. The detail editor remains available per task."""
import tkinter as tk
from datetime import datetime
from rain_scope import CATALOG,scope,choose
import json

BG="#f1f1f3"
BLUE="#196de1"
INK="#17191d"
MUTED="#727985"

class Home:
    def __init__(self,app):
        self.app=app
        self.tab="今天"
        self.offset=0
        self.root=app.root
        for child in self.root.winfo_children():
            if child is not app.window:child.destroy()
        app.window.withdraw()
        self.root.geometry("360x540")
        self.root.minsize(360,400)
        self.canvas=tk.Canvas(self.root,bg=BG,highlightthickness=0)
        self.canvas.pack(fill="both",expand=True)
        self.canvas.bind("<Configure>",lambda _:self.draw())
        self.canvas.bind("<MouseWheel>",self.scroll)
        self.draw()

    def scroll(self,e):
        self.offset=max(0,min(self.limit,self.offset+(-1 if e.delta>0 else 1)))
        self.draw()

    def text(self,x,y,value,size=9,color=INK,bold=False):
        return self.canvas.create_text(x,y,text=value,anchor="w",fill=color,font=("Microsoft YaHei UI",size,"bold" if bold else "normal"))

    def pill(self,x,y,w,h,color,fn=None,r=12):
        pts=[x+r,y,x+w-r,y,x+w,y,x+w,y+r,x+w,y+h-r,x+w,y+h,x+w-r,y+h,x+r,y+h,x,y+h,x,y+h-r,x,y+r,x,y]
        item=self.canvas.create_polygon(pts,smooth=True,fill=color,outline="")
        if fn:self.canvas.tag_bind(item,"<Button-1>",lambda _:fn())
        return item

    def button(self,x,y,w,h,label,fn,active=False):
        self.pill(x,y,w,h,BLUE if active else "#e9eaed",fn)
        t=self.canvas.create_text(x+w/2,y+h/2,text=label,fill="white" if active else MUTED,font=("Microsoft YaHei UI",9,"bold"))
        self.canvas.tag_bind(t,"<Button-1>",lambda _:fn())

    def select(self,tab):
        self.tab=tab;self.offset=0;self.draw()

    def open_task(self,row):
        self.app.view.set("已完成" if row["status"]=="done" else "未完成")
        self.app.open()
        self.app.table.selection_set(str(row["id"]))
        self.app.table.see(str(row["id"]))
        self.app.detail()

    def draw(self):
        c=self.canvas;c.delete("all")
        w=max(360,c.winfo_width());h=max(400,c.winfo_height())
        rows=list(self.app.rows.values())
        active=[r for r in rows if r["status"] in ("review","pending")]
        today=datetime.now().strftime("%Y-%m-%d")
        due=[r for r in active if (r.get("due") or "").startswith(today)]
        self.pill(15,17,28,28,BLUE,r=14);self.text(22,31,"☂",12,"white",True)
        self.text(54,23,"今天有截止事项" if due else "今天暂无已确认截止",11,INK,True)
        self.text(54,44,f"长江雨课堂 · {len(active)} 项未完成",8,MUTED)
        self.button(w-46,17,32,29,"↻",self.app.sync)
        c.create_line(0,63,w,63,fill="#d9dadd")
        self.pill(12,69,w-24,32,"white")
        for i,(tab,label) in enumerate(zip(("今天","课程","作业","动态"),("● 今天","▦ 课程","☰ 作业","▥ 动态"))):
            width=(w-28)/4
            self.button(15+i*width,72,width-5,26,label,lambda t=tab:self.select(t),tab==self.tab)
        title={"今天":datetime.now().strftime("%m月%d日"),"课程":"本学期课程","作业":"待办与待核对","动态":"最近更新"}[self.tab]
        self.text(15,121,title,10,INK,True)
        catalog=json.loads(CATALOG.read_text(encoding="utf8"));term,ids=scope(catalog)
        self.button(w-97,109,82,24,"课程范围",lambda:choose(self.root,self.app.refresh))
        if self.tab=="课程":
            cards=[(r["name"],f"学期 {r['term']}",lambda:choose(self.root,self.app.refresh)) for r in catalog if str(r["classroomId"])+"/"+str(r["courseId"]) in ids]
        else:
            data=due if self.tab=="今天" else sorted(rows,key=lambda r:r.get("updated",""),reverse=True) if self.tab=="动态" else sorted(active,key=lambda r:r.get("due") or "9999")
            cards=[(r["title"],r["course"]+"  ·  "+str(r.get("due_raw") or r.get("due") or "时间待核对"),lambda r=r:self.open_task(r)) for r in data]
        visible=max(1,(h-175)//66);self.limit=max(0,len(cards)-visible);self.offset=min(self.offset,self.limit)
        if not cards:
            self.pill(12,143,w-24,108,"white");self.text(30,173,"今天暂无已确认截止" if self.tab=="今天" else "暂无记录",12,INK,True)
            self.button(28,198,140,30,"查看作业与待核对",lambda:self.select("作业"))
        for i,(name,sub,fn) in enumerate(cards[self.offset:self.offset+visible]):
            y=143+i*66;self.pill(12,y,w-24,59,"white",fn)
            for t in [self.text(25,y+20,name[:24],10,INK,True),self.text(25,y+41,sub[:33],8,MUTED)]:
                c.tag_bind(t,"<Button-1>",lambda _,f=fn:f())
        self.text(14,h-14,f"{term} 学期",8,MUTED)
        if self.limit:self.text(w-136,h-14,f"滚轮翻阅  {self.offset+1} / {len(cards)}",8,MUTED)
