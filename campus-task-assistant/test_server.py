import json
import multiprocessing
import socket
import tempfile
import time
import unittest
import urllib.request
import urllib.error
from pathlib import Path
from server import serve

class ServerTests(unittest.TestCase):
    def test_authenticated_roundtrip(self):
        with tempfile.TemporaryDirectory() as folder:
            with socket.socket() as sock:
                sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
            proc=multiprocessing.Process(target=serve,args=(str(Path(folder)/'test.sqlite'),'x'*32,port))
            proc.start()
            base=f'http://127.0.0.1:{port}'
            try:
                for attempt in range(50):
                    try:
                        with urllib.request.urlopen(base) as r:
                            self.assertIn('校园事务助手',r.read().decode())
                        break
                    except OSError:
                        time.sleep(.1)
                else:
                    self.fail('Server did not start')
                with self.assertRaises(urllib.error.HTTPError) as err:
                    urllib.request.urlopen(base+'/api/tasks')
                self.assertEqual(err.exception.code,401)
                err.exception.close()
                def call(path,data=None):
                    request=urllib.request.Request(base+path,data=json.dumps(data).encode() if data is not None else None,headers={'Authorization':'Bearer '+'x'*32})
                    with urllib.request.urlopen(request) as r:
                        return json.load(r)
                item=dict(platform='mock',course='模拟课程',source_id='demo',title='模拟任务',evidence='模拟通知')
                task=call('/api/ingest',item)['id']
                self.assertEqual(call('/api/ingest',item)['id'],task)
                call('/api/edit',{'id':task,'changes':{'status':'done'}})
                self.assertEqual(call('/api/tasks')[0]['status'],'done')
                self.assertEqual(len(call('/api/history/'+str(task))),2)
                with self.assertRaises(urllib.error.HTTPError) as invalid:
                    call('/api/edit',{'id':task,'changes':{'status':'invalid'}})
                invalid.exception.close()
                call('/api/gateway',{'connected':False})
                call('/api/gateway',{'connected':True})
                self.assertTrue(any('恢复于' in (s['error'] or '') for s in call('/api/sources')))
                self.assertEqual(call('/api/tasks')[0]['status'],'done')
            finally:
                proc.terminate();proc.join()

if __name__=='__main__':unittest.main()
