from playwright.sync_api import sync_playwright
from pathlib import Path
import os,sys,tempfile,subprocess,socket,time,urllib.request,secrets
app=Path(__file__).resolve().parents[1]/'04_Pilot_App'
with tempfile.TemporaryDirectory() as tmp:
 with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
 origin=f'http://127.0.0.1:{port}';password=secrets.token_urlsafe(24)
 proc=subprocess.Popen([sys.executable,str(app/'server.py')],env={**os.environ,'DS_PORT':str(port),'DS_ORIGIN':origin,'DS_ADMIN_PASSWORD':password,'DS_MODE':'demo','DS_DATA_DIR':tmp},stdout=subprocess.DEVNULL)
 try:
  for _ in range(50):
   try:urllib.request.urlopen(origin+'/api/config',timeout=1);break
   except OSError:time.sleep(.1)
  with sync_playwright() as p:
   browser=p.chromium.launch(headless=True,args=['--no-sandbox'])
   page=browser.new_page(viewport={'width':1365,'height':900});errors=[];page.on('pageerror',lambda err:errors.append(str(err)))
   page.goto(origin+'/?ref=co-demo');page.get_by_text('Everyday air fresheners').wait_for();page.screenshot(path=str(Path(tmp)/'ds_home.png'),full_page=True)
   page.get_by_role('link',name='Tell us what you buy').click();page.locator('[name=region]').fill('Fictional Metro');page.locator('[name=product]').fill('Synthetic dish soap');page.locator('[name=sku]').fill('Demo pack');page.locator('[name=adult]').check();page.locator('[name=consent]').check();page.get_by_role('button',name='Submit interest').click();page.get_by_text('Request saved').wait_for();receipt=page.locator('#receipt').inner_text();assert receipt.startswith('DS-')
   page.goto(origin+'/operator.html');page.locator('[name=password]').fill(password);page.get_by_role('button',name='Sign in',exact=True).click();page.get_by_text('Demand conversion').wait_for();page.screenshot(path=str(Path(tmp)/'ds_admin.png'),full_page=True)
   page.get_by_role('button',name='Demand intake',exact=True).click();page.get_by_text(receipt).wait_for();page.get_by_role('button',name='Review',exact=True).click();page.locator('[name=evidence]').fill('Synthetic verification');page.get_by_role('button',name='Record transition').click();page.get_by_text('Synthetic verification').wait_for();page.get_by_role('button',name='Demand pools').click();page.get_by_text('Synthetic dish soap').wait_for()
   page.get_by_role('button',name='Campaigns',exact=True).click();page.get_by_role('button',name='Add campaign',exact=True).click();page.locator('[name=title]').fill('Test soap campaign');page.locator('[name=category]').fill('Dish soap');page.locator('[name=region]').fill('Synthetic region');page.locator('[name=description]').fill('Test interest only');page.locator('[name=status]').select_option('open');page.get_by_role('button',name='Save',exact=True).click();page.get_by_text('Test soap campaign').wait_for()
   page.get_by_role('button',name='Marketing channels',exact=True).click();page.get_by_role('button',name='Add marketing channel',exact=True).click();page.locator('[name=name]').fill('Demo partner');page.locator('[name=code]').fill('co-demo');page.locator('[name=permission]').select_option('approved');page.get_by_role('button',name='Save',exact=True).click();page.get_by_text('Demo partner').wait_for()
   for tab in ['Supplier quotes','Launch checklist','Incident log','Campaign economics','Exports & retention']:
    page.get_by_role('button',name=tab,exact=True).click()
   page.get_by_role('button',name='Sign out',exact=True).click();page.get_by_text('Operator sign in').wait_for()
   mobile=browser.new_page(viewport={'width':390,'height':844},is_mobile=True,device_scale_factor=1);mobile.goto(origin+'/');mobile.get_by_text('Everyday air fresheners').wait_for();mobile.screenshot(path=str(Path(tmp)/'ds_mobile.png'),full_page=True)
   assert mobile.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'Mobile overflow'
   mobile.goto(origin+'/signup.html');mobile.locator('#submitBtn').wait_for();mobile.screenshot(path=str(Path(tmp)/'ds_mobile_signup.png'),full_page=True);assert mobile.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
   assert not errors,errors
   browser.close();print('PASS browser: desktop/mobile home, signup receipt, login, stage, pools, campaign create, channel create, tabs, logout; no page errors or mobile overflow')
 finally:proc.terminate();proc.wait()
