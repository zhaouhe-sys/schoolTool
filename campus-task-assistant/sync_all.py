"""Scan every enrolled class using the same read-only single-course adapter."""
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

def main():
    selected="--selected" in sys.argv
    if selected:sys.argv.remove("--selected")
    command=[sys.executable,str(Path(__file__).with_name("course_sync.py")),*sys.argv[1:]]
    courses=json.loads(subprocess.check_output(command+["--list"],encoding="utf8"))
    if sys.argv[1]=="ykt":
        from rain_scope import CATALOG,scope,key
        CATALOG.write_text(json.dumps(courses,ensure_ascii=False),encoding="utf8")
        if selected:
            _,ids=scope(courses)
            courses=[c for c in courses if key(c) in ids]
    def sync(course):
        classroom=str(course.get("classroomId",course.get("clazzid")))
        course_id=str(course.get("courseId",course.get("courseid")))
        result=subprocess.run(command+["--classroom",classroom,"--course",course_id],capture_output=True)
        return result.returncode
    print(f"开始扫描 {len(courses)} 个课程班",flush=True)
    with ThreadPoolExecutor(3) as pool:
        errors=sum(code!=0 for code in pool.map(sync,courses))
    print(f"课程班 {len(courses)}，成功 {len(courses)-errors}，失败 {errors}",flush=True)
    return int(bool(errors))

if __name__=="__main__":
    sys.exit(main())
