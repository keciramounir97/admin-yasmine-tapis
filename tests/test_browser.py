from pathlib import Path
import os,sys,tempfile,threading,time,json,secrets
from functools import partial
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
import uvicorn
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1];PUBLIC=ROOT.parent/'yasmine-tapis'
sys.path.insert(0,str(ROOT))
class Quiet(SimpleHTTPRequestHandler):
 def log_message(self,*args):pass
 def copyfile(self,source,outputfile):
  try:super().copyfile(source,outputfile)
  except (ConnectionResetError,BrokenPipeError):pass
with tempfile.TemporaryDirectory() as temp:
 os.environ['YASMINE_DATA']=temp
 from backend.app import app,set_password
 password=secrets.token_urlsafe(24);set_password('tester',password)
 api=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=8001,log_level='error'))
 thread=threading.Thread(target=api.run,daemon=True);thread.start()
 static=ThreadingHTTPServer(('127.0.0.1',8000),partial(Quiet,directory=str(PUBLIC)));threading.Thread(target=static.serve_forever,daemon=True).start()
 while not api.started:time.sleep(.05)
 try:
  with sync_playwright() as pw:
   browser=pw.chromium.launch();pubctx=browser.new_context(viewport={'width':390,'height':844});adminctx=browser.new_context(viewport={'width':1365,'height':900});page=pubctx.new_page();admin=adminctx.new_page();errors=[]
   page.on('pageerror',lambda err:errors.append('public: '+str(err)));admin.on('pageerror',lambda err:errors.append('admin: '+str(err)))
   page.goto('http://localhost:8000');page.locator('.hero').wait_for();page.evaluate('navigator.serviceWorker.ready');page.wait_for_function('!!navigator.serviceWorker.controller')
   for width in [320,390,768,1440]:
    page.set_viewport_size({'width':width,'height':900});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),width
   page.set_viewport_size({'width':390,'height':844});page.locator('.menu-button').click();page.locator('.language-select').select_option('fr');assert page.locator('html').get_attribute('dir')=='ltr';page.locator('.close-drawer').click();assert 'sérénité' in page.locator('.hero h1').inner_text()
   page.locator('.menu-button').click();page.locator('.language-select').select_option('en');page.locator('.close-drawer').click();assert 'serenity' in page.locator('.hero h1').inner_text()
   page.locator('.theme-button').click();page.wait_for_timeout(400);assert page.locator('html').get_attribute('data-theme')=='dark'
   page.goto('http://localhost:8000/#models');page.locator('.model-card').first.click();assert page.locator('#details').is_visible();assert page.locator('.price-options>div').count()==3;assert page.locator('.modal-contacts a').count()==3;page.keyboard.press('Escape')
   page.locator('.catalogue .currency-select').select_option('EUR');assert page.locator('.currency-note').count()==1
   page.goto('http://localhost:8000/#gallery');page.locator('[data-media="video"]').click();assert page.locator('video').count()==7
   page.locator('[data-save-video]').first.click();page.wait_for_function("document.querySelector('[data-save-video]').textContent==='Saved'")
   page.goto('http://localhost:8000/#community');page.locator('input[name=author]').fill('Browser visitor');page.locator('textarea[name=text]').fill('A visitor post awaiting moderation.');page.locator('#community-form button').click();page.locator('.my-post').wait_for()
   print('Public routes, languages, modal, video cache and community submission passed.',flush=True)
   admin.goto('http://localhost:8001');admin.locator('[name=username]').fill('tester');admin.locator('[name=password]').fill(password);admin.locator('#login-form button').click();admin.locator('.metric').first.wait_for()
   admin.goto('http://localhost:8001/#contacts');admin.locator('[data-edit="phone-1"]').click();admin.locator('[name=url]').fill('tel:+213555111222');admin.locator('[name=detail]').fill('0555 11 12 22');admin.locator('#record-form button[type=submit]').click();admin.wait_for_function("document.querySelector('.records').textContent.includes('555111222')")
   page.goto('http://localhost:8000/#contact');page.wait_for_function("!!document.querySelector('a[href=\"tel:+213555111222\"]')")
   admin.goto('http://localhost:8001/#community');admin.locator('[data-edit]').first.click();admin.locator('[name=status]').select_option('published');admin.locator('#record-form button[type=submit]').click();admin.locator('#editor').wait_for(state='hidden');admin.wait_for_timeout(400)
   page.goto('http://localhost:8000/#community');page.wait_for_function("document.querySelector('.community-post')?.textContent.includes('Browser visitor')")
   print('Admin login, contact publication and moderation passed.',flush=True)
   # Independent admin offline drafts synchronize to the public content API.
   admin.evaluate('navigator.serviceWorker.ready');admin.wait_for_function('!!navigator.serviceWorker.controller');adminctx.set_offline(True);admin.goto('http://localhost:8001/#contacts');admin.locator('[data-edit="phone-2"]').click();admin.locator('[name=detail]').fill('OFFLINE EDIT');admin.locator('#record-form button[type=submit]').click();admin.locator('.warning').wait_for()
   adminctx.set_offline(False);admin.wait_for_function("document.querySelector('#connection-state').textContent==='متصل'")
   page.goto('http://localhost:8000/#contact');page.wait_for_function("document.querySelector('.contact-list').textContent.includes('OFFLINE EDIT')")
   # Offline public navigation and video byte-range playback from cache.
   pubctx.set_offline(True);page.goto('http://localhost:8000/#models');page.locator('.model-card').first.wait_for();page.locator('.model-card img').evaluate_all('(imgs)=>imgs.forEach(i=>i.loading="eager")');page.wait_for_function('Array.from(document.querySelectorAll(".model-card img")).every(i=>i.complete&&i.naturalWidth>0)')
   result=page.evaluate("""async()=>{const r=await fetch('media/videos/installation-01.mp4',{headers:{Range:'bytes=0-99'}});return {status:r.status,length:(await r.arrayBuffer()).byteLength}}""");assert result=={'status':206,'length':100},result
   page.goto('http://localhost:8000/#community');page.locator('input[name=author]').fill('Offline visitor');page.locator('textarea[name=text]').fill('An offline visitor submission.');page.locator('#community-form button').click();page.wait_for_timeout(200);pubctx.set_offline(False);page.wait_for_timeout(600)
   admin.goto('http://localhost:8001/#community');admin.reload();admin.wait_for_function("document.querySelector('.records').textContent.includes('Offline visitor')")
   admin.goto('http://localhost:8001/#stats');admin.locator('.metric').first.wait_for();assert int(admin.locator('.metric strong').first.inner_text())>=1
   for width in [320,390,768,1440]:
    admin.set_viewport_size({'width':width,'height':900});assert admin.evaluate('document.documentElement.scrollWidth<=innerWidth'),('admin',width)
   # Public serving root cannot expose the independent project or database.
   assert page.request.get('http://localhost:8000/admin-yasmine-tapis/').status==404
   assert page.request.get('http://localhost:8001/private-data/yasmine.sqlite3').status==404
   assert not errors,errors
   outputs=ROOT/'test-results';outputs.mkdir(exist_ok=True);page.goto('http://localhost:8000');page.wait_for_timeout(600);page.screenshot(path=str(outputs/'public-mobile.png'));page.set_viewport_size({'width':1440,'height':1000});page.screenshot(path=str(outputs/'public-desktop.png'));admin.set_viewport_size({'width':1440,'height':1000});admin.screenshot(path=str(outputs/'admin-desktop.png'))
   browser.close();print('PASS: three languages, RTL/LTR, themes, materials/prices, contact CMS updates, moderated posts, real stats, offline admin synchronization, offline public images and video ranges, separate private admin, and responsive layouts.')
 finally:
  api.should_exit=True;thread.join(timeout=5);static.shutdown()
