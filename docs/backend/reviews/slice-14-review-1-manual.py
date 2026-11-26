"""Independent execution of the written manual setup and exact saved HTTP sequence."""
import http.cookiejar
import json
import select
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path('/home/mohammed/MyFiles/Projects/Django/Rentiva')
sys.path.insert(0, str(ROOT / 'backend/scripts'))
from verify_backend import source_manifest
from verify_slice02 import matches_example, resolve
from verify_slice04 import curl

OUT = Path(sys.argv[1]).resolve()
OUT.mkdir(parents=True, exist_ok=False)
checks = []
source_before = source_manifest()

def check(label, actual, expected):
    if actual != expected:
        raise AssertionError(f'{label}: actual={actual!r} expected={expected!r}')
    checks.append(label)

with (OUT / 'console.txt').open('w') as err:
    process = subprocess.Popen([
        str(ROOT / 'backend/.venv/bin/python'),
        str(ROOT / 'backend/scripts/manual_slice14.py'),
        '--output', str(OUT / 'session.json'),
    ], cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, text=True, bufsize=1)
    directory = None
    try:
        def receive(predicate, timeout=90):
            until = time.monotonic() + timeout
            while time.monotonic() < until:
                if not select.select([process.stdout], [], [], 1)[0]:
                    if process.poll() is not None:
                        raise RuntimeError('Manual process exited; inspect sanitized console/session.')
                    continue
                line = process.stdout.readline()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if predicate(data):
                    return data
            raise TimeoutError('Manual process acknowledgement timed out.')

        ready = receive(lambda d: d.get('manual_ready'))
        directory = Path(ready['directory'])
        env = json.loads(Path(ready['environment']).read_text())
        variables = {i['key']: i['value'] for i in env['values']}
        check('manual directory mode', directory.stat().st_mode & 0o777, 0o700)
        check('environment mode', Path(ready['environment']).stat().st_mode & 0o777, 0o600)

        def command(name, result='done'):
            process.stdin.write(name + '\n')
            process.stdin.flush()
            ack = receive(lambda d: d.get('command') == name)
            check('control ' + name, ack['result'], result)

        status, catalog, headers = curl({'auth': {'type': 'noauth'}, 'header': [], 'method': 'GET', 'url': variables['base_url'] + '/api/v1/catalog/'}, variables)
        check('catalog public read after documented manual seed', status, 200)
        check('catalog fixture has visible rows', bool(catalog['results']), True)
        for row in catalog['results']:
            check('catalog daily money is string ' + row['slug'], type(row['price']['daily_minor']) is str, True)
            check('catalog deposit money is string ' + row['slug'], type(row['price']['deposit_minor']) is str, True)
        command('pickup', 'refused')
        command('deadline', 'refused')
        command('redis-start', 'refused')
        command('unknown', 'refused')
        collection = json.loads((ROOT / 'postman/Rentiva.postman_collection.json').read_text())
        folders = [f for f in collection['item'] if f['name'].startswith('Slice 14')]
        captures = [
            {1:{'journey_csrf':('csrfToken',)},6:{'journey_csrf':('csrfToken',)},
             7:{'journey_token':('access',)},8:{'journey_account_line':('lines',0,'id')},
             10:{'journey_csrf':('csrfToken',)},12:{'journey_token':('access',)},
             13:{'journey_merge_id':('merges',0,'id'),'journey_guest_line':('merges',0,'guest','lines',0,'id'),
                 'journey_merge_revision':('revision',),'journey_revision':('revision',)},
             16:{'journey_revision':('revision',)},18:{'journey_quote_id':('quote_id',),'journey_quote_revision':('revision',)},
             21:{'journey_proof_id':('id',)},24:{'journey_topup_id':('id',)},29:{'journey_review_id':('review','id')},
             35:{'journey_booking_id':('booking_id',)}},
            {2:{'journey_change_preview':('preview_id',)},8:{'journey_slot_a':('slots',0,'slot_id'),'journey_slot_b':('slots',1,'slot_id')},
             9:{'journey_condition_id':('id',)},13:{'journey_prepared_at':('prepared_at',)},15:{'journey_pickup_code':('code',)},
             21:{'journey_extend_preview':('preview_id',)}},
            {1:{'journey_case_id':('case_id',),'journey_claim_s1':('id',),'journey_claim_line_s1':('lines',0,'id')},
             2:{'journey_dispute_s1':('id',)},3:{'journey_claim_s2':('id',),'journey_claim_line_s2':('lines',0,'id')},
             5:{'journey_dispute_s2':('id',)},13:{'journey_source_id':('results',0,'source_id')},15:{'journey_refund_preview':('preview_id',)},
             16:{'journey_refund_id':('id',),'journey_refund_part':('parts',0,'id')},19:{'journey_send_reference':('attempt','send_reference'),'journey_destination_id':('destination_id',)}},
            {1:{'journey_conversation':('id',)},3:{'journey_question_id':('id',)},6:{'journey_support_after':('after',)},7:{'journey_reply_id':('id',)}},
        ]
        count = 0
        with TemporaryDirectory(prefix='rentiva14-manual-client-') as browser:
            jar = Path(browser) / 'first.cookies'
            for phase, folder in enumerate(folders):
                if phase == 1:
                    command('redis-start'); command('scan'); command('scan'); command('price')
                    status, _, _ = curl({'auth':{'type':'noauth'},'header':[],'method':'GET','url':variables['base_url']+'/api/health/'}, variables)
                    check('healthy after recovery',status,200)
                for n,item in enumerate(folder['item'],1):
                    if phase == 0:
                        if n == 10: jar = Path(browser) / 'second.cookies'
                        if n in (18,24,35,43): command('open')
                        if n in (23,33,36): command('close')
                        if n == 30:
                            command('redis-stop')
                            for path,expected in (('ready',200),('health',503)):
                                status,_,_=curl({'auth':{'type':'noauth'},'header':[],'method':'GET','url':variables['base_url']+'/api/'+path+'/'},variables)
                                check(path+' during outage',status,expected)
                    if phase == 1 and n in (3,5,11): command({3:'block',5:'unblock',11:'pickup'}[n])
                    if phase == 2 and n in (8,15): command({8:'deadline',15:'close'}[n])
                    if jar.exists():
                        cookies = http.cookiejar.MozillaCookieJar(str(jar))
                        cookies.load(ignore_discard=True,ignore_expires=True)
                        for cookie in cookies:
                            if cookie.name == 'csrftoken': variables['journey_csrf'] = cookie.value
                    status,data,headers=curl(item['request'],variables,receipt=directory/'synthetic.png',cookie_jar=jar)
                    if (phase,n) in ((0,22),(1,10)):
                        for attempt in range(100):
                            if data.get('state') == 'ready': break
                            time.sleep(.1)
                            status,data,headers=curl(item['request'],variables,cookie_jar=jar)
                    label=f'{phase}/{n} {item["name"]}'
                    check(label+' status',status,item['response'][0]['code'])
                    check(label+' no-store',b'no-store' in headers.lower(),True)
                    for key,path in captures[phase].get(n,{}).items():
                        value=data
                        for field in path:value=value[field]
                        variables[key]=value
                    if phase == 0 and n == 3:
                        command('activate')
                        variables.update(json.loads((directory/'activation.json').read_text()))
                    if phase == 1 and n == 16:
                        allocations={r['slot_id']:r['id'] for r in data['allocations']}
                        variables['journey_allocation_a']=allocations[variables['journey_slot_a']]
                        variables['journey_allocation_b']=allocations[variables['journey_slot_b']]
                    body=item['response'][0]['body']
                    if body is not None:
                        check(label+' documented fields',matches_example(data,json.loads(resolve(body,variables))),True)
                    count+=1
        command('tokens')
        fresh=json.loads((directory/'tokens.json').read_text())
        check('renewed owner token present',bool(fresh.get('journey_token')),True)
        process.stdin.write('finish\n'); process.stdin.flush()
        process.wait(timeout=45)
        check('manual process exit',process.returncode,0)
        check('temporary credentials/provider/files removed',directory.exists(),False)
        session=json.loads((OUT/'session.json').read_text())
        check('disposable database removed',session['disposable_database_removed'],True)
        source_after = source_manifest()
        check('manual source unchanged', source_before, source_after)
        result={'status':'passed','actor':'independent reviewer /root/slice14_fresh_review','requests':count,'checks':len(checks),'checks_passed':checks,
                'scope':'Interactive setup/control commands and all112 saved Postman requests via curl; independently executed via curl, not GUI Postman or performance acceptance.',
                'temporary_directory_removed':True,'disposable_database_removed':True,
                'source_before':source_before, 'source_after':source_after}
        (OUT/'result.json').write_text(json.dumps(result,indent=2)+'\n')
        print(json.dumps({k:v for k,v in result.items()
                          if k not in {'checks_passed', 'source_before', 'source_after'}}))
    finally:
        if process.poll() is None:
            process.stdin.close()
            try:process.wait(timeout=45)
            except subprocess.TimeoutExpired:process.terminate();process.wait(timeout=45)
