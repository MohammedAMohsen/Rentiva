from pathlib import Path
source = Path(__file__).with_name('review3_runtime.py').read_text()
source = source.rsplit('v.run(', 1)[0]
namespace = {'__name__': 'review3_timing'}
exec(compile(source, '/tmp/rentiva_review3_runtime.py', 'exec'), namespace)
v = namespace['v']
CurlClient = namespace['CurlClient']
original_request = CurlClient.request
import time
samples = {}

def timed_request(self, method, path, data=None, **kwargs):
    start = time.perf_counter()
    response = original_request(self, method, path, data, **kwargs)
    elapsed = (time.perf_counter() - start) * 1000
    if method == 'POST' and path == '/api/v1/files/' and response[0] == 202:
        samples['upload_http_ms'] = round(elapsed, 2)
        samples['upload_started'] = start
    if method == 'GET' and path.startswith('/api/v1/files/') and not path.endswith('/download/'):
        if isinstance(response[1], dict) and response[1].get('state') == 'ready' and 'upload_started' in samples:
            samples.setdefault('upload_to_ready_ms', round((time.perf_counter()-samples['upload_started'])*1000, 2))
    if method == 'GET' and path.endswith('/download/') and response[0] == 200:
        samples['download_http_ms'] = round(elapsed, 2)
        samples['download_bytes'] = len(response[1])
    return response
CurlClient.request = timed_request
v.verify_account_flow = namespace['original_account']
v.verify_staff_flow = namespace['original_staff']
v.verify_avatar_flow = namespace['original_avatar']

def record(port, content, report, **kwargs):
    from io import BytesIO
    from PIL import Image
    from django.core.files.base import ContentFile
    from apps.accounts.validators.image import shrink
    raw = BytesIO()
    Image.new('RGB', (700,350), color='teal').save(raw, 'PNG')
    start = time.perf_counter()
    shrink(ContentFile(raw.getvalue(), name='review.png'),512)
    samples['decode_only_in_reviewer_process_ms'] = round((time.perf_counter()-start)*1000,2)
    samples.pop('upload_started')
    report['single_sample_timings'] = samples
    report['single_sample_note'] = 'One 700x350 PNG; upload-to-ready includes queueing and polling. Decode-only is measured in reviewer, not in worker.'
    report['benchmarks_skipped'] = True
v.benchmark_routes = record
v.run(namespace['ROOT']/'docs/backend/reviews/slice-01-review-3-evidence/runtime-file-timings.json', functional_only=True)
