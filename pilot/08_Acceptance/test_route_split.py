"""Test future hostname isolation; no network exposure or real data."""
import tempfile,subprocess,socket,sys,os,time,urllib.request,urllib.error,json,secrets
from pathlib import Path
app=Path(__file__).resolve().parents[1]/'04_Pilot_App'/'server.py'
with tempfile.TemporaryDirectory() as tmp:
 with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
 addr=f'http://127.0.0.1:{port}';op='https://ops.example.invalid';pub='https://public.example.invalid';pwd=secrets.token_urlsafe(24)
 env={**os.environ,'DS_MODE':'demo','DS_DEPLOYMENT_LOCK':'demo','DS_ORIGIN':op,'DS_PUBLIC_ORIGIN':pub,'DS_PORT':str(port),'DS_ADMIN_PASSWORD':pwd,'DS_DATA_DIR':tmp}
 assert subprocess.run([sys.executable,str(app)],env={**env,'DS_MODE':'research'},capture_output=True,timeout=5).returncode!=0
 assert subprocess.run([sys.executable,str(app)],env={**env,'DS_COMMERCE_APPROVAL':'test'},capture_output=True,timeout=5).returncode!=0
 proc=subprocess.Popen([sys.executable,str(app)],env=env,stdout=subprocess.DEVNULL)
 try:
  def call(path,host,body=None,origin=None):
   headers={'Host':host}
   if body is not None:headers.update({'Origin':origin or 'https://'+host,'Content-Type':'application/json'})
   req=urllib.request.Request(addr+path,data=json.dumps(body).encode() if body is not None else None,headers=headers)
   try:r=urllib.request.urlopen(req,timeout=2)
   except urllib.error.HTTPError as e:r=e
   return r.status,r.headers
  for _ in range(50):
   try:
    if call('/api/config','public.example.invalid')[0]==200:break
   except OSError:time.sleep(.1)
  assert call('/','untrusted.example.invalid')[0]==404
  for path in ['/operator.html','/operator.js','/api/operator/data','/api/operator/export','/api/operator/session','/api/operator/login','/api/operator/../operator/data','/%6fperator.html']:
   assert call(path,'public.example.invalid')[0]==404,path
  assert call('/api/operator/login','public.example.invalid',{'password':pwd})[0]==404
  assert call('/api/operator/login','ops.example.invalid',{'password':pwd},pub)[0]==403
  assert call('/api/operator/data','ops.example.invalid')[0]==401
  status,headers=call('/api/operator/login','ops.example.invalid',{'password':pwd});assert status==200 and 'Secure' in headers['Set-Cookie']
  print('PASS: demo lock, Host allowlist, public operator denial, cross-origin denial and HTTPS secure cookie')
 finally:proc.terminate();proc.wait(timeout=5)
