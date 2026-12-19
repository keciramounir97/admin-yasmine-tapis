from pathlib import Path
import os,tempfile,sys,uuid,json
from fastapi.testclient import TestClient
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as temp:
 os.environ['YASMINE_DATA']=temp
 from backend.app import app,set_password
 set_password('test-admin','test-password-for-automated-checks')
 c=TestClient(app);admin={'Origin':'http://localhost:8001'};public={'Origin':'http://localhost:8000'}
 assert c.get('/api/admin/content').status_code==401
 assert c.post('/api/auth/login',headers=public,json={'username':'test-admin','password':'test-password-for-automated-checks'}).status_code==403
 r=c.post('/api/auth/login',headers=admin,json={'username':'test-admin','password':'test-password-for-automated-checks'});assert r.status_code==200
 headers={**admin,'X-CSRF-Token':r.json()['csrf']}
 record={'title':{'ar':'اختبار'},'status':'published','icon':'phone','url':'tel:+213555000000','order':0}
 body={'mutationId':str(uuid.uuid4()),'version':0,'data':record}
 assert c.put('/api/admin/contacts/test',headers=admin,json=body).status_code==403
 assert c.put('/api/admin/contacts/test',headers=headers,json=body).status_code==200
 assert c.put('/api/admin/contacts/test',headers=headers,json=body).json()['version']==1
 assert any(r['id']=='test' for r in c.get('/api/content').json()['contacts'])
 conflict={**body,'mutationId':str(uuid.uuid4())};assert c.put('/api/admin/contacts/test',headers=headers,json=conflict).status_code==409
 bad={**body,'mutationId':str(uuid.uuid4()),'data':{**record,'url':'javascript:alert(1)'}};assert c.put('/api/admin/contacts/bad',headers=headers,json=bad).status_code==422
 event={'id':str(uuid.uuid4()),'visitor':str(uuid.uuid4()),'kind':'click','target':'contact:test'}
 for i in range(2):assert c.post('/api/events',headers=public,json=event).status_code==200
 stats=c.get('/api/admin/stats').json();assert stats['visitors']==1 and stats['clicks']==1
 post={'id':str(uuid.uuid4()),'author':'Visitor','text':'A legitimate community post','language':'en','deleteToken':str(uuid.uuid4())}
 assert c.post('/api/community',headers=public,json=post).status_code==200
 assert not c.get('/api/content').json()['community']
 pending=c.get('/api/admin/content').json()['community'][0];pending['status']='published'
 assert c.put('/api/admin/community/'+pending['id'],headers=headers,json={'mutationId':str(uuid.uuid4()),'version':1,'data':pending}).status_code==200
 assert len(c.get('/api/content').json()['community'])==1
 assert c.request('DELETE','/api/community/'+post['id'],headers=public,json={'token':'wrong'}).status_code==403
 assert c.request('DELETE','/api/community/'+post['id'],headers=public,json={'token':post['deleteToken']}).status_code==200
 assert c.request('DELETE','/api/admin/contacts/test',headers=headers,json={'mutationId':str(uuid.uuid4()),'version':1}).status_code==200
 assert not any(r['id']=='test' for r in c.get('/api/content').json()['contacts'])
 assert c.post('/api/auth/logout',headers=headers).status_code==200
 assert c.get('/api/admin/stats').status_code==401
 print('PASS: server authentication, CSRF/origin checks, CRUD, idempotency, conflicts, URL validation, real analytics, community moderation and owner deletion.')
