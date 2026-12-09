"""Loopback-only local service. Token kept separately from task database."""
import argparse
import subprocess
import sys
import hmac
import secrets
from http.cookies import SimpleCookie
import json
import os
from pathlib import Path
from http.server import HTTPServer, BaseHTTPRequestHandler
from store import Store
from notices import import_notice

ROOT = Path(__file__).parent

def serve(db_path, token, port=8765):
    browser_key = secrets.token_hex(32)
    workers = {}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def respond(self, status, data, mime='application/json; charset=utf-8'):
            body = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header('Content-Type', mime)
            if self.path=='/' and status==200:
                self.send_header('Set-Cookie',f'campus_view={browser_key}; HttpOnly; SameSite=Strict; Path=/')
                self.send_header('X-Frame-Options','DENY')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers(); self.wfile.write(body)

        def do_GET(self):
            self.dispatch()

        def do_POST(self):
            self.dispatch()

        def dispatch(self):
            host=self.headers.get('Host','')
            if host not in {f'127.0.0.1:{port}',f'localhost:{port}'}:
                return self.respond(403, {'error':'仅限本机访问'})
            if self.path == '/' and self.command == 'GET':
                return self.respond(200, (ROOT/'index.html').read_bytes(), 'text/html; charset=utf-8')
            cookies=SimpleCookie(self.headers.get('Cookie',''))
            browser=cookies.get('campus_view')
            local_session=browser and hmac.compare_digest(browser.value,browser_key)
            if self.command=='POST' and self.headers.get('Origin')!='http://'+host:
                local_session=False
            if not local_session and not hmac.compare_digest(self.headers.get('Authorization',''), 'Bearer '+token):
                return self.respond(401, {'error':'需要本地访问令牌'})
            db = Store(db_path)
            try:
                data = {}
                if self.command == 'POST':
                    size = int(self.headers.get('Content-Length','0'))
                    if not 0 < size <= 262144:
                        raise ValueError('请求大小不合法')
                    data = json.loads(self.rfile.read(size))
                    if not isinstance(data, dict):
                        raise ValueError('需要 JSON 对象')
                if self.path == '/api/tasks' and self.command == 'GET':
                    result = db.tasks()
                elif self.path == '/api/sources' and self.command == 'GET':
                    result = [dict(r) for r in db.db.execute('SELECT * FROM sync')]
                elif self.path in ('/api/login','/api/sync') and self.command == 'POST':
                    platform=data['platform']
                    if platform not in ('xxt','ykt'):
                        raise ValueError('Unknown platform')
                    key=(self.path,platform)
                    if key in workers and workers[key].poll() is None:
                        result={'message':'正在进行中'}
                    else:
                        if self.path=='/api/login':
                            args=['platform_login.py',platform]
                        else:
                            upstream=os.environ.get('CAMPUS_UPSTREAM')
                            if not upstream:
                                return self.respond(503,{'error':'请配置 CAMPUS_UPSTREAM 上游源码目录'})
                            repo,creds=('xuexitong-cli',Path(os.environ['LOCALAPPDATA'])/'CampusTasks'/'xxt') if platform=='xxt' else ('yuketang-mcp',Path.home()/'.yuketang-mcp')
                            args=['sync_all.py',platform,'--upstream',str(Path(upstream)/repo),'--credentials',str(creds),'--db',str(Path(db_path).resolve())]
                            if platform=='ykt':
                                args+=['--region','changjiang']
                        workers[key]=subprocess.Popen([sys.executable,*args],cwd=ROOT,env={**os.environ,'PYTHONUTF8':'1'},creationflags=subprocess.CREATE_NO_WINDOW)
                        result={'message':'已启动扫码窗口' if self.path=='/api/login' else '正在同步全部课程班'}
                elif self.path == '/api/notices' and self.command == 'POST':
                    result = {'ids':import_notice(db,data)}
                elif self.path == '/api/ingest' and self.command == 'POST':
                    result = {'id':db.ingest(data)}
                elif self.path == '/api/events' and self.command == 'POST':
                    result = db.event(data)
                elif self.path == '/api/events/processed' and self.command == 'POST':
                    db.processed(data['group'],data['source']); result={'ok':True}
                elif self.path == '/api/gateway' and self.command == 'POST':
                    if type(data.get('connected')) is not bool:
                        raise ValueError('Invalid gateway state')
                    from store import now
                    mark=now()
                    label='QQ 网关'
                    if not data['connected']:
                        db.sync_result(label,'连接中断，可能缺失自 '+mark+' 起的通知')
                    else:
                        previous=db.db.execute('SELECT error FROM sync WHERE source=?',(label,)).fetchone()
                        db.sync_result(label)
                        if previous and previous[0]:
                            db.sync_result('QQ 历史覆盖',previous[0]+'；恢复于 '+mark+'，请核对历史')
                    result={'ok':True}
                elif self.path == '/api/coverage' and self.command == 'GET':
                    result=[dict(r) for r in db.db.execute('SELECT group_id,min(received) AS collection_started,min(published) AS earliest_observed,count(*) AS received_count,sum(processed) AS processed_count FROM events GROUP BY group_id')]
                elif self.path == '/api/confirm' and self.command == 'POST':
                    db.confirm(int(data['id']),data['changes']); result={'ok':True}
                elif self.path == '/api/edit' and self.command == 'POST':
                    db.edit(int(data['id']), data['changes']); result={'ok':True}
                elif self.path.startswith('/api/history/') and self.command == 'GET':
                    result=[dict(r) for r in db.db.execute('SELECT * FROM history WHERE task_id=? ORDER BY rowid',(int(self.path.rsplit('/',1)[1]),))]
                else:
                    return self.respond(404, {'error':'不存在的接口'})
                self.respond(200, result)
            except (ValueError, KeyError, TypeError):
                self.respond(400, {'error':'字段不完整或格式错误，未完成操作'})
            finally:
                db.db.close()
    HTTPServer(('127.0.0.1', port), Handler).serve_forever()

if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--db',default=str(ROOT/'local.sqlite'))
    parser.add_argument('--port',type=int,default=8765)
    args=parser.parse_args()
    token=os.environ.get('CAMPUS_TOKEN','')
    if len(token)<24:
        raise SystemExit('请设置至少 24 字符的 CAMPUS_TOKEN 环境变量')
    print(f'校园事务助手 http://127.0.0.1:{args.port}；Ctrl+C 停止',flush=True)
    serve(args.db,token,args.port)
