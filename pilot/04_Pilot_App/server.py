#!/usr/bin/env python3
"""DemandShift CO-001 local pilot tracker. No payment processing or identity federation."""
import os, re, json, sqlite3, secrets, hmac, csv, io, time, html, sys, threading
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from http.cookies import SimpleCookie

ROOT=Path(__file__).resolve().parent
PUBLIC=ROOT/'public'
MODE=os.environ.get('DS_MODE','demo')
HOST=os.environ.get('DS_BIND_HOST','127.0.0.1')
PORT=int(os.environ.get('DS_PORT','8765'))
ORIGIN=os.environ.get('DS_ORIGIN',f'http://{HOST}:{PORT}').rstrip('/')
PASSWORD=Path(os.environ['DS_ADMIN_PASSWORD_FILE']).read_text().strip() if os.environ.get('DS_ADMIN_PASSWORD_FILE') else os.environ.get('DS_ADMIN_PASSWORD','')
PUBLIC_ORIGIN=os.environ.get('DS_PUBLIC_ORIGIN','').rstrip('/')
REGION=os.environ.get('DS_REGION','Colorado pilot area (to be selected)')
PRIVACY_CONTACT=os.environ.get('DS_PRIVACY_CONTACT','')
APPROVAL=os.environ.get('DS_APPROVAL_REF','')
RETENTION=int(os.environ.get('DS_RETENTION_DAYS','30'))
COMMERCE=os.environ.get('DS_COMMERCE_APPROVAL','')
DATA=Path(os.environ.get('DS_DATA_DIR',str(ROOT/'private-data'))).resolve()
DB=DATA/'pilot.sqlite3'
SESSIONS={}; RATE={}; LOCK=threading.Lock()
CAMPAIGN_TRANSITIONS={'draft':{'open'},'open':{'paused','closed'},'paused':{'open','closed'},'closed':set()}
STAGES=['interested','verified','matched','reserved','reconfirmed','funded','fulfilled']
TERMINALS=['withdrawn','rejected','cancelled','refunded']
SCHEMAS={
 'campaigns':{'title':('text',100),'category':('text',60),'region':('text',100),'description':('text',400),'minimum':('int',1000000),'deadline':('text',40),'status':('enum',['draft','open','paused','closed'])},
 'channels':{'name':('text',100),'code':('code',50),'permission':('enum',['pending','approved','declined']),'impressions':('int',100000000),'unique_visitors':('int',100000000),'spend':('money',1000000),'evidence':('text',250)},
 'quotes':{'supplier':('text',100),'sku':('text',120),'minimum':('int',1000000),'unit_price':('money',100000),'delivery_per_order':('money',100000),'expires':('text',40),'verification':('enum',['pending','verified','rejected']),'status':('enum',['requested','received','reviewed','selected','declined']),'terms_ref':('text',250)},
 'tasks':{'title':('text',150),'owner':('text',70),'due':('text',40),'status':('enum',['todo','doing','done','blocked']),'evidence':('text',250)},
 'incidents':{'title':('text',120),'severity':('enum',['low','medium','high','critical']),'status':('enum',['open','contained','resolved']),'reference':('text',100),'notes':('text',350)},
 'settlements':{'campaign':('text',100),'eligible_merchandise':('money',10000000),'supplier_fee_received':('money',10000000),'partner_paid':('money',10000000),'other_costs':('money',10000000),'refunds':('money',10000000),'labor_hours':('money',100000),'evidence':('text',250),'status':('enum',['estimated','reconciled'])}
}
def now(): return datetime.now(timezone.utc).isoformat(timespec='seconds')
def db():
 conn=sqlite3.connect(DB,timeout=10);conn.row_factory=sqlite3.Row;conn.execute('PRAGMA foreign_keys=ON');return conn
def init():
 if os.environ.get('DS_DEPLOYMENT_LOCK')=='demo' and (MODE!='demo' or COMMERCE):raise SystemExit('Demo deployment lock: research and commerce approval disabled')
 if PUBLIC_ORIGIN and (not PUBLIC_ORIGIN.startswith('https://') or not ORIGIN.startswith('https://') or PUBLIC_ORIGIN==ORIGIN):raise SystemExit('Separate HTTPS public and operator origins required')
 if MODE not in ('demo','research'): raise SystemExit('DS_MODE must be demo or research')
 if len(PASSWORD)<14: raise SystemExit('Set DS_ADMIN_PASSWORD to a unique password at least 14 characters long.')
 if MODE=='research' and (not ORIGIN.startswith('https://') or not APPROVAL or not PRIVACY_CONTACT or 'to be selected' in REGION or not 1<=RETENTION<=365):
  raise SystemExit('Research requires approved HTTPS origin, approval ref, privacy contact, explicit region and retention 1-365 days.')
 if PUBLIC==DATA or PUBLIC in DATA.parents: raise SystemExit('Private database must not be in public web root.')
 os.umask(0o077);DATA.mkdir(parents=True,exist_ok=True)
 with db() as c:
  c.executescript("""CREATE TABLE IF NOT EXISTS requests(id TEXT PRIMARY KEY, nonce TEXT UNIQUE, created TEXT, updated TEXT, mode TEXT, source TEXT, campaign TEXT, region TEXT, product TEXT, sku TEXT, qty INTEGER, ceiling REAL, current_price REAL, flexibility TEXT, frequency TEXT, window TEXT, consent_version TEXT, stage TEXT, evidence TEXT);
  CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, ref TEXT, previous TEXT, stage TEXT, evidence TEXT, time TEXT);
  CREATE TABLE IF NOT EXISTS records(id TEXT PRIMARY KEY, kind TEXT, mode TEXT, created TEXT, updated TEXT, data TEXT);
  CREATE TABLE IF NOT EXISTS visits(mode TEXT, source TEXT, day TEXT, count INTEGER, PRIMARY KEY(mode,source,day));""")
  if MODE=='demo' and not c.execute("SELECT 1 FROM records WHERE kind='campaigns' AND mode='demo'").fetchone():
   for title,cat,desc in [('Everyday air fresheners','Air freshener refills','Tell us which refill system and pack size you use.'),('Dishwasher essentials','Dishwasher tablets','Help identify compatible pack sizes and everyday needs.'),('Pet supplies','Pet waste bags','Share the size and quantity you regularly purchase.')]:
    add_record(c,'campaigns',dict(title=title,category=cat,description=desc,region=REGION,minimum=250,deadline='',status='open'))
   for title in ['Confirm Colorado service area','Obtain permission from community admins','Review privacy and consent notice','Recruit 100 genuine local opt-ins','Collect three written comparable quotes','Confirm supplier minimum and refund terms','Review pilot outcomes']:
    add_record(c,'tasks',dict(title=title,owner='',due='',status='todo',evidence=''))
 os.chmod(DB,0o600)
def add_record(c,kind,data):
 rid=secrets.token_hex(6);t=now();c.execute('INSERT INTO records VALUES(?,?,?,?,?,?)',(rid,kind,MODE,t,t,json.dumps(data)));return rid
def record_list(c,kind=None):
 sql='SELECT * FROM records WHERE mode=?';p=[MODE]
 if kind:sql+=' AND kind=?';p.append(kind)
 return [dict(id=r['id'],kind=r['kind'],created=r['created'],updated=r['updated'],**json.loads(r['data'])) for r in c.execute(sql+' ORDER BY created DESC',p)]
def textval(x,maxlen,required=False):
 if not isinstance(x,str):raise ValueError('Text field required')
 x=x.strip()
 if len(x)>maxlen or (required and not x):raise ValueError('Missing or too-long text field')
 if any(ord(ch)<32 for ch in x):raise ValueError('Control character not allowed')
 return x
def number(x,lo,hi,integer=False):
 if isinstance(x,bool):raise ValueError('Number required')
 try:n=float(x)
 except (ValueError,TypeError):raise ValueError('Number required')
 if not lo<=n<=hi or (integer and n!=int(n)):raise ValueError('Number out of range')
 return int(n) if integer else round(n,2)
def code(x):
 x=textval(x,50)
 if not re.fullmatch(r'[a-zA-Z0-9_-]{1,50}',x):raise ValueError('Invalid source code')
 return x.lower()
def checked_record(kind,d):
 if kind not in SCHEMAS:raise ValueError('Invalid record kind')
 out={}
 for k,(typ,v) in SCHEMAS[kind].items():
  x=d.get(k,'')
  if typ=='text':out[k]=textval(x,v,k in ('title','name','supplier','sku','campaign','category','region','description'))
  elif typ=='enum':
   if x not in v:raise ValueError('Invalid '+k)
   out[k]=x
  elif typ=='code':out[k]=code(x)
  elif typ in ('int','money'):out[k]=number(x,1 if k=='minimum' else 0,v,typ=='int')
 if kind=='campaigns' and out['status']=='open' and MODE=='research' and not APPROVAL:raise ValueError('Approval required')
 if kind=='quotes' and out['status']=='selected' and (out['verification']!='verified' or not out['terms_ref']):raise ValueError('Selected quote must be verified with terms reference')
 return out
def within_limit(key,limit,seconds):
 t=time.monotonic()
 with LOCK:
  if len(RATE)>10000:
   for k in list(RATE):
    if not RATE[k] or t-RATE[k][-1]>3600: del RATE[k]
   if len(RATE)>10000 and key not in RATE:return False
  times=RATE.setdefault(key,[]);times[:]=[v for v in times if t-v<seconds]
  if len(times)>=limit:return False
  times.append(t);return True
def session(cookie):
 try: token=SimpleCookie(cookie).get('ds_session').value
 except (AttributeError,KeyError):return None
 with LOCK:
  s=SESSIONS.get(token)
  if not s or s['expires']<time.monotonic():
   SESSIONS.pop(token,None);return None
  return token,s
def csv_safe(v):
 if isinstance(v,(list,dict)):v=json.dumps(v,ensure_ascii=False)
 if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@','\t','\r')):return "'"+v
 return v
class Handler(BaseHTTPRequestHandler):
 server_version='DemandShift';sys_version=''
 def log_message(self,*args):pass
 def send(self,status,body,ctype='application/json; charset=utf-8',headers=None):
  if not isinstance(body,bytes):body=body.encode() if isinstance(body,str) else json.dumps(body,ensure_ascii=False).encode()
  self.send_response(status);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(body)))
  self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff')
  self.send_header('X-Frame-Options','DENY');self.send_header('Referrer-Policy','same-origin')
  self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
  if headers:
   for k,v in headers.items():self.send_header(k,v)
  self.end_headers();self.wfile.write(body)
 def error(self,status,msg):self.send(status,{'error':msg})
 def get_session(self,csrf=False):
  s=session(self.headers.get('Cookie',''))
  if not s or (csrf and not hmac.compare_digest(self.headers.get('X-CSRF-Token',''),s[1]['csrf'])):return None
  return s
 def read_json(self):
  if self.headers.get_content_type()!='application/json':raise ValueError('Expected JSON')
  try:n=int(self.headers.get('Content-Length','0'))
  except ValueError:raise ValueError('Invalid length')
  if not 0<n<=16000:raise ValueError('Request too large or empty')
  data=json.loads(self.rfile.read(n))
  if not isinstance(data,dict):raise ValueError('Expected object')
  return data
 def expected_origin(self):
  host=self.headers.get('Host','').lower()
  for origin in (ORIGIN,PUBLIC_ORIGIN):
   if origin and urlparse(origin).netloc.lower()==host:return origin
  return None
 def route_allowed(self,path):
  origin=self.expected_origin()
  if not origin:return False
  if origin==PUBLIC_ORIGIN and (path.startswith('/api/operator/') or path in ('/operator.html','/operator.js')):return False
  return True
 def do_GET(self):
  path=urlparse(self.path).path
  if not self.route_allowed(path):return self.error(404,'Not found')
  try:
   if path=='/api/config':
    with db() as c:
     campaigns=[x for x in record_list(c,'campaigns') if x['status']=='open']
    return self.send(200,dict(mode=MODE,region=REGION,privacy_contact=PRIVACY_CONTACT,retention_days=RETENTION,consent_version='CO-001-v1',campaigns=campaigns))
   if path.startswith('/api/operator/'):
    s=self.get_session()
    if not s:return self.error(401,'Operator login required')
    if path=='/api/operator/session':return self.send(200,{'actor':s[1]['actor'],'role':s[1]['role'],'csrf':s[1]['csrf'],'mode':MODE,'commerce_tracking':MODE=='demo' or bool(COMMERCE)})
    with db() as c:
     req=[dict(r) for r in c.execute('SELECT id,created,updated,source,campaign,region,product,sku,qty,ceiling,current_price,flexibility,frequency,window,stage,evidence,consent_version FROM requests WHERE mode=? ORDER BY created DESC',(MODE,))]
     rows=record_list(c);vis=[dict(r) for r in c.execute('SELECT source,day,count FROM visits WHERE mode=? ORDER BY day DESC',(MODE,))]
     events=[dict(r) for r in c.execute('SELECT e.* FROM events e JOIN requests r ON r.id=e.ref WHERE r.mode=? ORDER BY e.id DESC',(MODE,))]
    if path=='/api/operator/data':return self.send(200,dict(requests=req,records=rows,visits=vis,events=events,mode=MODE))
    if path=='/api/operator/export':
     kind=parse_qs(urlparse(self.path).query).get('kind',['requests'])[0]
     dataset={'requests':req,'visits':vis,'events':events,**{k:[r for r in rows if r['kind']==k] for k in SCHEMAS}}
     if kind not in dataset:return self.error(400,'Invalid export')
     values=dataset[kind]; cols=list(values[0]) if values else {'requests':['id','source','product','qty','stage'],'visits':['source','day','count'],'events':['id','ref','previous','stage','evidence','time']}.get(kind,['id',*SCHEMAS.get(kind,{})])
     fp=io.StringIO();w=csv.DictWriter(fp,fieldnames=cols,extrasaction='ignore');w.writeheader()
     for row in values:w.writerow({k:csv_safe(v) for k,v in row.items()})
     return self.send(200,fp.getvalue(),'text/csv; charset=utf-8',{'Content-Disposition':f'attachment; filename="demandshift-{kind}.csv"'})
    return self.error(404,'Not found')
   files={'/':'index.html','/index.html':'index.html','/signup.html':'signup.html','/campaigns.html':'campaigns.html','/campaign.html':'campaign.html','/faq.html':'faq.html','/privacy.html':'privacy.html','/operator.html':'operator.html','/style.css':'style.css','/public.js':'public.js','/operator.js':'operator.js'}
   if path not in files:return self.error(404,'Not found')
   f=PUBLIC/files[path];ctype={'.html':'text/html; charset=utf-8','.css':'text/css; charset=utf-8','.js':'text/javascript; charset=utf-8'}[f.suffix]
   return self.send(200,f.read_bytes(),ctype)
  except (ValueError,OSError,sqlite3.Error):return self.error(500,'Unable to complete request')
 def do_POST(self):
  path=urlparse(self.path).path
  if not self.route_allowed(path):return self.error(404,'Not found')
  if self.headers.get('Origin')!=self.expected_origin():return self.error(403,'Unexpected origin')
  try:
   d=self.read_json()
   ip=self.client_address[0]
   if path=='/api/visit':
    if not within_limit(('visit',ip),240,60):return self.error(429,'Slow down')
    s=code(d.get('source','direct'))
    with db() as c:c.execute('INSERT INTO visits VALUES(?,?,?,1) ON CONFLICT(mode,source,day) DO UPDATE SET count=count+1',(MODE,s,now()[:10]))
    return self.send(200,{'ok':True})
   if path=='/api/signup':
    if not within_limit(('signup',ip),20,600):return self.error(429,'Too many requests; try later')
    if d.get('consent') is not True or d.get('adult') is not True:raise ValueError('Adult confirmation and nonbinding consent required')
    nonce=code(d.get('nonce',''));source=code(d.get('source','direct'))
    campaign=textval(d.get('campaign',''),30)
    product=textval(d.get('product',''),80,True);sku=textval(d.get('sku',''),100)
    region=textval(d.get('region',''),60,True)
    if any('@' in x or '://' in x for x in (product,sku,region)):raise ValueError('Do not enter personal details or links')
    qty=number(d.get('qty'),1,1000,True);ceiling=number(d.get('ceiling'),0.01,10000);current=number(d.get('current_price'),0,10000)
    flex=d.get('flexibility');freq=d.get('frequency');window=d.get('window')
    if flex not in ['exact','alternatives']:raise ValueError('Invalid flexibility')
    if freq not in ['one-time','monthly','quarterly','other']:raise ValueError('Invalid frequency')
    if window not in ['within 2 weeks','within 30 days','flexible']:raise ValueError('Invalid timeframe')
    with db() as c:
     c.execute('BEGIN IMMEDIATE')
     existing=c.execute('SELECT id,mode FROM requests WHERE nonce=?',(nonce,)).fetchone()
     if existing:
      if existing['mode']!=MODE:raise ValueError('Invalid request')
      return self.send(200,{'receipt':existing['id'],'mode':MODE,'duplicate_submission':True})
     if campaign and not any(x['id']==campaign and x['status']=='open' for x in record_list(c,'campaigns')):raise ValueError('Campaign is not open')
     rid='DS-'+secrets.token_hex(8).upper();t=now()
     c.execute('INSERT INTO requests VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(rid,nonce,t,t,MODE,source,campaign,region,product,sku,qty,ceiling,current,flex,freq,window,'CO-001-v1','interested',''))
     c.execute('INSERT INTO events(ref,previous,stage,evidence,time) VALUES(?,?,?,?,?)',(rid,'','interested','Public nonbinding intake',t))
    return self.send(201,{'receipt':rid,'mode':MODE,'duplicate_submission':False})
   if path=='/api/operator/login':
    if not within_limit(('login',ip),8,900):return self.error(429,'Too many login attempts. Try again later.')
    pw=d.get('password','')
    if not isinstance(pw,str) or not hmac.compare_digest(pw.encode(),PASSWORD.encode()):return self.error(401,'Invalid credentials')
    tok=secrets.token_urlsafe(32);csrf=secrets.token_urlsafe(24)
    with LOCK:
     for key in list(SESSIONS):
      if SESSIONS[key]['expires']<time.monotonic():del SESSIONS[key]
     if len(SESSIONS)>=100:return self.error(503,'Too many active sessions')
     SESSIONS[tok]={'csrf':csrf,'expires':time.monotonic()+3600,'actor':'local-founder','role':'founder'}
    cookie=f'ds_session={tok}; HttpOnly; SameSite=Strict; Path=/; Max-Age=3600'+('; Secure' if ORIGIN.startswith('https://') else '')
    return self.send(200,{'csrf':csrf,'mode':MODE,'commerce_tracking':MODE=='demo' or bool(COMMERCE)},headers={'Set-Cookie':cookie})
   if path.startswith('/api/operator/'):
    s=self.get_session(True)
    if not s:return self.error(403,'Operator login or CSRF token required')
    if s[1].get('role')!='founder':return self.error(403,'Founder permission required')
    if path=='/api/operator/logout':
     with LOCK:SESSIONS.pop(s[0],None)
     return self.send(200,{'ok':True},headers={'Set-Cookie':'ds_session=; Max-Age=0; Path=/; HttpOnly; SameSite=Strict'+('; Secure' if ORIGIN.startswith('https://') else '')})
    if path=='/api/operator/record':
     kind=d.get('kind');body=d.get('data')
     if not isinstance(body,dict):raise ValueError('Invalid record data')
     row=checked_record(kind,body);rid=d.get('id')
     with db() as c:
      c.execute('BEGIN IMMEDIATE')
      if kind=='campaigns':
       if not rid and row['status']!='draft':raise ValueError('New campaigns must start in draft')
       if rid:
        previous=c.execute('SELECT data FROM records WHERE id=? AND kind=? AND mode=?',(rid,kind,MODE)).fetchone()
        if not previous:return self.error(404,'Record not found')
        old=json.loads(previous['data'])['status']
        if old!=row['status'] and row['status'] not in CAMPAIGN_TRANSITIONS[old]:raise ValueError('Campaign transition not permitted')
      if kind=='channels' and any(x['code']==row['code'] and x['id']!=rid for x in record_list(c,'channels')):raise ValueError('Channel code already exists')
      if rid:
       n=c.execute('UPDATE records SET data=?,updated=? WHERE id=? AND kind=? AND mode=?',(json.dumps(row),now(),rid,kind,MODE)).rowcount
       if not n:return self.error(404,'Record not found')
      else:rid=add_record(c,kind,row)
     return self.send(200,{'id':rid})
    if path=='/api/operator/stage':
     rid=textval(d.get('id',''),40,True);target=d.get('stage');evidence=textval(d.get('evidence',''),250,True)
     with db() as c:
      c.execute('BEGIN IMMEDIATE')
      prev=c.execute('SELECT stage FROM requests WHERE id=? AND mode=?',(rid,MODE)).fetchone()
      if not prev:return self.error(404,'Request not found')
      old=prev['stage'];allowed=[]
      if old in STAGES:
       i=STAGES.index(old)
       if i+1<len(STAGES):allowed.append(STAGES[i+1])
       if i<STAGES.index('funded'):allowed+=['withdrawn','rejected','cancelled']
       if old in ('funded','fulfilled'):allowed+=['refunded']
      if target not in allowed:raise ValueError('Transition not permitted')
      if MODE=='research' and target in ['reconfirmed','funded','fulfilled','refunded'] and not COMMERCE:raise ValueError('Commerce tracking approval is required')
      t=now();c.execute('UPDATE requests SET stage=?,evidence=?,updated=? WHERE id=? AND mode=?',(target,evidence,t,rid,MODE));c.execute('INSERT INTO events(ref,previous,stage,evidence,time) VALUES(?,?,?,?,?)',(rid,old,target,evidence,t))
     return self.send(200,{'ok':True})
    if path=='/api/operator/purge':
     if d.get('confirm')!='PURGE EXPIRED':raise ValueError('Confirm retention purge')
     with db() as c:
      ids=[r[0] for r in c.execute("SELECT id FROM requests WHERE mode=? AND julianday(created)<julianday('now',?)",(MODE,f'-{RETENTION} days'))]
      for rid in ids:c.execute('DELETE FROM events WHERE ref=?',(rid,));c.execute('DELETE FROM requests WHERE id=?',(rid,))
     return self.send(200,{'removed':len(ids)})
    if path=='/api/operator/delete-request':
     if d.get('confirm')!='DELETE REQUEST':raise ValueError('Confirm request deletion')
     rid=textval(d.get('id',''),40,True)
     with db() as c:
      if not c.execute('SELECT 1 FROM requests WHERE id=? AND mode=?',(rid,MODE)).fetchone():return self.error(404,'Not found')
      c.execute('DELETE FROM events WHERE ref=?',(rid,));c.execute('DELETE FROM requests WHERE id=?',(rid,))
     return self.send(200,{'ok':True})
   return self.error(404,'Not found')
  except (ValueError,TypeError,KeyError,json.JSONDecodeError) as e:return self.error(400,str(e)[:200])
  except sqlite3.Error:return self.error(500,'Database operation failed')
if __name__=='__main__':
 init();print(f'DemandShift {MODE} on http://{HOST}:{PORT} | private data: {DATA}',flush=True)
 ThreadingHTTPServer((HOST,PORT),Handler).serve_forever()
