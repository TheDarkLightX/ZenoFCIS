//! `zeno-fcis contract review --gaps`, `contract profile`, `contract lemma`,
//! `contract scenario` and `contract probe`: packets are byte-identical on
//! repeat and grant no authority, every exit code means what the reference
//! says, a limit makes a judge inconclusive rather than passing, and every
//! command is described with its effects.
#![forbid(unsafe_code)]

use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};
use std::sync::atomic::{AtomicU64, Ordering};

use serde_json::Value;

#[path = "support/cpmm.rs"]
mod cpmm;

static TEMP_SEQUENCE: AtomicU64 = AtomicU64::new(0);

struct TempRoot(PathBuf);
impl TempRoot {
    fn new(label: &str) -> Self {
        let path = std::env::temp_dir().join(format!(
            "zeno-fcis-judges-{label}-{}-{}",
            std::process::id(),
            TEMP_SEQUENCE.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path).unwrap_or_else(|error| panic!("create temp root: {error}"));
        Self(path)
    }
    fn path(&self) -> &Path {
        &self.0
    }
}
impl Drop for TempRoot {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

/// A bounded counter of capacity 2 from the core-component templates.
fn counter(root: &TempRoot) -> PathBuf {
    let base =
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../core-components/bounded-counter");
    let app = root.path().join("counter");
    fs::create_dir_all(app.join("v2")).unwrap_or_else(|error| panic!("{error}"));
    fs::create_dir_all(app.join("tests")).unwrap_or_else(|error| panic!("{error}"));
    for (from, to) in [
        ("project.zeno.in", "project.zeno"),
        ("policy.json.in", "v2/policy.json"),
    ] {
        let text = fs::read_to_string(base.join(from)).unwrap_or_else(|error| panic!("{error}"));
        let text = text.replace("${C}", "2").replace("${INSTANCE}", "c2");
        fs::write(app.join(to), text).unwrap_or_else(|error| panic!("{error}"));
    }
    fs::write(
        app.join("tests/decision-scenarios.txt"),
        "# scenario up\n0 | 150 | 1 | accept - 1 | -\n1 | 150 | 1 | accept - 2 | -\n",
    )
    .unwrap_or_else(|error| panic!("{error}"));
    app
}

fn zeno(args: &[&str]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_zeno-fcis"))
        .args(args)
        .env_remove("ZENO_FCIS_Z3")
        .env_remove("ZENO_FCIS_CVC5")
        .env_remove("ZENO_FCIS_SYMBOLIC_QUERIES")
        .output()
        .unwrap_or_else(|error| panic!("run zeno-fcis: {error}"))
}

fn run(args: &[&str], expected: i32) -> Value {
    let output = zeno(args);
    assert_eq!(
        output.status.code(),
        Some(expected),
        "{args:?}: {}",
        String::from_utf8_lossy(&output.stderr)
    );
    serde_json::from_slice(&output.stdout).unwrap_or_else(|error| {
        panic!(
            "{args:?}: JSON: {error}: {}",
            String::from_utf8_lossy(&output.stdout)
        )
    })
}

fn text(path: &Path) -> &str {
    path.to_str().unwrap_or_else(|| panic!("UTF-8 path"))
}

#[test]
fn transition_lemma_cli_checks_actual_swaps_and_refutes_a_decreasing_step() {
    let root = TempRoot::new("transition-lemma");
    let app = root.path().join("swap");
    fs::create_dir_all(app.join("v2")).unwrap_or_else(|error| panic!("{error}"));
    let write = |limit, bps, bad| {
        fs::write(app.join("project.zeno"), cpmm::project(limit))
            .unwrap_or_else(|error| panic!("{error}"));
        fs::write(
            app.join("v2/policy.json"),
            cpmm::policy(limit, bps, bad).to_string(),
        )
        .unwrap_or_else(|error| panic!("{error}"));
    };
    write(40, 30, false);
    let result = run(
        &[
            "contract",
            "lemma",
            text(&app),
            "--transition",
            "--lemma",
            cpmm::RELATION,
        ],
        0,
    );
    assert_eq!(result["schema"], "zeno-fcis/contract-transition-lemma/2");
    assert_eq!(result["status"], "checked");
    assert_eq!(result["authority"], "none");
    assert_eq!(result["lemmas"][0]["mode"], "transition-relation");
    assert_eq!(result["lemmas"][0]["admitted"], 68_921);
    assert_eq!(result["lemmas"][0]["checked"], 68_921);
    assert_eq!(result["lemmas"][0]["undefined"], 0);
    assert!(result["lemmas"][0].get("initiation").is_none());
    let stop = run(
        &[
            "contract",
            "lemma",
            text(&app),
            "--transition",
            "--lemma",
            cpmm::RELATION,
            "--max-tuples",
            "1",
        ],
        2,
    );
    assert_eq!(stop["status"], "UNKNOWN");
    assert_eq!(stop["mode"], "symbolic");
    write(3, 0, true);
    let refuted = run(
        &[
            "contract",
            "lemma",
            text(&app),
            "--transition",
            "--lemma",
            cpmm::RELATION,
        ],
        1,
    );
    assert_eq!(refuted["status"], "refuted");
    assert_eq!(
        refuted["lemmas"][0]["counterexample"]["state"],
        serde_json::json!([1, 1])
    );
    assert_eq!(
        refuted["lemmas"][0]["counterexample"]["outcome"]["post"],
        serde_json::json!([2, 0])
    );
}

#[test]
fn review_with_gaps_is_packet_version_three_and_repeats_byte_for_byte() {
    let root = TempRoot::new("gaps");
    let app = counter(&root);
    let first = zeno(&["contract", "review", text(&app), "--gaps"]);
    let second = zeno(&["contract", "review", text(&app), "--gaps"]);
    assert_eq!(
        first.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&first.stderr)
    );
    assert_eq!(first.stdout, second.stdout);
    let packet: Value =
        serde_json::from_slice(&first.stdout).unwrap_or_else(|error| panic!("{error}"));
    assert_eq!(packet["schema"], "zeno-fcis/contract-review/4");
    assert_eq!(packet["authority"], "none");
    assert_eq!(packet["gaps"]["admissible"]["full"]["determined"], 12);
    let stderr = String::from_utf8_lossy(&first.stderr);
    assert!(
        stderr.contains("gaps: 12 of 12 tuples determined"),
        "{stderr}"
    );
    assert!(
        stderr.contains("original decisions: 0 example disagreements, 0 law refusals"),
        "{stderr}"
    );
    assert!(
        stderr.contains("scenario coverage: run contract scenario"),
        "{stderr}"
    );
    let out = root.path().join("packet.json");
    let summary = run(
        &[
            "contract",
            "review",
            text(&app),
            "--gaps",
            "--out",
            text(&out),
            "--format",
            "json",
        ],
        0,
    );
    assert_eq!(summary["packet_schema"], "zeno-fcis/contract-review/4");
    assert_eq!(summary["summary"]["gaps"]["status"], "measured");
    // Without --gaps the packet stays version 2.
    let plain = run(&["contract", "review", text(&app)], 0);
    assert_eq!(plain["schema"], "zeno-fcis/contract-review/2");
    assert!(plain.get("gaps").is_none());
    let laws = root.path().join("laws.zeno");
    fs::write(&laws, "law 9000 never on any = false;\n").unwrap_or_else(|error| panic!("{error}"));
    let alarm = run(
        &[
            "contract",
            "review",
            text(&app),
            "--gaps",
            "--gaps-laws",
            text(&laws),
        ],
        1,
    );
    assert_eq!(alarm["gaps"]["status"], "proposal-false-alarm");
    let over = run(
        &[
            "contract",
            "review",
            text(&app),
            "--gaps",
            "--max-work",
            "1",
        ],
        2,
    );
    assert_eq!(over["gaps"]["status"], "inconclusive");
    let bad = root.path().join("bad.zeno");
    fs::write(
        &bad,
        "law 9000 a on any = true; law 9001 b on any = true;\n",
    )
    .unwrap_or_else(|error| panic!("{error}"));
    let invalid = run(
        &[
            "contract",
            "review",
            text(&app),
            "--gaps",
            "--gaps-laws",
            text(&bad),
        ],
        65,
    );
    assert_eq!(invalid["gaps"]["status"], "invalid-proposals");
    // --gaps-laws needs --gaps.
    assert_eq!(
        zeno(&["contract", "review", text(&app), "--gaps-laws", text(&laws)])
            .status
            .code(),
        Some(64)
    );
}

#[test]
fn proposal_summary_retains_both_measures_and_prints_the_effect() {
    let root = TempRoot::new("proposal-summary");
    let app = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../examples/guide-counter");
    let project_before =
        fs::read(app.join("project.zeno")).unwrap_or_else(|error| panic!("{error}"));
    let policy_before =
        fs::read(app.join("v2/policy.json")).unwrap_or_else(|error| panic!("{error}"));
    let laws = root.path().join("proposed.zeno");
    fs::write(&laws, "law 9000 rejects_only_when_needed on reject = context.102.130 == 0 || (command.101.120 == 150 && pre.100.110 == 2) || (command.101.120 == 151 && pre.100.110 == 0);\n").unwrap_or_else(|error| panic!("{error}"));
    let out = root.path().join("review.json");
    let args = [
        "contract",
        "review",
        text(&app),
        "--gaps",
        "--gaps-laws",
        text(&laws),
        "--out",
        text(&out),
    ];
    let human = zeno(&args);
    assert_eq!(human.status.code(), Some(0));
    let terminal = String::from_utf8_lossy(&human.stdout);
    assert!(
        terminal.contains("gaps: 0 of 12 tuples determined"),
        "{terminal}"
    );
    assert!(
        terminal.contains("gaps with proposals: 4 of 12 tuples determined"),
        "assertion failed: missing proposal effect\n{terminal}"
    );
    let mut json_args = args.to_vec();
    json_args.extend(["--format", "json"]);
    let summary = run(&json_args, 0);
    let packet: Value =
        serde_json::from_slice(&fs::read(&out).unwrap_or_else(|error| panic!("{error}")))
            .unwrap_or_else(|error| panic!("{error}"));
    let base = &summary["summary"]["gaps"];
    let after = &base["with_proposals"];
    assert_eq!(base["full"]["determined"], 0);
    assert_eq!(base["full"]["mutants_admitted"], 9);
    assert_eq!(after["full"]["determined"], 4);
    assert_eq!(after["full"]["mutants_admitted"], 3);
    for (counts, measure) in [
        (base, &packet["gaps"]),
        (after, &packet["gaps"]["proposals"]["after"]),
    ] {
        for domain in ["full", "valid"] {
            assert_eq!(
                counts[domain]["tuples"],
                measure["admissible"][domain]["tuples"]
            );
            assert_eq!(
                counts[domain]["determined"],
                measure["admissible"][domain]["determined"]
            );
            assert_eq!(
                counts[domain]["mutants_admitted"],
                measure["mutation"][domain]["admitted"]
            );
            assert_eq!(
                counts[domain]["mutants_caught"],
                measure["mutation"][domain]["caught"]
            );
        }
        assert_eq!(counts["inactive_laws"], measure["activation"]["inactive"]);
        assert_eq!(
            counts["reject_everything_admitted"],
            measure["reject_everything"]["admitted_where_the_contract_decides"]
        );
    }
    assert_eq!(packet["authority"], "none");
    assert_eq!(
        project_before,
        fs::read(app.join("project.zeno")).unwrap_or_else(|error| panic!("{error}"))
    );
    assert_eq!(
        policy_before,
        fs::read(app.join("v2/policy.json")).unwrap_or_else(|error| panic!("{error}"))
    );
    let plain = run(
        &[
            "contract",
            "review",
            text(&app),
            "--gaps",
            "--out",
            text(&out),
            "--format",
            "json",
        ],
        0,
    );
    assert!(plain["summary"]["gaps"].get("with_proposals").is_none());
    fs::write(&laws, "law 9000 false_proposal on any = false;\n")
        .unwrap_or_else(|error| panic!("{error}"));
    let alarm = run(&json_args, 1);
    assert_eq!(alarm["summary"]["gaps"]["status"], "proposal-false-alarm");
    assert!(alarm["summary"]["gaps"].get("with_proposals").is_none());
}

#[test]
fn failure_only_reasons_cannot_keep_fully_specified_rejects_ambiguous() {
    let root = TempRoot::new("reason-classes");
    let app = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../examples/dual-approval");
    let laws = root.path().join("closing.zeno");
    // A failure-only reason remains unavailable in a rejection law. Fixing
    // the judge must not weaken the language's independent scope check.
    fs::write(&laws, "law 9000 wrong_scope on reject:202 = false;\n")
        .unwrap_or_else(|error| panic!("experience fixture failed: {error:?}"));
    let invalid = run(
        &[
            "contract",
            "review",
            text(&app),
            "--gaps",
            "--gaps-laws",
            text(&laws),
            "--format",
            "json",
        ],
        1,
    );
    assert_eq!(invalid["status"], "error");
    assert!(
        invalid["error"]["message"]
            .as_str()
            .unwrap_or_else(|| panic!("expected refusal message"))
            .contains("declared Reject reason")
    );
    fs::write(
        &laws,
        fs::read(app.join("proposed-laws.txt"))
            .unwrap_or_else(|error| panic!("experience fixture failed: {error:?}")),
    )
    .unwrap_or_else(|error| panic!("experience fixture failed: {error:?}"));
    let out = root.path().join("review.json");
    let report = run(
        &[
            "contract",
            "review",
            text(&app),
            "--gaps",
            "--gaps-laws",
            text(&laws),
            "--out",
            text(&out),
            "--format",
            "json",
        ],
        0,
    );
    let gaps = &report["summary"]["gaps"];
    assert_eq!(gaps["full"]["determined"], 0);
    // 32 non-pending states * 8 inputs, 16 pending states * 2
    // unauthorized inputs, plus 12 repeated-officer approvals: 300.
    assert_eq!(gaps["with_proposals"]["full"]["determined"], 300);
    // Ten invalid Approved states remove 10*8 closed rejects.
    assert_eq!(gaps["with_proposals"]["valid"]["determined"], 220);
    assert_eq!(report["authority"], "none");
}

#[test]
fn every_judge_writes_an_advisory_packet_and_exits_by_its_verdict() {
    let root = TempRoot::new("judges");
    let app = counter(&root);
    let app = text(&app);
    let profile = run(&["contract", "profile", app], 0);
    assert_eq!(profile["schema"], "zeno-fcis/contract-profile/2");
    assert_eq!(profile["authority"], "none");
    assert_eq!(profile["status"], "measured");
    assert_eq!(profile["states"]["reachable"], 3);
    let again = zeno(&["contract", "profile", app]);
    assert_eq!(again.stdout, zeno(&["contract", "profile", app]).stdout);
    let inductive = run(
        &["contract", "lemma", app, "--lemma", "post.100.110 <= 2"],
        0,
    );
    assert_eq!(inductive["status"], "inductive");
    let refuted = run(
        &["contract", "lemma", app, "--lemma", "post.100.110 <= 1"],
        1,
    );
    assert_eq!(refuted["status"], "refuted");
    assert_eq!(refuted["lemmas"][0]["verdict"], "false");
    assert_eq!(
        zeno(&["contract", "lemma", app, "--lemma", "pre.100.110 == 0"])
            .status
            .code(),
        Some(65)
    );
    let vacuous = run(
        &[
            "contract", "probe", "implies", app, "--if", "false", "--then", "true",
        ],
        2,
    );
    assert_eq!(vacuous["status"], "vacuous");
    let replayed = run(&["contract", "scenario", app], 0);
    assert_eq!(replayed["schema"], "zeno-fcis/contract-scenario/2");
    assert_eq!(replayed["reject_everything"]["killed"], true);
    assert!(replayed.get("max_tuples").is_none());
    let failing = PathBuf::from(app).join("failing.txt");
    fs::write(
        &failing,
        "# scenario wrong\n0 | 150 | 1 | reject 201 0 | -\n",
    )
    .unwrap_or_else(|error| panic!("{error}"));
    let failed = run(&["contract", "scenario", app, "--file", text(&failing)], 1);
    assert_eq!(failed["status"], "failed");
    assert_eq!(failed["mutants"]["status"], "withheld");
    let malformed = PathBuf::from(app).join("malformed.txt");
    fs::write(&malformed, "0 | 150 | 1 | accept - 1 | -\n")
        .unwrap_or_else(|error| panic!("{error}"));
    assert_eq!(
        zeno(&["contract", "scenario", app, "--file", text(&malformed)])
            .status
            .code(),
        Some(65)
    );
    let explained = run(
        &["contract", "probe", "explain", app, "--input", "2 150 1"],
        0,
    );
    assert_eq!(explained["schema"], "zeno-fcis/contract-probe/2");
    assert_eq!(explained["result"]["case"], 1);
    assert_eq!(
        zeno(&["contract", "probe", "explain", app, "--input", "2 x 1"])
            .status
            .code(),
        Some(64)
    );
    let decisions = run(&["contract", "probe", "decisions", app], 0);
    assert_eq!(decisions["result"]["inputs"], 12);
    for args in [
        vec!["contract", "profile", app, "--max-tuples", "11"],
        vec![
            "contract",
            "lemma",
            app,
            "--lemma",
            "true",
            "--max-tuples",
            "11",
        ],
        vec![
            "contract",
            "probe",
            "count",
            app,
            "--where",
            "true",
            "--max-tuples",
            "11",
        ],
    ] {
        let over = run(&args, 2);
        if args[1] == "lemma" {
            assert_eq!(over["status"], "UNKNOWN", "{args:?}");
            assert_eq!(over["mode"], "symbolic", "{args:?}");
        } else {
            assert_eq!(over["status"], "inconclusive", "{args:?}");
            assert_eq!(over["reason"], "domain-over-limit", "{args:?}");
        }
    }
}

#[test]
fn probe_verdict_exits_distinguish_yes_no_and_unknown() {
    let root = TempRoot::new("probe-exits");
    let app = counter(&root);
    let app = text(&app);
    for (question, positive, negative) in [
        (
            "implies",
            vec!["--if", "true", "--then", "true"],
            vec!["--if", "true", "--then", "false"],
        ),
        (
            "reachable",
            vec!["--state", "true"],
            vec!["--state", "false"],
        ),
        (
            "depends",
            vec!["--position", "pre.100.110"],
            vec![
                "--position",
                "pre.100.110",
                "--where",
                "context.102.130 == 0",
            ],
        ),
    ] {
        for (options, exit, answer) in [(&positive, 0, "yes"), (&negative, 1, "no")] {
            let args = [vec!["contract", "probe", question, app], options.clone()].concat();
            let report = run(&args, exit);
            assert_eq!(report["result"]["answer"], answer, "{report}");
            assert_eq!(report["authority"], "none");
        }
        let args = [
            vec!["contract", "probe", question, app],
            positive,
            vec!["--max-tuples", "1"],
        ]
        .concat();
        assert_eq!(run(&args, 2)["status"], "inconclusive");
    }
}

#[test]
fn every_judge_is_described_with_its_effects() {
    for (path, reads) in [
        (vec!["contract", "profile"], vec!["application-contract"]),
        (vec!["contract", "lemma"], vec!["application-contract"]),
        (
            vec!["contract", "scenario"],
            vec!["application-contract", "decision-scenarios"],
        ),
        (
            vec!["contract", "probe", "explain"],
            vec!["application-contract"],
        ),
        (
            vec!["contract", "probe", "depends"],
            vec!["application-contract"],
        ),
    ] {
        let mut args = vec!["describe"];
        args.extend(&path);
        let description = run(&args, 0);
        let effects = &description["command"]["effects"];
        assert_eq!(effects["classification"], "declared", "{path:?}");
        let symbolic = path.as_slice() == ["contract", "lemma"];
        let mut reads = reads;
        if symbolic {
            reads.push("optional-pinned-solvers");
        }
        assert_eq!(effects["reads"], serde_json::json!(reads), "{path:?}");
        assert_eq!(
            effects["writes"],
            if symbolic {
                serde_json::json!([
                    "optional-judge-packet",
                    "optional-query-directory",
                    "temporary-files"
                ])
            } else {
                serde_json::json!(["optional-judge-packet"])
            },
            "{path:?}"
        );
        assert_eq!(effects["executes_tools"], symbolic, "{path:?}");
    }
    let group = run(&["describe", "contract", "probe"], 0);
    assert_eq!(
        group["command"]["effects"]["classification"],
        "command-group"
    );
}

#[test]
fn describe_exit_inventory_includes_the_actual_invalid_judge_input_exit() {
    let root = TempRoot::new("described-exits");
    let app = counter(&root);
    let invalid = zeno(&[
        "contract",
        "lemma",
        text(&app),
        "--lemma",
        "pre.100.110 == 0",
    ]);
    assert_eq!(invalid.status.code(), Some(65));
    let description = run(&["describe", "contract", "lemma"], 0);
    assert_eq!(description["cli_version"], env!("CARGO_PKG_VERSION"));
    assert_eq!(
        description["source_identity"]["kind"],
        "compiled-loop-program-sources/1"
    );
    let identity = description["source_identity"]["sha256"]
        .as_str()
        .unwrap_or_else(|| panic!("source identity"));
    assert_eq!(identity.len(), 64);
    assert!(identity.bytes().all(|b| b.is_ascii_hexdigit()));
    assert!(
        description["exit_codes"]
            .as_array()
            .is_some_and(|codes| codes.iter().any(|row| row["code"] == 65)),
        "{description}"
    );
}

/// The receipt describes execution. The remaining packet, including digests,
/// concrete counters and witnesses, is the canonical verdict.
fn compare_slicing(args: &[&str]) -> (Value, Value, i32) {
    let call = |disabled| {
        let mut command = Command::new(env!("CARGO_BIN_EXE_zeno-fcis"));
        command
            .args(args)
            .env_remove("ZENO_FCIS_SLICING")
            .env_remove("ZENO_FCIS_NO_SLICING")
            .env_remove("ZENO_FCIS_Z3")
            .env_remove("ZENO_FCIS_CVC5")
            .env_remove("ZENO_FCIS_SYMBOLIC_QUERIES");
        command.arg(if disabled {
            "--no-slicing"
        } else {
            "--slicing"
        });
        command
            .output()
            .unwrap_or_else(|error| panic!("{args:?}: {error}"))
    };
    let sliced = call(false);
    let full = call(true);
    let mut sliced_packet: Value = serde_json::from_slice(&sliced.stdout)
        .unwrap_or_else(|error| panic!("{args:?}: {error}: {:?}", sliced.stderr));
    let mut full_packet: Value = serde_json::from_slice(&full.stdout).unwrap_or_else(|error| {
        panic!(
            "{args:?}: {error}: {}",
            String::from_utf8_lossy(&full.stderr)
        )
    });
    let exit = sliced
        .status
        .code()
        .unwrap_or_else(|| panic!("{args:?}: interrupted"));
    assert_eq!(Some(exit), full.status.code(), "{args:?}");
    assert!((0..=2).contains(&exit), "{args:?}");
    assert_eq!(sliced.stderr, full.stderr, "{args:?}");
    let sliced_receipt = sliced_packet
        .as_object_mut()
        .and_then(|packet| packet.remove("slicing"))
        .unwrap_or_else(|| panic!("{args:?}: opt-in route must issue a slicing receipt"));
    let full_receipt = full_packet
        .as_object_mut()
        .and_then(|packet| packet.remove("slicing"))
        .unwrap_or_else(|| panic!("{args:?}: full route must issue a slicing receipt"));
    assert_eq!(full_receipt["mode"], "full", "{args:?}");
    for check in sliced_receipt["checks"]
        .as_array()
        .unwrap_or_else(|| panic!("{args:?}: missing checks"))
    {
        if check["mode"] == "sliced" {
            assert!(
                check["slice_sha256"].as_str().is_some_and(
                    |id| id.len() == 2 * 32 && id.bytes().all(|c| c.is_ascii_hexdigit())
                ),
                "{args:?}: {check}"
            );
        } else {
            assert!(
                check["reason"]
                    .as_str()
                    .is_some_and(|reason| !reason.is_empty()),
                "{args:?}: full-route check must explain fallback"
            );
        }
    }

    assert!(
        serde_json::to_vec(&sliced_packet)
            .unwrap_or_else(|error| panic!("serialize opt-in verdict: {error}"))
            == serde_json::to_vec(&full_packet)
                .unwrap_or_else(|error| panic!("serialize full verdict: {error}")),
        "{args:?}: verdict bytes differ, selected result: {}, reference result: {}, selected gap class freedom: {}, reference gap class freedom: {}",
        sliced_packet["result"],
        full_packet["result"],
        sliced_packet["gaps"]["proposals"]["after"]["admissible"]["full"]["freedom"]["class"],
        full_packet["gaps"]["proposals"]["after"]["admissible"]["full"]["freedom"]["class"],
    );
    (sliced_packet, sliced_receipt, exit)
}

#[test]
fn slicing_requires_opt_in_and_explicit_disable_wins() {
    let app = slicing_fixture("guarded-tick");
    let app = text(&app);
    let args = [
        "contract",
        "probe",
        "count",
        app,
        "--where",
        "context.102.120 == 1 && post.100.111 >= 0",
    ];
    let run = |flags: &[&str], settings: &[(&str, &str)], mode| {
        let output = Command::new(env!("CARGO_BIN_EXE_zeno-fcis"))
            .args(args)
            .args(flags)
            .env_remove("ZENO_FCIS_SLICING")
            .env_remove("ZENO_FCIS_NO_SLICING")
            .envs(settings.iter().copied())
            .output()
            .unwrap_or_else(|error| panic!("run probe: {error}"));
        assert_eq!(output.status.code(), Some(0), "{output:?}");
        let mut packet: Value = serde_json::from_slice(&output.stdout)
            .unwrap_or_else(|error| panic!("decode probe: {error}"));
        let receipt = packet
            .as_object_mut()
            .and_then(|p| p.remove("slicing"))
            .unwrap_or_else(|| panic!("missing slicing receipt"));
        assert_eq!(receipt["requested_mode"], mode, "{flags:?} {settings:?}");
        assert_eq!(receipt["mode"], mode, "{flags:?} {settings:?}");
        (packet, output.stderr)
    };
    let default = run(&[], &[], "full");
    assert_eq!(run(&["--slicing"], &[], "sliced"), default);
    assert_eq!(run(&[], &[("ZENO_FCIS_SLICING", "1")], "sliced"), default);
    assert_eq!(run(&[], &[("ZENO_FCIS_SLICING", "0")], "full"), default);
    assert_eq!(
        run(&["--no-slicing"], &[("ZENO_FCIS_SLICING", "1")], "full"),
        default
    );
    assert_eq!(
        run(&["--slicing"], &[("ZENO_FCIS_NO_SLICING", "1")], "full"),
        default
    );
}

#[test]
fn slicing_records_unsigned_candidate_scans_and_limit_refusals() {
    let app = Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("tests/test-data/genesis-proposals/u128-zero-one");
    let root = TempRoot::new("unsigned-accepted-proposal");
    let proposal = root.path().join("proposal.zeno");
    fs::write(
        &proposal,
        "law 9000 valid_genesis on commit, genesis = post.100.110 <= u128(1);\n",
    )
    .unwrap_or_else(|error| panic!("write genesis proposal: {error}"));
    let args = [
        "contract",
        "review",
        text(&app),
        "--gaps",
        "--gaps-laws",
        text(&proposal),
    ];
    let (packet, receipt, exit) = compare_slicing(&args);
    assert_eq!(exit, 1); // The fixture has a dead case independently of the proposal.
    assert_eq!(packet["gaps"]["status"], "measured");
    assert_eq!(packet["gaps"]["proposals"]["after"]["status"], "measured");
    let checks = receipt["checks"]
        .as_array()
        .unwrap_or_else(|| panic!("checks"));
    assert_eq!(checks.len(), 3);
    assert_eq!(checks[0]["criterion"], "gap candidates");
    assert_eq!(checks[1]["criterion"], "proposal check");
    assert_eq!(checks[1]["calls"], 9);
    assert_eq!(checks[2]["criterion"], "gap candidates with proposals");
    assert_eq!(checks[2]["unit"], "none");

    let baseline_work = packet["gaps"]["work"]
        .as_str()
        .unwrap_or_else(|| panic!("baseline work"));
    // One is the smallest positive allowance and cannot admit this baseline.
    for (limit, stage, check_count) in [
        ("1", "gap candidates", 1),
        (baseline_work, "gap candidates with proposals", 3),
    ] {
        let (packet, receipt, exit) =
            compare_slicing(&[args.as_slice(), &["--max-work", limit]].concat());
        assert_eq!(exit, 1);
        assert_eq!(packet["gaps"]["status"], "inconclusive");
        assert_eq!(packet["gaps"]["reason"], "work-exceeds-limit");
        let checks = receipt["checks"]
            .as_array()
            .unwrap_or_else(|| panic!("checks"));
        assert_eq!(checks.len(), check_count);
        assert_eq!(checks[check_count - 1]["criterion"], stage);
        assert_eq!(checks[check_count - 1]["reason"], "work-exceeds-limit");
    }
}

#[test]
fn slicing_preserves_native_lemma_and_probe_witnesses() {
    let root = TempRoot::new("slicing");
    let app = counter(&root);
    let app = text(&app);
    let (packet, receipt, _) = compare_slicing(&[
        "contract",
        "lemma",
        app,
        "--lemma",
        "post.100.110 <= 1",
        "--lemma",
        "true",
    ]);
    assert_eq!(packet["lemmas"][0]["verdict"], "false");
    assert_eq!(receipt["mode"], "sliced");
    let (packet, receipt, _) = compare_slicing(&[
        "contract",
        "lemma",
        app,
        "--transition",
        "--lemma",
        "post.100.110 == 0",
    ]);
    assert_eq!(packet["lemmas"][0]["verdict"], "false");
    assert_eq!(receipt["mode"], "sliced");
    let (packet, receipt, _) = compare_slicing(&[
        "contract",
        "probe",
        "implies",
        app,
        "--if",
        "true",
        "--then",
        "context.102.130 == 1 -> post.100.110 == 0",
    ]);
    assert_eq!(packet["result"]["answer"], "no");
    assert_eq!(receipt["mode"], "sliced");
    for (question, args) in [
        ("count", vec!["--where", "true"]),
        ("decisions", vec!["--where", "true"]),
        ("reachable", vec!["--state", "true"]),
        (
            "depends",
            vec!["--position", "command.101.120", "--where", "true"],
        ),
    ] {
        let command = [&["contract", "probe", question, app][..], args.as_slice()].concat();
        let (_, receipt, _) = compare_slicing(&command);
        assert_eq!(receipt["mode"], "sliced", "{question}");
    }
    let (_, receipt, _) =
        compare_slicing(&["contract", "probe", "explain", app, "--input", "0 150 1"]);
    assert_eq!(receipt["checks"][0]["reason"], "single-input");
}

fn slicing_fixture(name: &str) -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("tests/fixtures")
        .join(name)
}

// Test each edge on its own so the mutation matrix names the failed input.
#[test]
fn slicing_preserves_scalar_command_root_counts_and_witnesses() {
    compare_scalar_root("scalar-roots", "command.101 == 140", 36, 18);
}

#[test]
fn slicing_preserves_scalar_context_root_counts_and_witnesses() {
    compare_scalar_root("scalar-context", "context.102 == 1", 12, 6);
}

fn compare_scalar_root(fixture: &str, predicate: &str, tuples: usize, matching: usize) {
    let app = slicing_fixture(fixture);
    let (packet, receipt, exit) = compare_slicing(&[
        "contract",
        "probe",
        "count",
        text(&app),
        "--where",
        predicate,
    ]);
    assert_eq!(exit, 0);
    assert_eq!(packet["question"], "count");
    assert_eq!(packet["status"], "answered");
    assert_eq!(
        packet["result"],
        serde_json::json!({
            "answer": matching, "fails": tuples - matching, "of": tuples,
            "refused": 0, "undefined": 0,
        })
    );
    assert_eq!(receipt["mode"], "sliced");
    let checks = receipt["checks"]
        .as_array()
        .unwrap_or_else(|| panic!("count checks"));
    assert_eq!(checks.len(), 1);
    assert_eq!(checks[0]["criterion"], "--where");
    assert_eq!(checks[0]["mode"], "sliced");
    assert_eq!(checks[0]["full_calls"], tuples);
    assert_eq!(checks[0]["replay_calls"], 0);

    let (witness, receipt, exit) = compare_slicing(&[
        "contract",
        "probe",
        "implies",
        text(&app),
        "--if",
        predicate,
        "--then",
        "false",
    ]);
    assert_eq!(exit, 1);
    assert_eq!(witness["result"]["answer"], "no");
    assert_eq!(witness["result"]["count"], matching);
    assert!(witness["result"]["input"].is_array());
    assert_eq!(receipt["mode"], "sliced");
    assert_eq!(receipt["checks"][0]["replay_calls"], 1);
}

#[test]
fn slicing_names_the_full_check_that_refutes_a_proposal() {
    let app = slicing_fixture("guarded-tick");
    let (packet, receipt, exit) = compare_slicing(&[
        "contract",
        "review",
        text(&app),
        "--gaps",
        "--gaps-laws",
        text(&app.join("false-alarm.zeno")),
        "--format",
        "json",
    ]);
    assert_eq!(exit, 1);
    assert_eq!(packet["gaps"]["status"], "proposal-false-alarm");
    assert_eq!(packet["gaps"]["false_alarm"]["law"], 9000);
    assert!(packet["gaps"]["false_alarm"]["input"].is_array());
    let checks = receipt["checks"]
        .as_array()
        .unwrap_or_else(|| panic!("proposal checks"));
    assert_eq!(checks.len(), 2);
    assert_eq!(checks[0]["criterion"], "gap candidates");
    assert_eq!(checks[0]["mode"], "sliced");
    assert_eq!(checks[1]["criterion"], "proposal check");
    assert_eq!(checks[1]["mode"], "full");
    assert_eq!(checks[1]["reason"], "full-proposal-check");
    assert_eq!(checks[1]["calls"], 216);
    assert_eq!(checks[1]["full_calls"], 216);
    assert_eq!(checks[1]["replay_calls"], 0);
    assert_eq!(receipt["verdict_criterion"], "proposal check");
}

#[test]
fn slicing_names_the_unsigned_proposal_check_that_refutes_genesis() {
    let app = Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("tests/test-data/genesis-proposals/u128-zero-one");
    let root = TempRoot::new("unsigned-proposal");
    let proposal = root.path().join("proposal.zeno");
    fs::write(
        &proposal,
        "law 9000 bad_genesis on commit, genesis = post.100.110 == u128(1);\n",
    )
    .unwrap_or_else(|error| panic!("write genesis proposal: {error}"));
    let (packet, receipt, exit) = compare_slicing(&[
        "contract",
        "review",
        text(&app),
        "--gaps",
        "--gaps-laws",
        text(&proposal),
        "--format",
        "json",
    ]);
    assert_eq!(exit, 1);
    assert_eq!(packet["gaps"]["status"], "proposal-false-alarm");
    assert_eq!(packet["gaps"]["false_alarm"]["at"], "genesis");
    assert_eq!(receipt["mode"], "full");
    assert_eq!(receipt["verdict_criterion"], "proposal check");
    let checks = receipt["checks"]
        .as_array()
        .unwrap_or_else(|| panic!("proposal checks"));
    assert_eq!(checks.len(), 2);
    assert_eq!(checks[0]["criterion"], "gap candidates");
    assert_eq!(checks[0]["reason"], "unsigned-contract");
    assert_eq!(checks[1]["criterion"], "proposal check");
    assert_eq!(checks[1]["engine"], "native-law-evaluator");
    assert_eq!(checks[1]["unit"], "law-frame-call");
    assert_eq!(checks[1]["calls"], 1);
}

#[test]
fn slicing_labels_counter_engines_and_units() {
    let app = slicing_fixture("guarded-tick");
    let count = |predicate| {
        compare_slicing(&[
            "contract",
            "probe",
            "count",
            text(&app),
            "--where",
            predicate,
        ])
    };
    let (packet, receipt, exit) = count("verdict.accept");
    assert_eq!(exit, 0);
    assert_eq!(packet["result"]["answer"], 56);
    let check = &receipt["checks"][0];
    assert_eq!(check["mode"], "full");
    assert_eq!(check["reason"], "scalar-observation-interpreter");
    assert_eq!(check["calls"], 216);
    assert_eq!(check["engine"], "scalar-observation-interpreter");
    assert_eq!(check["unit"], "condition-attempt");

    let (_, receipt, exit) = count("context.102.120 == 1");
    assert_eq!(exit, 0);
    let check = &receipt["checks"][0];
    assert_eq!(check["mode"], "sliced");
    assert_eq!(check["engine"], "native-law-evaluator");
    assert_eq!(check["unit"], "law-frame-call");
}

// Run with the adoption review's omission enabled in the production binary.
// The source patch and launch command live with the review evidence.
#[test]
#[ignore = "requires the adoption review's planted slicer omission"]
fn slicing_retries_all_gap_measures_after_replay_mismatch() {
    let app = slicing_fixture("guarded-tick");
    assert_full_gap_retry(&app, &app.join("reasons.zeno"), &["gap candidates"]);
}

#[test]
#[ignore = "requires the adoption review's planted slicer omission"]
fn slicing_discards_an_earlier_measure_after_a_late_replay_mismatch() {
    let fixture = slicing_fixture("guarded-tick");
    let root = TempRoot::new("late-gap-replay");
    let app = root.path();
    fs::create_dir(app.join("v2"))
        .unwrap_or_else(|error| panic!("create policy directory: {error}"));
    // Move the reason-scoped laws into the proposed criterion. The same
    // omission can now first affect the second measure.
    let source = fs::read_to_string(fixture.join("project.zeno"))
        .unwrap_or_else(|error| panic!("read project: {error}"));
    let (proposed, baseline): (Vec<_>, Vec<_>) = source
        .lines()
        .partition(|line| line.contains(" on reject:"));
    fs::write(app.join("project.zeno"), baseline.join("\n"))
        .unwrap_or_else(|error| panic!("write project: {error}"));
    let policy = fs::read(fixture.join("v2/policy.json"))
        .unwrap_or_else(|error| panic!("read policy: {error}"));
    let mut policy: Value =
        serde_json::from_slice(&policy).unwrap_or_else(|error| panic!("parse policy: {error}"));
    let kinds = policy["law_kinds"]
        .as_object_mut()
        .unwrap_or_else(|| panic!("law kinds"));
    for law in &proposed {
        let id = law
            .split_whitespace()
            .nth(1)
            .unwrap_or_else(|| panic!("scoped law ID"));
        assert!(kinds.remove(id).is_some());
    }
    fs::write(app.join("v2/policy.json"), policy.to_string())
        .unwrap_or_else(|error| panic!("write policy: {error}"));
    let proposal = app.join("reasons.zeno");
    fs::write(&proposal, proposed.join("\n"))
        .unwrap_or_else(|error| panic!("write proposed law scopes: {error}"));
    assert_full_gap_retry(
        app,
        &proposal,
        &["gap candidates", "gap candidates with proposals"],
    );
}

fn assert_full_gap_retry(app: &Path, proposal: &Path, expected_attempts: &[&str]) {
    let (packet, receipt, exit) = compare_slicing(&[
        "contract",
        "review",
        text(app),
        "--gaps",
        "--gaps-laws",
        text(proposal),
        "--format",
        "json",
    ]);
    assert_eq!(exit, 0);
    assert_eq!(packet["gaps"]["status"], "measured");
    assert_eq!(
        packet["gaps"]["proposals"]["after"]["admissible"]["full"]["freedom"]["class"],
        160
    );
    assert_eq!(receipt["mode"], "full");
    let checks = receipt["checks"]
        .as_array()
        .unwrap_or_else(|| panic!("retried checks"));
    for criterion in ["gap candidates", "gap candidates with proposals"] {
        let check = checks
            .iter()
            .find(|check| check["criterion"] == criterion)
            .unwrap_or_else(|| panic!("missing full retry for {criterion}"));
        assert_eq!(check["mode"], "full");
        assert_eq!(check["reason"], "witness-replay-mismatch");
        assert_eq!(check["calls"], check["full_calls"]);
        assert_eq!(check["full_calls"], 4536);
    }
    let attempts = receipt["discarded_checks"]
        .as_array()
        .unwrap_or_else(|| panic!("discarded attempts"));
    assert_eq!(receipt["retry_reason"], "witness-replay-mismatch");
    let attempted: Vec<_> = attempts
        .iter()
        .filter(|check| check["mode"] == "sliced")
        .collect();
    assert_eq!(attempted.len(), expected_attempts.len());
    for (check, criterion) in attempted.iter().zip(expected_attempts) {
        assert_eq!(check["criterion"], *criterion);
        assert!(
            check["slice_sha256"]
                .as_str()
                .is_some_and(|id| !id.is_empty())
        );
    }
    assert_eq!(
        attempted
            .last()
            .unwrap_or_else(|| panic!("mismatching attempt"))["reason"],
        "witness-replay-mismatch"
    );
}

/// The run-time probe evaluates the last tuple of each class as well as the
/// first. On a sound projection it finds no pair and the receipt counts it.
#[test]
fn slicing_probe_calls_are_counted_on_a_sound_projection() {
    let app = slicing_fixture("scalar-context");
    let (packet, receipt, exit) = compare_slicing(&[
        "contract",
        "probe",
        "count",
        text(&app),
        "--where",
        "context.102 == 1",
    ]);
    assert_eq!(exit, 0);
    assert_eq!(packet["result"]["answer"], 6);
    let check = &receipt["checks"][0];
    assert_eq!(check["mode"], "sliced");
    // Two classes of six tuples. Ten of the twelve tuples are evaluated: in
    // each class the first member, the last, and one member for each further
    // value of each column the projection omits. (The first-and-last probe
    // made four calls here; the unprobed lift made two.)
    assert_eq!(check["calls"], 10);
    assert_eq!(check["full_calls"], 12);
    assert_eq!(check["replay_calls"], 0);
}

#[test]
fn slicing_names_the_probe_when_it_saves_no_call() {
    // Three classes of four tuples (by the amount). Probing each class would
    // evaluate every tuple, so every tuple is evaluated and the receipt says
    // why. The projection is not the identity.
    let app = slicing_fixture("scalar-context");
    let (packet, receipt, exit) = compare_slicing(&[
        "contract",
        "probe",
        "count",
        text(&app),
        "--where",
        "pre.100.110 == 1",
    ]);
    assert_eq!(exit, 0);
    assert_eq!(packet["result"]["answer"], 4);
    let check = &receipt["checks"][0];
    assert_eq!(check["mode"], "full");
    assert_eq!(check["reason"], "probe-saves-no-call");
    assert_eq!(check["calls"], 12);
    assert_eq!(check["full_calls"], 12);
}

#[test]
fn slicing_probes_a_condition_that_holds_at_a_middle_value() {
    // 324 tuples; the condition reads one three-valued state field. Six
    // classes (the field's value and the outcome), and nine evaluated members
    // of each: the first, the last, and one for each further value of each
    // omitted column.
    let app = slicing_fixture("slicing-control-three");
    let (packet, receipt, exit) = compare_slicing(&[
        "contract",
        "probe",
        "count",
        text(&app),
        "--where",
        "pre.100.110 == 1",
    ]);
    assert_eq!(exit, 0);
    assert_eq!(packet["result"]["answer"], 108);
    let check = &receipt["checks"][0];
    assert_eq!(check["mode"], "sliced");
    assert_eq!(check["calls"], 54);
    assert_eq!(check["full_calls"], 324);
}
