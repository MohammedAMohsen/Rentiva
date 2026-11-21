from pathlib import Path
import os,sys,json,secrets,subprocess,time,hashlib
import psycopg
from psycopg import sql
from dotenv import dotenv_values
root=Path('/home/mohammed/MyFiles/Projects/Django/Rentiva')
b=root/'backend'; out=root/'docs/backend/reports/slice-12-evidence/reviewer-final/gate'
vals={**dotenv_values(b/'.env'),**os.environ}
opts={k:vals.get(v,'') for k,v in [('user','DB_USER'),('password','DB_PASSWORD'),('host','DB_HOST'),('port','DB_PORT')]}
name='rentiva_r12final_'+secrets.token_hex(6)
env={**os.environ, 'DB_NAME':name,'DB_USER':opts['user'],'DB_PASSWORD':opts['password'],'DB_HOST':opts['host'],'DB_PORT':opts['port'],'SECRET_KEY':secrets.token_urlsafe(50),'DEBUG':'True','ALLOWED_HOSTS':'localhost,127.0.0.1,testserver','SENTRY_DSN':'','GOOGLE_CLIENT_ID':'','EMAIL_USER':'','EMAIL_PASS':'','PRIVATE_MEDIA_ROOT':'/tmp/'+name+'_private','MEDIA_ROOT':'/tmp/'+name+'_public','AXES_ENABLED':'False'}
python=str(b/'.venv/bin/python')
commands=[('compile',[python,'manage.py','compilemessages','--ignore=.venv'],{}),('audit',[str(b/'.venv/bin/pip-audit'),'--strict','-r','requirements.txt'],{}),('ruff',[str(b/'.venv/bin/ruff'),'check','.'],{}),('migrations',[python,'manage.py','makemigrations','--check','--dry-run'],{}),('pip-check',[python,'-m','pip','check'],{}),('schema',[python,'manage.py','spectacular','--validate','--fail-on-warn','--file',str(out/'openapi.yaml')],{}),('tests-default',[python,'manage.py','test','--noinput'],{}),('deploy',[python,'manage.py','check','--deploy','--fail-level','ERROR'],{'DEBUG':'False','ALLOWED_HOSTS':'example.com'}),('tests-axes',[python,'manage.py','test','--noinput'],{'AXES_ENABLED':'True'}),('deploy-axes',[python,'manage.py','check','--deploy','--fail-level','ERROR'],{'DEBUG':'False','ALLOWED_HOSTS':'example.com','AXES_ENABLED':'True'})]
def manifest():
 return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(b.rglob('*.py')) if '.venv' not in p.parts and '__pycache__' not in p.parts}
records={'database':name,'source_before':manifest(),'commands':[]}
out.mkdir(parents=True,exist_ok=True)
with psycopg.connect(dbname='postgres',autocommit=True,**opts) as c: c.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
try:
 with (out/'prepare-migrations.txt').open('w') as f:
  prep=subprocess.run([python,'manage.py','migrate','--noinput'],cwd=b,env=env,stdout=f,stderr=subprocess.STDOUT)
 if prep.returncode: raise RuntimeError('migration preparation failed')
 for label,args,extra in commands:
  started=time.time()
  with (out/(label+'.txt')).open('w') as f:
   result=subprocess.run(args,cwd=b,env={**env,**extra},stdout=f,stderr=subprocess.STDOUT)
  records['commands'].append({'label':label,'command':args,'environment_overrides':extra,'exit_code':result.returncode,'seconds':round(time.time()-started,3)})
  print(label,result.returncode,flush=True)
  (out/'results.json').write_text(json.dumps(records,indent=2)+'\n')
 records['source_after']=manifest(); records['source_stable']=records['source_before']==records['source_after']; records['passed']=all(x['exit_code']==0 for x in records['commands']) and records['source_stable']
 (out/'results.json').write_text(json.dumps(records,indent=2)+'\n')
finally:
 with psycopg.connect(dbname='postgres',autocommit=True,**opts) as c:
  for n in ('test_'+name,name): c.execute(sql.SQL('DROP DATABASE IF EXISTS {} WITH (FORCE)').format(sql.Identifier(n)))
