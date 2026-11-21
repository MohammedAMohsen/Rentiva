import os,sys,json,secrets,tempfile,subprocess,time,threading,urllib.request,urllib.error
from pathlib import Path
from datetime import timedelta
import psycopg
from psycopg import sql
from dotenv import dotenv_values
root=Path('/home/mohammed/MyFiles/Projects/Django/Rentiva'); b=root/'backend'; out=root/'docs/backend/reports/slice-12-evidence/system-reviewer-closure'
sys.path[:0]=[str(b),str(b/'scripts')]
from verify_slice01 import Client,free_port,wait_until
from verify_slice12 import ACCOUNTING,verify_postman
values={**dotenv_values(b/'.env'),**os.environ}; opts={'user':values['DB_USER'],'password':values.get('DB_PASSWORD',''),'host':values.get('DB_HOST',''),'port':values.get('DB_PORT','5432'),'connect_timeout':2}
if opts['host'] not in ('','localhost','127.0.0.1') and not opts['host'].startswith('/'): raise RuntimeError('Local DB only')
name='rentiva12_systemclosure_'+secrets.token_hex(6)
report={'reviewer':'/root/s12_system_closure','database':name,'checks':[],'scope':'Fresh disposable local HTTP runserver + Redis/Celery; no provider'}
processes=[]; streams=[]
def check(label,actual,expected):
 if actual!=expected: raise AssertionError(f'{label}: {actual!r} != {expected!r}')
 report['checks'].append({'check':label,'result':'passed'})
with tempfile.TemporaryDirectory(prefix='rentiva12-finalmanual-') as directory:
 scratch=Path(directory); port=free_port(); redis=free_port()
 (scratch/'r12final_settings.py').write_text("from config.settings import *\nCELERY_TASK_ALWAYS_EAGER=False\nCELERY_TASK_DEFAULT_QUEUE='r12_system_closure'\nEMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'\n")
 env={**os.environ,'DJANGO_SETTINGS_MODULE':'r12final_settings','DB_NAME':name,'DB_USER':opts['user'],'DB_PASSWORD':opts['password'],'DB_HOST':opts['host'],'DB_PORT':str(opts['port']),'SECRET_KEY':secrets.token_urlsafe(50),'DEBUG':'True','ALLOWED_HOSTS':'127.0.0.1,localhost','CELERY_ALWAYS_EAGER':'False','GOOGLE_CLIENT_ID':'','SENTRY_DSN':'','EMAIL_USER':'','EMAIL_PASS':'','REDIS_URL':f'redis://127.0.0.1:{redis}','MEDIA_ROOT':str(scratch/'public'),'PRIVATE_MEDIA_ROOT':str(scratch/'private'),'PYTHONPATH':str(scratch)+os.pathsep+str(b),'ISOLATED_ASSISTANT':'true','ASSISTANT_ACCOUNTING':json.dumps(ACCOUNTING),'ASSISTANT_FAKE_SCENARIO':'default','ASSISTANT_FAKE_DELAY':'0','AXES_ENABLED':'False'}
 os.environ.update(env); sys.path.insert(0,str(scratch)); py=str(b/'.venv/bin/python')
 def start(args,label):
  stream=(scratch/(label+'.txt')).open('w'); streams.append(stream)
  proc=subprocess.Popen(args,cwd=b,env=env,stdout=stream,stderr=subprocess.STDOUT); processes.append(proc); return proc
 def command(args,label,expected=0):
  p=subprocess.run([py,'manage.py',*args],cwd=b,env=env,text=True,capture_output=True,timeout=60)
  check(label,p.returncode,expected)
  return p
 with psycopg.connect(dbname='postgres',autocommit=True,**opts) as conn: conn.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
 try:
  import django; django.setup()
  from django.core.management import call_command
  from django.db import connections
  from django.utils import timezone
  from django.utils.encoding import force_bytes
  from django.utils.http import urlsafe_base64_encode
  from apps.accounts.models import User,StaffAccess,AuditEvent
  from apps.accounts.tokens import activation_token
  from apps.assistant.models import AssistantSession,AssistantTurn,QuotaBucket,DailyBudget
  from apps.rentals.booking_fixtures import next_rental_day
  from rest_framework_simplejwt.tokens import AccessToken
  command(['migrate','--noinput'],'manual migrate')
  start(['redis-server','--bind','127.0.0.1','--port',str(redis),'--save','','--appendonly','no'],'redis')
  start([str(b/'.venv/bin/celery'),'-A','config','worker','--pool=solo','--loglevel=WARNING','--without-gossip','--without-mingle','--without-heartbeat'],'worker')
  start([py,'manage.py','runserver','--noreload',f'127.0.0.1:{port}'],'runserver')
  base=f'http://127.0.0.1:{port}'; wait_until(lambda:Client(base).request('GET','/api/ready/')[0]==200)
  actors=[]
  for n in range(3):
   client=Client(base); password=secrets.token_urlsafe(24); email=f'manual-review-{n}@example.test'
   check(f'signup {n}',client.request('POST','/api/v1/auth/users/',{'first_name':'Synthetic','last_name':'Review','email':email,'password':password,'re_password':password})[0],201)
   user=User.objects.get(email=email)
   check(f'activation {n}',client.request('POST','/api/v1/auth/users/activation/',{'uid':urlsafe_base64_encode(force_bytes(user.pk)),'token':activation_token.make_token(user)})[0],204)
   user.refresh_from_db()
   client.request('GET','/api/v1/auth/csrf/')
   status,body,_=client.request('POST','/api/v1/auth/jwt/create/',{'email':email,'password':password}); check(f'login {n}',status,200); client.access=body['access']; actors.append((user,client))
  manager,owner,other=[a[0] for a in actors]
  command(['bootstrap_manager','--email',manager.email],'bootstrap manager exact documented command')
  before=StaffAccess.objects.filter(grants__contains=['team.manage']).count()
  command(['bootstrap_manager','--email',manager.email],'second bootstrap refused',1)
  check('second bootstrap has no additional manager',StaffAccess.objects.filter(grants__contains=['team.manage']).count(),before)
  command(['shell','-c','from apps.assistant_evaluation.fixture import seed_catalog; seed_catalog()'],'seed exact documented catalog')
  command(['publish_demo_calendar',manager.email,'--isolated'],'publish exact documented isolated calendar')
  day=next_rental_day(5); verify_postman(port,owner,other,day,check,report)
  expired=AssistantSession.objects.create(owner=owner,principal_key='synthetic-manual-expired',kind='account',context={'task':'synthetic'},last_active_at=timezone.now()-timedelta(minutes=31))
  result=subprocess.run([str(b/'.venv/bin/celery'),'-A','config','call','apps.assistant.tasks.purge_assistant_data'],cwd=b,env=env,capture_output=True,text=True,timeout=30)
  check('actual Celery call exit',result.returncode,0); wait_until(lambda:AssistantSession.objects.get(pk=expired.pk).context=={},timeout=25); check('worker actually purged context',True,True)
  AssistantSession.objects.filter(pk=expired.pk).update(ended_at=None,context={'task':'synthetic restore'})
  command(['purge_assistant_data'],'independent cleanup command');check('independent command purged restored context',AssistantSession.objects.get(pk=expired.pk).context,{})
  # Full HTTP admission must finish near20 seconds while an independent PG connection holds the global row.
  rows_before=[m.objects.count() for m in (AssistantSession,AssistantTurn,QuotaBucket,DailyBudget)]; done=threading.Event(); outcome={}; headers={'Authorization':'Bearer '+str(AccessToken.for_user(other)),'Content-Type':'application/json'}
  def blocked_http():
   started=time.monotonic()
   req=urllib.request.Request(base+'/api/v1/assistant/suggestions/',method='POST',data=json.dumps({'task':'Synthetic deadline review','query':'LUMA-P7','language':'en','start_date':str(day),'end_date':str(day)}).encode(),headers=headers)
   try:
    try: response=urllib.request.urlopen(req,timeout=24)
    except urllib.error.HTTPError as error: response=error
    with response: outcome.update(http_status=response.status,body_code=json.loads(response.read()).get('code'))
   finally: outcome['elapsed_seconds']=round(time.monotonic()-started,3); done.set()
  with psycopg.connect(dbname=name,**opts) as locked:
   locked.execute('SELECT id FROM assistant_accountinglock WHERE id=1 FOR UPDATE').fetchone()
   worker=threading.Thread(target=blocked_http);worker.start();done.wait(21.5);check('HTTP no longer waits after21.5sec',done.is_set(),True);locked.commit();worker.join(3)
  check('blocked HTTP fails closed',outcome['http_status'],503);check('blocked HTTP within21sec',19<=outcome['elapsed_seconds']<=21,True);check('blocked admission has no side effects',[m.objects.count() for m in (AssistantSession,AssistantTurn,QuotaBucket,DailyBudget)],rows_before);report['deadline_lock_wait']=outcome
  report['result']='passed'
 finally:
  for p in reversed(processes):
   p.terminate()
   try:p.wait(10)
   except subprocess.TimeoutExpired:p.kill();p.wait(5)
  for s in streams:s.close()
  report['logs']={}
  for label in ('worker','runserver'):
   content=(scratch/(label+'.txt')).read_text();report['logs'][label]={'tracebacks':content.count('Traceback (most recent call last)'),'lines':len(content.splitlines())}
   if label=='runserver':(out/'manual-runserver.txt').write_text(content)
   if label=='worker':(out/'manual-worker.txt').write_text(content)
  if 'django.db' in sys.modules:connections.close_all()
  with psycopg.connect(dbname='postgres',autocommit=True,**opts) as conn:conn.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))
  report['disposable_database_removed']=True
  report['service_pids']=[{'pid':p.pid,'returncode':p.returncode} for p in processes]
  report['all_processes_stopped']=all(p.poll() is not None for p in processes)
  (out/'manual-runtime.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({'result':report.get('result'),'checks':len(report['checks']),'deadline':report.get('deadline_lock_wait'),'logs':report['logs']},indent=2))
