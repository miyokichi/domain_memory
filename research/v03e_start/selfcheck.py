"""Offline test. The fake server reads no expected labels and cannot be used for model evaluation."""
import hashlib,json,sys,tempfile,subprocess,threading,unittest
from http.server import BaseHTTPRequestHandler,HTTPServer
from pathlib import Path
from on_model_pc import probe as p
ROOT=Path(__file__).resolve().parent
def reply(**kwargs):
    return {'model':'stub','choices':[{'message':kwargs}]}

class Stub(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def send(self,payload):
        data=json.dumps(payload).encode()
        self.send_response(200)
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(data)))
        self.end_headers()
        self.wfile.write(data)
    def do_GET(self):
        self.send({'data':[{'id':'stub'}]})
    def do_POST(self):
        r=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if r['messages'][-1]['role']=='tool':
            self.send(reply(content='DM-6821'))
        elif r.get('tools'):
            self.send(reply(content=None,tool_calls=[dict(type='function',id='k',function=dict(name='read_note',arguments='{"id":"demo"}'))]))
        elif r['messages'][0]['role']=='system':
            self.send(reply(content='{"X1":["unknown",null],"X2":["unknown",null]}'))
        else: self.send(reply(content='READY'))

class Offline(unittest.TestCase):
    def test_transport(self):
        with HTTPServer(('127.0.0.1',0),Stub) as s,tempfile.TemporaryDirectory() as td:
            t=threading.Thread(target=s.serve_forever,daemon=True)
            t.start()
            try:
                for action in ['list','check','run']:
                    cmd=[sys.executable,'-B',str(ROOT/'on_model_pc/probe.py'),action,'--port',str(s.server_port),'--model','stub','--output','result']
                    z=subprocess.run(cmd,cwd=td,text=True,capture_output=True,timeout=20)
                    self.assertEqual(z.returncode,0,z.stderr)
                out=Path(td)/'result'
                diag=json.loads((out/'manifest.json').read_text())
                self.assertEqual((diag['n_calls'],diag['errors'],diag['forced_tool_roundtrip']),(8,0,'ok'))
                self.assertEqual(diag['prediction_sha256'],hashlib.sha256((out/'predictions.json').read_bytes()).hexdigest())
                sc=subprocess.run([sys.executable,str(ROOT/'score/score.py'),str(out/'predictions.json')],text=True,capture_output=True)
                self.assertEqual(json.loads(sc.stdout)['matched_total']['attributes'],[2,16])
            finally: s.shutdown();t.join()
    def test_partial_failure(self):
        it=iter([reply(content='bad')]*8)
        res,log=p.batch(lambda req:next(it),'stub',p.fixture())
        self.assertEqual(len(res['rows']),12)
        self.assertEqual(len([e for e in log if e['status']=='error']),8)
    def test_no_raw_identifiers(self):
        for r in p.fixture()['rows']:
            if r['quote']:
                user=json.loads(p.request('stub',p.fixture()['definitions'],r['quote'])['messages'][1]['content'])
                self.assertEqual(set(user),{'definitions','quote'})
    def test_missing_tool(self):
        self.assertEqual(p.tool_check(lambda r:reply(content='x'),'stub'),'no_single_tool_call')
    def test_fabrication(self):
        with self.assertRaises(ValueError):
            p.extract('{"X1":["known","上部"],"X2":["unknown",null]}','断面の底部。',p.fixture()['definitions'])
    def test_repeated_key(self):
        with self.assertRaises(ValueError): p.strict('{"x":1,"x":2}')
    def test_novel(self):
        x=p.extract('{"X1":["novel","中間部"],"X2":["unknown",null]}','断面の中間部。',p.fixture()['definitions'])
        self.assertEqual(x['X1'][2],3)
if __name__=='__main__':unittest.main()
