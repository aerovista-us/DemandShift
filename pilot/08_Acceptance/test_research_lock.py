"""Test research guardrails against an isolated synthetic database without public deployment."""
import tempfile, subprocess, socket, sys, os, time, json, secrets, urllib.request, urllib.error
from pathlib import Path
app=Path(__file__).resolve().parents[1]/'04_Pilot_App'/'server.py'
with tempfile.TemporaryDirectory() as tmp:
 with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
 addr=f'http://127.0.0.1:{port}';origin='https://pilot.example.invalid';pwd=secrets.token_urlsafe(24)
 base={**os.environ,'DS_MODE':'research','DS_PORT':str(port),'DS_ORIGIN':origin,'DS_ADMIN_PASSWORD':pwd,'DS_DATA_DIR':tmp,'DS_REGION':'Synthetic Colorado metro','DS_PRIVACY_CONTACT':'test@example.invalid','DS_RETENTION_DAYS':'30','DS_APPROVAL_REF':'SYNTHETIC-TEST'}
 base.pop('DS_COMMERCE_APPROVAL',None)
 refused=subprocess.run([sys.executable,str(app)],env={**base,'DS_APPROVAL_REF':''},capture_output=True,timeout=5)
 assert refused.returncode!=0 and b'Research requires' in refused.stderr
 proc=subprocess.Popen([sys.executable,str(app)],env=base,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
 try:
  for _ in range(50):
   try:urllib.request.urlopen(urllib.request.Request(addr+'/api/config',headers={'Host':'pilot.example.invalid'}),timeout=1);break
   except OSError:time.sleep(.1)
  def call(path,d=None,h=None):
   headers={'Host':'pilot.example.invalid',**(h or {})}
   if d is not None:headers.update({'Origin':origin,'Content-Type':'application/json'})
   req=urllib.request.Request(addr+path,data=json.dumps(d).encode() if d is not None else None,headers=headers)
   try:r=urllib.request.urlopen(req,timeout=5)
   except urllib.error.HTTPError as err:r=err
   return r.status,json.loads(r.read()),r.headers
  _,config,_=call('/api/config');assert config['mode']=='research' and config['campaigns']==[]
  _,session,headers=call('/api/operator/login',{'password':pwd});assert 'Secure' in headers['Set-Cookie'] and not session['commerce_tracking']
  auth={'Cookie':headers['Set-Cookie'].split(';')[0],'X-CSRF-Token':session['csrf']}
  _,request,_=call('/api/signup',dict(nonce='synthetic',source='test',campaign='',region='Synthetic metro',product='Synthetic product',sku='Synthetic SKU',qty=1,ceiling=1,current_price=2,flexibility='exact',frequency='monthly',window='flexible',adult=True,consent=True))
  rid=request['receipt']
  for stage in ['verified','matched','reserved']:assert call('/api/operator/stage',{'id':rid,'stage':stage,'evidence':'Synthetic only'},auth)[0]==200
  assert call('/api/operator/stage',{'id':rid,'stage':'reconfirmed','evidence':'Synthetic only'},auth)[0]==400
  print('PASS: research startup guard, fresh research campaigns, secure cookie, approval-gated commerce transition')
 finally:proc.terminate();proc.wait(timeout=5)
