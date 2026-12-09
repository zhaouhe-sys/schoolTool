"""Local rain source lifecycle. Settings and health use the existing Store metadata."""
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import threading
import time
from rain_sync import sync, timestamp
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
DEFAULTS = {'enabled':False, 'courses':[], 'interval':30, 'upstream':'vendor/yuketang-mcp', 'node':'node', 'account':''}

class RainSource:
    def __init__(self, store):
        self.store = store
        self.config = {**DEFAULTS, **json.loads(store.meta_get('ykt_config','{}'))}
        self.state = json.loads(store.meta_get('ykt_health','{}'))
        self.state.update(busy=False, qr='', operation='')
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.process = None
        self.thread = None
        self.worker = None
        self.next_run = 0

    def status(self):
        return {'ok':True, 'config':{k:self.config[k] for k in ('enabled','courses','interval','account')}, **self.state}

    def save(self, payload):
        if not self.lock.acquire(blocking=False):
            raise ValueError('正在执行操作，请完成或停止后修改设置')
        try:
            return self._save(payload)
        finally:
            self.lock.release()

    def _save(self, payload):
        config = {**self.config, **{k:payload[k] for k in ('enabled','courses','interval') if k in payload}}
        if not isinstance(config['enabled'], bool) or type(config['interval']) is not int:
            raise ValueError('启用开关或同步间隔无效')
        config['interval'] = max(5,min(1440,int(config['interval'])))
        allowed = {str(c['classroomId']) for c in self.state.get('catalog',[])}
        if not isinstance(config['courses'],list) or any(str(x) not in allowed for x in config['courses']):
            raise ValueError('请先读取课程目录，再勾选课程')
        config['courses'] = list(dict.fromkeys(map(str,config['courses'])))
        self.store.meta_set('ykt_config',json.dumps(config,ensure_ascii=False))
        self.config = config
        self.next_run = 0
        return self.status()

    def _persist(self):
        self.store.meta_set('ykt_health',json.dumps({k:v for k,v in self.state.items() if k not in ('qr','busy','operation')},ensure_ascii=False))

    def _command(self, *args):
        upstream = Path(self.config['upstream'])
        if not upstream.is_absolute(): upstream = ROOT/upstream
        node = shutil.which(self.config['node']) or shutil.which('node')
        if not node or not (upstream/'dist/index.js').is_file():
            raise ValueError('读取组件未安装：请在群务台目录运行 tools/install-rain.ps1')
        return [node,'--disable-warning=ExperimentalWarning','--experimental-transform-types',str(ROOT/'tools/ykt-read.mjs'),str(upstream.resolve()),*args]

    def _kill(self):
        process = self.process
        if process and process.poll() is None:
            if os.name == 'nt':
                subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
            else: process.kill()

    def _read(self, *args, login=False):
        env = dict(os.environ)
        env['YKT_STATE_DIR'] = str(self.store.path.parent/'ykt-session')
        self.process = subprocess.Popen(self._command(*args),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',env=env,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        timer = threading.Timer(300 if login else 180,self._kill)
        timer.start()
        try:
            if login:
                first = self.process.stdout.readline()
                if first: self.state['qr'] = json.loads(first)['qr']
                result = self.process.stdout.read()
            else: result = self.process.stdout.read()
            code = self.process.wait()
            if code:
                message = self.process.stderr.read()
                try: detail = json.loads(message)
                except ValueError: detail = {'error':'读取组件异常或超时，请检查安装和网络后重试','category':'runtime'}
                self.state['category'] = detail.get('category','read')
                if self.state['category'] == 'auth': self.state['loggedIn'] = False
                raise ValueError(detail['error'])
            return json.loads(result)
        finally:
            timer.cancel()
            if self.process.poll() is None:
                self._kill()
                self.process.wait(timeout=5)
            self.process.stdout.close()
            self.process.stderr.close()
            self.process = None

    def request(self, operation):
        if operation not in ('catalog','sync','login','status'): raise ValueError('未知操作')
        if not self.lock.acquire(blocking=False): raise ValueError('已有操作进行中，请稍候')
        self.state.update(busy=True,operation=operation,error='',category='',qr='')
        self.worker = threading.Thread(target=self._work,args=(operation,),daemon=True,name='rain-sync')
        self.worker.start()
        return self.status()

    def _work(self, operation):
        try:
            self.state['last_attempt'] = timestamp(datetime.now(timezone.utc).isoformat())
            if operation == 'login':
                self._read('--login',login=True)
                operation = 'catalog'
            if operation == 'catalog':
                data = self._read()
                if data['account'] != self.config['account']:
                    self.config.update(account=data['account'],courses=[],enabled=False)
                    self.store.meta_set('ykt_config',json.dumps(self.config,ensure_ascii=False))
                self.state.update(catalog=data['courses'],loggedIn=True)
            elif operation == 'status':
                self.state['loggedIn'] = bool(self._read('--status').get('loggedIn'))
            elif operation == 'sync':
                if not self.config['courses']: raise ValueError('请先选择并保存课程')
                changed, failures = 0, []
                health = self.state.setdefault('courses',{})
                for classroom in self.config['courses']:
                    if self.stop_event.is_set(): raise ValueError('同步已停止，未完成的课程保留原数据')
                    try:
                        snapshot = self._read(classroom)
                        if self.stop_event.is_set(): raise ValueError('同步已停止，未写入本次结果')
                        if snapshot['account'] != self.config['account']:
                            self.config.update(enabled=False,courses=[],account='')
                            self.store.meta_set('ykt_config',json.dumps(self.config))
                            raise ValueError('登录账号已改变，订阅已停用，请重新读取并选择课程')
                        with closing(sqlite3.connect(self.store.path,timeout=20)) as db:
                            count = sync(db,snapshot)
                        changed += count
                        health[classroom] = {'last_success':timestamp(datetime.now(timezone.utc).isoformat()),'changed':count,'error':''}
                    except (ValueError, OSError, sqlite3.Error) as error:
                        failures.append(classroom)
                        health[classroom] = {**health.get(classroom,{}),'error':str(error)}
                        if self.state.get('category') == 'auth' or not self.config['account']:
                            self.state.update(changed=changed,failed_courses=failures)
                            raise
                self.state.update(changed=changed,failed_courses=failures)
                if failures: raise ValueError('部分课程同步失败，请查看课程状态；历史数据已保留')
            self.state['last_success' if operation == 'sync' else 'last_connection'] = timestamp(datetime.now(timezone.utc).isoformat())
        except (ValueError, OSError, sqlite3.Error) as error:
            self.state['error'] = str(error)
            if self.state.get('category') == 'auth':
                self.config['enabled'] = False
                self.store.meta_set('ykt_config',json.dumps(self.config,ensure_ascii=False))
        finally:
            self.next_run = time.monotonic()+self.config['interval']*60
            self.state.update(busy=False,qr='',operation='')
            try:
                self._persist()
            finally:
                self.lock.release()

    def start(self):
        if self.thread and self.thread.is_alive(): return
        self.stop_event.clear()
        self.thread = threading.Thread(target=self._loop,daemon=True,name='rain-schedule')
        self.thread.start()

    def _loop(self):
        while not self.stop_event.wait(5):
            if self.config['enabled'] and self.config['courses'] and time.monotonic() >= self.next_run and not self.lock.locked():
                try: self.request('sync')
                except ValueError: pass  # A manual request acquired the same lock.

    def stop(self):
        self.stop_event.set()
        self._kill()
        if self.worker and self.worker is not threading.current_thread(): self.worker.join(timeout=8)
        if self.thread: self.thread.join(timeout=6)

    def may_remind(self, task):
        if task.get('source') != 'yuketang': return True
        parts = task.get('task_key','').split(':')
        if not self.config['enabled'] or len(parts)<6 or parts[2]!=self.config['account'] or parts[3] not in self.config['courses']:
            return False
        with closing(sqlite3.connect(self.store.path,timeout=20)) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='ykt_delivery'").fetchone(): return False
            row = db.execute('SELECT eligible FROM ykt_delivery WHERE key=?',(task['task_key'],)).fetchone()
            return bool(row and row[0])

    def handle(self, payload=None):
        if payload is None: return self.status()
        if not isinstance(payload, dict): raise ValueError('操作参数必须是对象')
        action = payload.get('action','save')
        if action in ('stop','logout'):
            self.stop()
            self.config['enabled'] = False
            self.store.meta_set('ykt_config',json.dumps(self.config,ensure_ascii=False))
            if action == 'logout':
                session = self.store.path.parent/'ykt-session/session.changjiang.json'
                session.unlink(missing_ok=True)
                self.state.update(loggedIn=False,qr='')
                self._persist()
            self.start()
            return self.status()
        if action == 'save': return self.save(payload)
        return self.request(action)
