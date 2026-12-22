"""Automated local API acceptance. No real data, network or payment."""
import tempfile, subprocess, os, sys, time, urllib.request, urllib.error, json, socket, secrets, unittest
from pathlib import Path
APP=Path(__file__).resolve().parents[1]/'04_Pilot_App'
class Pilot(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory()
  with socket.socket() as s:s.bind(('127.0.0.1',0));cls.port=s.getsockname()[1]
  cls.origin=f'http://127.0.0.1:{cls.port}';cls.password=secrets.token_urlsafe(24)
  env={**os.environ,'DS_PORT':str(cls.port),'DS_ORIGIN':cls.origin,'DS_ADMIN_PASSWORD':cls.password,'DS_MODE':'demo','DS_DATA_DIR':cls.tmp.name}
  cls.p=subprocess.Popen([sys.executable,str(APP/'server.py')],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
  for _ in range(50):
   try:
    if urllib.request.urlopen(cls.origin+'/api/config',timeout=1).status==200:break
   except OSError:time.sleep(.1)
  else:raise RuntimeError('Server did not start')
 @classmethod
 def tearDownClass(cls):cls.p.terminate();cls.p.wait(timeout=5);cls.tmp.cleanup()
 def request(self,path,body=None,headers=None):
  headers=headers or {}
  if body is not None:headers={'Origin':self.origin,'Content-Type':'application/json',**headers}
  req=urllib.request.Request(self.origin+path,data=json.dumps(body).encode() if body is not None else None,headers=headers)
  try:r=urllib.request.urlopen(req,timeout=5)
  except urllib.error.HTTPError as x:r=x
  raw=r.read();return r.status,(json.loads(raw) if r.headers.get_content_type()=='application/json' else raw),r.headers
 def test_full_sequence(self):
  s,c,_=self.request('/api/config');self.assertEqual(s,200);self.assertEqual(c['mode'],'demo');self.assertEqual(len(c['campaigns']),3)
  for path in ['/','/signup.html','/campaigns.html','/faq.html','/privacy.html','/operator.html','/style.css']:self.assertEqual(self.request(path)[0],200)
  self.assertEqual(self.request('/api/operator/data')[0],401)
  self.assertEqual(self.request('/private-data/pilot.sqlite3')[0],404)
  d=dict(nonce='test1',source='co-test',campaign=c['campaigns'][0]['id'],region='Test Metro',product='Synthetic refills',sku='Demo pack',qty=5,ceiling=1.5,current_price=2.5,flexibility='exact',frequency='monthly',window='flexible',adult=True,consent=True)
  self.assertEqual(self.request('/api/signup',d,{'Origin':'https://wrong.example'})[0],403)
  self.assertEqual(self.request('/api/signup',{**d,'consent':False})[0],400)
  self.assertEqual(self.request('/api/signup',{**d,'qty':0})[0],400)
  s,r,_=self.request('/api/signup',d);self.assertEqual(s,201)
  code=r['receipt'];self.assertEqual(self.request('/api/signup',d)[1]['receipt'],code)
  self.assertEqual(self.request('/api/visit',{'source':'co-test'})[0],200)
  self.assertEqual(self.request('/api/operator/login',{'password':'wrong'})[0],401)
  s,r,h=self.request('/api/operator/login',{'password':self.password});self.assertEqual(s,200)
  self.assertIn('HttpOnly',h['Set-Cookie']);auth={'Cookie':h['Set-Cookie'].split(';')[0],'X-CSRF-Token':r['csrf']}
  self.assertEqual(self.request('/api/operator/stage',{'id':code,'stage':'verified','evidence':'synthetic'}, {'Cookie':auth['Cookie']})[0],403)
  self.assertEqual(self.request('/api/operator/stage',{'id':code,'stage':'funded','evidence':'synthetic'},auth)[0],400)
  for stage in ['verified','matched','reserved','reconfirmed','funded','fulfilled','refunded']:
   self.assertEqual(self.request('/api/operator/stage',{'id':code,'stage':stage,'evidence':'synthetic acceptance'},auth)[0],200)
  ch={'kind':'channels','data':dict(name='Test community',code='co-test',permission='approved',impressions=500,unique_visitors=100,spend=0,evidence='synthetic')}
  self.assertEqual(self.request('/api/operator/record',ch,auth)[0],200)
  self.assertEqual(self.request('/api/operator/record',ch,auth)[0],400)
  q={'kind':'quotes','data':dict(supplier='Synthetic seller',sku='Refill pack',minimum=250,unit_price=1.5,delivery_per_order=1,expires='2027-01-01',verification='pending',status='selected',terms_ref='synthetic')}
  self.assertEqual(self.request('/api/operator/record',q,auth)[0],400)
  q['data']['verification']='verified';self.assertEqual(self.request('/api/operator/record',q,auth)[0],200)
  s,data,_=self.request('/api/operator/data',headers=auth);self.assertEqual(s,200);self.assertEqual(len(data['requests']),1);self.assertEqual(len(data['events']),8);self.assertEqual(data['requests'][0]['stage'],'refunded');self.assertEqual(data['visits'][0]['count'],1)
  s,raw,h=self.request('/api/operator/export?kind=requests',headers=auth);self.assertEqual(s,200);self.assertIn(code.encode(),raw)
  self.assertEqual(self.request('/api/operator/delete-request',{'id':code,'confirm':'DELETE REQUEST'},auth)[0],200)
  self.assertEqual(len(self.request('/api/operator/data',headers=auth)[1]['requests']),0)
  self.assertEqual(self.request('/api/operator/logout',{},auth)[0],200);self.assertEqual(self.request('/api/operator/data',headers=auth)[0],401)
 def test_v03_campaign_permissions(self):
  endpoint='/api/operator/record'
  body=dict(kind='campaigns',data=dict(title='Synthetic V03',category='Demo',region='Test',description='Synthetic only',minimum=10,deadline='',status='draft'))
  self.assertEqual(self.request(endpoint,body)[0],403)
  _,r,h=self.request('/api/operator/login',{'password':self.password})
  auth={'Cookie':h['Set-Cookie'].split(';')[0],'X-CSRF-Token':r['csrf']}
  self.assertEqual(self.request('/api/operator/session',headers=auth)[1]['role'],'founder')
  body['data']['status']='open';self.assertEqual(self.request(endpoint,body,auth)[0],400)
  body['data']['status']='draft';status,r,_=self.request(endpoint,body,auth);self.assertEqual(status,200);body['id']=r['id']
  for stage in ['open','paused','open','closed']:
   body['data']['status']=stage;self.assertEqual(self.request(endpoint,body,auth)[0],200)
  body['data']['status']='open';self.assertEqual(self.request(endpoint,body,auth)[0],400)
  self.assertEqual(self.request('/api/operator/logout',{},auth)[0],200)
if __name__=='__main__':unittest.main(verbosity=2)
