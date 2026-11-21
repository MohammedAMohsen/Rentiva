from pathlib import Path
import json,os,re,subprocess,secrets
import psycopg
from dotenv import dotenv_values
root=Path('/home/mohammed/MyFiles/Projects/Django/Rentiva');b=root/'backend';out=root/'docs/backend/reports/slice-12-evidence/reviewer-final'
text=(root/'docs/backend/SLICE-12-LOCAL.md').read_text().split('## Manual server preparation',1)[1].split('## Postman',1)[0]
blocks=re.findall(r'```bash\n(.*?)\n```',text,re.S)
assert len(blocks)==3
create,workflow,drop=blocks
py=str(b/'.venv/bin/python');vals={**dotenv_values(b/'.env'),**os.environ}
opts={k:vals.get(v,'') for k,v in [('user','DB_USER'),('password','DB_PASSWORD'),('host','DB_HOST'),('port','DB_PORT')]}
report={'reviewer':'/root/s12_review_final','scope':'R12-04 exact documented create/migrate/seed/drop commands; local disposable only','checks':[]}
def command(label,args,env,expected=0):
 p=subprocess.run(args,cwd=b,env=env,capture_output=True,text=True,timeout=90)
 report['checks'].append({'check':label,'exit_code':p.returncode,'passed':p.returncode==expected})
 if p.returncode!=expected: raise RuntimeError(label+': '+p.stderr)
 return p
create_py=re.search(r"<<'PY_CREATE'\n(.*?)\nPY_CREATE",create,re.S)[1]
drop_py=re.search(r"<<'PY_DROP'\n(.*?)\nPY_DROP",drop,re.S)[1]
command('create guard rejects ordinary database name',[py,'-c',create_py],{**os.environ,'DB_NAME':'rentiva_db'},1)
command('drop guard rejects ordinary database name',[py,'-c',drop_py],{**os.environ,'DB_NAME':'rentiva_db'},1)
p=command('exact CREATE bash block',['bash','-c','set -e\n'+create],os.environ)
name=re.search(r'Created disposable database: (rentiva_s12_manual_[0-9a-f]{12})',p.stdout)[1];report['database']=name
created=True
try:
 env={**os.environ,'DB_NAME':name,'DB_USER':opts['user'],'DB_PASSWORD':opts['password'],'DB_HOST':opts['host'],'DB_PORT':opts['port'],'DEBUG':'True','ALLOWED_HOSTS':'127.0.0.1,localhost','PRIVATE_MEDIA_ROOT':f'/tmp/{name}-private','MEDIA_ROOT':f'/tmp/{name}-public','SECRET_KEY':secrets.token_urlsafe(50),'EMAIL_USER':'','EMAIL_PASS':'','GOOGLE_CLIENT_ID':'','SENTRY_DSN':''}
 command('documented migrate',[py,'manage.py','migrate'],env)
 command('documented seed_catalog',[py,'manage.py','shell','-c','from apps.assistant_evaluation.fixture import seed_catalog; seed_catalog()'],env)
 with psycopg.connect(dbname=name,**opts) as c:
  counts={}
  for table in ('catalog_equipmentmodel','rentals_unit','catalog_sector','catalog_category'):
   counts[table]=c.execute('SELECT count(*) FROM '+table).fetchone()[0]
 report['fixture_counts']=counts
 assert counts['catalog_equipmentmodel']==300 and counts['rentals_unit']==1500
 command('exact DROP bash block',['bash','-c','set -e\n'+drop],{**os.environ,'DB_NAME':name});created=False
 with psycopg.connect(dbname='postgres',**opts) as c:
  assert c.execute('SELECT count(*) FROM pg_database WHERE datname=%s',[name]).fetchone()[0]==0
 report['disposable_database_removed']=True;report['result']='passed'
finally:
 if created:
  command('documented cleanup after review interruption',['bash','-c','set -e\n'+drop],{**os.environ,'DB_NAME':name})
 (out/'manual-document-commands.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
