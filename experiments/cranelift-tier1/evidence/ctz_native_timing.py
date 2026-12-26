"""Replay exact qualified CTZ function bodies; no compiler rebuild or whole-program benchmark."""
import csv, hashlib, json, os, pathlib, statistics, subprocess, tempfile, zipfile
P=pathlib.Path(__file__).resolve().parent
archive=P/'ctz-review-qualified.zip'
sha=lambda b: hashlib.sha256(b).hexdigest()
assert sha(archive.read_bytes())=='dd07038508e8b674ccc57b07b5b884d5c1464e03e244a9afdcaa3c9090af7971'
assert 'bmi1' in pathlib.Path('/proc/cpuinfo').read_text().split()
fields='layout mode feature pair patched calls cpu_ns wall_ns involuntary_switches voluntary_switches checksum'.split()
rows=[]; bodies={}
with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(archive) as z:
    d=pathlib.Path(tmp); assert z.testzip() is None; z.extractall(d)
    bins=[]
    for feature in ('generic','bmi1'):
        for stage in ('baseline','patched'):
            stem=f'{stage}-{feature}'; body=d/(stem+'.text'); obj=d/(stem+'.o')
            subprocess.run(['objcopy','--dump-section',f'.text={body}',str(obj)],check=True)
            assert body.read_bytes()==(d/(stem+'.bin')).read_bytes()
            rel=subprocess.check_output(['readelf','-r',str(obj)],text=True); assert 'There are no relocations' in rel
            bodies[stem]={'sha256':sha(body.read_bytes()),'bytes':body.stat().st_size}; bins.append(str(body))
    exe=d/'bench'; subprocess.run(['cc','-O3','-Wall','-Wextra','-o',str(exe),str(P/'ctz_native_timing.c')],check=True)
    cpu=min(os.sched_getaffinity(0));
    for layout in (0,1):
        output=subprocess.check_output([str(exe),str(cpu),str(layout),*bins],text=True)
        rows.extend(dict(zip(fields,map(int,r))) for r in csv.reader(output.splitlines()))
    upstream=(d/'upstream-pin.txt').read_text().strip()
with (P/'ctz_native_timing.csv').open('w') as f:
    w=csv.DictWriter(f,fields);w.writeheader();w.writerows(rows)
summary=[]
for layout in (0,1):
    for mode in (0,1):
        for feature in (0,1):
            subset=[r for r in rows if (r['layout'],r['mode'],r['feature'])==(layout,mode,feature)]
            pairs=[sorted([r for r in subset if r['pair']==p],key=lambda r:r['patched']) for p in range(32)]
            assert all(len(p)==2 and p[0]['checksum']==p[1]['checksum'] for p in pairs)
            for metric in ('cpu_ns','wall_ns'):
                ratios=[b[metric]/a[metric] for a,b in pairs]; sorted_ratios=sorted(ratios)
                summary.append(dict(layout=layout,mode=['independent_calls','dependent_chain'][mode],feature=['generic','BMI1'][feature],metric=metric,pairs=len(pairs),baseline_median_ns_per_call=statistics.median(a[metric]/a['calls'] for a,b in pairs),patched_median_ns_per_call=statistics.median(b[metric]/b['calls'] for a,b in pairs),paired_ratio_median=statistics.median(ratios),paired_ratio_q1=statistics.quantiles(ratios,n=4)[0],paired_ratio_q3=statistics.quantiles(ratios,n=4)[2],patched_faster_pairs=sum(r<1 for r in ratios),paired_ratio_min=min(ratios),paired_ratio_max=max(ratios),pairs_with_context_switch=sum(any(x['involuntary_switches'] or x['voluntary_switches'] for x in p) for p in pairs)))
receipt=dict(upstream_pin=upstream,archive_sha256=sha(archive.read_bytes()),bodies=bodies,cpu=cpu,cpu_model=next(l.split(':',1)[1].strip() for l in pathlib.Path('/proc/cpuinfo').read_text().splitlines() if l.startswith('model name')),compiler=subprocess.check_output(['cc','--version'],text=True).splitlines()[0],source_sha256=sha((P/'ctz_native_timing.c').read_bytes()),csv_sha256=sha((P/'ctz_native_timing.csv').read_bytes()),timed_calls=sum(r['calls'] for r in rows),summary=summary,scope='Single virtualized x86-64 host with BMI1, exact archived relocation-free text in page-aligned RX mappings; same indirect call site per mode, LCG/call/frame overhead included. Alternate AB/BA, reverse mapping order. No outlier exclusions. CPU and wall time are not isolated instruction throughput; no whole-app claim, no compiler rebuild.')
(P/'ctz_native_timing.json').write_text(json.dumps(receipt,indent=2)+'\n');print(json.dumps(receipt,indent=2))
