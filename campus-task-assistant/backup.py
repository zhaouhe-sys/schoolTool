"""Create a consistent SQLite copy without overwriting an existing file."""
import argparse
import sqlite3
from pathlib import Path

def backup(source, target):
    if not source.is_file():
        raise FileNotFoundError(source)
    with target.open("xb"):
        pass
    src=sqlite3.connect(source.resolve().as_uri()+"?mode=ro",uri=True)
    dst=sqlite3.connect(target)
    try:
        src.backup(dst)
        if dst.execute("PRAGMA integrity_check").fetchone()[0]!="ok":
            raise ValueError("SQLite integrity check failed")
    finally:
        dst.close()
        src.close()

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("source",type=Path)
    parser.add_argument("new_copy",type=Path)
    args=parser.parse_args()
    backup(args.source,args.new_copy)
