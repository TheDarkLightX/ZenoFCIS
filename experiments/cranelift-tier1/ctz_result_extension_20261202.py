import ctypes as C, hashlib, json, os, pathlib as P, re, subprocess as S, sys
out=P.Path(sys.argv[1]).resolve(); up=P.Path("upstream").resolve()
def run(*a,cwd=None):return S.check_output(list(map(str,a)),cwd=cwd,text=True,stderr=S.STDOUT)
def logged(p,*a):
    with p.open("w") as f:r=S.run(list(map(str,a)),stdout=f,stderr=S.STDOUT)
    if r.returncode:print(p.read_text()[-12000:],file=sys.stderr);r.check_returncode()
def stack_ref(instruction):
    return re.search(r"\[(?:rsp|rbp)(?:[+-]|\])",instruction.replace(" ","")) is not None
assert all(stack_ref(s) for s in ("mov QWORD PTR [rsp+0x20],rax","mov rax,QWORD PTR [rbp-0x8]","mov rax,[rsp]","mov rax,[rsp + 8]"))
assert not any(stack_ref(s) for s in ("mov rax,rsp","mov rax,[r12+8]","push rbp","mov rax,[rsp2]"))
assert run("git","rev-parse","HEAD",cwd=up).strip()=="e7238f7011619a4832794f36db8ff685ffc7eff8"
src="cranelift/codegen/src/isa/x64/inst.isle"
assert run("git","hash-object",src,cwd=up).strip()=="8a9eeb4820fac7dee2ede4ffb852085beeb05d15"
assert run("git","hash-object","cranelift/codegen/src/isa/x64/lower.isle",cwd=up).strip()=="e9c6c6f27681b7d6489c66d1048dcf4c963f0f3f"
assert not run("git","diff","--name-only",cwd=up).strip()
rule=""";; Experimental: narrow CTZ is computed by the existing 32-bit lowering.
;; Reuse the existing SSA value, rather than recomputing CTZ.
(rule tier1_ctz_result_extension 4
      (extend_to_gpr src @ (ctz (ty_8_or_16 _) _) (ty_32_or_64 _) (ExtendKind.Zero))
      src)

"""
fixtures={}
for n in (8,16):
    for w in (32,64):
        for kind in ("direct","multiuse","control"):
            name=f"ctz_{n}_{w}_{kind}"
            first="ctz v0" if kind!="control" else "iadd v0, v0"
            lines=[f"function %{name}(i{n}) -> i{w} {{",f"block0(v0: i{n}):",f"    v1 = {first}",f"    v2 = uextend.i{w} v1"]
            if kind=="multiuse":lines+=["    v3 = bxor v1, v0",f"    v4 = uextend.i{w} v3","    v5 = iadd v2, v4","    return v5"]
            else:lines+=["    return v2"]
            p=out/(name+".clif");p.write_text("\n".join(lines+["}",""]));fixtures[n,w,kind]=(name,p)
# New qualification fixtures: cross-block producer, arbitrary phi control,
# and 20 narrow CTZ values stored before an opaque call, then consumed after it.
# The callback mutates input memory and clobbers all SysV caller-saved GPRs.
callback_src=out/"pressure_callback.S"
callback_src.write_text(""".text
.globl pressure_callback
.type pressure_callback,@function
pressure_callback:
    movq $-1, 0(%rdi)
    movq $-1, 8(%rdi)
    movq $-1, 16(%rdi)
    movq $-1, 24(%rdi)
    movq $-1, 32(%rdi)
    movq $-1, 40(%rdi)
    movl $0x12345678, %ecx
    movl $0x87654321, %edx
    movl $0x12345678, %esi
    movl $0x87654321, %edi
    movl $0x12345678, %r8d
    movl $0x87654321, %r9d
    movl $0x12345678, %r10d
    movl $0x87654321, %r11d
    movl $17, %eax
    ret
.size pressure_callback,.-pressure_callback
.section .note.GNU-stack,"",@progbits
""")
logged(out/"pressure_callback_build.log","gcc","-shared","-fPIC","-o",out/"pressure_callback.so",callback_src)
callback_lib=C.CDLL(str(out/"pressure_callback.so"))
callback_addr=C.cast(callback_lib.pressure_callback,C.c_void_p).value
for n in (8,16):
    for w in (32,64):
        for kind in ("crossblock","phi_control","pressure"):
            name=f"ctz_{n}_{w}_{kind}"
            if kind=="crossblock":
                lines=[f"function %{name}(i{n}) -> i{w} {{",f"block0(v0: i{n}):","    v1 = ctz v0","    brif v0, block1, block2","block1:",f"    v2 = uextend.i{w} v1","    return v2","block2:",f"    v3 = uextend.i{w} v1",f"    v4 = iconst.i{w} 7","    v5 = iadd v3, v4","    return v5"]
            elif kind=="phi_control":
                lines=[f"function %{name}(i{n}) -> i{w} {{",f"block0(v0: i{n}):","    v1 = ctz v0",f"    v2 = iconst.i{n} 1","    v3 = band v0, v2","    brif v3, block1, block2","block1:","    jump block3(v1)","block2:","    jump block3(v0)",f"block3(v4: i{n}):",f"    v5 = uextend.i{w} v4","    return v5"]
            else:
                lines=[f"function %{name}(i{n}, i64, i64) -> i{w} system_v {{","    sig0 = (i64) -> i64 system_v",f"block0(v0: i{n}, v1: i64, v2: i64):"]
                results=[]
                for j in range(20):
                    vi=10+2*j; ci=vi+1
                    if j==0: lines.append(f"    v{ci} = ctz v0")
                    else: lines.extend([f"    v{vi} = load.i{n} v1+{j*(n//8)}",f"    v{ci} = ctz v{vi}"])
                    lines.append(f"    store v{ci}, v1+{64+j*(n//8)}")
                    results.append(ci)
                lines.append("    v60 = call_indirect sig0, v2(v1)")
                if w==32: lines.append("    v61 = ireduce.i32 v60"); acc=61
                else: acc=60
                for j,ci in enumerate(results):
                    ext=70+2*j; nxt=ext+1
                    lines.extend([f"    v{ext} = uextend.i{w} v{ci}",f"    v{nxt} = iadd v{acc}, v{ext}"])
                    acc=nxt
                lines.append(f"    return v{acc}")
            p=out/(name+".clif");p.write_text("\n".join(lines+["}",""]));fixtures[n,w,kind]=(name,p)
def ctz(x,n):
    return (x & -x).bit_length()-1 if x else n
def ref(x,n,kind):
    if kind=="control":return (x+x)&((1<<n)-1)
    if kind=="crossblock":return ctz(x,n)+(7 if x==0 else 0)
    if kind=="phi_control":return ctz(x,n) if x&1 else x
    v=next((i for i in range(n) if (x>>i)&1),n)
    return v+(v^x) if kind=="multiuse" else v
clif=P.Path(os.environ["CARGO_TARGET_DIR"])/"debug/clif-util"
rows=[]; flags=P.Path("/proc/cpuinfo").read_text().split("flags")[1].splitlines()[0].split()
for stage in ("baseline","extension-only"):
    if stage!="baseline":
        p=up/src;old=p.read_text();needle=";; Both extend instructions are guaranteed to load exactly the source type's size."
        assert old.count(needle)==1
        p.write_text(old.replace(needle,rule+needle))
        (out/"extension-only.patch").write_text(run("git","diff","--",src,cwd=up))
    logged(out/(stage+"-build.log"),"cargo","build","--locked","--manifest-path",up/"cranelift/Cargo.toml","--bin","clif-util")
    # Compile every fixture before native replay so a malformed late fixture fails early.
    # The upstream symbolic allocator checker verifies pre/post-allocation dataflow
    # for these compilations, but does not prove the ISLE rewrite itself.
    for (n,w,kind),(name,p) in fixtures.items():
        for opt in ("speed","speed_and_size"):
            for feat in ("false","true"):
                stem=f"{stage}-{name}-{opt}-{feat}";obj=out/(stem+".o")
                logged(out/(stem+".compile.log"),clif,"compile","--target","x86_64","--set","opt_level="+opt,"--set","has_bmi1="+feat,"--set","regalloc_checker=true","-o",obj,p)
    for (n,w,kind),(name,p) in fixtures.items():
        for opt in ("speed","speed_and_size"):
            for feat in ("false","true"):
                stem=f"{stage}-{name}-{opt}-{feat}";obj=out/(stem+".o");so=out/(stem+".so")
                dis=run("objdump","-dw","-Mintel",obj);(out/(stem+".disasm")).write_text(dis)
                syms=[s.split() for s in run("nm","-S","--defined-only","--format=posix",obj).splitlines()]
                ss=[s for s in syms if len(s)==4 and s[0]=="%"+name and s[1] in ("T","t")];assert len(ss)==1,ss
                start,size=int(ss[0][2],16),int(ss[0][3],16)
                ins=[]
                for l in dis.splitlines():
                    m=re.match(r"^\s*([0-9a-f]+):\s+((?:[0-9a-f]{2}\s+)+)\s*(\S.*)$",l)
                    if m and start<=int(m[1],16)<start+size:ins.append((int(m[1],16),bytes.fromhex(m[2]),m[3]))
                assert ins and ins[0][0]==start and all(a[0]+len(a[1])==b[0] for a,b in zip(ins,ins[1:]))
                code=b"".join(i[1] for i in ins);assert len(code)==size
                checks=0
                if feat=="false" or "bmi1" in flags:
                    logged(out/(stem+".link.log"),"gcc","-shared","-o",so,obj)
                    lib=C.CDLL(str(so));fn=getattr(lib,"%"+name);fn.argtypes=[C.c_uint64,C.c_void_p,C.c_void_p] if kind=="pressure" else [C.c_uint64];fn.restype=C.c_uint32 if w==32 else C.c_uint64
                    if kind=="pressure":
                        # Actual stored values and callback side effects are also checked.
                        # Dense exhaustive logical x, correlated memory inputs (not full Cartesian domain).
                        T=C.c_uint8 if n==8 else C.c_uint16
                        mem=(T*(128//(n//8)))()
                        outidx=64//(n//8)
                    mask=(1<<n)-1
                    for high in (0,0xffffffffffffffff,0x123456789abcdef0,0xaaaaaaaaaaaaaaaa):
                        for x in range(1<<n):
                            arg=(high&~mask)|x
                            if kind=="pressure":
                                vals=[(x+j*0x9e37)&mask for j in range(20)]
                                expected=[ctz(v,n) for v in vals]
                                for j,v in enumerate(vals):mem[j]=v;mem[outidx+j]=mask
                                actual=fn(arg,C.addressof(mem),callback_addr)
                                assert actual==17+sum(expected),(stem,high,x,actual,expected)
                                assert list(mem[outidx:outidx+20])==expected,(stem,high,x,"store")
                                assert bytes(mem)[:48]==b"\xff"*48,(stem,high,x,"call")
                            else:
                                assert fn(arg)==ref(x,n,kind),(stem,high,x)
                            checks+=1
                # Stack traffic is only a screening signal, not a proof of a particular SSA spill.
                stack_refs=[i[2] for i in ins if stack_ref(i[2])]
                rows.append(dict(stage=stage,width=n,result_width=w,kind=kind,opt=opt,bmi1=feat,bytes=size,instructions=len(ins),body_hex=code.hex(),body_sha256=hashlib.sha256(code).hexdigest(),object_sha256=hashlib.sha256(obj.read_bytes()).hexdigest(),native_checks=checks,stack_references=stack_refs))
                (out/"objects.json").write_text(json.dumps(rows,indent=2)+"\n")
    for suite in ("runtests/ctz.clif","runtests/i128-bitops-count.clif","isa/x64/ctz.clif","isa/x64/ctz-bmi1.clif"):
        log=out/(stage+"-"+suite.replace("/","-")+".log")
        with log.open("w") as f:r=S.run([str(clif),"test",str(up/"cranelift/filetests/filetests"/suite)],stdout=f,stderr=S.STDOUT)
        (out/(stage+"-"+suite.replace("/","-")+".exit")).write_text(str(r.returncode)+"\n")
pairs=[];keys=("width","result_width","kind","opt","bmi1")
for a in rows:
    if a["stage"]!="baseline":continue
    b=next(v for v in rows if v["stage"]=="extension-only" and all(v[k]==a[k] for k in keys))
    pairs.append(dict(**{k:a[k] for k in keys},before=a["bytes"],after=b["bytes"],instructions_before=a["instructions"],instructions_after=b["instructions"],equal_body=a["body_sha256"]==b["body_sha256"]))
summary=dict(upstream="e7238f7011619a4832794f36db8ff685ffc7eff8",checks=sum(v["native_checks"] for v in rows),pairs=pairs,scope="extension-only; regalloc_checker=true for all A/B object compilations; exhaustive logical inputs, four sampled high patterns; pressure memory inputs correlated, return/stores/callback effects checked; no full refinement or speed claim")
(out/"summary.json").write_text(json.dumps(summary,indent=2)+"\n");print(json.dumps(summary,indent=2))
assert all(p["equal_body"] for p in pairs if p["kind"]=="control"),"unexpected change to unrelated narrow iadd"
assert all(p["after"]<=p["before"] for p in pairs if p["kind"] in ("direct","multiuse","control")),"prior tested context grew; investigate"
# New contexts may grow; retain measurements for review instead of hiding adverse cases.
assert all(v["stack_references"] for v in rows if v["kind"]=="pressure"),"pressure fixture failed to produce stack traffic"
assert any(p["after"]<p["before"] for p in pairs if p["kind"]=="direct"),"no direct size improvement"
assert all(p.read_text().strip()=="0" for p in out.glob("*.exit")),"filetest failure"
