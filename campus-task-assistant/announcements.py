"""Local extraction of course announcements; keep event-relative deadlines verbatim."""
import html
import re


def announcement_rows(records, course, scope, clock):
    for notice in records:
        title = notice["title"]
        body = html.unescape(re.sub(r"<[^>]+>", " ", notice["text"])).strip()
        evidence = title + "\n" + body
        files = notice.get("files", [])
        for file in files:
            evidence += "\n\n附件：" + file["name"] + "\n" + (file["text"] or file["reason"])
        base = dict(platform="雨课堂", course=course, evidence=evidence,
                    published=clock(notice["published"]), due=None, status="review",
                    attachment_unparsed=bool(notice.get("images") or any(f["reason"] for f in files) or (notice["attachment"] and not files)))
        actions = []
        collect = re.search(r"([^，。\n]{1,18}实验课)收(第[一二三四五六七八九十\d]+次实验报告)", body)
        if collect:
            when = collect[1].strip()
            actions.append(("report", "交" + collect[2], collect[0], when))
        lab = re.search(r"(第[一二三四五六七八九十\d]+次实验)内容[：:]", body)
        if lab and "预习" in body:
            actions.append(("prep", "预习"+lab[1]+"并撰写预习报告", body[lab.start():], "实验课前"))
        if not actions:
            deadline = re.search(r"提交时间[：:，]?\s*([^。\n]+)", body)
            if deadline:
                actions.append(("assignment",title,body,deadline[1]))
            elif "有需要的同学可以" in body:
                continue
            else:
                actions.append(("review",title,body or "附件内容未解析",""))
        for kind, action, requirement, raw in actions:
            yield dict(base,source_id=f"{scope}/announcement/{notice['id']}/{kind}",
                       title=action,requirements=requirement,due_raw=raw,
                       optional="选做" in evidence)
