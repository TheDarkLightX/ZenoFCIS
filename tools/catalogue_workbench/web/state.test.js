import test from "node:test";
import assert from "node:assert/strict";
import {EpochGate, checkedBudget, canExport, checkedProgress, safeFilename, statusClass} from "./state.js";
test("late results cannot cross a source or request epoch", () => {const g=new EpochGate();const old=g.next();assert.ok(g.accepts(old));const fresh=g.next();assert.ok(!g.accepts(old));assert.ok(g.accepts(fresh));assert.ok(!g.accepts(String(fresh)));});
test("budget refuses decimals, spaces, signs, zero, unsafe and excessive values", () => {for(const s of ["0","-1","+1","1.0"," 1","1 ","1e2","9007199254740992","9"])assert.throws(()=>checkedBudget(s,8));assert.equal(checkedBudget("8",8),8);});
test("export requires current completed bound result",()=>{const j={job_id:"a",status:"completed",result:{outcome:"refuted"}};assert.ok(canExport(j,"a",true));assert.ok(!canExport(j,"b",true));assert.ok(!canExport(j,"a",false));assert.ok(!canExport({...j,status:"running"},"a",true));assert.ok(!canExport({...j,result:null},"a",true));});
test("progress never fabricates counts",()=>{assert.deepEqual(checkedProgress({checked:0,total:4}),{checked:0,total:4});for(const p of [null,{}, {checked:5,total:4},{checked:0,total:0},{checked:1.2,total:4},{checked:"1",total:4}])assert.equal(checkedProgress(p),null);});
test("filename and states are bounded inert text",()=>{assert.ok(!safeFilename("../../x<script>").includes("/"));assert.equal(statusClass("unknown"),"caution");assert.equal(statusClass("completed"),"neutral");assert.equal(statusClass("equivalent"),"positive");});

test("goal metadata selects real domain and executable grammar without fixed case counts", async () => {
  const {goalMetadata} = await import("./state.js");
  const boot={domains:{a:{case_count:7},b:{case_count:21168}},candidates:[{id:"a1",example_ids:["a"]},{id:"b1",example_ids:["b"]}],executable_library:[{id:"sort",example_ids:["a","b"]},{id:"graph",example_ids:["b"]}]};
  assert.equal(goalMetadata(boot,"a").domain.case_count,7);
  assert.equal(goalMetadata(boot,"b").domain.case_count,21168);
  assert.equal(goalMetadata(boot,"a").primitives.length,1);
  assert.equal(goalMetadata(boot,"b").candidates[0].id,"b1");
  assert.equal(goalMetadata(boot,"missing").domain,null);
});
test("counterexample text distinguishes mismatches from speed or proof claims", async () => {
  const {counterexampleExplanation} = await import("./state.js");
  assert.equal(counterexampleExplanation(null),"");
  assert.match(counterexampleExplanation({actual:0,expected:1}),/independent reference/);
});

test("UI element references resolve and dynamic content uses inert DOM construction", async () => {
  const {readFile} = await import("node:fs/promises");
  const html=await readFile(new URL("./index.html",import.meta.url),"utf8");
  const app=await readFile(new URL("./app.js",import.meta.url),"utf8");
  const ids=[...html.matchAll(/\bid="([^"]+)"/g)].map(match=>match[1]);
  assert.equal(new Set(ids).size,ids.length,"duplicate HTML IDs");
  for (const match of app.matchAll(/\$\("([^"]+)"\)/g)) assert.ok(ids.includes(match[1]),`missing DOM ID ${match[1]}`);
  assert.doesNotMatch(app,/\.innerHTML\s*=|\beval\(|localStorage/);
  assert.match(app,/X-Workbench-Token/);
});

test("fixed recipe execution requires explicit backend eligibility", async () => {
  const {recipeExample}=await import("./state.js");
  const boot={recipe_examples:[{id:"yes",status:"executable",executable:true},{id:"no",status:"executable",executable:false},{id:"wrong",status:"proposal",executable:true}]};
  assert.equal(recipeExample(boot,"yes").id,"yes");
  for(const id of ["no","wrong","missing"]) assert.equal(recipeExample(boot,id),null);
  assert.equal(recipeExample({},"yes"),null);
});

test("qualified new goals display unranked set rather than absent winner", async () => {
  const {selectionSummary}=await import("./state.js");
  const s=selectionSummary({selected_candidate_id:null,qualified_candidate_ids:["a","b"],selection_scope:"unranked-qualified-candidates",selection_reason:"Compare work vectors."});
  assert.match(s.label,/unranked/); assert.deepEqual(s.value,["a","b"]);
  assert.equal(s.reason,"Compare work vectors.");
  assert.equal(selectionSummary({selected_candidate_id:"old"}).value,"old");
});
test("workload report needs exact schema and source identity", async () => {
  const {checkedWorkloadReport}=await import("./state.js");
  for(const bad of [null,{}, {schema:"wrong"},{schema:"zenofcis-workbench/workload-report/1",goals:{}}]) assert.throws(()=>checkedWorkloadReport(bad));
  const good={schema:"zenofcis-workbench/workload-report/1",source_identity:{revision:"bound"},goals:{}};
  assert.equal(checkedWorkloadReport(good),good);
});

test("comparison preservation requires exact mode set and exact qualified identities", async()=>{
  const {checkedComparison,COMPARISON_MODES}=await import("./state.js");
  const result={schema:"zenofcis-workbench/search-comparison/1",goal:"g",max_depth:4,context:{goal:"g",depth_bound:4,source_identity:{revision:"r"},domain:{case_count:1},plans:[],operators:[],domain_cases_sha256:"a".repeat(64)},valid_set_preserved:true,modes:COMPARISON_MODES.map(mode=>({mode,qualified_candidate_ids:["a","b"]}))};
  assert.equal(checkedComparison(result),result);
  const reordered=structuredClone(result);reordered.modes[1].qualified_candidate_ids.reverse();assert.equal(checkedComparison(reordered),reordered);
  for (const alter of [r=>r.modes.pop(),r=>r.modes[1].mode="basic-types",r=>r.modes[1].qualified_candidate_ids=["a","a"],r=>r.modes[1].qualified_candidate_ids=["a","c"],r=>r.valid_set_preserved="true",r=>r.context=null,r=>r.schema="unbound"]) {
    const invalid=structuredClone(result);alter(invalid);assert.throws(()=>checkedComparison(invalid));
  }
  const lost=structuredClone(result);lost.modes[1].qualified_candidate_ids=["a"];lost.valid_set_preserved=false;assert.equal(checkedComparison(lost),lost);
});
test("certified pruning has a distinct presentation from refutation and refusal",()=>{
  assert.equal(statusClass("certified-pruned"),"pruned");
  assert.notEqual(statusClass("certified-pruned"),statusClass("refuted"));
  assert.notEqual(statusClass("certified-pruned"),statusClass("refused"));
  assert.equal(statusClass("failed"),"caution"); // a tool failure is never styled as a refutation
  assert.notEqual(statusClass("failed"),statusClass("refuted"));
});

test("comparison UI stale submissions, cancellation and export are fenced (mock DOM, not browser QA)", async()=>{
  const {readFile}=await import("node:fs/promises");
  const vm=await import("node:vm");
  const guards=await import("./state.js");
  let clicks=0;
  class Node {
    constructor(){this.value="";this.files=[];this.children=[];this.disabled=false;this.textContent="";this.hidden=false;}
    append(...nodes){this.children.push(...nodes);}
    replaceChildren(...nodes){this.children=nodes;}
    get firstChild(){return this.children[0];}
    addEventListener(){} focus(){} click(){clicks+=1;} remove(){}
  }
  const nodes=new Map(),get=id=>{if(!nodes.has(id))nodes.set(id,new Node());return nodes.get(id);};
  const bootstrap={csrf_token:"t",limits:{max_candidates:32},examples:[{id:"g",title:"Goal",zal_source:"ontology"}],catalogue:[],candidates:[],scope:[],search_comparison:{max_depth:8,default_depths:{g:4}}};
  const calls=[];let resolveSubmit,resolveExport;
  const fetch=async(path,options)=>{
    calls.push({path,options});
    if(path==="/api/bootstrap")return {ok:true,json:async()=>bootstrap};
    if(path==="/api/search-comparisons")return await new Promise(resolve=>{resolveSubmit=job=>resolve({ok:true,json:async()=>job});});
    if(path.endsWith("/export"))return await new Promise(resolve=>{resolveExport=receipt=>resolve({ok:true,json:async()=>receipt});});
    if(path.endsWith("/cancel"))return {ok:true,json:async()=>({job_id:"old",status:"cancelled"})};
    throw Error(`Unexpected test fetch ${path}`);
  };
  const context={...guards,document:{getElementById:get,createElement:()=>new Node(),body:new Node()},fetch,TextEncoder,AbortController,Blob,URL,setTimeout,clearTimeout,console};
  let app=await readFile(new URL("./app.js",import.meta.url),"utf8");
  app=app.replace(/^import .*?;\n/,"");
  app+='\nglobalThis.testUI={startComparison,clearComparison,exportComparison,comparison,renderComparisonJob,loadExample};';
  vm.runInNewContext(app,context);
  await new Promise(resolve=>setTimeout(resolve,0));
  get("example-select").value="g";context.testUI.loadExample();
  const pending=context.testUI.startComparison();
  assert.equal(context.testUI.comparison.busy,true);
  context.testUI.clearComparison("Source changed");
  resolveSubmit({job_id:"old",status:"queued"});await pending;
  assert.equal(context.testUI.comparison.jobId,null);
  assert.equal(get("comparison-status").textContent,"Source changed");
  assert.ok(calls.some(call=>call.path==="/api/jobs/old/cancel"));
  const count=calls.length;await context.testUI.exportComparison();assert.equal(calls.length,count);
  assert.throws(()=>context.testUI.renderComparisonJob({job_id:"old",status:"completed",result:{}}));
  Object.assign(context.testUI.comparison,{jobId:"current",job:{job_id:"current",status:"completed",result:{}},sourceSnapshot:get("zal-source").value});
  const exporting=context.testUI.exportComparison();
  context.testUI.clearComparison("Depth changed during export");
  resolveExport({schema:"receipt"});await exporting;
  assert.equal(clicks,0,"stale export must not download evidence");
  assert.equal(get("comparison-status").textContent,"Depth changed during export");
});

test("catalogue view validation refuses incomplete or authority-bearing views", async () => {
  const {checkedCatalogueView} = await import("./state.js");
  const entry = {id: "kernel:k", kind: "kernel", authority: "none", evidence: [{state: "decoded-machine-checked", basis: "rechecked-now"}]};
  const view = {schema: "zeno-fcis/catalogue-view/1", authority: "none", summary: {}, entries: [entry],
                coverage: {denominator: 1, problems: [{id: "adm2-14.1"}]}};
  assert.equal(checkedCatalogueView(view), view);
  assert.throws(() => checkedCatalogueView({...view, authority: "admitted"}));
  assert.throws(() => checkedCatalogueView({...view, coverage: {denominator: 2, problems: [{}]}}));
  assert.throws(() => checkedCatalogueView({...view, entries: [{...entry, kind: "anything"}]}));
  assert.throws(() => checkedCatalogueView({...view, entries: [{...entry, authority: "granted"}]}));
  assert.throws(() => checkedCatalogueView({...view, entries: [{...entry, evidence: []}]}));
  // Evidence without a stated basis is never displayed (an item must say whether it was rechecked now).
  assert.throws(() => checkedCatalogueView({...view, entries: [{...entry, evidence: [{state: "decoded-machine-checked"}]}]}));
});

test("catalogue filtering by kind, text and classified ids", async () => {
  const {filterCatalogue, parseClassList} = await import("./state.js");
  const rows = [{id: "kernel:a", kind: "kernel", title: "abs"}, {id: "idiom:b", kind: "idiom", title: "mask"}];
  assert.deepEqual(filterCatalogue(rows, {kind: "kernel"}).map(r => r.id), ["kernel:a"]);
  assert.deepEqual(filterCatalogue(rows, {text: "MASK"}).map(r => r.id), ["idiom:b"]);
  assert.deepEqual(filterCatalogue(rows, {ids: new Set(["idiom:b"])}).map(r => r.id), ["idiom:b"]);
  assert.deepEqual(parseClassList(" MachineKernel , TargetRV64I "), ["MachineKernel", "TargetRV64I"]);
  assert.throws(() => parseClassList(" , "));
  assert.throws(() => parseClassList("a,b,c,d,e,f,g,h,i"));
});

test("syllabus filter and verdict labels", async () => {
  const {filterCatalogue, verdictLabel} = await import("./state.js");
  const rows = [{id: "family:a", kind: "family", syllabus: ["adm2-14.1"]}, {id: "kernel:b", kind: "kernel", syllabus: []}];
  assert.deepEqual(filterCatalogue(rows, {syllabus: "adm2-14.1"}).map(r => r.id), ["family:a"]);
  assert.deepEqual(filterCatalogue(rows, {syllabus: "adm2-99.9"}), []);
  assert.equal(verdictLabel("certified-pruned"), "Certified pruned");
  assert.equal(verdictLabel("equivalent"), "Equivalent");
  assert.equal(verdictLabel(""), "Unknown");
  assert.equal(verdictLabel(undefined), "Unknown");
});

test("quality grades, grade and gap filters", async () => {
  const {gradeOf, filterCatalogue} = await import("./state.js");
  const tested = {id: "family:a", kind: "family", quality: {level: 3, name: "tested", next: {criterion: "second-method", action: "add one"}}};
  const component = {id: "operator:b", kind: "operator", quality: {level: null, name: "component"}};
  const unverified = {id: "kernel:c", kind: "kernel", quality: null};
  assert.deepEqual(gradeOf(tested), {level: 3, name: "tested", graded: true});
  assert.deepEqual(gradeOf(component), {level: null, name: "component", graded: false});
  assert.equal(gradeOf(unverified).graded, false);
  assert.throws(() => gradeOf({quality: {level: 7}}));
  const rows = [tested, component, unverified];
  assert.deepEqual(filterCatalogue(rows, {grade: "3"}).map(r => r.id), ["family:a"]);
  assert.deepEqual(filterCatalogue(rows, {grade: "ungraded"}).map(r => r.id), ["operator:b", "kernel:c"]);
  assert.deepEqual(filterCatalogue(rows, {gap: {kind: "family", criterion: "second-method", action: "add one"}}).map(r => r.id), ["family:a"]);
  assert.deepEqual(filterCatalogue(rows, {gap: {kind: "family", criterion: "can-fail", action: "add one"}}), []);
});

test("defect logs and readings are validated before display", async () => {
  const {checkedDefectLog, checkedReading} = await import("./state.js");
  const record = {id: "D-001", status: "fixed", title: "t", guarded_by: ["x::y"]};
  const log = {status: "valid", records: [record]};
  assert.equal(checkedDefectLog(log), log);
  assert.throws(() => checkedDefectLog({status: "invalid", records: []}), /invalid/);
  assert.throws(() => checkedDefectLog({status: "valid", records: [{...record, status: "closed"}]}));
  const reading = {schema: "zal.ontology-reading/1", authority: "none", notation: "Ontology", plain: {individuals: []},
                   precise: {text: ""}, diagram: {panels: []}, route: {status: "routed"}};
  assert.equal(checkedReading(reading), reading);
  assert.throws(() => checkedReading({...reading, authority: "granted"}));
  assert.throws(() => checkedReading({...reading, route: undefined}));
});

test("the defect guard note never says a conditionally skipped guard runs", async () => {
  const {defectGuardNote} = await import("./state.js");
  const plain = defectGuardNote({guarded_only_conditionally: [], conditional_guards: []});
  assert.match(plain, /exists, is collected by its runner and is not skipped unconditionally/);
  assert.doesNotMatch(plain, /exists and runs/);
  const some = defectGuardNote({guarded_only_conditionally: ["D-033", "D-039"], conditional_guards: ["a::b::c"]});
  assert.match(some, /D-033, D-039/);
  assert.match(some, /skip/);
  assert.equal(defectGuardNote(undefined), plain);
});

test("reasoning drawings flow left to right without overlapping nodes", async () => {
  const {layoutDiagramPanel, wrapLabel} = await import("./state.js");
  assert.deepEqual(wrapLabel("asks for the first original position of the key", 22),
                   ["asks for the first", "original position of", "the key"]);
  assert.deepEqual(wrapLabel("supercalifragilisticexpialidocious", 10), ["supercalifragilisticexpialidocious"]);
  assert.deepEqual(wrapLabel("rule search-routing", 12, {hyphens: true}), ["rule search-", "routing"]);
  assert.deepEqual(wrapLabel("rule search-routing", 12), ["rule", "search-routing"]);
  const panel = {nodes: [{id: "n0", kind: "individual", label: "the request", column: 0},
                         {id: "n1", kind: "stated", label: "is a query over a finite sequence", column: 1},
                         {id: "n2", kind: "stated", label: "works on exact integers", column: 1},
                         {id: "n3", kind: "concluded", label: "needs a search", column: 2, rule: "search-routing"}],
                 edges: [{from: "n0", to: "n1", kind: "stated"}, {from: "n0", to: "n2", kind: "stated"},
                         {from: "n1", to: "n3", kind: "because", rule: "search-routing"}, {from: "n9", to: "n3"}]};
  const layout = layoutDiagramPanel(panel);
  assert.equal(layout.edges.length, 3);  // an edge to an unknown node is dropped, never drawn loose
  const byId = Object.fromEntries(layout.nodes.map(node => [node.id, node]));
  assert.ok(byId.n0.x < byId.n1.x && byId.n1.x < byId.n3.x);
  assert.ok(byId.n1.y + byId.n1.h <= byId.n2.y);
  for (const edge of layout.edges) assert.ok(edge.path.startsWith("M "));
  assert.deepEqual(byId.n3.ruleLines, ["rule search-routing"]);
  const {fitDiagram} = await import("./state.js");
  const fits = fitDiagram(3, 460), narrow = fitDiagram(3, 300), wide = fitDiagram(2, 2000), hidden = fitDiagram(3, 0);
  assert.ok(fits.nodeWidth > 112 && 3 * fits.nodeWidth + 2 * fits.columnGap + 20 <= 460);
  assert.equal(narrow.nodeWidth, 112);  // below the minimum the drawing keeps legible boxes and is scaled instead
  assert.equal(wide.nodeWidth, 168);  // never wider than the natural size
  assert.equal(hidden.nodeWidth, 168);  // a hidden container has no width; the natural size is used
  assert.ok(layout.width >= byId.n3.x + byId.n3.w && layout.height >= byId.n2.y + byId.n2.h);
});
