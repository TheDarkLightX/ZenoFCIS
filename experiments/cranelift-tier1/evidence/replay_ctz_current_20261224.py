import ctypes as C, hashlib, json, mmap, os, platform, random, re, subprocess, sys, tempfile, zipfile
from pathlib import Path
archive=Path(sys.argv[1]); digest=hashlib.sha256(archive.read_bytes()).hexdigest()
assert digest=='b18b713684552fe5da7651fc48ca1fd0738eeca7efa47a32d276ad17c62818b0'
assert platform.machine()=='x86_64' and 'bmi1' in Path('/proc/cpuinfo').read_text().split('flags',1)[1].splitlines()[0].split()
mask=(1<<64)-1
ctz=lambda x: ((x&-x).bit_length()-1) if x else 16
rng=random.Random(20261224)
rows=[]
with zipfile.ZipFile(archive) as z, tempfile.TemporaryDirectory() as d:
 assert z.testzip() is None
 assert z.read('upstream-pin.txt').decode().strip()=='2984ebe33cde25d67ea118063785fd101690c13b'
 names=sorted(n for n in z.namelist() if re.fullmatch(r'contexts/(direct|live_input|pair|pressure|shared_count)-(speed|speed_and_size)-(generic|bmi1)-(baseline|patched)\.bin',n))
 assert len(names)==40
 # Reuse precisely the same fresh input tuples for each variant of each case.
 cases={}
 for kind,arity in [('direct',1),('live_input',1),('shared_count',1),('pair',2),('pressure',9)]:
  data=[]
  for low in range(65536):
   x=low|(rng.getrandbits(48)<<16)
   xs=[x]+[rng.getrandbits(64) for _ in range(arity-1)]
   if kind=='direct': expected=ctz(low)
   elif kind=='live_input': expected=ctz(low)^low
   elif kind=='shared_count': expected=ctz(low)+(ctz(low)^low)
   elif kind=='pair': expected=ctz(low)+ctz(xs[1]&65535)
   else:
    expected=ctz(low)
    for i,y in enumerate(xs[1:]): expected=((expected+y)&mask) if i%2==0 else expected^y
   data.append((xs,expected))
  cases[kind]=data
 for n in names:
  kind=Path(n).name.split('-')[0]; b=z.read(n); stem=n[:-4]
  obj=Path(d)/'code.o'; raw=Path(d)/'code.bin'; obj.write_bytes(z.read(stem+'.o'))
  subprocess.run(['objcopy','-O','binary','--only-section=.text',str(obj),str(raw)],check=True)
  assert raw.read_bytes()==b
  rel=subprocess.check_output(['objdump','-r','-j','.text',str(obj)],text=True)
  assert 'RELOCATION RECORDS' not in rel
  dis=subprocess.check_output(['objdump','-d','-Mintel',str(obj)],text=True)
  for line in dis.splitlines():
   if re.match(r'^\s*[0-9a-f]+:',line):
    op=line.split('\t')[-1].strip().split()[0]
    assert op in {'push','pop','mov','movzx','or','bsf','cmove','tzcnt','xor','add','sub','ret','lea','and','nop','cmovz'}, (n,op)
  page=mmap.mmap(-1,len(b),prot=mmap.PROT_READ|mmap.PROT_WRITE|mmap.PROT_EXEC);page.write(b)
  ptr=C.addressof(C.c_char.from_buffer(page)); fun=C.CFUNCTYPE(C.c_uint64,*([C.c_uint64]*len(cases[kind][0][0])))(ptr)
  for xs,expected in cases[kind]:
   actual=fun(*xs)
   assert actual==expected,(n,xs,expected,actual)
  del fun;page.close()
  rows.append({'file':n,'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest(),'checks':len(cases[kind]),'mismatches':0})
 print(json.dumps({'archive_sha256':digest,'upstream':z.read('upstream-pin.txt').decode().strip(),'zenofcis':z.read('zenofcis-pin.txt').decode().strip(),'host':platform.platform(),'cpu':next(l.split(':',1)[1].strip() for l in Path('/proc/cpuinfo').read_text().splitlines() if l.startswith('model name')),'seed':20261224,'checks':sum(r['checks'] for r in rows),'rows':rows,'scope':'All low16 first operands with deterministic random upper48 and additional physical operands; tests of raw text, SysV x64 only; not exhaustive over upper bits or multiple inputs, no flag, memory, or full refinement proof.'},indent=2))
