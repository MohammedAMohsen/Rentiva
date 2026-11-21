import json, os, sys, tempfile, threading, time, uuid
from pathlib import Path
import psycopg
from psycopg import sql
from dotenv import dotenv_values
root=Path('/home/mohammed/MyFiles/Projects/Django/Rentiva')
backend=root/'backend'
values={**dotenv_values(backend/'.env'), **os.environ}
host=values.get('DB_HOST','')
if host not in ('','localhost','127.0.0.1') and not host.startswith('/'):
    raise RuntimeError('Only local PostgreSQL is permitted')
options=dict(user=values['DB_USER'],password=values.get('DB_PASSWORD',''),host=host,port=values.get('DB_PORT','5432'),connect_timeout=2)
name='rentiva_review12_deadline_'+uuid.uuid4().hex[:10]
report={'reviewer':'/root/s12_review_resumed','database':name,'scope':'local isolated PostgreSQL lock-wait deadline; no external calls'}
with tempfile.TemporaryDirectory(prefix='rentiva12-reviewdeadline-') as directory:
    scratch=Path(directory)
    (scratch/'review12deadline_settings.py').write_text("from config.settings import *\nCACHES={'default':{'BACKEND':'django.core.cache.backends.locmem.LocMemCache'}}\nEMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'\nCELERY_TASK_ALWAYS_EAGER=True\nAXES_ENABLED=False\nISOLATED_ASSISTANT=True\nASSISTANT_ACCOUNTING={'input_token_units':1,'output_token_units':4,'daily_budget_units':100000000,'schema_version':'review-v1'}\n")
    os.environ.update(DJANGO_SETTINGS_MODULE='review12deadline_settings',DB_NAME=name,GOOGLE_CLIENT_ID='',SENTRY_DSN='',DEBUG='True',PRIVATE_MEDIA_ROOT=str(scratch/'private'),MEDIA_ROOT=str(scratch/'public'))
    sys.path[:0]=[str(scratch),str(backend)]
    with psycopg.connect(dbname='postgres',autocommit=True,**options) as admin:
        admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
    try:
        import django
        django.setup()
        from django.core.management import call_command
        from django.db import connection, connections, close_old_connections
        from apps.assistant.test_accounting import account_principal
        from apps.assistant.accounting import begin_turn, finish_turn
        from apps.assistant.models import AssistantTurn, AssistantSession, QuotaBucket
        call_command('migrate',verbosity=0,interactive=False)
        principal=account_principal('deadline-review')
        done=threading.Event()
        result={}
        def request():
            close_old_connections()
            started=time.monotonic()
            try:
                session,turn=begin_turn(principal,context={'task':'synthetic deadline review'})
                result.update(status='accepted',turn_id=str(turn.pk),lease_remaining_seconds=(turn.deadline_at-turn.created_at).total_seconds())
                finish_turn(turn.pk,'fallback')
            except Exception as error:
                result.update(status='refused',error_type=type(error).__name__)
            finally:
                result['elapsed_seconds']=round(time.monotonic()-started,3)
                connections.close_all()
                done.set()
        with psycopg.connect(dbname=name,**options) as locked:
            locked.execute('SELECT id FROM assistant_accountinglock WHERE id=1 FOR UPDATE').fetchone()
            worker=threading.Thread(target=request)
            worker.start()
            done.wait(timeout=21)
            report['request_still_waiting_after_21_seconds']=not done.is_set()
            locked.commit()
            worker.join(timeout=5)
        report['request']=result
        report['new_turns']=AssistantTurn.objects.count()
        report['new_sessions']=AssistantSession.objects.count()
        report['new_quota_rows']=QuotaBucket.objects.count()
        report['fix_verified']=(result.get('status')=='refused' and result.get('elapsed_seconds',99)<=20.5 and report['new_turns']==0 and report['new_sessions']==0 and report['new_quota_rows']==0)
        connections.close_all()
    finally:
        with psycopg.connect(dbname='postgres',autocommit=True,**options) as admin:
            admin.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))
        report['disposable_database_removed']=True
out=root/'docs/backend/reports/slice-12-evidence/reviewer-resumed/deadline-lock-wait.json'
out.write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
