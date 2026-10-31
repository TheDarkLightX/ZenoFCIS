"""Independent loopback boundary checks; no external service needed."""
import http.client, json, threading, unittest, time
from server import WorkbenchServer
class HTTPReview(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.server=WorkbenchServer(('127.0.0.1',0)); cls.port=cls.server.server_address[1]
  cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
 @classmethod
 def tearDownClass(cls): cls.server.shutdown();cls.server.server_close()
 def req(self,path='/',method='GET',body=None,headers=None):
  c=http.client.HTTPConnection('127.0.0.1',self.port,timeout=4)
  c.request(method,path,body,headers or {});r=c.getresponse();data=r.read();hs=dict(r.getheaders());c.close();return r.status,data,hs
 def bootstrap(self): return json.loads(self.req('/api/bootstrap')[1])
 def post(self,path,body,extra=None):
  h={'Content-Type':'application/json','X-Workbench-Token':self.bootstrap()['csrf_token']};h.update(extra or {})
  return self.req(path,'POST',json.dumps(body),h)
 def test_host_origin_static_and_headers(self):
  for host in ['evil.example',f'127.0.0.1:{self.port}.evil',f'localhost:{self.port}@evil']:
   self.assertEqual(self.req(headers={'Host':host})[0],400)
  self.assertEqual(self.req(headers={'Origin':'https://evil.example'})[0],400)
  for path in ['/../server.py','/%2e%2e/server.py','/server.py','/core/engine.py','/?file=server.py']:
   self.assertEqual(self.req(path)[0],404)
  status,_,h=self.req();self.assertEqual(status,200)
  self.assertEqual(h['X-Content-Type-Options'],'nosniff');self.assertEqual(h['Cache-Control'],'no-store');self.assertIn("frame-ancestors 'none'",h['Content-Security-Policy']);self.assertNotIn('Access-Control-Allow-Origin',h)
 def test_no_csrf_and_invalid_body(self):
  self.assertEqual(self.req('/api/jobs','POST','{}',{'Content-Type':'application/json'})[0],400)
  token=self.bootstrap()['csrf_token'];h={'Content-Type':'application/json','X-Workbench-Token':token}
  for body in ['{"a":1,"a":2}','{"x":NaN}','{"x":1.2}','{"x":'+('9'*5000)+'}','{}'+' '*131072]:
   self.assertEqual(self.req('/api/jobs','POST',body,h)[0],400)
 def test_actual_run_export_replay_and_tamper(self):
  example=self.bootstrap()['examples'][0]
  req=dict(example_id=example['id'],zal_source=example['zal_source'],max_candidates=32,candidate_id=None)
  status,b,_=self.post('/api/jobs',req);self.assertEqual(status,202);jid=json.loads(b)['job_id']
  for _ in range(100):
   job=json.loads(self.req('/api/jobs/'+jid)[1])
   if job['status'] in ['completed','failed','cancelled']:break
   time.sleep(.01)
  self.assertEqual(job['status'],'completed');self.assertEqual(job['result']['outcome'],'equivalent')
  status,b,_=self.req('/api/jobs/'+jid+'/export');self.assertEqual(status,200);receipt=json.loads(b)
  status,b,_=self.post('/api/replay',{'receipt':receipt});self.assertEqual(status,200);self.assertEqual(json.loads(b)['outcome'],'replayed')
  receipt['receipt_sha256']='0'*64
  status,b,_=self.post('/api/replay',{'receipt':receipt});self.assertEqual(status,400)
 def test_duplicate_headers_and_transfer_encoding(self):
  for pairs in [[('Host',f'127.0.0.1:{self.port}'),('Host',f'127.0.0.1:{self.port}')],[('Host',f'127.0.0.1:{self.port}'),('Transfer-Encoding','chunked')]]:
   c=http.client.HTTPConnection('127.0.0.1',self.port,timeout=4);c.putrequest('GET','/',skip_host=True)
   for k,v in pairs:c.putheader(k,v)
   c.endheaders();r=c.getresponse();self.assertEqual(r.status,400);r.read();c.close()
 def test_nonascii_token_and_get_body_refused(self):
  self.assertEqual(self.req('/api/jobs','POST','{}',{'Content-Type':'application/json','X-Workbench-Token':'é'})[0],400)
  self.assertEqual(self.req('/',body='x')[0],400)
 def test_loopback_only(self):
  with self.assertRaises(ValueError):WorkbenchServer(('0.0.0.0',0))
if __name__=='__main__':unittest.main()
