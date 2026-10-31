/** Small pure guards shared by the browser and race/refusal tests. */
export class EpochGate {
  #epoch = 0;
  next() { this.#epoch += 1; return this.#epoch; }
  current() { return this.#epoch; }
  accepts(epoch) { return Number.isSafeInteger(epoch) && epoch === this.#epoch; }
}
export const TERMINAL = new Set(["completed", "cancelled", "failed"]);
export function statusClass(value) {
  if (value === "certified-pruned") return "pruned";
  if (["equivalent", "replayed"].includes(value)) return "positive";
  if (value === "refuted") return "negative";
  // A tool failure is not a semantic refutation: it is styled like other unestablished outcomes.
  if (["unknown", "refused", "cancelled", "failed"].includes(value)) return "caution";
  return "neutral";
}
export function checkedBudget(raw, maximum) {
  if (typeof raw !== "string" || !/^[1-9][0-9]*$/.test(raw)) throw new Error("Candidate budget must be a positive whole number.");
  const value = Number(raw);
  if (!Number.isSafeInteger(value) || !Number.isSafeInteger(maximum) || value > maximum) throw new Error(`Candidate budget must be between 1 and ${maximum}.`);
  return value;
}
export function canExport(job, currentJobId, sourceUnchanged) {
  return Boolean(sourceUnchanged && job && job.job_id === currentJobId && job.status === "completed" && job.result);
}
export function checkedProgress(progress) {
  if (!progress || !Number.isSafeInteger(progress.checked) || !Number.isSafeInteger(progress.total) || progress.checked < 0 || progress.total < 1 || progress.checked > progress.total) return null;
  return {checked: progress.checked, total: progress.total};
}
export function safeFilename(jobId) {
  return `zenofcis-receipt-${String(jobId).replace(/[^a-zA-Z0-9_-]/g, "_").slice(0, 80)}.json`;
}

/** Goal metadata is supplied by the host; never infer behavioral bounds from ZAL. */
export function goalMetadata(bootstrap, goalId) {
  const compatible = item => !item.example_ids || item.example_ids.includes(goalId);
  return {
    domain: bootstrap.domains?.[goalId] ?? null,
    candidates: (bootstrap.candidates || []).filter(compatible),
    primitives: (bootstrap.executable_library || []).filter(compatible)
  };
}
export function counterexampleExplanation(witness) {
  if (!witness || typeof witness !== "object") return "";
  return "The checker found an input where this composition disagrees with the independent reference. Inspect expected and actual outputs below; original query order and identity mappings are part of the contract.";
}

export function recipeExample(bootstrap, id) {
  return (bootstrap.recipe_examples || []).find(item =>
    item.id === id && item.executable === true && item.status === "executable") || null;
}

export function selectionSummary(result) {
  if (result.selection_scope === "unranked-qualified-candidates") {
    return {label:"Qualified compositions (unranked)", value:result.qualified_candidate_ids || [],
      reason:result.selection_reason || "No single winner is selected. Compare workload-specific operation vectors; pipeline length is not speed."};
  }
  return {label:"Selected composition", value:result.selected_candidate_id ?? "None", reason:result.selection_reason};
}
export function checkedWorkloadReport(report) {
  if (!report || report.schema !== "zenofcis-workbench/workload-report/1" ||
      !report.source_identity || !report.goals || typeof report.goals !== "object" ||
      Array.isArray(report.goals)) throw new Error("Unsupported or incomplete workload report; no measurements accepted.");
  return report;
}

export const COMPARISON_MODES = ["basic-types", "refinements", "pruning-lemmas"];
export function checkedComparison(result) {
  if (!result || result.schema !== "zenofcis-workbench/search-comparison/1" ||
      !result.context || typeof result.context !== "object" || Array.isArray(result.context) ||
      !Array.isArray(result.modes) || result.modes.length !== COMPARISON_MODES.length ||
      typeof result.valid_set_preserved !== "boolean") throw new Error("Incomplete comparison evidence; no preservation claim accepted.");
  const context=result.context;
  if (typeof result.goal!=="string" || !Number.isSafeInteger(result.max_depth) || result.max_depth<1 ||
      context.goal!==result.goal || context.depth_bound!==result.max_depth ||
      !context.source_identity || typeof context.source_identity!=="object" || Array.isArray(context.source_identity) ||
      !context.domain || typeof context.domain!=="object" || !Array.isArray(context.plans) || !Array.isArray(context.operators) ||
      typeof context.domain_cases_sha256!=="string" || !/^[0-9a-f]{64}$/.test(context.domain_cases_sha256))
    throw new Error("Comparison lacks consistent source, domain, grammar, goal or depth binding.");
  for (const name of COMPARISON_MODES) {
    const matches=result.modes.filter(item=>item?.mode===name);
    if (matches.length!==1 || !Array.isArray(matches[0].qualified_candidate_ids) ||
        matches[0].qualified_candidate_ids.some(id=>typeof id!=="string") ||
        new Set(matches[0].qualified_candidate_ids).size!==matches[0].qualified_candidate_ids.length)
      throw new Error("Invalid comparison mode or qualified set; no preservation claim accepted.");
  }
  const baseline=result.modes.find(item=>item.mode==="basic-types").qualified_candidate_ids;
  const preserved=result.modes.every(item=>item.qualified_candidate_ids.length===baseline.length && item.qualified_candidate_ids.every(id=>baseline.includes(id)));
  if (preserved!==result.valid_set_preserved) throw new Error("Reported valid-set preservation disagrees with the actual qualified candidate sets.");
  return result;
}
export function comparisonModeLabel(mode) {
  return {"basic-types":"Basic types · baseline",refinements:"Refinement-aware", "pruning-lemmas":"Scoped pruning lemmas"}[mode] || String(mode);
}

export const CATALOGUE_KINDS = ["goal", "operator", "recipe", "family", "kernel", "idiom", "palette"];
export function checkedCatalogueView(view) {
  if (!view || view.schema !== "zeno-fcis/catalogue-view/1" || view.authority !== "none" ||
      !Array.isArray(view.entries) || !view.summary || typeof view.summary !== "object" ||
      !view.coverage || !Array.isArray(view.coverage.problems) ||
      view.coverage.denominator !== view.coverage.problems.length) {
    throw new Error("Unsupported or incomplete catalogue view; nothing is displayed.");
  }
  for (const row of view.entries) {
    if (!row || typeof row.id !== "string" || !CATALOGUE_KINDS.includes(row.kind) || row.authority !== "none" ||
        !Array.isArray(row.evidence) || !row.evidence.length ||
        !row.evidence.every(item => item && typeof item.state === "string" && typeof item.basis === "string")) {
      throw new Error("A catalogue entry is malformed; nothing is displayed.");
    }
  }
  return view;
}
export function filterCatalogue(entries, {kind = "", text = "", ids = null, syllabus = ""} = {}) {
  const query = text.trim().toLowerCase();
  return entries.filter(row => (!kind || row.kind === kind) && (!ids || ids.has(row.id)) &&
    (!syllabus || (Array.isArray(row.syllabus) && row.syllabus.includes(syllabus))) &&
    (!query || JSON.stringify(row).toLowerCase().includes(query)));
}
export function verdictLabel(value) {
  const text = String(value ?? "").replace(/[-_]+/g, " ").trim();
  return text ? text[0].toUpperCase() + text.slice(1) : "Unknown";
}
export function parseClassList(text) {
  const names = text.split(",").map(name => name.trim()).filter(Boolean);
  if (!names.length || names.length > 8) throw new Error("Enter one to eight ontology class names, separated by commas.");
  return names;
}
