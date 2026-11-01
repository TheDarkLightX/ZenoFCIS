"""Loopback-only, bounded local prototype service; no remote execution."""
import argparse
import copy
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import queue
import re
import secrets
import threading
import uuid

from core import engine, refinement_search
from core.strict import MAX_BODY, Refusal, exact_keys, loads, canonical
import zal_adapter

ROOT = Path(__file__).resolve().parent

def workload_report():
    path = ROOT / 'evaluation' / 'workload_summary.json'
    if not path.is_file():
        raise Refusal('Independent workload report is not available for this revision.')
    if path.stat().st_size > MAX_BODY:
        raise Refusal('Workload report exceeds transport limit.')
    report = loads(path.read_bytes())
    if type(report) is not dict or report.get('schema') != 'zenofcis-workbench/workload-report/1':
        raise Refusal('Unsupported workload report schema.')
    if canonical(report.get('source_identity')) != canonical(engine.source_identity()):
        raise Refusal('Workload report is stale for the current source identity.')
    evaluation = ROOT / 'evaluation'
    digest = lambda name: hashlib.sha256((evaluation / name).read_bytes()).hexdigest()
    sources = report.get('evaluation_source_sha256')
    if (type(sources) is not dict or not sources
            or any(type(name) is not str or not name.startswith('evaluation/') or '/' in name[len('evaluation/'):]
                   or digest(name[len('evaluation/'):]) != value for name, value in sources.items())):
        raise Refusal('Workload report is stale: the evaluation scripts or plan changed.')
    if report.get('results_sha256') != digest('RESULTS.json') or report.get('plan_sha256') != digest('PLAN.json'):
        raise Refusal('Workload report is stale: RESULTS.json or PLAN.json changed.')
    if type(report.get('goals')) is not dict or set(report['goals']) != set(engine.PLUGIN_MODULES):
        raise Refusal('Workload report goal coverage is invalid.')
    return report

def recipe_inventory():
    import known_recipe_examples
    return known_recipe_examples.inventory()

def catalogue_error():
    import catalogue
    return catalogue.CatalogueError

def catalogue_view():
    """The unified index: entries, counts and syllabus coverage. Read-only; no entry gains authority here."""
    import catalogue
    from catalogue import defects, quality
    rows, sources = catalogue.entries()
    try:
        log = defects.report()
    except (defects.DefectLogError, OSError, ValueError) as error:
        log = {'status': 'refused', 'reason': f'{type(error).__name__}: {error}'[:300], 'records': []}
    return dict(schema='zeno-fcis/catalogue-view/1', authority='none', summary=catalogue.summary(rows, sources),
                coverage=catalogue.coverage(rows), entries=rows, evidence_states=catalogue.EVIDENCE_STATES,
                evidence_bases=catalogue.BASES, evidence_checks=catalogue.CHECKS,
                quality_levels=[{'level': level, 'name': name, 'meaning': quality.MEANINGS[level]}
                                for level, name in enumerate(quality.LEVELS)],
                quality_criteria=quality.CRITERIA, defects=log)

def catalogue_query(body):
    exact_keys(body, {'classes', 'kind'})
    import catalogue
    try:
        return catalogue.query(body['classes'], body['kind'])
    except catalogue.CatalogueError as exc:
        raise Refusal(str(exc)) from exc

def zal_reading(body, action):
    """Readings of a goal's routing ontology, or the exact source that answers or Precise English state.

    Display and authoring only: a composed source is parsed and classified again by the bound frontend when a
    search runs, so nothing here decides a route."""
    import zal_readings
    fields = {'reading': ('zal_source', 16384), 'compose': ('answers', None), 'precise': ('text', 32768)}[action]
    exact_keys(body, {'example_id', fields[0]})
    if type(body['example_id']) is not str or len(body['example_id']) > 64:
        raise Refusal('example_id must name a registered goal')
    value = body[fields[0]]
    if fields[1] is not None and (type(value) is not str or len(value.encode('utf-8')) > fields[1]):
        raise Refusal(f'{fields[0]} must be text of at most {fields[1]} bytes')
    if action == 'compose' and type(value) is not dict:
        raise Refusal('answers must be an object of question ids')
    call = {'reading': zal_readings.readings, 'compose': zal_readings.compose,
            'precise': zal_readings.from_precise}[action]
    try:
        return call(body['example_id'], value)
    except zal_readings.ReadingError as exc:
        raise Refusal(str(exc)[:400]) from exc

def run_recipe_example(body):
    exact_keys(body, {'id'})
    if type(body['id']) is not str or not 0 < len(body['id']) <= 128:
        raise Refusal('recipe id must be a bounded string')
    import known_recipe_examples
    identity = engine.source_identity()
    result = known_recipe_examples.run_example(body['id'])
    if engine.source_identity() != identity:
        raise Refusal('source identity changed during recipe example')
    if len(canonical(result)) > 32768:
        raise Refusal('recipe example response exceeds fixed limit')
    return result

class UnknownJob(KeyError):
    """No job with this id: never created here, or evicted."""


class JobStore:
    def __init__(self):
        self.lock = threading.Lock()
        self.jobs = {}
        self.pending = queue.Queue(maxsize=16)
        self.worker = threading.Thread(target=self._work, daemon=True)
        self.worker.start()

    def submit(self, request, kind="finite"):
        if kind not in ("finite", "search-comparison"):
            raise Refusal("Unsupported job kind")
        request = (engine.validate_request(request) if kind == "finite" else refinement_search.validate_request(request))
        with self.lock:
            if len(self.jobs) >= 16:
                removable = next((k for k,v in self.jobs.items() if v['status'] in ('completed','failed','cancelled') and not v['_active']), None)
                if removable is None:
                    raise Refusal('Job capacity reached; wait or cancel a job.')
                del self.jobs[removable]
            jid = uuid.uuid4().hex
            self.jobs[jid] = dict(job_id=jid, status='queued', progress=dict(checked=0,total=0), result=None,error=None,_request=request,_kind=kind,_cancel=threading.Event(),_active=True)
            self.pending.put_nowait(jid)
        return dict(job_id=jid,status='queued')

    def snapshot(self, jid):
        with self.lock:
            if jid not in self.jobs: raise UnknownJob(jid)
            return copy.deepcopy({k:v for k,v in self.jobs[jid].items() if not k.startswith('_')})

    def cancel(self, jid):
        with self.lock:
            if jid not in self.jobs: raise UnknownJob(jid)
            job=self.jobs[jid]
            if job['status'] in ('queued','running'):
                job['_cancel'].set()
                job['status']='cancelled'
                job['result']=None
        return self.snapshot(jid)

    def export(self, jid):
        with self.lock:
            if jid not in self.jobs: raise UnknownJob(jid)
            j=self.jobs[jid]
            if j['status'] != 'completed': raise Refusal('Only a completed job can export evidence.')
            request,result=copy.deepcopy((j['_request'],j['result']))
            kind=j['_kind']
        return (engine.receipt(request,result) if kind == "finite" else refinement_search.receipt(request,result))

    def _work(self):
        while True:
            jid=self.pending.get()
            try:
                with self.lock:
                    job=self.jobs[jid]
                    cancel=job['_cancel']
                    request=job['_request']
                    kind=job['_kind']
                    if cancel.is_set():
                        job['_active']=False
                        continue
                    job['status']='running'
                def progress(checked,total):
                    with self.lock:
                        if not cancel.is_set(): self.jobs[jid]['progress']=dict(checked=checked,total=total)
                runner=engine.run_request if kind == "finite" else refinement_search.compare
                result=runner(request,cancel.is_set,progress)
                with self.lock:
                    if not cancel.is_set():
                        job['result']=result
                        job['status']='completed'
            except engine.Cancelled:
                with self.lock: job['status']='cancelled'
            except Exception as exc:
                with self.lock:
                    if not cancel.is_set():
                        job['status']='failed'
                        job['error']=str(exc)[:500]
            finally:
                with self.lock:
                    if jid in self.jobs: self.jobs[jid]['_active']=False
                self.pending.task_done()

class WorkbenchServer(HTTPServer):
    # Deliberately one HTTP handler at a time: fixed resource use, 3-second socket timeout.
    # Search runs on one bounded worker; polling/cancellation remains available.
    allow_reuse_address=True
    def __init__(self, address=('127.0.0.1',8765)):
        if address[0] != '127.0.0.1': raise ValueError('Only 127.0.0.1 binding is supported.')
        self.token=secrets.token_urlsafe(32)
        self.jobs=JobStore()
        super().__init__(address,Handler)

class Handler(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.0'
    server_version='ZenoFCISLocal/0.1'
    def setup(self):
        super().setup()
        self.connection.settimeout(3)
    def log_message(self, fmt,*args):
        pass
    def _send(self,status,value,content_type='application/json; charset=utf-8'):
        data=value if isinstance(value,bytes) else json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
        self.send_response(status)
        self.send_header('Content-Type',content_type)
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        self.send_header('Connection','close')
        self.end_headers()
        self.wfile.write(data)
        self.close_connection=True
    def _error(self,status,code,message):
        self._send(status,dict(error=dict(code=code,message=message)))
    def _boundary(self,post=False):
        port=self.server.server_address[1]
        allowed={f'127.0.0.1:{port}',f'localhost:{port}'}
        hosts=self.headers.get_all('Host',[])
        if len(hosts)!=1 or hosts[0] not in allowed: raise Refusal('Invalid Host header.')
        origins=self.headers.get_all('Origin',[])
        if len(origins)>1 or (origins and origins[0] != 'http://'+hosts[0]): raise Refusal('Invalid Origin header.')
        if self.headers.get_all('Transfer-Encoding',[]): raise Refusal('Transfer-Encoding is unsupported.')
        lengths=self.headers.get_all('Content-Length',[])
        if len(lengths)>1: raise Refusal('Duplicate Content-Length is unsupported.')
        if not post and lengths and lengths[0]!='0': raise Refusal('GET request bodies are unsupported.')
        if post:
            tokens=self.headers.get_all('X-Workbench-Token',[])
            if len(tokens)!=1 or not tokens[0].isascii() or not hmac.compare_digest(tokens[0],self.server.token): raise Refusal('Missing or invalid local session token.')
    def _body(self):
        lengths=self.headers.get_all('Content-Length',[])
        if len(lengths)!=1 or not re.fullmatch(r'[0-9]{1,7}',lengths[0]): raise Refusal('One valid Content-Length is required.')
        n=int(lengths[0])
        if not 0<n<=MAX_BODY: raise Refusal('Body exceeds request limit or is empty.')
        types=self.headers.get_all('Content-Type',[])
        if len(types)!=1 or types[0].lower() not in ('application/json','application/json; charset=utf-8'): raise Refusal('JSON Content-Type is required.')
        data=self.rfile.read(n)
        if len(data)!=n: raise Refusal('Incomplete request body.')
        return loads(data)
    def do_GET(self):
        try:
            self._boundary()
            if self.path=='/api/workload-report': return self._send(200,workload_report())
            if self.path=='/api/catalogue': return self._send(200,catalogue_view())
            if self.path=='/api/bootstrap':
                return self._send(200,dict(schema='zenofcis-workbench/bootstrap/1',prototype=True,authority='none',csrf_token=self.server.token,catalogue=engine.catalogue(),examples=zal_adapter.examples(),candidates=engine.candidates(),domains=engine.domains(),executable_library=engine.executable_library(),recipe_examples=recipe_inventory(),search_comparison=dict(max_depth=5,maximum_depths=refinement_search.maximum_depths(),default_depths=refinement_search.default_depths(),modes=list(refinement_search.MODES)),limits=dict(max_candidates=32,default_max_candidates=32,max_body_bytes=MAX_BODY,max_zal_bytes=16384,max_jobs=16),scope=engine.SCOPE))
            match=re.fullmatch(r'/api/jobs/([a-f0-9]{32})(/export)?',self.path)
            if match:
                return self._send(200,self.server.jobs.export(match[1]) if match[2] else self.server.jobs.snapshot(match[1]))
            static={'/':('index.html','text/html; charset=utf-8'),'/app.js':('app.js','text/javascript; charset=utf-8'),'/state.js':('state.js','text/javascript; charset=utf-8'),'/styles.css':('styles.css','text/css; charset=utf-8')}
            if self.path in static:
                name,mime=static[self.path]
                return self._send(200,(ROOT/'web'/name).read_bytes(),mime)
            return self._error(404,'not_found','No such route.')
        except UnknownJob: self._error(404,'not_found','Unknown or evicted job.')
        except (Refusal,zal_adapter.AdapterError) as exc: self._error(400,'refused',str(exc))
        except catalogue_error() as exc: self._error(500,'catalogue_unavailable',str(exc)[:400])
        except (OSError,ValueError): self._error(500,'unavailable','Local resource unavailable.')
        except Exception as exc: self._error(500,'internal','Internal error: '+type(exc).__name__)
    def do_POST(self):
        try:
            self._boundary(post=True)
            body=self._body()
            if self.path=='/api/recipe-example': return self._send(200,run_recipe_example(body))
            if self.path=='/api/catalogue-query': return self._send(200,catalogue_query(body))
            if self.path=='/api/zal-reading': return self._send(200,zal_reading(body,'reading'))
            if self.path=='/api/zal-compose': return self._send(200,zal_reading(body,'compose'))
            if self.path=='/api/zal-precise': return self._send(200,zal_reading(body,'precise'))
            if self.path=='/api/jobs': return self._send(202,self.server.jobs.submit(body))
            if self.path=='/api/search-comparisons': return self._send(202,self.server.jobs.submit(body,kind='search-comparison'))
            match=re.fullmatch(r'/api/jobs/([a-f0-9]{32})/cancel',self.path)
            if match:
                exact_keys(body,set())
                return self._send(200,self.server.jobs.cancel(match[1]))
            if self.path=='/api/search-replay':
                exact_keys(body,{'receipt'})
                return self._send(200,refinement_search.replay(body['receipt']))
            if self.path=='/api/replay':
                exact_keys(body,{'receipt'})
                return self._send(200,engine.replay(body['receipt']))
            return self._error(404,'not_found','No such route.')
        except UnknownJob: self._error(404,'not_found','Unknown or evicted job.')
        except (Refusal,zal_adapter.AdapterError) as exc: self._error(400,'refused',str(exc))
        except catalogue_error() as exc: self._error(500,'catalogue_unavailable',str(exc)[:400])
        except (OSError,ValueError): self._error(400,'refused','Invalid or incomplete request.')
        except Exception as exc: self._error(500,'internal','Internal error: '+type(exc).__name__)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=8765)
    args=parser.parse_args()
    if not 0<=args.port<=65535: parser.error('Invalid port')
    server=WorkbenchServer(('127.0.0.1',args.port))
    print(f'ZenoFCIS local prototype: http://127.0.0.1:{server.server_address[1]}',flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()

if __name__=='__main__': main()
