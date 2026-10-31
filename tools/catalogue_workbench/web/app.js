import {EpochGate, TERMINAL, statusClass, checkedBudget, canExport, checkedProgress, safeFilename, goalMetadata, counterexampleExplanation, recipeExample, selectionSummary, checkedWorkloadReport, checkedComparison, comparisonModeLabel, CATALOGUE_KINDS, checkedCatalogueView, filterCatalogue, parseClassList, verdictLabel} from "./state.js";

const $ = id => document.getElementById(id);
const runGate = new EpochGate();
const replayGate = new EpochGate();
const recipeGate = new EpochGate();
const workloadGate = new EpochGate();
const comparisonGate = new EpochGate();
const comparisonReplayGate = new EpochGate();
const comparison = {jobId:null,job:null,busy:false,poll:null,sourceSnapshot:null,goalSnapshot:null,depthSnapshot:null,replayBusy:false};
let workloadReport=null;
const state = {bootstrap:null, exampleId:null, jobId:null, job:null, busy:false, poll:null, sourceSnapshot:null, replayBusy:false};
const jsonText = value => JSON.stringify(value, null, 2);
const plainText = value => typeof value === "string" ? value : jsonText(value);
function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = plainText(text);
  return node;
}
function errorMessage(error) { return error instanceof Error ? error.message : "The request failed."; }
function pageError(message) { $("page-error").textContent=message || ""; $("page-error").hidden=!message; }
function badge(text) { return element("span", `status-badge ${statusClass(text)}`, verdictLabel(text)); }

async function api(path, {method="GET", body, signal}={}) {
  const headers = {"Accept":"application/json"};
  if (method !== "GET") {
    headers["Content-Type"] = "application/json";
    headers["X-Workbench-Token"] = state.bootstrap?.csrf_token || "";
  }
  const response = await fetch(path, {method, headers, body:body===undefined?undefined:JSON.stringify(body), signal, cache:"no-store", credentials:"same-origin", redirect:"error"});
  let data;
  try { data=await response.json(); } catch { throw new Error(`The local server returned a non-JSON response (${response.status}).`); }
  if (!response.ok) throw new Error(data?.error?.message || `Request refused (${response.status}).`);
  return data;
}

function updateControls() {
  const ready=Boolean(state.bootstrap);
  const comparisonReady=ready && Boolean(state.bootstrap.search_comparison);
  $("start-comparison").disabled=!comparisonReady || comparison.busy || !state.exampleId || !$("zal-source").value.trim();
  $("cancel-comparison").disabled=!comparison.busy || !comparison.jobId;
  $("export-comparison").disabled=!canExport(comparison.job,comparison.jobId,$("zal-source").value===comparison.sourceSnapshot);
  $("replay-comparison").disabled=!comparisonReady || comparison.replayBusy || !$("comparison-receipt-file").files.length;
  $("start-search").disabled=!ready || state.busy || !state.exampleId || !$("zal-source").value.trim();
  $("cancel-search").disabled=!state.busy || !state.jobId;
  $("export-evidence").disabled=!canExport(state.job,state.jobId,$("zal-source").value===state.sourceSnapshot);
  $("replay-receipt").disabled=!ready || state.replayBusy || !$("receipt-file").files.length;
}
function resetEvidence() {
  $("evidence-empty").hidden=false;
  $("evidence-summary").hidden=true;
  $("evidence-summary").replaceChildren();
  $("raw-result").textContent="No result for the current editor state.";
  $("candidate-results").replaceChildren();
  $("counterexample-section").hidden=true;
  $("counterexample-output").textContent="";
  $("progress-wrap").hidden=true;
}
function stopPolling() { state.poll?.abort(); state.poll=null; }
function clearRun(message="Ready to search the selected finite contract.") {
  const oldId=state.jobId;
  const shouldCancel=oldId && (!state.job || !TERMINAL.has(state.job.status));
  runGate.next(); stopPolling();
  state.jobId=null; state.job=null; state.busy=false; state.sourceSnapshot=null;
  resetEvidence();
  $("run-status").textContent="Not run"; $("run-status").className="status-badge neutral";
  $("job-label").textContent=""; $("run-message").textContent=message;
  updateControls();
  // A stale cancellation response never changes the current editor or job.
  if (shouldCancel) api(`/api/jobs/${encodeURIComponent(oldId)}/cancel`,{method:"POST",body:{}}).catch(()=>{});
}
function loadExample() {
  const example=state.bootstrap?.examples.find(item=>item.id===$("example-select").value);
  if (!example) return;
  clearRun(); clearComparison();
  state.exampleId=example.id;
  const comparisonLimit=state.bootstrap.search_comparison?.maximum_depths?.[example.id] || state.bootstrap.search_comparison?.max_depth || 1;
  $("comparison-depth").max=String(comparisonLimit);
  $("comparison-depth").value=String(state.bootstrap.search_comparison?.default_depths?.[example.id] || comparisonLimit);
  $("candidate-select").replaceChildren(element("option",null,"Search all available candidates")); $("candidate-select").firstChild.value="";
  for (const item of state.bootstrap.candidates.filter(item=>!item.example_ids || item.example_ids.includes(example.id))) { const option=element("option",null,item.title || item.id);option.value=item.id;$("candidate-select").append(option); }
  const metadata=goalMetadata(state.bootstrap,example.id);
  $("goal-domain").textContent=metadata.domain ? jsonText(metadata.domain) : "No host domain metadata supplied.";
  $("goal-grammar").textContent=`${metadata.candidates.length} registered compositions; ${metadata.primitives.length} executable primitives for this goal. Candidate budget bounds checking, not correctness.`;
  $("primitive-list").replaceChildren(...metadata.primitives.map(item=>{
    const card=element("article","catalogue-card");
    card.append(element("h3",null,item.title || item.id || item.name),badge(item.negative_control ? "negative control" : "executable primitive"));
    if (item.negative_control) card.append(element("p",null,"Deliberately suspect operator for checker controls, not a validated building block."));
    const details=element("details","detail-block");
    details.append(element("summary",null,"Types, obligations and provenance"),element("pre",null,jsonText(item)));
    card.append(details); return card;
  }));
  $("zal-source").value=example.zal_source;
  $("example-description").textContent=example.description || "";
  $("source-state").textContent=`Loaded ${example.title}. Not checked yet.`;
  pageError(""); updateControls();
}
function renderProgress(progress) {
  const p=checkedProgress(progress);
  $("progress-wrap").hidden=!p;
  if (p) {
    $("run-progress").max=p.total; $("run-progress").value=p.checked;
    $("progress-text").textContent=`${p.checked} of ${p.total} candidates checked, as reported by the backend.`;
  }
}
function renderCandidate(candidate, selectedId) {
  const row=element("article","candidate");
  const top=element("div","candidate-top");
  const title=element("h3",null,candidate.title || candidate.id || "Candidate");
  top.append(badge(candidate.outcome || "unknown"),title);
  if (candidate.id===selectedId) top.append(element("span","tag","Selected"));
  if (Number.isSafeInteger(candidate.checked_cases) && Number.isSafeInteger(candidate.total_cases)) top.append(element("span","cases",`${candidate.checked_cases} of ${candidate.total_cases} cases`));
  row.append(top);
  if (candidate.steps?.length) {
    title.className="visually-hidden";
    const plan=element("ol","plan");
    plan.append(...candidate.steps.map(step=>{const item=element("li");item.append(element("code",null,step));return item;}));
    row.append(plan);
  }
  if (candidate.reason) row.append(element("p","note",candidate.reason));
  for (const [key,label] of [["counterexample","Counterexample"],["composition","Composition obligations"],["work","Recorded work"],["work_counts","Recorded work counters"],["workloads","Workloads"],["metrics","Metrics"],["evaluation","Evaluation"]]) {
    const value=candidate[key];
    if (value===undefined || value===null || (Array.isArray(value) && !value.length)) continue;
    const details=element("details","disclosure");
    details.append(element("summary",null,label),element("pre",null,jsonText(value)));
    row.append(details);
  }
  return row;
}
function summaryItem(label,value) {
  if (value===undefined || value===null || value==="") return;
  $("evidence-summary").append(element("dt",null,label),element("dd",null,typeof value==="object"?jsonText(value):String(value)));
}
function shortDigest(value) { return typeof value==="string" && /^[0-9a-f]{16,}$/.test(value) ? `${value.slice(0,16)}…` : value; }
function identitySummary(identity) {
  if (!identity || typeof identity!=="object") return undefined;
  const files=Object.keys(identity.core_files_sha256 || {}).length;
  const modules=Object.keys(identity.zal_adapter?.loaded_module_sha256 || {}).length;
  const parts=[];
  if (files) parts.push(`${files} workbench source files`);
  if (modules) parts.push(`${modules} ZAL modules`);
  return parts.length ? `${parts.join(" and ")} bound by SHA-256. Full digests are in the raw result and the receipt.` : undefined;
}
function renderWitness(witness) {
  const rows=witness ? [["Input",witness.input],["Expected",witness.expected],["Actual",witness.actual],["Why",witness.reason]] : [];
  $("counterexample-table").replaceChildren(...rows.filter(([,value])=>value!==undefined).flatMap(([label,value])=>[element("dt",null,label),element("dd",null,typeof value==="string"?value:JSON.stringify(value))]));
}
function renderResult(result) {
  $("raw-result").textContent=jsonText(result);
  $("candidate-results").replaceChildren(...(Array.isArray(result.candidates)?result.candidates:[]).map(candidate=>renderCandidate(candidate,result.selected_candidate_id)));
  const witness=result.counterexample || result.candidates?.find(c=>c.counterexample)?.counterexample;
  $("counterexample-section").hidden=!witness;
  $("counterexample-explanation").textContent=counterexampleExplanation(witness);
  $("counterexample-output").textContent=witness?jsonText(witness):"";
  renderWitness(witness);
  $("evidence-empty").hidden=true; $("evidence-summary").hidden=false; $("evidence-summary").replaceChildren();
  summaryItem("Outcome",result.outcome ? verdictLabel(result.outcome) : undefined);
  summaryItem("Reason",result.reason);
  const selection=selectionSummary(result);
  summaryItem(selection.label,selection.value);
  summaryItem("Why this selection",selection.reason);
  const domain=result.contract?.domain;
  if (domain) summaryItem("Finite domain",`${Number.isSafeInteger(domain.case_count)?`${domain.case_count} cases`:"Declared cases"}${result.contract.reference_semantics?`; reference: ${result.contract.reference_semantics}`:""}`);
  const counts=result.counts;
  if (counts) summaryItem("Plans checked",`${counts.checked} of ${counts.available}${counts.search_complete?", the whole grammar":"; the budget stopped the search"}`);
  if (counts?.search_complete===false) summaryItem("Search incomplete","Unchecked candidates remain. An equivalent candidate does not cover the rest of the grammar.");
  summaryItem("Selection objective",result.objective || result.selection_objective || result.selection);
  summaryItem("Workload measurements",result.workloads || result.evaluation);
  const requirements=result.zal?.requirements;
  summaryItem("ZAL routing",Array.isArray(requirements)?`${result.zal?.classification?.status || "classified"}; derived ${requirements.join(", ")}`:(result.zal?.status || result.zal?.classification?.status));
  summaryItem("Source identity",identitySummary(result.source_identity) || result.evidence?.source_identity);
  summaryItem("ZAL source SHA-256",shortDigest(result.zal?.source_sha256 || result.zal?.zal_source_sha256 || result.evidence?.zal_source_sha256));
  summaryItem("Not established","Runtime speed, optimality, or correctness outside the finite domain.");
  if (result.scope?.length) renderScope(result.scope);
}
function renderScope(scope) {
  $("scope-list").replaceChildren(...scope.map(s=>element("li",null,s)));
}
function verdictSentence(result) {
  const candidates=Array.isArray(result?.candidates)?result.candidates:[];
  if (!candidates.length) return "Completed. Read the scope before interpreting the result.";
  const tally={};
  for (const candidate of candidates) tally[candidate.outcome || "unknown"]=(tally[candidate.outcome || "unknown"] || 0)+1;
  const cases=result.contract?.domain?.case_count;
  const equivalent=tally.equivalent || 0;
  const others=Object.entries(tally).filter(([outcome])=>outcome!=="equivalent").map(([outcome,count])=>`${count} ${outcome}`);
  const head=equivalent
    ? `${equivalent} of ${candidates.length} checked candidates ${equivalent===1?"is":"are"} equivalent${Number.isSafeInteger(cases)?` on all ${cases} cases`:""}`
    : `None of the ${candidates.length} checked candidates is equivalent`;
  const incomplete=result.counts?.search_complete===false ? " The budget stopped the search before the whole grammar was checked." : "";
  return `${head}${others.length?`; ${others.join(", ")}`:""}.${incomplete}`;
}
function renderJob(job) {
  if (!job || typeof job.job_id!=="string" || job.job_id!==state.jobId || !["queued","running","completed","cancelled","failed"].includes(job.status)) throw new Error("Unexpected job status response; no completion is claimed.");
  state.job=job;
  const value=job.status==="completed" ? (job.result?.outcome || "completed") : job.status;
  $("run-status").textContent=verdictLabel(value); $("run-status").className=`status-badge ${statusClass(value)}`;
  $("job-label").textContent=`Job ${job.job_id}`;
  renderProgress(job.progress);
  const messages={queued:"Queued by the local backend.",running:"Checking the declared finite domain. Progress below is reported by the backend.",cancelled:"The backend reports this job cancelled. No completed result is being claimed.",failed:"The job failed. A failure is not a semantic counterexample."};
  $("run-message").textContent=job.status==="failed" ? `${messages.failed}${job.error?` Reported error: ${job.error}`:""}` : (messages[job.status] || verdictSentence(job.result));
  if (TERMINAL.has(job.status)) $("progress-wrap").hidden=true;
  if (job.result) renderResult(job.result);
  if (TERMINAL.has(job.status)) { state.busy=false; stopPolling(); }
  updateControls();
}
async function pollJob(id,epoch) {
  const controller=new AbortController(); state.poll=controller;
  try {
    while (runGate.accepts(epoch) && state.jobId===id) {
      const job=await api(`/api/jobs/${encodeURIComponent(id)}`,{signal:controller.signal});
      if (!runGate.accepts(epoch) || state.jobId!==id) return;
      renderJob(job);
      if (TERMINAL.has(job.status)) return;
      await new Promise(resolve=>setTimeout(resolve,180));
    }
  } catch(error) {
    if (error.name==="AbortError" || !runGate.accepts(epoch)) return;
    state.busy=false; $("run-status").textContent="Status unavailable"; $("run-status").className="status-badge caution";
    $("run-message").textContent=`Could not read the job status: ${errorMessage(error)} No completion is claimed. Edit or reload the example before retrying.`;
    updateControls();
  }
}
async function startSearch() {
  if (state.busy || !state.bootstrap) return;
  let budget;
  try { budget=checkedBudget($("candidate-budget").value,state.bootstrap.limits.max_candidates); }
  catch(error) { pageError(errorMessage(error)); $("candidate-budget").focus(); return; }
  const source=$("zal-source").value;
  const maxSource=state.bootstrap.limits.max_zal_bytes || state.bootstrap.limits.max_source_bytes || state.bootstrap.limits.source_bytes || 16384;
  if (new TextEncoder().encode(source).length>maxSource) { pageError(`ZAL source exceeds the ${maxSource}-byte limit.`); return; }
  clearRun(); const epoch=runGate.next();
  state.busy=true; state.sourceSnapshot=source;
  $("run-status").textContent="Submitting"; $("run-message").textContent="Submitting the bounded request. No check result yet.";
  $("source-state").textContent="This run is bound to the current source and selected finite contract.";
  pageError(""); updateControls();
  try {
    const job=await api("/api/jobs",{method:"POST",body:{example_id:state.exampleId,zal_source:source,max_candidates:budget,candidate_id:$("candidate-select").value || null}});
    if (!runGate.accepts(epoch)) {
      if (job.job_id) api(`/api/jobs/${encodeURIComponent(job.job_id)}/cancel`,{method:"POST",body:{}}).catch(()=>{});
      return;
    }
    state.jobId=job.job_id; renderJob(job);
    if (!TERMINAL.has(job.status)) pollJob(job.job_id,epoch);
  } catch(error) {
    if (!runGate.accepts(epoch)) return;
    state.busy=false; $("run-status").textContent="Request refused"; $("run-status").className="status-badge caution";
    $("run-message").textContent=errorMessage(error); updateControls();
  }
}
async function cancelSearch() {
  if (!state.busy || !state.jobId) return;
  const id=state.jobId; const epoch=runGate.next(); stopPolling();
  $("cancel-search").disabled=true;
  $("run-message").textContent="Cancellation requested. Waiting for the backend to confirm.";
  try {
    const job=await api(`/api/jobs/${encodeURIComponent(id)}/cancel`,{method:"POST",body:{}});
    if (!runGate.accepts(epoch) || state.jobId!==id) return;
    renderJob(job);
    if (!TERMINAL.has(job.status)) pollJob(id,epoch);
  } catch(error) {
    if (!runGate.accepts(epoch)) return;
    $("run-message").textContent=`Cancellation not confirmed: ${errorMessage(error)}`;
    updateControls(); pollJob(id,epoch);
  }
}
async function exportEvidence() {
  if (!canExport(state.job,state.jobId,$("zal-source").value===state.sourceSnapshot)) return;
  const id=state.jobId,epoch=runGate.current();
  $("export-evidence").disabled=true;
  try {
    const receipt=await api(`/api/jobs/${encodeURIComponent(id)}/export`);
    if (!runGate.accepts(epoch) || !canExport(state.job,id,$("zal-source").value===state.sourceSnapshot)) return;
    // Compact, as the CLI writes receipts: the replay limit applies to the compact form.
    const url=URL.createObjectURL(new Blob([JSON.stringify(receipt)+"\n"],{type:"application/json"}));
    const link=element("a"); link.href=url; link.download=safeFilename(id); document.body.append(link); link.click(); link.remove();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  } catch(error) { if (runGate.accepts(epoch)) pageError(`Could not export receipt: ${errorMessage(error)}`); }
  finally { updateControls(); }
}
async function replayReceipt() {
  const file=$("receipt-file").files[0]; if (!file || state.replayBusy) return;
  const epoch=replayGate.next(); const cap=state.bootstrap.limits.max_body_bytes || 131072;
  if (file.size>4*cap) { $("replay-status").textContent=`Receipt file is far larger than the request limit (${cap} bytes for the compact JSON envelope).`; return; }
  state.replayBusy=true; updateControls(); $("replay-status").textContent="Reading and submitting the receipt for backend replay…";
  try {
    const receipt=JSON.parse(await file.text());
    if (!replayGate.accepts(epoch)) return;
    if (!receipt || Array.isArray(receipt) || typeof receipt!=="object") throw new Error("The receipt must be a JSON object.");
    if (new TextEncoder().encode(JSON.stringify({receipt})).length>cap) throw new Error("The wrapped receipt exceeds the backend request limit.");
    const result=await api("/api/replay",{method:"POST",body:{receipt}});
    if (!replayGate.accepts(epoch)) return;
    $("replay-output").textContent=jsonText(result);
    $("replay-status").textContent=`${result.outcome || "Response"}: ${result.reason || "Inspect the replay response for its exact scope."}`;
  } catch(error) { if (replayGate.accepts(epoch)) { $("replay-status").textContent=`Replay not established: ${errorMessage(error)}`; $("replay-output").textContent="No successful replay response."; } }
  finally { if (replayGate.accepts(epoch)) { state.replayBusy=false; updateControls(); } }
}
async function runRecipeExample(id) {
  if (!recipeExample(state.bootstrap,id)) return;
  const epoch=recipeGate.next();
  $("recipe-example-details").open=true;
  $("recipe-example-status").textContent="Running the fixed bounded example against its independent reference…";
  $("recipe-example-output").textContent="No result for this request yet.";
  try {
    const result=await api("/api/recipe-example",{method:"POST",body:{id}});
    if (!recipeGate.accepts(epoch)) return;
    if (result.id!==id) throw new Error("Recipe response does not match the selected entry.");
    $("recipe-example-status").textContent=`${result.status || "Response"}: one fixed example only; not exhaustive proof, synthesis admission or speed evidence.`;
    $("recipe-example-output").textContent=jsonText(result);
  } catch(error) {
    if (!recipeGate.accepts(epoch)) return;
    $("recipe-example-status").textContent=`No example agreement established: ${errorMessage(error)}`;
    $("recipe-example-output").textContent="No successful result.";
  }
}
function renderCatalogue() {
  const query=$("catalogue-filter").value.trim().toLowerCase();
  const items=state.bootstrap.catalogue.filter(item=>jsonText(item).toLowerCase().includes(query));
  $("catalogue-count").textContent=`${items.length} of ${state.bootstrap.catalogue.length} catalogue entries. Proposal evidence is distinct from this prototype’s executable search grammar.`;
  const cards=items.map(item=>{
    const card=element("article","catalogue-card");
    card.append(element("h3",null,item.title || item.name || item.id),badge(item.status || "proposal"));
    card.append(element("p",null,item.description || "Inspect the metadata for this proposal’s scope."));
    if (item.requires?.length) card.append(element("p",null,`Requires: ${item.requires.join(", ")}`));
    else card.append(element("p",null,"Requirements not yet normalized; see the source contract."));
    const runnable=recipeExample(state.bootstrap,item.id);
    if (runnable) {
      const button=element("button","button secondary","Run fixed example");
      button.type="button"; button.addEventListener("click",()=>runRecipeExample(item.id));
      card.append(button,element("p",null,"Example executable; not automatically a compositional synthesis rule."));
    }
    card.append(element("p",null,item.executable_in_prototype?"Available in this prototype’s executable subset.":(runnable?"Fixed example available. Not admitted to the composition grammar.":"Metadata only. No executable example registered.")));
    const details=element("details","detail-block"); details.append(element("summary",null,"Contract and provenance"),element("pre",null,jsonText(item))); card.append(details); return card;
  });
  $("catalogue-list").replaceChildren(...(cards.length?cards:[element("p","helper","No catalogue entries match this filter.")]));
}
async function loadWorkloadReport() {
  const epoch=workloadGate.next(); workloadReport=null;
  $("export-workload").disabled=true;
  $("workload-status").textContent="Loading source-checked workload evidence…";
  $("workload-output").textContent="No current report.";
  try {
    const report=checkedWorkloadReport(await api("/api/workload-report"));
    if (!workloadGate.accepts(epoch)) return;
    workloadReport=report;
    $("workload-status").textContent="Source-bound workload report loaded. Each goal has its own finite-domain case count; workload cases below are separate experiments. Operation vectors and Pareto sets are not CPU timings or a universal ranking.";
    $("workload-output").textContent=jsonText(report);
    $("export-workload").disabled=false;
  } catch(error) {
    if (!workloadGate.accepts(epoch)) return;
    $("workload-status").textContent=`Report unavailable: ${errorMessage(error)} No current workload evidence is displayed.`;
  }
}
function exportWorkloadReport() {
  if (!workloadReport) return;
  const url=URL.createObjectURL(new Blob([jsonText(workloadReport)+"\n"],{type:"application/json"}));
  const link=element("a"); link.href=url; link.download="zenofcis-workload-report.json";
  document.body.append(link); link.click(); link.remove(); setTimeout(()=>URL.revokeObjectURL(url),1000);
}
const catalogueGate = new EpochGate();
const UNIFIED_PAGE = 30;
const unified = {view:null, ids:null, explanations:null, limit:UNIFIED_PAGE, syllabus:""};
const KIND_ORDER = ["family","kernel","idiom","palette","recipe","goal","operator"];
const KIND_LABEL = {goal:"Goal", operator:"Operator", recipe:"Recipe", family:"Family", kernel:"Kernel", idiom:"Idiom", palette:"Palette"};
const KIND_PLURAL = {goal:"Goals", operator:"Operators", recipe:"Recipes", family:"Families", kernel:"Kernels", idiom:"Idioms", palette:"Palettes"};
const EVIDENCE_LABEL = {"finite-checked":"Finite check", "example-agreement":"Example agreed", "solver-proved":"Solver check", "decoded-machine-checked":"Machine check", "abi-qualified":"ABI gate", "native-tested":"Native run", "measured":"Measured", "refuted":"Refuted", "not-established":"Not established", "stale":"Stale", "component-only":"Component"};
// Mirrors catalogue.STRONG and catalogue.ESTABLISHED: only these items can count toward syllabus coverage, and only from entries with no failed established item.
const STRONG_EVIDENCE = new Set(["finite-checked","solver-proved","decoded-machine-checked"]);
const ESTABLISHED_BASIS = new Set(["rechecked-now","bound-record"]);
const BASIS_LABEL = {"rechecked-now":"rechecked now", "bound-record":"bound record, verified now", "recorded":"recorded observation", "declared":"declared"};
function evidenceClass(item) {
  if (item.state==="stale" || item.state==="not-established") return "evidence open";
  if (item.state==="refuted") return "evidence refuted";
  if (STRONG_EVIDENCE.has(item.state) && ESTABLISHED_BASIS.has(item.basis)) return "evidence strong";
  return `evidence${item.basis==="recorded"?" recorded":""}`;
}
function evidenceChip(item) {
  const chip=element("span",evidenceClass(item),EVIDENCE_LABEL[item.state] || verdictLabel(item.state));
  // The basis is spoken as part of the chip, not left to a hover title that keyboards and screen readers miss.
  chip.append(element("span","visually-hidden",`, ${BASIS_LABEL[item.basis] || item.basis}`));
  chip.title=`${BASIS_LABEL[item.basis] || item.basis}: ${item.scope}${item.reason?` (${item.reason})`:""}`;
  return chip;
}
const COVERAGE_LABEL = {"checked":"checked", "example-only":"example only", "missing":"missing"};
function tallyItem(label,value,wide=false) {
  const group=element("div",wide?"tally-wide":null);
  group.append(element("dt",null,label),element("dd",null,String(value)));
  return group;
}
function renderUnifiedSummary(view) {
  const summary=view.summary;
  const items=[tallyItem("Entries",summary.entries)];
  for (const kind of KIND_ORDER) if (summary.by_kind[kind]) items.push(tallyItem(KIND_PLURAL[kind],summary.by_kind[kind]));
  const x86=summary.by_target["kernel:TargetX86_64"] || 0, rv64=summary.by_target["kernel:TargetRV64I"] || 0;
  if (x86) items.push(tallyItem("x86-64 kernels",x86));
  if (rv64) items.push(tallyItem("RV64I kernels",rv64));
  items.push(tallyItem("Syllabus",`${summary.coverage_totals.checked || 0} of ${summary.denominator} checked`,true));
  const basis=summary.by_basis || {};
  items.push(tallyItem("Checks rerun now",basis["rechecked-now"] || 0),tallyItem("Records verified now",basis["bound-record"] || 0));
  const open=(summary.by_evidence_state["stale"] || 0)+(summary.by_evidence_state["not-established"] || 0);
  if (open) items.push(tallyItem("Stale or open",open,true));
  $("unified-summary").replaceChildren(...items);
}
function inspectProblem(problem) {
  const entries=problem.entries.length ? `${problem.entries.length} ${problem.entries.length===1?"entry":"entries"}: ${problem.entries.slice(0,4).join(", ")}${problem.entries.length>4?", and more":""}` : "no entry yet";
  $("matrix-inspector").textContent=`${problem.section} ${problem.problem}. ${verdictLabel(COVERAGE_LABEL[problem.status])}; ${entries}.`;
}
function renderCoverage(view) {
  $("unified-coverage-note").textContent=`${view.coverage.denominator} problems from ${view.coverage.citation} A cell is checked when a tagged entry has finite, solver or machine evidence for its own scope, established during this load: rechecked now, or a record whose binding to the current bytes was verified now. An entry with any refuted, not established or stale check from this load counts for nothing (a negative control's expected refutation excepted). That does not mean the whole problem is solved.`;
  const categories=[];
  for (const problem of view.coverage.problems) if (!categories.includes(problem.category)) categories.push(problem.category);
  const rows=categories.map(category=>{
    const counts=view.coverage.by_category[category];
    const row=element("div","matrix-row");
    const label=element("div","matrix-label");
    const total=counts.checked+counts["example-only"]+counts.missing;
    label.append(element("strong",null,category),element("span",null,`${counts.checked} of ${total} checked${counts["example-only"]?`, ${counts["example-only"]} example only`:""}`));
    const cells=element("div","matrix-cells");
    for (const problem of view.coverage.problems.filter(item=>item.category===category)) {
      const cell=element("button",`cell cell-${problem.status}`,problem.section);
      cell.type="button";
      cell.setAttribute?.("aria-label",`${problem.section} ${problem.problem}: ${COVERAGE_LABEL[problem.status]}, ${problem.entries.length} entries`);
      cell.setAttribute?.("aria-pressed",String(unified.syllabus===problem.id));
      cell.addEventListener("mouseenter",()=>inspectProblem(problem));
      cell.addEventListener("focus",()=>inspectProblem(problem));
      cell.addEventListener("click",()=>{
        unified.syllabus=unified.syllabus===problem.id?"":problem.id; resetUnifiedLimit();
        renderCoverage(view); renderUnified(); inspectProblem(problem);
      });
      cells.append(cell);
    }
    row.append(label,cells); return row;
  });
  $("unified-coverage").replaceChildren(...rows);
}
function entryFact(row) {
  const contract=row.contract || {}, links=row.links || {};
  if (row.kind==="kernel" && contract.cost) return `${contract.cost.bytes} bytes, ${contract.cost.instructions} instructions on ${String(contract.target).startsWith("x86_64")?"x86-64":"RV64I"}`;
  if (row.kind==="family" && Number.isSafeInteger(links.case_count)) return `${links.case_count.toLocaleString("en")} cases, ${(links.mutants || []).length} mutants`;
  if (row.kind==="idiom" && contract.family) return `${contract.expected==="refuted"?"Negative control in ":""}${contract.family}`;
  if (row.kind==="palette" && Number.isSafeInteger(links.measured_problems)) return `Reached the library cost on ${links.reached} of ${links.measured_problems}`;
  if (row.kind==="goal" && Number.isSafeInteger(contract.domain?.case_count)) return `${contract.domain.case_count.toLocaleString("en")} cases`;
  return "";
}
function unifiedEntry(row) {
  const item=element("li","entry");
  item.append(element("span","entry-kind",KIND_LABEL[row.kind] || row.kind));
  const head=element("div","entry-head");
  head.append(element("h3",null,row.title || row.id),element("span","mono entry-id",row.id));
  item.append(head);
  if (row.summary) item.append(element("p","entry-summary",row.summary));
  if (unified.explanations?.has(row.id)) item.append(element("p","note",`Classes: ${Object.entries(unified.explanations.get(row.id)).map(([name,how])=>`${name} (${how})`).join(", ")}`));
  const meta=element("div","entry-meta");
  for (const evidence of row.evidence) meta.append(evidenceChip(evidence));
  const fact=entryFact(row);
  if (fact) meta.append(element("span","entry-fact",fact));
  if (row.syllabus.length) meta.append(element("span","syllabus-ref",`Syllabus ${row.syllabus.map(id=>id.replace(/^adm2-/,"")).join(", ")}`));
  item.append(meta);
  const details=element("details","disclosure");
  const evidence=row.evidence.map(e=>`${EVIDENCE_LABEL[e.state] || e.state} (${BASIS_LABEL[e.basis] || e.basis}): ${e.scope}${e.reason?`\n  reason: ${e.reason}`:""}${e.recheck?`\n  recheck: ${e.recheck.join(" ")}`:""}`).join("\n");
  const further=(row.further_checks || []).map(f=>`${f.name}: ${f.command.join(" ")}\n  ${f.scope}`).join("\n");
  details.append(element("summary",null,"Evidence, further checks and contract"),
    element("pre",null,`${evidence}${further?`\n\nFurther checks, not run in this listing:\n${further}`:""}\n\n${jsonText({contract:row.contract,links:row.links,sources:row.sources,dedup:row.dedup,ontology_classes:row.ontology_classes})}`));
  item.append(details); return item;
}
function renderUnified() {
  if (!unified.view) return;
  const rows=filterCatalogue(unified.view.entries,{kind:$("unified-kind").value,text:$("unified-filter").value,ids:unified.ids,syllabus:unified.syllabus})
    .sort((left,right)=>KIND_ORDER.indexOf(left.kind)-KIND_ORDER.indexOf(right.kind));
  const shown=rows.slice(0,unified.limit);
  const filters=[];
  if (unified.ids) filters.push("matching the ZAL classification");
  if (unified.syllabus) filters.push(`tagged ${unified.syllabus.replace(/^adm2-/,"")}`);
  $("unified-status").textContent=`${rows.length} of ${unified.view.entries.length} entries${filters.length?` ${filters.join(" and ")}`:""}${rows.length>shown.length?`; showing ${shown.length}`:""}.`;
  $("unified-list").replaceChildren(...shown.map(unifiedEntry));
  $("unified-more").hidden=rows.length<=shown.length;
}
function resetUnifiedLimit() { unified.limit=UNIFIED_PAGE; }
async function loadUnifiedCatalogue() {
  const epoch=catalogueGate.next();
  $("unified-status").textContent="Rechecking the catalogue now: kernels are rechecked by the machine-code tool and recorded checks are bound to the current bytes. This takes a few seconds.";
  try {
    const view=checkedCatalogueView(await api("/api/catalogue"));
    if (!catalogueGate.accepts(epoch)) return;
    unified.view=view; unified.ids=null; unified.explanations=null; unified.syllabus=""; resetUnifiedLimit();
    const kinds=KIND_ORDER.filter(kind=>view.summary.by_kind[kind]);
    $("unified-kind").replaceChildren(element("option",null,"All kinds"),...kinds.map(kind=>{const option=element("option",null,`${KIND_PLURAL[kind]} (${view.summary.by_kind[kind]})`);option.value=kind;return option;}));
    $("unified-kind").firstChild.value="";
    renderUnifiedSummary(view); renderCoverage(view); renderUnified();
    for (const id of ["unified-kind","unified-filter","unified-classes","unified-query","unified-clear"]) $(id).disabled=false;
  } catch(error) {
    if (!catalogueGate.accepts(epoch)) return;
    unified.view=null;
    $("unified-status").textContent=`The catalogue could not be loaded: ${errorMessage(error)}`;
    $("unified-list").replaceChildren();
  }
}
async function queryUnifiedCatalogue() {
  if (!unified.view) return;
  let classes;
  try { classes=parseClassList($("unified-classes").value); } catch(error) { $("unified-status").textContent=errorMessage(error); return; }
  const epoch=catalogueGate.next();
  $("unified-status").textContent="Classifying with the in-tree ZAL ontology classifier.";
  try {
    const result=await api("/api/catalogue-query",{method:"POST",body:{classes,kind:$("unified-kind").value || null}});
    if (!catalogueGate.accepts(epoch)) return;
    unified.ids=new Set(result.matches.map(match=>match.id));
    unified.explanations=new Map(result.matches.map(match=>[match.id,match.explanation]));
    resetUnifiedLimit(); renderUnified();
    if (result.unknown_classes.length) $("unified-status").textContent+=` Unknown class names: ${result.unknown_classes.join(", ")}. Nothing can be derived for them.`;
  } catch(error) {
    if (!catalogueGate.accepts(epoch)) return;
    $("unified-status").textContent=`Classification refused: ${errorMessage(error)}`;
  }
}
function clearUnifiedQuery() {
  catalogueGate.next(); unified.ids=null; unified.explanations=null; unified.syllabus="";
  $("unified-classes").value=""; $("unified-filter").value=""; $("unified-kind").value="";
  resetUnifiedLimit(); if (unified.view) renderCoverage(unified.view); renderUnified();
}
const VIEWS=["workbench","catalogue","evidence"];
function showView(name) {
  const view=VIEWS.includes(name)?name:"workbench";
  for (const item of VIEWS) {
    $(`view-${item}`).hidden=item!==view;
    const link=$(`nav-${item}`);
    if (item===view) link.setAttribute?.("aria-current","page"); else link.removeAttribute?.("aria-current");
  }
  return view;
}
function hashView() { return (globalThis.location?.hash || "").replace(/^#/,""); }
async function initialize() {
  try {
    const data=await api("/api/bootstrap");
    if (!data || !Array.isArray(data.examples) || !data.examples.length || !Array.isArray(data.catalogue) || !Array.isArray(data.candidates) || typeof data.csrf_token!=="string" || !Number.isSafeInteger(data.limits?.max_candidates)) throw new Error("The local bootstrap response is incomplete. No controls were enabled.");
    state.bootstrap=data;
    if (data.search_comparison) {
      $("comparison-depth").disabled=false;
      $("comparison-depth").max=String(data.search_comparison.max_depth);
      $("comparison-receipt-file").disabled=false;
    }
    $("example-select").replaceChildren(...data.examples.map(item=>{const option=element("option",null,item.title);option.value=item.id;return option;}));
    $("candidate-select").replaceChildren(element("option",null,"Search all available candidates")); $("candidate-select").firstChild.value="";
    for (const item of data.candidates) {const option=element("option",null,item.title || item.id);option.value=item.id;$("candidate-select").append(option);}
    $("candidate-budget").max=String(data.limits.max_candidates); $("candidate-budget").value=String(Math.min(data.limits.default_max_candidates || data.limits.default_candidates || 12,data.limits.max_candidates));
    for (const id of ["example-select","load-example","zal-source","candidate-select","candidate-budget","receipt-file","catalogue-filter","load-workload"]) $(id).disabled=false;
    if (Array.isArray(data.scope)) renderScope(data.scope);
    $("connection-status").textContent="Local backend connected"; $("connection-status").className="connection connected";
    renderCatalogue(); loadExample(); loadUnifiedCatalogue();
  } catch(error) {
    $("connection-status").textContent="Local backend unavailable"; $("connection-status").className="connection offline";
    pageError(`Could not initialize the workbench: ${errorMessage(error)} Start the supplied local server, then reload this page.`);
  }
}
$("load-example").addEventListener("click",loadExample);
$("example-select").addEventListener("change",()=>{
  clearComparison();
  clearRun("Example selection changed. Load it before starting another search.");
  state.exampleId=null; $("source-state").textContent="Selection changed; press Load to replace the editor."; updateControls();
});
$("zal-source").addEventListener("input",()=>{clearComparison();clearRun("Source edited. Previous results no longer apply to this editor state.");$("source-state").textContent="Edited source; not checked.";});
$("candidate-select").addEventListener("change",()=>clearRun("Search settings changed. Run a new bounded check."));
$("candidate-budget").addEventListener("input",()=>clearRun("Search settings changed. Run a new bounded check."));
$("start-search").addEventListener("click",startSearch);
$("cancel-search").addEventListener("click",cancelSearch);
$("export-evidence").addEventListener("click",exportEvidence);
$("catalogue-filter").addEventListener("input",renderCatalogue);
$("receipt-file").addEventListener("change",()=>{replayGate.next();state.replayBusy=false;$("replay-status").textContent="Receipt selection changed. No replay has been established.";$("replay-output").textContent="No replay run for this selection.";updateControls();});
$("replay-receipt").addEventListener("click",replayReceipt);
$("load-workload").addEventListener("click",loadWorkloadReport);
$("export-workload").addEventListener("click",exportWorkloadReport);
$("comparison-depth").addEventListener("input",()=>clearComparison("Depth changed; previous cache scope and evidence no longer apply."));
$("start-comparison").addEventListener("click",startComparison);
$("cancel-comparison").addEventListener("click",cancelComparison);
$("export-comparison").addEventListener("click",exportComparison);
$("replay-comparison").addEventListener("click",replayComparison);
$("unified-kind").addEventListener("change",()=>{resetUnifiedLimit();renderUnified();});
$("unified-filter").addEventListener("input",()=>{resetUnifiedLimit();renderUnified();});
globalThis.addEventListener?.("hashchange",()=>{ if (VIEWS.includes(hashView())) { showView(hashView()); globalThis.scrollTo?.(0,0); } });
showView(hashView());
$("unified-more").addEventListener("click",()=>{unified.limit+=UNIFIED_PAGE*2;renderUnified();});
$("unified-query").addEventListener("click",queryUnifiedCatalogue);
$("unified-clear").addEventListener("click",clearUnifiedQuery);
$("comparison-receipt-file").addEventListener("change",()=>{
  comparisonReplayGate.next(); comparison.replayBusy=false;
  $("comparison-replay-status").textContent="Receipt selection changed. No replay established.";
  $("comparison-replay-output").textContent="No replay response for this selection."; updateControls();
});
initialize();

function clearComparison(message="No comparison run for the current source.") {
  const oldId=comparison.jobId;
  const shouldCancel=oldId && (!comparison.job || !TERMINAL.has(comparison.job.status));
  comparisonGate.next(); comparison.poll?.abort(); comparison.poll=null;
  Object.assign(comparison,{jobId:null,job:null,busy:false,sourceSnapshot:null,goalSnapshot:null,depthSnapshot:null});
  $("comparison-status").textContent=message;
  $("comparison-preservation").textContent="No baseline preservation claim established.";
  $("comparison-modes").replaceChildren();
  $("comparison-context").textContent="No current comparison context.";
  $("comparison-output").textContent="No current comparison result.";
  updateControls();
  if (shouldCancel) api(`/api/jobs/${encodeURIComponent(oldId)}/cancel`,{method:"POST",body:{}}).catch(()=>{});
}
function renderComparison(result) {
  checkedComparison(result);
  if (result.goal!==comparison.goalSnapshot || result.max_depth!==comparison.depthSnapshot) throw new Error("Comparison response does not match the requested goal and depth.");
  $("comparison-context").textContent=jsonText({goal:result.goal,max_depth:result.max_depth,context:result.context,scope:result.scope});
  $("comparison-output").textContent=jsonText(result);
  $("comparison-preservation").textContent=result.valid_set_preserved
    ? "All three reported qualified candidate sets exactly match the basic-types baseline within this source, grammar, goal, domain and depth. This is bounded valid-set preservation, not universal completeness."
    : "VALID-SET PRESERVATION FAILED: the reported modes do not have the same qualified candidate set. Do not treat this comparison as a sound pruning result.";
  $("comparison-modes").replaceChildren(...result.modes.map(mode=>{
    const card=element("article","catalogue-card");
    card.append(element("h3",null,comparisonModeLabel(mode.mode)),element("p",null,`${mode.qualified_candidate_ids.length} qualified compositions, unranked.`));
    const qualified=element("details","detail-block");
    qualified.append(element("summary",null,"Exact qualified candidate IDs"),element("pre",null,jsonText(mode.qualified_candidate_ids)));card.append(qualified);
    card.append(element("h4",null,"Search work counters · not runtime"));
    card.append(element("pre","comparison-counts",jsonText(mode.counts ?? {status:"Counters not supplied; no saving inferred."})));
    card.append(element("p","helper","Cold learning includes finding/checking evidence; warm replay rechecks cached evidence. Keep these costs separate. Fewer candidate checks alone do not establish faster synthesis or faster generated algorithms."));
    const checked=element("details","detail-block");
    checked.append(element("summary",null,"Complete candidates: semantic outcomes, not pruning"));
    for (const candidate of mode.candidates || []) {
      const row=element("article","candidate-card");row.append(badge(candidate.outcome || "unknown"),element("p","mono",candidate.id),element("pre",null,jsonText(candidate)));checked.append(row);
    }
    if (!mode.candidates?.length) checked.append(element("p",null,"No complete candidate checks reported in this arm."));
    card.append(checked);
    const prunes=element("details","detail-block");
    prunes.append(element("summary",null,"Pruned prefixes: certification, guards and witnesses"));
    for (const item of mode.pruned_prefixes || []) {
      const detail=element("article","candidate-card");
      detail.append(badge(item.outcome || item.status || "reported pruning"),element("pre",null,jsonText(item)));
      prunes.append(detail);
    }
    if (!mode.pruned_prefixes?.length) prunes.append(element("p",null,"No pruned prefixes reported for this mode."));
    card.append(prunes);
    const states=element("details","detail-block");states.append(element("summary",null,"Partial-state explanations and obligations"),element("pre",null,jsonText(mode.partial_states || [])));card.append(states);
    return card;
  }));
}
function renderComparisonJob(job) {
  if (!job || job.job_id!==comparison.jobId || !["queued","running","completed","cancelled","failed"].includes(job.status)) throw new Error("Unexpected comparison job response; completion not established.");
  if (job.result) renderComparison(job.result);
  comparison.job=job;
  const messages={queued:"Comparison queued by backend.",running:"Comparison running. No invented progress or speed estimate.",completed:"Comparison completed. Inspect exact bounded sets, cache scope and separated work counters below.",cancelled:"Backend confirmed comparison cancellation. No completed comparison claimed.",failed:"Comparison failed. A tool failure is not a semantic refutation."};
  $("comparison-status").textContent=job.status==="failed" ? `${messages.failed}${job.error?` Reported error: ${job.error}`:""}` : messages[job.status];
  if (TERMINAL.has(job.status)) { comparison.busy=false; comparison.poll?.abort(); comparison.poll=null; }
  updateControls();
}
async function pollComparison(id,epoch) {
  const controller=new AbortController();comparison.poll=controller;
  try {
    while (comparisonGate.accepts(epoch) && comparison.jobId===id) {
      const job=await api(`/api/jobs/${encodeURIComponent(id)}`,{signal:controller.signal});
      if (!comparisonGate.accepts(epoch) || comparison.jobId!==id) return;
      renderComparisonJob(job);
      if (TERMINAL.has(job.status)) return;
      await new Promise(resolve=>setTimeout(resolve,180));
    }
  } catch(error) {
    if (error.name==="AbortError" || !comparisonGate.accepts(epoch)) return;
    comparison.busy=false;
    $("comparison-status").textContent=`Comparison status unavailable: ${errorMessage(error)} No completion established. Retry or edit to invalidate.`;
    updateControls();
  }
}
async function startComparison() {
  if (comparison.busy || !state.bootstrap?.search_comparison || !state.exampleId) return;
  let depth;
  try { depth=checkedBudget($("comparison-depth").value,state.bootstrap.search_comparison.maximum_depths?.[state.exampleId] || state.bootstrap.search_comparison.max_depth); }
  catch(error) { pageError(`Invalid composition depth: ${errorMessage(error)}`);return; }
  const source=$("zal-source").value;
  const cap=state.bootstrap.limits.max_zal_bytes || 16384;
  if (new TextEncoder().encode(source).length>cap) { pageError(`ZAL source exceeds the ${cap}-byte limit.`);return; }
  clearComparison();const epoch=comparisonGate.next();
  comparison.busy=true;comparison.sourceSnapshot=source;comparison.goalSnapshot=state.exampleId;comparison.depthSnapshot=depth;updateControls();pageError("");
  $("comparison-status").textContent="Submitting the three-mode comparison. No result yet.";
  try {
    const job=await api("/api/search-comparisons",{method:"POST",body:{example_id:state.exampleId,zal_source:source,max_depth:depth}});
    if (!comparisonGate.accepts(epoch)) {
      if (job.job_id) api(`/api/jobs/${encodeURIComponent(job.job_id)}/cancel`,{method:"POST",body:{}}).catch(()=>{});
      return;
    }
    comparison.jobId=job.job_id;renderComparisonJob(job);
    if (!TERMINAL.has(job.status)) pollComparison(job.job_id,epoch);
  } catch(error) {
    if (!comparisonGate.accepts(epoch)) return;
    comparison.busy=false;$("comparison-status").textContent=`Comparison not established: ${errorMessage(error)}`;updateControls();
  }
}
async function cancelComparison() {
  if (!comparison.busy || !comparison.jobId) return;
  const id=comparison.jobId,epoch=comparisonGate.next();comparison.poll?.abort();comparison.poll=null;
  $("cancel-comparison").disabled=true;$("comparison-status").textContent="Cancellation requested; awaiting backend confirmation.";
  try {
    const job=await api(`/api/jobs/${encodeURIComponent(id)}/cancel`,{method:"POST",body:{}});
    if (!comparisonGate.accepts(epoch) || comparison.jobId!==id) return;
    renderComparisonJob(job);
    if (!TERMINAL.has(job.status)) pollComparison(id,epoch);
  } catch(error) {
    if (!comparisonGate.accepts(epoch)) return;
    $("comparison-status").textContent=`Cancellation not confirmed: ${errorMessage(error)}`;updateControls();pollComparison(id,epoch);
  }
}
async function exportComparison() {
  if (!canExport(comparison.job,comparison.jobId,$("zal-source").value===comparison.sourceSnapshot)) return;
  const id=comparison.jobId,epoch=comparisonGate.current();$("export-comparison").disabled=true;
  try {
    const receipt=await api(`/api/jobs/${encodeURIComponent(id)}/export`);
    if (!comparisonGate.accepts(epoch) || !canExport(comparison.job,id,$("zal-source").value===comparison.sourceSnapshot)) return;
    const url=URL.createObjectURL(new Blob([jsonText(receipt)+"\n"],{type:"application/json"}));
    const link=element("a");link.href=url;link.download=`comparison-${safeFilename(id)}`;document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
  } catch(error) { if (comparisonGate.accepts(epoch)) pageError(`Comparison export failed: ${errorMessage(error)}`); }
  finally { updateControls(); }
}
async function replayComparison() {
  const file=$("comparison-receipt-file").files[0];if (!file || comparison.replayBusy) return;
  const epoch=comparisonReplayGate.next(),cap=state.bootstrap.limits.max_body_bytes || 131072;
  $("comparison-replay-output").textContent="No replay response for this request.";
  if (file.size>4*cap) { $("comparison-replay-status").textContent=`Comparison receipt file is far larger than the request limit (${cap} bytes for the compact JSON envelope).`;return; }
  comparison.replayBusy=true;updateControls();$("comparison-replay-status").textContent="Replaying bounded comparison evidence…";
  try {
    const receipt=JSON.parse(await file.text());
    if (!comparisonReplayGate.accepts(epoch)) return;
    if (!receipt || Array.isArray(receipt) || typeof receipt!=="object") throw new Error("Receipt must be a JSON object.");
    if (new TextEncoder().encode(JSON.stringify({receipt})).length>cap) throw new Error("Wrapped receipt exceeds the backend request limit.");
    const result=await api("/api/search-replay",{method:"POST",body:{receipt}});
    if (!comparisonReplayGate.accepts(epoch)) return;
    $("comparison-replay-output").textContent=jsonText(result);
    $("comparison-replay-status").textContent=`${result.outcome || "Response"}: ${result.reason || "Read exact replay scope. No invalid cache is accepted by this view."}`;
  } catch(error) {
    if (comparisonReplayGate.accepts(epoch)) { $("comparison-replay-status").textContent=`Comparison replay not established: ${errorMessage(error)}`;$("comparison-replay-output").textContent="No successful replay response."; }
  } finally { if (comparisonReplayGate.accepts(epoch)) { comparison.replayBusy=false;updateControls(); } }
}
