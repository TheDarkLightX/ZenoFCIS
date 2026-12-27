"""Independent QF_BV check of the OR-immediate/BSF32 grammar, not a compiler proof.

Checkpoint 2026-12-27; ZenoFCIS main d490124fd4bdff63bc2130d4129adfa181eff3f5
Wasmtime pin 2984ebe33cde25d67ea118063785fd101690c13b
Prior experimental head 928bdf6a21b372fc6b0b59d5aa3be9153046ca2f.
CI https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/52050036880
Control 130/130; candidate and mutant each 0 applicable, 1 expansion error:
no spec for x64_or_mi32_raw. No VeriISLE proof or semantic rejection.
Artifact 17951534118, reported zip sha256 e8b468dc51dac2b316e8635a9167c841457e547691807524ee910bbd23d1801b.
Pinned upstream gen_asm.rs generates external raw constructors; OR MI32
is register-or-memory read/write. The register-only proof below does not
model memory, EFLAGS, MInst effects, or establish compiler refinement.
Do not add a blanket raw-OR axiom: model register vs memory effects and
BSF nonzero/undefined and flag behavior before full rule verification.
Deduplication key: x64/non-BMI1/ctz-i16/OR-imm32-BSF32/register-value/dead-flags.
Previous emitted-code cost evidence stays separate: run 51889809025;
no new cost or performance claim.

Actual local run: Z3 4.13.3.0, library sha256
7accc397d4ac387468b09489bdaff9d82bfac4ca6a7e339b8fbb2167edf9c1c0.
Query outcomes in order: unsat, unsat, unsat, unsat, sat, sat.
This classifies immediate masks symbolically, not global optimality or
a fresh ZenoFCIS synthesis result. Re-run this file to reproduce.
"""
import ctypes as C, hashlib, json
from pathlib import Path
z=C.CDLL('libz3.so.4')
for name,args,res in [('Z3_mk_config',[],C.c_void_p),('Z3_mk_context',[C.c_void_p],C.c_void_p),('Z3_del_config',[C.c_void_p],None),('Z3_del_context',[C.c_void_p],None),('Z3_eval_smtlib2_string',[C.c_void_p,C.c_char_p],C.c_char_p),('Z3_get_full_version',[],C.c_char_p)]:
 f=getattr(z,name); f.argtypes=args; f.restype=res
# Oracle returns width on zero; BSF is undefined on zero, separately excluded.
def ctz(v,w):
 s=f'(_ bv{w} 32)'
 for i in reversed(range(w)):
  s=f'(ite (= ((_ extract {i} {i}) {v}) #b1) (_ bv{i} 32) {s})'
 return s
base='''(set-logic QF_BV)
(declare-const x (_ BitVec 64))
(declare-const m (_ BitVec 32))
(define-fun low () (_ BitVec 32) ((_ extract 31 0) x))
(define-fun y () (_ BitVec 32) (bvor low m))
(define-fun valid () Bool (= (bvand m #x0001ffff) #x00010000))
'''+f'(define-fun oracle () (_ BitVec 32) {ctz("((_ extract 15 0) x)",16)})\n'+f'(define-fun scan () (_ BitVec 32) {ctz("y",32)})\n'
queries={
 'all_admitted_masks_all_64bit_inputs':(' (assert valid) (assert (or (= y #x00000000) (not (= ((_ zero_extend 32) scan) ((_ zero_extend 32) oracle)))))','unsat'),
 'all_excluded_masks_fail_at_zero':(' (assert (= x #x0000000000000000)) (assert (not valid)) (assert (and (not (= y #x00000000)) (= scan oracle)))','unsat'),
 'no_sign_extended_imm8_can_be_valid':(' (declare-const b (_ BitVec 8)) (assert (= m ((_ sign_extend 24) b))) (assert valid)','unsat'),
 'canonical_stopbit_passes':(' (assert (= m #x00010000)) (assert (or (= y #x00000000) (not (= scan oracle))))','unsat'),
 'mutant_32768_counterexample_at_zero':(' (assert (= m #x00008000)) (assert (= x #x0000000000000000)) (assert (and (not (= y #x00000000)) (not (= scan oracle))))','sat'),
 'zero_mask_can_trigger_undefined_bsf':(' (assert (= m #x00000000)) (assert (= x #x0000000000000000)) (assert (= y #x00000000))','sat')}
rows={}
for k,(q,expected) in queries.items():
 smt=base+q+'\n(check-sat)\n'; cfg=z.Z3_mk_config();ctx=z.Z3_mk_context(cfg);z.Z3_del_config(cfg)
 result=z.Z3_eval_smtlib2_string(ctx,smt.encode()).decode().strip();z.Z3_del_context(ctx)
 rows[k]={'expected':expected,'actual':result,'smtlib_sha256':hashlib.sha256(smt.encode()).hexdigest()}
 if result!=expected: raise RuntimeError((k,result))
lib=Path('/lib/x86_64-linux-gnu/libz3.so.4')
print(json.dumps({'solver':z.Z3_get_full_version().decode(),'solver_sha256':hashlib.sha256(lib.read_bytes()).hexdigest(),'domain':'arbitrary 64-bit input GPR, low i16 CTZ with width at zero; OR r32,imm32 then BSF r32,r32; flags dead; register only; no memory or compiler refinement','mask_class':'(m & 0x1ffff) == 0x10000','number_of_valid_masks':32768,'queries':rows},indent=2))
