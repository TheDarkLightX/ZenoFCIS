"""Actual loopback HTTP/schema smoke; not browser interaction or pixel QA.

Run from prototype root: python web/http_smoke.py
Uses an ephemeral loopback port and closes its server on completion.
"""
from __future__ import annotations
import json
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from server import WorkbenchServer


def main():
    server=WorkbenchServer(('127.0.0.1',0))
    thread=threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    base='http://127.0.0.1:'+str(server.server_address[1])
    token=''
    def request(path,body=None,expected=200):
        headers={'X-Workbench-Token':token,'Content-Type':'application/json'}
        req=Request(base+path,data=None if body is None else json.dumps(body).encode(),headers=headers)
        try:
            response=urlopen(req,timeout=180)
        except HTTPError as error:
            response=error
        with response:
            data=response.read()
            assert response.status==expected,(path,response.status,data[:500])
            return json.loads(data) if 'json' in response.headers.get('Content-Type','') else data
    report={'kind':'actual-loopback-http-and-node-schema-smoke','browser_qa':'NOT RUN','ui_source_sha256':{name:hashlib.sha256((ROOT/'web'/name).read_bytes()).hexdigest() for name in ('index.html','styles.css','app.js','state.js','state.test.js','http_smoke.py')},'goals':[]}
    try:
        bootstrap=request('/api/bootstrap');token=bootstrap['csrf_token']
        assert len(bootstrap['examples'])==4
        assert len(bootstrap['executable_library'])==28
        assert len(bootstrap['recipe_examples'])==24
        for path in ('/','/app.js','/state.js','/styles.css'):
            assert request(path)
        for example in bootstrap['examples']:
            goal=example['id']
            body={'example_id':goal,'zal_source':example['zal_source'],'max_depth':bootstrap['search_comparison']['default_depths'][goal]}
            submitted=request('/api/search-comparisons',body,202)
            job_id=submitted['job_id']
            while True:
                job=request('/api/jobs/'+job_id)
                if job['status'] in ('completed','failed','cancelled'):break
                time.sleep(.05)
            assert job['status']=='completed',job
            result=job['result']
            if 'source_identity' not in report:report['source_identity']=result['context']['source_identity']
            assert report['source_identity']==result['context']['source_identity'],'source identity changed across goal comparisons'
            with tempfile.NamedTemporaryFile(mode='w',suffix='.json') as handle:
                json.dump(result,handle);handle.flush()
                script="import {readFileSync} from 'node:fs'; import {checkedComparison} from './web/state.js'; checkedComparison(JSON.parse(readFileSync(process.argv[1],'utf8')));"
                subprocess.run(['node','--input-type=module','-e',script,handle.name],cwd=ROOT,check=True)
            receipt=request('/api/jobs/'+job_id+'/export')
            replay=request('/api/search-replay',{'receipt':receipt})
            assert replay['outcome']=='replayed',replay
            tampered=json.loads(json.dumps(receipt));tampered['result']['valid_set_preserved']=False
            refused=request('/api/search-replay',{'receipt':tampered},400)
            assert refused['error']['code']=='refused'
            request('/api/search-comparisons',dict(body,max_depth=bootstrap['search_comparison']['maximum_depths'][goal]+1),400)
            report['goals'].append({'goal':goal,'qualified_sets':[len(m['qualified_candidate_ids']) for m in result['modes']],'valid_set_preserved':result['valid_set_preserved'],'receipt_bytes':len(json.dumps(receipt).encode()),'replay':'replayed','tampered_receipt':'refused','excessive_depth':'refused'})
        print(json.dumps(report,indent=2))
    finally:
        server.shutdown();server.server_close();thread.join(timeout=5)


if __name__=='__main__':main()
