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
/** A quality grade as the index states it: a level 0..4 with its name, or an ungraded role. */
export const GRADE_NAMES = ["not established", "example", "checked", "tested", "assured"];
export function gradeOf(row) {
  const quality = row && row.quality;
  if (!quality || typeof quality !== "object") return {level: null, name: "not verified", graded: false};
  if (quality.level === null) return {level: null, name: String(quality.name || "not graded"), graded: false};
  if (!Number.isInteger(quality.level) || quality.level < 0 || quality.level > 4) throw new Error("Malformed quality grade.");
  return {level: quality.level, name: GRADE_NAMES[quality.level], graded: true};
}
export function filterCatalogue(entries, {kind = "", text = "", ids = null, syllabus = "", grade = "", gap = null} = {}) {
  const query = text.trim().toLowerCase();
  return entries.filter(row => (!kind || row.kind === kind) && (!ids || ids.has(row.id)) &&
    (!syllabus || (Array.isArray(row.syllabus) && row.syllabus.includes(syllabus))) &&
    (!grade || (grade === "ungraded" ? !gradeOf(row).graded : gradeOf(row).level === Number(grade))) &&
    (!gap || (row.kind === gap.kind && row.quality?.next?.criterion === gap.criterion &&
              (row.quality?.next?.action ?? null) === (gap.action ?? null))) &&
    (!query || JSON.stringify(row).toLowerCase().includes(query)));
}
/** The defect log as served by the catalogue view; anything else is refused rather than half shown. */
export const DEFECT_STATUSES = ["open", "contained", "fixed"];
export function checkedDefectLog(log) {
  if (!log || typeof log !== "object" || !Array.isArray(log.records)) throw new Error("No defect log in this view.");
  if (log.status !== "valid") throw new Error(`The defect log is ${log.status || "unreadable"}${log.reason ? `: ${log.reason}` : ""}.`);
  for (const record of log.records) {
    if (!record || typeof record.id !== "string" || !DEFECT_STATUSES.includes(record.status) ||
        typeof record.title !== "string" || !Array.isArray(record.guarded_by)) throw new Error("A defect record is malformed.");
  }
  return log;
}
/** What the validated log shows about its guards. The validator reads the tests rather than running them, so a
 *  guard skipped under a condition (such as a missing browser) is collected but may not run on a given host. */
export function defectGuardNote(metrics) {
  const only = Array.isArray(metrics?.guarded_only_conditionally) ? metrics.guarded_only_conditionally : [];
  const note = "Every guarding test named here exists, is collected by its runner and is not skipped unconditionally; acceptance checks it.";
  if (!only.length) return note;
  return `${note} Some guards skip where a condition fails, such as a missing browser; on such a host nothing guards ${only.join(", ")}.`;
}
/** A reading response of /api/zal-reading, or the readings inside a compose or Precise English response. */
export function checkedReading(value) {
  if (!value || value.schema !== "zal.ontology-reading/1" || value.authority !== "none" || typeof value.notation !== "string" ||
      !value.plain || !Array.isArray(value.plain.individuals) || !value.precise || typeof value.precise.text !== "string" ||
      !value.diagram || !Array.isArray(value.diagram.panels) || !value.route || typeof value.route.status !== "string") {
    throw new Error("Unsupported or incomplete reading; nothing is displayed.");
  }
  return value;
}
/** Break a label into lines of at most `width` characters at spaces; a longer word keeps its own line. With
 *  `hyphens`, a word longer than a line is also broken after each of its hyphens. */
export function wrapLabel(text, width = 22, {hyphens = false} = {}) {
  const tokens = [];
  for (const word of String(text).split(" ")) {
    if (hyphens && word.length > width && word.includes("-")) {
      word.split(/(?<=-)/).forEach((part, at) => tokens.push({text: part, space: at === 0}));
    } else {
      tokens.push({text: word, space: true});
    }
  }
  const lines = [];
  for (const token of tokens) {
    const last = lines.length ? lines[lines.length - 1] : null;
    const gap = token.space ? " " : "";
    if (last !== null && last.length + gap.length + token.text.length <= width) lines[lines.length - 1] = last + gap + token.text;
    else lines.push(token.text);
  }
  return lines.length ? lines : [""];
}
/** Positions for one reasoning drawing: columns left to right, nodes stacked in each column, curved edges.
 *  `fitDiagram` picks a node width and wrap length so a drawing fits a given width at its natural text size. */
export function fitDiagram(columns, available, {minimum = 112, maximum = 168, columnGap = 36, margin = 10} = {}) {
  if (!(available > 0) || !(columns > 0)) return {nodeWidth: maximum, columnGap, wrap: 22};
  const nodeWidth = Math.max(minimum, Math.min(maximum, Math.floor((available - 2 * margin - (columns - 1) * columnGap) / columns)));
  return {nodeWidth, columnGap, wrap: Math.max(10, Math.floor((nodeWidth - 24) / 6.9))};
}
export function layoutDiagramPanel(panel, {nodeWidth = 168, columnGap = 36, rowGap = 12, lineHeight = 16, padding = 10, wrap = 22} = {}) {
  const columns = new Map();
  for (const node of panel.nodes) {
    if (!columns.has(node.column)) columns.set(node.column, []);
    columns.get(node.column).push(node);
  }
  const placed = new Map();
  let height = 0;
  for (const [column, nodes] of [...columns.entries()].sort((a, b) => a[0] - b[0])) {
    let y = 0;
    for (const node of nodes) {
      const lines = wrapLabel(node.label, wrap);
      // The rule line is set in a smaller monospace face, so it fits about as many characters as the label.
      const ruleLines = node.kind === "concluded" && node.rule ? wrapLabel(`rule ${node.rule}`, wrap, {hyphens: true}) : [];
      const h = (lines.length + ruleLines.length) * lineHeight + 2 * padding;
      placed.set(node.id, {...node, x: column * (nodeWidth + columnGap), y, w: nodeWidth, h, lines, ruleLines});
      y += h + rowGap;
    }
    height = Math.max(height, y - rowGap);
  }
  const width = Math.max(...[...placed.values()].map(node => node.x + node.w));
  const edges = panel.edges.filter(edge => placed.has(edge.from) && placed.has(edge.to)).map(edge => {
    const a = placed.get(edge.from), b = placed.get(edge.to);
    const x1 = a.x + a.w, y1 = a.y + a.h / 2, x2 = b.x, y2 = b.y + b.h / 2, bend = (x2 - x1) / 2;
    return {...edge, path: `M ${x1} ${y1} C ${x1 + bend} ${y1}, ${x2 - bend} ${y2}, ${x2} ${y2}`};
  });
  return {width, height, nodes: [...placed.values()], edges};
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
