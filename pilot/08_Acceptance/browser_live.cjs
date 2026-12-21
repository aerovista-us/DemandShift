// Run against loopback isolated demo runtime with an existing Playwright module.
const {chromium}=require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const fs=require('node:fs');
const base=process.env.DS_TEST_ORIGIN || 'http://127.0.0.1:18765';
const pwd=fs.readFileSync(process.env.DS_TEST_PASSWORD_FILE,'utf8').trim();
(async()=>{
 const browser=await chromium.launch({headless:true});let receipt;const errors=[];
 try {
 const page=await browser.newPage({viewport:{width:1365,height:900}});page.on('pageerror',e=>errors.push(String(e)));
 await page.goto(base+'/?ref=co-demo');await page.getByText('Everyday air fresheners').waitFor();
 await page.getByRole('link',{name:'Tell us what you buy'}).click();
 for(const [name,value] of Object.entries({region:'Fictional Metro',product:'Synthetic dish soap',sku:'Demo pack'}))await page.locator('[name='+name+']').fill(value);
 await page.locator('[name=adult]').check();await page.locator('[name=consent]').check();
 await page.getByRole('button',{name:'Submit interest'}).click();await page.getByText('Request saved').waitFor();
 receipt=await page.locator('#receipt').innerText();if(!receipt.startsWith('DS-'))throw Error('missing receipt');
 await page.goto(base+'/operator.html');await page.locator('[name=password]').fill(pwd);
 await page.getByRole('button',{name:'Sign in',exact:true}).click();await page.getByText('Demand conversion').waitFor();
 await page.getByRole('button',{name:'Demand intake',exact:true}).click();await page.getByText(receipt).waitFor();
 await page.getByRole('button',{name:'Review',exact:true}).click();await page.locator('[name=evidence]').fill('Synthetic acceptance');
 await page.getByRole('button',{name:'Record transition'}).click();await page.getByText('Synthetic acceptance').waitFor();
 await page.getByRole('button',{name:'Demand pools'}).click();await page.getByRole('cell',{name:'Synthetic dish soap',exact:true}).waitFor();
 for(const tab of ['Campaigns','Marketing channels','Supplier quotes','Launch checklist','Incident log','Campaign economics','Exports & retention'])await page.getByRole('button',{name:tab,exact:true}).click();
 await page.getByRole('button',{name:'Sign out',exact:true}).click();await page.getByText('Operator sign in').waitFor();
 const mobile=await browser.newPage({viewport:{width:390,height:844},isMobile:true,deviceScaleFactor:1});mobile.on('pageerror',e=>errors.push(String(e)));
 for(const path of ['/','/signup.html']){await mobile.goto(base+path);await mobile.locator('main').waitFor();if(!await mobile.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))throw Error('mobile overflow '+path);}
 if(errors.length)throw Error(errors.join('; '));
 console.log('PASS browser: desktop/mobile, signup, receipt, operator login, transition, pools, tabs, logout; no JS errors or mobile overflow');
 }finally{
  await browser.close();
  if(receipt){const login=await fetch(base+'/api/operator/login',{method:'POST',headers:{Origin:base,'Content-Type':'application/json'},body:JSON.stringify({password:pwd})});const s=await login.json();const cookie=login.headers.get('set-cookie')?.split(';')[0];if(!cookie)throw Error('cleanup login failed');const del=await fetch(base+'/api/operator/delete-request',{method:'POST',headers:{Origin:base,'Content-Type':'application/json',Cookie:cookie,'X-CSRF-Token':s.csrf},body:JSON.stringify({id:receipt,confirm:'DELETE REQUEST'})});if(!del.ok)throw Error('cleanup failed');console.log('PASS synthetic browser request removed');}
 }
})().catch(e=>{console.error(e);process.exitCode=1});
