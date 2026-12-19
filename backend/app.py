"""Independent administration + content API. Run from admin-yasmine-tapis."""
from pathlib import Path
import os,json,sqlite3,time,secrets,hashlib,hmac,uuid,io
from contextlib import contextmanager
from collections import defaultdict,deque
from fastapi import FastAPI,Request,Response,HTTPException,UploadFile,File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel,Field
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
DATA=Path(os.getenv('YASMINE_DATA',str(ROOT/'private-data')));DATA.mkdir(parents=True,exist_ok=True)
UPLOADS=DATA/'uploads';UPLOADS.mkdir(exist_ok=True)
ADMIN_ORIGIN=os.getenv('ADMIN_ORIGIN','http://localhost:8001')
PUBLIC_ORIGIN=os.getenv('PUBLIC_ORIGIN','http://localhost:8000')
ORIGINS=[ADMIN_ORIGIN,PUBLIC_ORIGIN]
KINDS={'settings','models','gallery','jobs','categories','contacts','community'}
DB=DATA/'yasmine.sqlite3'
app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
app.add_middleware(CORSMiddleware,allow_origins=ORIGINS,allow_credentials=True,allow_methods=['GET','POST','PUT','DELETE'],allow_headers=['Content-Type','X-CSRF-Token'])

@contextmanager
def db():
 con=sqlite3.connect(DB,timeout=15);con.row_factory=sqlite3.Row
 try:yield con;con.commit()
 except:con.rollback();raise
 finally:con.close()

def initialize():
 with db() as c:
  c.executescript('''PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS records(kind TEXT,id TEXT,data TEXT,version INTEGER DEFAULT 1,PRIMARY KEY(kind,id));
CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY,salt TEXT,password TEXT);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,csrf TEXT,expires REAL);
CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY,visitor TEXT,kind TEXT,target TEXT,created REAL);
CREATE INDEX IF NOT EXISTS events_created ON events(created);
CREATE TABLE IF NOT EXISTS submissions(id TEXT PRIMARY KEY,delete_token TEXT);
CREATE TABLE IF NOT EXISTS mutations(id TEXT PRIMARY KEY,result TEXT);
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT);
''')
  if not c.execute("SELECT 1 FROM meta WHERE key='seeded'").fetchone():
   for kind,records in json.loads((ROOT/'backend/seed.json').read_text(encoding='utf8')).items():
    for record in records:c.execute('INSERT INTO records(kind,id,data) VALUES(?,?,?)',(kind,record['id'],json.dumps(record,ensure_ascii=False)))
   c.execute("INSERT INTO meta VALUES('seeded','1')")
initialize()

def set_password(name,password):
 if len(password)<12:raise ValueError('Use at least 12 characters.')
 salt=secrets.token_hex(16);digest=hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex()
 with db() as c:
  c.execute('INSERT OR REPLACE INTO users VALUES(?,?,?)',(name,salt,digest));c.execute('DELETE FROM sessions')

def require_origin(request,admin=False):
 if request.headers.get('origin') not in ([ADMIN_ORIGIN] if admin else ORIGINS):raise HTTPException(403,'Origin not allowed')

limits=defaultdict(deque)
def rate(request,bucket,limit,seconds=60):
 key=(request.client.host,bucket);now=time.time();q=limits[key]
 while q and q[0]<now-seconds:q.popleft()
 if len(q)>=limit:raise HTTPException(429,'Please wait before trying again')
 q.append(now)

def auth(request,write=False):
 token=request.cookies.get('yasmine_session','')
 with db() as c:r=c.execute('SELECT * FROM sessions WHERE token=? AND expires>?',(hashlib.sha256(token.encode()).hexdigest(),time.time())).fetchone()
 if not r:raise HTTPException(401,'Login required')
 if write:
  require_origin(request,True)
  if not hmac.compare_digest(request.headers.get('x-csrf-token',''),r['csrf']):raise HTTPException(403,'Invalid CSRF token')
 return r

@app.middleware('http')
async def security_headers(request,call_next):
 if request.headers.get('content-length','0').isdigit() and int(request.headers.get('content-length','0'))>55*1024*1024:return Response(status_code=413)
 response=await call_next(request)
 response.headers['X-Content-Type-Options']='nosniff';response.headers['Referrer-Policy']='strict-origin-when-cross-origin'
 if request.url.path.startswith('/api/admin') or request.url.path.startswith('/api/auth'):response.headers['Cache-Control']='no-store'
 return response

class Login(BaseModel):
 username:str=Field(max_length=100)
 password:str=Field(max_length=256)

@app.post('/api/auth/login')
def login(body:Login,request:Request,response:Response):
 require_origin(request,True);rate(request,'login',8,300)
 with db() as c:r=c.execute('SELECT * FROM users WHERE name=?',(body.username,)).fetchone()
 salt=bytes.fromhex(r['salt']) if r else bytes(16)
 digest=hashlib.scrypt(body.password.encode(),salt=salt,n=16384,r=8,p=1).hex()
 if not r or not hmac.compare_digest(digest,r['password']):raise HTTPException(401,'Invalid credentials')
 token=secrets.token_urlsafe(32);csrf=secrets.token_urlsafe(24)
 with db() as c:
  c.execute('DELETE FROM sessions WHERE expires<?',(time.time(),));c.execute('INSERT INTO sessions VALUES(?,?,?)',(hashlib.sha256(token.encode()).hexdigest(),csrf,time.time()+43200))
 response.set_cookie('yasmine_session',token,httponly=True,secure=ADMIN_ORIGIN.startswith('https'),samesite='strict',max_age=43200,path='/api')
 return {'csrf':csrf}

@app.get('/api/auth/session')
def session(request:Request):return {'csrf':auth(request)['csrf']}

@app.post('/api/auth/logout')
def logout(request:Request,response:Response):
 auth(request,True)
 with db() as c:c.execute('DELETE FROM sessions WHERE token=?',(hashlib.sha256(request.cookies['yasmine_session'].encode()).hexdigest(),))
 response.delete_cookie('yasmine_session',path='/api');return {'ok':True}

def content(public=False):
 result={kind:[] for kind in KINDS}
 with db() as c:
  for r in c.execute('SELECT * FROM records ORDER BY rowid'):
   d=json.loads(r['data']);d['version']=r['version']
   if public and d.get('status')!='published':continue
   result[r['kind']].append(d)
 for records in result.values():records.sort(key=lambda d:d.get('order',0))
 return result

@app.get('/api/content')
def get_content(response:Response):
 response.headers['Cache-Control']='no-cache';return content(True)

@app.get('/api/admin/content')
def get_admin_content(request:Request):auth(request);return content()

def valid_url(value,contact=False):
 if not value:return True
 if not isinstance(value,str) or len(value)>2000:return False
 if value.startswith('https://'):return True
 if contact:return value.startswith(('tel:+','mailto:','https://'))
 return value.startswith(('media/','/media/')) and '..' not in value

def validate(kind,data):
 if kind not in KINDS:raise HTTPException(404,'Unknown resource')
 if len(json.dumps(data))>80000:raise HTTPException(413,'Record too large')
 if data.get('status') not in ['published','draft','pending']:raise HTTPException(422,'Invalid status')
 for key in ['title','description','hero']:
  if key in data and (not isinstance(data[key],dict) or any(not isinstance(v,str) or len(v)>5000 for v in data[key].values())):raise HTTPException(422,'Invalid translated text')
 for key in ['image','logo']:
  if not valid_url(data.get(key,'')):raise HTTPException(422,'Invalid media URL')
 if not valid_url(data.get('url',''),True):raise HTTPException(422,'Use an HTTPS, telephone or email URL')
 for value in data.get('proof',[]):
  if not valid_url(value):raise HTTPException(422,'Invalid evidence URL')
 for key in ['economy','premium','luxury','eurRate','usdRate','order']:
  if key in data and (not isinstance(data[key],(float,int)) or data[key]<0 or data[key]>100000000):raise HTTPException(422,'Invalid numeric value')
 if kind=='contacts' and data.get('icon') not in ['phone','whatsapp','facebook','instagram','mail','map','link','youtube','tiktok']:raise HTTPException(422,'Invalid icon')

class Mutation(BaseModel):
 mutationId:str=Field(min_length=8,max_length=100)
 version:int=0
 data:dict={}

@app.put('/api/admin/{kind}/{record_id}')
def save_record(kind:str,record_id:str,body:Mutation,request:Request):
 auth(request,True);validate(kind,body.data)
 if len(record_id)>100:raise HTTPException(422,'Invalid ID')
 with db() as c:
  c.execute('BEGIN IMMEDIATE')
  previous=c.execute('SELECT result FROM mutations WHERE id=?',(body.mutationId,)).fetchone()
  if previous:return json.loads(previous['result'])
  row=c.execute('SELECT version FROM records WHERE kind=? AND id=?',(kind,record_id)).fetchone()
  if (row['version'] if row else 0)!=body.version:raise HTTPException(409,'This record changed. Refresh before saving.')
  data={**body.data,'id':record_id};version=body.version+1
  c.execute('INSERT OR REPLACE INTO records VALUES(?,?,?,?)',(kind,record_id,json.dumps(data,ensure_ascii=False),version))
  result={**data,'version':version};c.execute('INSERT INTO mutations VALUES(?,?)',(body.mutationId,json.dumps(result)))
 return result

@app.delete('/api/admin/{kind}/{record_id}')
def delete_record(kind:str,record_id:str,body:Mutation,request:Request):
 auth(request,True)
 if kind not in KINDS or (kind=='settings' and record_id=='site'):raise HTTPException(422,'Cannot delete this resource')
 with db() as c:
  c.execute('BEGIN IMMEDIATE')
  previous=c.execute('SELECT result FROM mutations WHERE id=?',(body.mutationId,)).fetchone()
  if previous:return json.loads(previous['result'])
  row=c.execute('SELECT version FROM records WHERE kind=? AND id=?',(kind,record_id)).fetchone()
  if row and row['version']!=body.version:raise HTTPException(409,'This record changed')
  if kind=='categories':
   for item in c.execute("SELECT data FROM records WHERE kind IN ('models','gallery')"):
    if json.loads(item['data']).get('category')==record_id:raise HTTPException(409,'Category is in use')
  c.execute('DELETE FROM records WHERE kind=? AND id=?',(kind,record_id));c.execute('INSERT INTO mutations VALUES(?,?)',(body.mutationId,'{"ok":true}'))
 return {'ok':True}

@app.post('/api/admin/upload')
async def upload(request:Request,file:UploadFile=File(...)):
 auth(request,True);raw=await file.read(50*1024*1024+1)
 if len(raw)>50*1024*1024:raise HTTPException(413,'Maximum 50 MB')
 if file.content_type.startswith('image/'):
  try:
   im=Image.open(io.BytesIO(raw));im.verify();im=Image.open(io.BytesIO(raw));im.thumbnail((2400,2400));out=io.BytesIO();im.convert('RGB').save(out,'WEBP',quality=88);raw=out.getvalue();ext='webp'
  except Exception:raise HTTPException(422,'Invalid image')
 elif file.content_type=='video/mp4' and raw[4:8]==b'ftyp':ext='mp4'
 else:raise HTTPException(422,'Upload an image or MP4 video')
 name=uuid.uuid4().hex+'.'+ext;(UPLOADS/name).write_bytes(raw);return {'url':'/media/'+name}

class Event(BaseModel):
 id:str=Field(min_length=8,max_length=80)
 visitor:str=Field(min_length=8,max_length=80)
 kind:str
 target:str=Field(max_length=200)

@app.post('/api/events')
def record_event(body:Event,request:Request):
 require_origin(request);rate(request,'events',240)
 if body.kind not in ['visit','view','click']:raise HTTPException(422,'Invalid event')
 with db() as c:c.execute('INSERT OR IGNORE INTO events VALUES(?,?,?,?,?)',(body.id,body.visitor,body.kind,body.target,time.time()))
 return {'ok':True}

@app.get('/api/admin/stats')
def stats(request:Request):
 auth(request)
 with db() as c:
  visitors=c.execute('SELECT COUNT(DISTINCT visitor) FROM events').fetchone()[0]
  views=c.execute("SELECT COUNT(*) FROM events WHERE kind='view'").fetchone()[0]
  clicks=c.execute("SELECT COUNT(*) FROM events WHERE kind='click'").fetchone()[0]
  top=[dict(r) for r in c.execute("SELECT target,COUNT(*) AS count FROM events WHERE kind='click' GROUP BY target ORDER BY count DESC LIMIT 15")]
  daily=[dict(r) for r in c.execute("SELECT date(created,'unixepoch') AS day,COUNT(DISTINCT visitor) AS visitors,SUM(kind='view') AS views,SUM(kind='click') AS clicks FROM events WHERE created>? GROUP BY day ORDER BY day",(time.time()-30*86400,))]
 return {'visitors':visitors,'views':views,'clicks':clicks,'top':top,'daily':daily,'updated':time.time()}

class Submission(BaseModel):
 id:str=Field(min_length=8,max_length=80)
 author:str=Field(min_length=2,max_length=80)
 text:str=Field(min_length=5,max_length=3000)
 language:str='ar'
 deleteToken:str=Field(min_length=20,max_length=100)

@app.post('/api/community')
def submit(body:Submission,request:Request):
 require_origin(request);rate(request,'community',5,3600)
 with db() as c:
  site=json.loads(c.execute("SELECT data FROM records WHERE kind='settings' AND id='site'").fetchone()[0])
  if not site.get('communityEnabled',True):raise HTTPException(403,'Submissions are closed')
  if c.execute('SELECT 1 FROM submissions WHERE id=?',(body.id,)).fetchone():return {'status':'pending','id':body.id}
  data={'id':body.id,'title':{body.language:body.author},'description':{body.language:body.text},'status':'pending','author':body.author,'created':time.time()}
  c.execute('INSERT INTO records VALUES(?,?,?,1)',('community',body.id,json.dumps(data,ensure_ascii=False)));c.execute('INSERT INTO submissions VALUES(?,?)',(body.id,hashlib.sha256(body.deleteToken.encode()).hexdigest()))
 return {'status':'pending','id':body.id}

class Removal(BaseModel):token:str
@app.delete('/api/community/{record_id}')
def remove_submission(record_id:str,body:Removal,request:Request):
 require_origin(request);rate(request,'community-delete',20)
 with db() as c:
  r=c.execute('SELECT delete_token FROM submissions WHERE id=?',(record_id,)).fetchone()
  if not r or not hmac.compare_digest(r[0],hashlib.sha256(body.token.encode()).hexdigest()):raise HTTPException(403,'Not authorized')
  c.execute("DELETE FROM records WHERE kind='community' AND id=?",(record_id,));c.execute('DELETE FROM submissions WHERE id=?',(record_id,))
 return {'ok':True}

app.mount('/media',StaticFiles(directory=UPLOADS),name='media')
app.mount('/',StaticFiles(directory=ROOT/'web',html=True),name='admin')
