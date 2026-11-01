import {EpochGate, TERMINAL, statusClass, checkedBudget, canExport, checkedProgress, safeFilename, goalMetadata, counterexampleExplanation, recipeExample, selectionSummary, checkedWorkloadReport, checkedComparison, comparisonModeLabel, CATALOGUE_KINDS, checkedCatalogueView, filterCatalogue, parseClassList, verdictLabel, gradeOf, checkedDefectLog, defectGuardNote, checkedReading, layoutDiagramPanel, fitDiagram} from "./state.js";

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
  $("zal-source").value=example.zal_source; request.preciseEdited=false;
  $("example-description").textContent=example.description || "";
  $("source-state").textContent=`Loaded ${example.title}. Not checked yet.`;
  pageError(""); updateControls();
  refreshReading();
}

// Request views. Questions, the plain reading, the drawing and Precise English all read or write the one exact
// statement under Notation; the server parses every statement again, and a search classifies it with the bound
// frontend, so none of these views decides a route by itself.
const readingGate = new EpochGate();
const composeGate = new EpochGate();
const TABS = ["questions","reading","diagram","notation"];
const TAB_HINT = {
  questions:"Answer in plain terms; the exact ZAL statement is written for you.",
  reading:"What the statement says and what follows from it, in plain sentences.",
  diagram:"The same reasoning drawn: what is stated, then what follows and from what.",
  notation:"The exact statement the checker reads. The other views read and write this text.",
};
const request = {view:null, timer:null, inputs:null, answers:null, preciseEdited:false};
const capitalise = text => String(text).charAt(0).toUpperCase()+String(text).slice(1);
function selectTab(name, focus=false) {
  for (const tab of TABS) {
    const selected=tab===name, button=$(`tab-${tab}`);
    button.setAttribute?.("aria-selected",String(selected));
    button.tabIndex=selected?0:-1;
    $(`panel-${tab}`).hidden=!selected;
    if (selected && focus) button.focus();
  }
  $("say-hint").textContent=TAB_HINT[name];
  // A hidden drawing has no width to fit, so it is laid out again once it is shown.
  if (name==="diagram" && request.view) renderDiagrams(request.view.diagram,request.view.plain);
}
function tabKeys(event) {
  const index=Math.max(0,TABS.findIndex(tab=>$(`tab-${tab}`).getAttribute?.("aria-selected")==="true"));
  const move={ArrowRight:1, ArrowLeft:-1, Home:-index, End:TABS.length-1-index}[event.key];
  if (move===undefined) return;
  event.preventDefault();
  selectTab(TABS[(index+move+TABS.length)%TABS.length],true);
}
function goalTitle(goal) { return state.bootstrap?.examples.find(item=>item.id===goal)?.title || goal; }
function routeLine(route, routesTo) {
  if (!route) { $("route-line").replaceChildren(); return; }
  if (route.status==="routed") {
    $("route-line").replaceChildren(element("span","status-badge positive","Routes"),
      element("span","route-text",` to ${goalTitle(route.goal)}. The classifier derives every class this goal needs.`));
    return;
  }
  const parts=[element("span","status-badge caution","Does not route"),element("span","route-text",` to ${goalTitle(route.goal)}: ${route.reason}`)];
  for (const goal of (routesTo || []).filter(goal=>goal!==route.goal)) {
    const button=element("button","button small",`Switch to ${goalTitle(goal)}`);
    button.type="button"; button.addEventListener("click",()=>switchGoal(goal));
    parts.push(button);
  }
  $("route-line").replaceChildren(...parts);
}
function renderQuestions(view) {
  request.inputs=[];
  if (!view) { $("question-list").replaceChildren(element("p","note","No questions for this goal.")); return; }
  const sets=view.questions.map(question=>{
    const set=element("fieldset","question");
    set.append(element("legend",null,question.ask));
    if (question.help) set.append(element("p","note",question.help));
    const answer=view.answers?.[question.id], inputs=[];
    for (const option of question.options) {
      const label=element("label","choice"), input=element("input");
      input.type=question.choose==="one"?"radio":"checkbox";
      input.name=`question-${question.id}`; input.value=option.id;
      input.checked=question.choose==="one" ? answer===option.id : Array.isArray(answer) && answer.includes(option.id);
      input.addEventListener("change",composeFromAnswers);
      label.append(input,element("span",null,option.label));
      set.append(label); inputs.push({option:option.id,input});
    }
    request.inputs.push({question:question.id,choose:question.choose,inputs});
    return set;
  });
  $("question-list").replaceChildren(...sets);
  $("question-status").textContent=view.answers ? "These answers state the current statement." :
    `The current statement says more than these questions can express (${view.unanswerable || "unknown reason"}). Choose answers to replace it, or edit it in Precise English or the notation.`;
}
function renderPlain(plain) {
  const blocks=plain.individuals.map(person=>{
    const block=element("div","reading-block");
    const stated=person.stated.map(item=>item.phrase);
    if (stated.length) {
      const said=element("p","said");
      said.append(element("strong",null,capitalise(person.phrase)),element("span",null,` ${stated.length===1?stated[0]:`${stated.slice(0,-1).join(", ")} and ${stated[stated.length-1]}`}.`));
      block.append(said);
    }
    person.links.forEach((link,index)=>block.append(element("p","said",`${stated.length || index ? "It" : capitalise(person.phrase)} ${link.phrase}.`)));
    for (const item of person.concluded) {
      const line=element("p","follows");
      line.append(element("span","so",stated.length || person.links.length ? "So it " : `So ${person.phrase} `),
        element("strong",null,item.phrase),
        element("span","because",`, because ${item.because.length===1?item.because[0]:`${item.because.slice(0,-1).join(", ")} and ${item.because[item.because.length-1]}`}`),
        element("code","rule",item.rule));
      line.title=`Rule ${item.rule}: ${item.rule_text}`;
      block.append(line);
    }
    if (!stated.length && !person.links.length && !person.concluded.length) block.append(element("p","note",`Nothing is stated or concluded about ${person.phrase}.`));
    return block;
  });
  $("plain-reading").replaceChildren(...blocks,...plain.notes.map(note=>element("p","notice error",note)),element("p","absence",plain.absence));
}
const SVG_NS="http://www.w3.org/2000/svg";
function svgNode(tag, attributes={}, text) {
  const node=document.createElementNS(SVG_NS,tag);
  for (const [name,value] of Object.entries(attributes)) node.setAttribute(name,String(value));
  if (text!==undefined) node.textContent=text;
  return node;
}
const NODE_WORD={individual:"Thing", stated:"Stated", link:"Stated link", external:"About something else", concluded:"Concluded"};
function renderDiagrams(diagram, plain) {
  if (typeof document.createElementNS!=="function") return;
  const texts=new Map(plain.individuals.map(person=>[person.individual,person.text]));
  const available=($("reading-diagram").clientWidth || 0)-30;  // the panel's padding and border
  const figures=diagram.panels.map((panel,index)=>{
    const layout=layoutDiagramPanel(panel,fitDiagram(panel.columns,available)), margin=10;
    const figure=element("figure","diagram-panel"), caption=element("figcaption",null,capitalise(panel.label));
    caption.id=`diagram-caption-${index}`;
    const width=layout.width+2*margin, height=layout.height+2*margin;
    const root=svgNode("svg",{viewBox:`${-margin} ${-margin} ${width} ${height}`,width,height,role:"img",class:"diagram-svg",
                              "aria-labelledby":`diagram-caption-${index} diagram-desc-${index}`});
    root.append(svgNode("desc",{id:`diagram-desc-${index}`},texts.get(panel.individual) || ""));
    const defs=svgNode("defs"), marker=svgNode("marker",{id:`diagram-arrow-${index}`,viewBox:"0 0 10 10",refX:9,refY:5,markerWidth:7,markerHeight:7,orient:"auto-start-reverse"});
    marker.append(svgNode("path",{d:"M 0 0 L 10 5 L 0 10 z",class:"arrow-head"})); defs.append(marker); root.append(defs);
    for (const edge of layout.edges) {
      const path=svgNode("path",{d:edge.path,class:`edge edge-${edge.kind}`,...(edge.kind==="because"?{"marker-end":`url(#diagram-arrow-${index})`}:{})});
      if (edge.rule) path.append(svgNode("title",{},`Rule ${edge.rule}`));
      root.append(path);
    }
    for (const node of layout.nodes) {
      const group=svgNode("g",{class:`node node-${node.kind}`,transform:`translate(${node.x} ${node.y})`});
      group.append(svgNode("title",{},`${NODE_WORD[node.kind] || node.kind}: ${node.label}${node.rule?`, by rule ${node.rule}`:""}${node.statement?`, statement ${node.statement}`:""}`));
      group.append(svgNode("rect",{width:node.w,height:node.h,rx:node.kind==="individual"?16:6}));
      const text=svgNode("text",{x:12,y:24});
      node.lines.forEach((line,line_index)=>text.append(svgNode("tspan",{x:12,dy:line_index?16:0},line)));
      for (const line of node.ruleLines) text.append(svgNode("tspan",{x:12,dy:16,class:"rule-line"},line));
      group.append(text); root.append(group);
    }
    figure.append(caption,root);
    return figure;
  });
  $("reading-diagram").replaceChildren(...figures);
}
function renderReading(value, routesTo, {questions=true}={}) {
  request.view=value;
  if (questions) renderQuestions(value.questions);
  renderPlain(value.plain);
  // Sentences the person is writing are kept until they apply them or load a goal; a reading never replaces them.
  if (request.preciseEdited) $("precise-status").textContent="Your sentences are kept. The statement has changed since you began; Use this text replaces it with them.";
  else { $("precise-text").value=value.precise.text; $("precise-status").textContent=""; }
  $("precise-text").disabled=false; $("apply-precise").disabled=false;
  $("formula-text").textContent=value.formula?.text || "";
  $("formula-legend").replaceChildren(...Object.entries(value.formula?.legend || {}).flatMap(([symbol,meaning])=>[element("dt","mono",symbol),element("dd",null,meaning)]));
  renderDiagrams(value.diagram,value.plain);
  routeLine(value.route,routesTo);
}
function unreadable(error) {
  request.view=null;
  const message=`This statement cannot be read: ${errorMessage(error)}`;
  $("plain-reading").replaceChildren(element("p","note",message));
  $("reading-diagram").replaceChildren(element("p","note",message));
  $("question-status").textContent=message;
  $("route-line").replaceChildren(element("span","status-badge caution","Unreadable"),element("span","route-text"," Fix the notation, or answer the questions to write a new statement."));
}
function scheduleReading() { clearTimeout(request.timer); request.timer=setTimeout(refreshReading,400); }
async function refreshReading() {
  if (!state.exampleId) return;
  const epoch=readingGate.next(); composeGate.next();
  try {
    const value=checkedReading(await api("/api/zal-reading",{method:"POST",body:{example_id:state.exampleId,zal_source:$("zal-source").value}}));
    if (readingGate.accepts(epoch)) renderReading(value,null);
  } catch(error) {
    if (readingGate.accepts(epoch)) unreadable(error);
  }
}
function replaceSource(text, message) {
  $("zal-source").value=text;
  clearComparison(); clearRun("The statement changed. Previous results no longer apply.");
  $("source-state").textContent=message;
  updateControls();
}
function composeFromAnswers() {
  if (!state.exampleId || !request.inputs) return;
  const answers={};
  for (const {question,choose,inputs} of request.inputs) {
    const chosen=inputs.filter(item=>item.input.checked).map(item=>item.option);
    if (choose==="one" && chosen.length!==1) { $("question-status").textContent="Answer every question to write the statement."; return; }
    answers[question]=choose==="one" ? chosen[0] : chosen;
  }
  return composeAnswers(answers,{questions:false});
}
async function composeAnswers(answers, {questions}) {
  const epoch=composeGate.next(); readingGate.next();
  request.answers=answers;
  $("question-status").textContent="Writing the statement from your answers.";
  try {
    const result=await api("/api/zal-compose",{method:"POST",body:{example_id:state.exampleId,answers}});
    if (!composeGate.accepts(epoch)) return;
    const value=checkedReading(result.readings);
    replaceSource(result.zal_source,"Statement written from your answers; not checked.");
    renderReading(value,result.routes_to,{questions});
    $("question-status").textContent="The exact statement was written from these answers; it is under Notation.";
  } catch(error) {
    if (composeGate.accepts(epoch)) $("question-status").textContent=`The answers were refused: ${errorMessage(error)}`;
  }
}
function switchGoal(goal) {
  const answers=request.answers;
  $("example-select").value=goal;
  loadExample();
  if (answers) composeAnswers(answers,{questions:true});
}
async function applyPrecise() {
  if (!state.exampleId) return;
  const epoch=readingGate.next(); composeGate.next();
  const text=$("precise-text").value;
  $("precise-status").textContent="Reading your sentences.";
  try {
    const result=await api("/api/zal-precise",{method:"POST",body:{example_id:state.exampleId,text}});
    if (!readingGate.accepts(epoch)) return;
    const value=checkedReading(result.readings);
    replaceSource(result.zal_source,"Statement written from Precise English; not checked.");
    request.preciseEdited=$("precise-text").value!==text;  // sentences typed while these were read are kept
    renderReading(value,null);
    if (!request.preciseEdited) $("precise-status").textContent="Applied. The exact statement under Notation says the same.";
  } catch(error) {
    if (readingGate.accepts(epoch)) $("precise-status").textContent=`Not applied: ${errorMessage(error)}`;
  }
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
const unified = {view:null, loading:false, ids:null, explanations:null, limit:UNIFIED_PAGE, syllabus:"", gap:null};
const KIND_ORDER = ["family","kernel","idiom","palette","recipe","goal","operator"];
const KIND_LABEL = {goal:"Goal", operator:"Operator", recipe:"Recipe", family:"Family", kernel:"Kernel", idiom:"Idiom", palette:"Palette"};
const KIND_PLURAL = {goal:"Goals", operator:"Operators", recipe:"Recipes", family:"Families", kernel:"Kernels", idiom:"Idioms", palette:"Palettes"};
const EVIDENCE_LABEL = {"finite-checked":"Finite check", "example-agreement":"Example agreed", "solver-proved":"Solver check", "decoded-machine-checked":"Machine check", "abi-qualified":"ABI gate", "native-tested":"Native run", "vector-tested":"Vector test", "measured":"Measured", "refuted":"Refuted", "not-established":"Not established", "stale":"Stale", "component-only":"Component"};
// Mirrors catalogue.STRONG and catalogue.ESTABLISHED: only these items can count toward syllabus coverage, and only from entries whose own check did not fail and that no check refuted.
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
  $("unified-coverage-note").textContent=`${view.coverage.denominator} problems from ${view.coverage.citation} A cell is checked when a tagged entry has finite, solver or machine evidence for its own scope, established during this load: rechecked now, or a record whose binding to the current bytes was verified now. An entry counts for nothing when its own check from this load is refuted, not established or stale, or when any check from this load refuted it (a negative control's expected refutation excepted); a secondary check that is only stale or not established lowers its grade instead. That does not mean the whole problem is solved.`;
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
  meta.append(gradeMark(row));
  for (const evidence of row.evidence) meta.append(evidenceChip(evidence));
  const fact=entryFact(row);
  if (fact) meta.append(element("span","entry-fact",fact));
  if (row.syllabus.length) meta.append(element("span","syllabus-ref",`Syllabus ${row.syllabus.map(id=>id.replace(/^adm2-/,"")).join(", ")}`));
  item.append(meta);
  const details=element("details","disclosure");
  const evidence=row.evidence.map(e=>`${e.check ? `${e.check}, ` : ""}${EVIDENCE_LABEL[e.state] || e.state} (${BASIS_LABEL[e.basis] || e.basis}): ${e.scope}${e.controls?`\n  caught: ${e.controls.caught}${e.controls.of===null?"":` of ${e.controls.of}`} ${e.controls.what}`:""}${e.reason?`\n  reason: ${e.reason}`:""}${e.recheck?`\n  recheck: ${e.recheck.join(" ")}`:""}`).join("\n");
  const further=(row.further_checks || []).map(f=>`${f.name}: ${f.command.join(" ")}\n  ${f.scope}`).join("\n");
  details.append(element("summary",null,"Quality, evidence, further checks and contract"));
  if (row.quality) details.append(qualityDetail(row.quality));
  details.append(
    element("pre",null,`${evidence}${further?`\n\nFurther checks, not run in this listing:\n${further}`:""}\n\n${jsonText({contract:row.contract,links:row.links,sources:row.sources,dedup:row.dedup,ontology_classes:row.ontology_classes})}`));
  item.append(details); return item;
}
// Quality grades. A grade is read off the entry's own evidence by the server; the page only displays it.
const GRADE_LABEL = ["not established","example","checked","tested","assured"];
const CRITERION_LABEL = {"example":"Example agrees", "checked":"Checked", "can-fail":"Shown able to fail",
  "independent-reference":"Independent reference", "second-method":"Second method", "calling-convention":"Calling convention",
  "larger-tests":"Larger experiment",
  "refuted":"Refuted as a negative control must be"};
const GRADED_KINDS = ["goal","recipe","family","kernel","idiom","operator","palette"];
function gradeMark(row) {
  const grade=gradeOf(row);
  const mark=element("span",`grade ${grade.graded?`grade-${grade.level}`:"grade-none"}`);
  if (grade.graded) {
    const steps=element("span","grade-steps");
    steps.setAttribute?.("aria-hidden","true");
    for (let step=1; step<=4; step+=1) steps.append(element("span",step<=grade.level?"step on":"step"));
    mark.append(steps,element("span",null,capitalise(grade.name)),element("span","visually-hidden",`, quality level ${grade.level} of 4`));
  } else {
    mark.append(element("span",null,capitalise(grade.name)));
  }
  return mark;
}
function qualityDetail(quality) {
  const block=element("div","quality-detail");
  const graded=quality.level!==null;
  block.append(element("p","quality-line",graded ? `Quality: ${capitalise(quality.name)}, level ${quality.level} of 4. ${quality.meaning || ""}` : `Not graded: ${quality.detail || quality.name}`));
  if (quality.blocked_by) block.append(element("p","notice error",`Blocked: ${quality.blocked_by}`));
  const list=element("ul","criteria");
  for (const item of quality.criteria) {
    const state=item.met===true?"met":item.met===false?"unmet":"na";
    const row=element("li",`criterion ${state}`);
    row.append(element("span","criterion-mark",{met:"Met",unmet:"Not met",na:"Not applicable"}[state]),
      element("span","criterion-name",CRITERION_LABEL[item.id] || item.id),element("span","criterion-detail",item.detail));
    list.append(row);
  }
  if (quality.criteria.length) block.append(list);
  if (quality.next?.action) block.append(element("p","note",`Next step: ${quality.next.action}.`));
  if (quality.speed) block.append(element("p","note",`Speed: ${quality.speed.status.replace("-"," ")}. ${quality.speed.detail}.`));
  return block;
}
function renderQuality(view) {
  const summary=view.summary, counts={};
  for (const row of view.entries) {
    const grade=gradeOf(row), key=grade.graded?String(grade.level):"ungraded";
    counts[row.kind]=counts[row.kind] || {};
    counts[row.kind][key]=(counts[row.kind][key] || 0)+1;
  }
  const columns=[...[4,3,2,1,0].map(level=>({key:String(level),label:capitalise(GRADE_LABEL[level])})),{key:"ungraded",label:"Not graded"}];
  const head=element("thead"), headRow=element("tr");
  headRow.append(element("th",null,"Kind"),...columns.map(column=>{const cell=element("th",null,column.label);cell.scope="col";return cell;}));
  head.append(headRow);
  const body=element("tbody");
  for (const kind of GRADED_KINDS.filter(kind=>counts[kind])) {
    const row=element("tr"), name=element("th",null,KIND_PLURAL[kind]);
    name.scope="row"; row.append(name);
    for (const column of columns) {
      const value=counts[kind][column.key] || 0, cell=element("td",`grade-cell level-${column.key}`);
      if (value) {
        const button=element("button","grade-count",String(value));
        button.type="button";
        button.setAttribute?.("aria-label",`${value} ${KIND_PLURAL[kind].toLowerCase()} ${column.key==="ungraded"?"not graded":`at level ${column.key}, ${GRADE_LABEL[Number(column.key)]}`}: list them`);
        button.addEventListener("click",()=>{ $("unified-kind").value=kind; $("unified-grade").value=column.key; unified.gap=null; resetUnifiedLimit(); renderUnified(); $("unified-status").scrollIntoView?.({block:"nearest"}); });
        cell.append(button);
      } else {
        cell.append(element("span","grade-zero","0"));
      }
      row.append(cell);
    }
    body.append(row);
  }
  $("grade-table").replaceChildren(element("caption","visually-hidden","Entries by kind and quality level"),head,body);
  $("gap-list").replaceChildren(...(summary.quality_gaps || []).map(gap=>{
    const item=element("li","gap"), button=element("button","gap-button");
    button.type="button";
    button.append(element("span","gap-count",String(gap.count)),
      element("span","gap-what",`${KIND_PLURAL[gap.kind] || gap.kind}: ${(CRITERION_LABEL[gap.criterion] || gap.criterion).toLowerCase()}`),
      element("span","gap-action",gap.action ? capitalise(gap.action) : ""));
    button.addEventListener("click",()=>{ unified.gap={kind:gap.kind,criterion:gap.criterion,action:gap.action}; $("unified-kind").value=gap.kind; $("unified-grade").value=""; resetUnifiedLimit(); renderUnified(); $("unified-status").scrollIntoView?.({block:"nearest"}); });
    item.append(button); return item;
  }));
  $("grade-key").replaceChildren(...(view.quality_levels || []).flatMap(level=>[element("dt",null,`${level.level}. ${capitalise(level.name)}`),element("dd",null,level.meaning)]));
}
const DEFECT_BADGE = {fixed:"positive", contained:"contained", open:"caution"};
function renderDefects(log) {
  let checked;
  try { checked=checkedDefectLog(log); } catch(error) { $("defect-status").textContent=errorMessage(error); $("defect-list").replaceChildren(); return; }
  const metrics=checked.metrics || {}, status=metrics.by_status || {};
  $("defect-summary").replaceChildren(tallyItem("Records",checked.records.length),tallyItem("Fixed",status.fixed || 0),
    tallyItem("Contained",status.contained || 0),tallyItem("Open",status.open || 0),
    tallyItem("Found after development",(metrics.escapes || []).length),tallyItem("Without a guarding test",(metrics.unguarded || []).length),
    tallyItem("Guarded only on some hosts",(metrics.guarded_only_conditionally || []).length));
  const filter=$("defect-filter").value;
  const records=checked.records.filter(record=>!filter || record.status===filter);
  $("defect-status").textContent=`${records.length} of ${checked.records.length} records${filter?`, ${filter}`:""}. ${defectGuardNote(metrics)}`;
  $("defect-list").replaceChildren(...records.map(record=>{
    const item=element("li","defect"), head=element("div","defect-head");
    head.append(element("span",`status-badge ${DEFECT_BADGE[record.status] || "neutral"}`,capitalise(record.status)),
      element("h3",null,record.title),element("span","mono entry-id",record.id));
    const meta=element("p","defect-meta",`${capitalise(record.kind)}, ${record.severity} severity, ${record.category.replace(/-/g," ")}. Found by ${record.found_by} (${record.found_in}), ${record.found}.`);
    const details=element("details","disclosure"), facts=element("dl","readout");
    details.append(element("summary",null,"Cause, escape, containment and guards"));
    for (const [label,value] of [["Symptom",record.symptom],["Root cause",record.root_cause],["Why it escaped",record.escape_cause],
                                 ["Containment",record.containment],["Process change",record.process_fix],
                                 ["Guarded by",record.guarded_by.length?record.guarded_by.map(guard=>(metrics.conditional_guards || []).includes(guard)?`${guard} (skipped where its condition fails)`:guard).join("\n"):"No guarding test yet"],
                                 ["Fixed in",record.fixed_in?`${record.fixed_in}${record.commit?`, commit ${record.commit}`:""}`:null]]) {
      if (value) facts.append(element("dt",null,label),element("dd",label==="Guarded by"?"mono":null,value));
    }
    details.append(facts);
    item.append(head,meta,details); return item;
  }));
}
function renderUnified() {
  if (!unified.view) return;
  const rows=filterCatalogue(unified.view.entries,{kind:$("unified-kind").value,text:$("unified-filter").value,ids:unified.ids,syllabus:unified.syllabus,grade:$("unified-grade").value,gap:unified.gap})
    .sort((left,right)=>KIND_ORDER.indexOf(left.kind)-KIND_ORDER.indexOf(right.kind));
  const shown=rows.slice(0,unified.limit);
  const filters=[];
  if (unified.ids) filters.push("matching the ZAL classification");
  if (unified.syllabus) filters.push(`tagged ${unified.syllabus.replace(/^adm2-/,"")}`);
  if (unified.gap) filters.push(`held back by ${(CRITERION_LABEL[unified.gap.criterion] || unified.gap.criterion).toLowerCase()}`);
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
    $("unified-grade").replaceChildren(element("option",null,"All grades"),...[4,3,2,1,0].map(level=>{const option=element("option",null,capitalise(GRADE_LABEL[level]));option.value=String(level);return option;}),
      Object.assign(element("option",null,"Not graded"),{value:"ungraded"}));
    $("unified-grade").firstChild.value="";
    renderUnifiedSummary(view); renderQuality(view); renderCoverage(view); renderUnified(); renderDefects(view.defects);
    for (const id of ["unified-kind","unified-grade","unified-filter","unified-classes","unified-query","unified-clear","defect-filter"]) $(id).disabled=false;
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
  catalogueGate.next(); unified.ids=null; unified.explanations=null; unified.syllabus=""; unified.gap=null;
  $("unified-classes").value=""; $("unified-filter").value=""; $("unified-kind").value=""; $("unified-grade").value="";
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
  if (view!=="workbench") ensureUnifiedCatalogue();
  return view;
}
// The catalogue is rechecked when one of its views is first shown, not at startup: the local server answers one
// request at a time, so a recheck of several seconds would otherwise hold back every reading of the request.
function ensureUnifiedCatalogue() {
  if (!state.bootstrap || unified.loading || unified.view) return;
  unified.loading=true;
  loadUnifiedCatalogue().finally(()=>{ unified.loading=false; });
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
    renderCatalogue(); loadExample(); showView(hashView());
  } catch(error) {
    $("connection-status").textContent="Local backend unavailable"; $("connection-status").className="connection offline";
    pageError(`Could not initialize the workbench: ${errorMessage(error)} Start the supplied local server, then reload this page.`);
  }
}
$("load-example").addEventListener("click",loadExample);
$("example-select").addEventListener("change",()=>{
  readingGate.next(); composeGate.next();
  clearComparison();
  clearRun("Example selection changed. Load it before starting another search.");
  state.exampleId=null; $("source-state").textContent="Selection changed; press Load to replace the editor."; updateControls();
});
$("zal-source").addEventListener("input",()=>{
  // Typing makes every reading, composition or Precise English response still in flight stale at once, so a late
  // response can never replace what the person is writing.
  readingGate.next(); composeGate.next();
  clearComparison();clearRun("Source edited. Previous results no longer apply to this editor state.");$("source-state").textContent="Edited source; not checked.";scheduleReading();
});
for (const tab of TABS) $(`tab-${tab}`).addEventListener("click",()=>selectTab(tab));
for (const tab of TABS) $(`tab-${tab}`).addEventListener("keydown",tabKeys);
$("apply-precise").addEventListener("click",applyPrecise);
$("precise-text").addEventListener("input",()=>{ request.preciseEdited=true; $("precise-status").textContent="Edited. Use this text to replace the statement with these sentences."; });
let resizeTimer=null;
globalThis.addEventListener?.("resize",()=>{ clearTimeout(resizeTimer); resizeTimer=setTimeout(()=>{ if (request.view && !$("panel-diagram").hidden) renderDiagrams(request.view.diagram,request.view.plain); },150); });
$("unified-grade").addEventListener("change",()=>{unified.gap=null;resetUnifiedLimit();renderUnified();});
$("defect-filter").addEventListener("change",()=>renderDefects(unified.view?.defects));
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
