//! Stability is a certificate condition, separate from reaching the right value.
//! The answer surface refuses instability. Its explicit diagnostic view lets
//! the tests inspect every approximant, including premature ones.

use std::collections::BTreeMap;
use std::path::PathBuf;
use std::process::{Command, Output};
use std::time::{SystemTime, UNIX_EPOCH};

#[path = "support/closed_table_laws.rs"]
mod closed_table_laws;

struct Scratch(PathBuf);

impl Scratch {
    fn new() -> Self {
        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap_or_else(|error| panic!("fixture clock: {error}"))
            .as_nanos();
        let path =
            std::env::temp_dir().join(format!("table-stability-{}-{nonce}", std::process::id()));
        std::fs::create_dir(&path).unwrap_or_else(|error| panic!("fixture directory: {error}"));
        Self(path)
    }
}

impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

fn certificate_source(n: usize, edges: u64, good: u64, updates: usize) -> String {
    let bits = |mask: u64| {
        (0..n)
            .map(|i| ((mask >> i) & 1).to_string())
            .collect::<Vec<_>>()
            .join(",")
    };
    let mut source = format!(
        "zeno 1; project 1 stability; type 100 state S; type 101 command C;
         type 102 context X; type 103 int Zero in 0..=0; type 104 int Bit in 0..=1;
         field 300 100 padding 103; field 301 101 dummy 103;
         variant 302 102 Session none;
         const table 110 good 104 size {n} [{}];\n",
        bits(good)
    );
    for i in 0..n {
        source.push_str(&format!(
            "const table {} edge{i} 104 size {n} [{}];\n",
            120 + i,
            bits(edges >> (i * n))
        ));
    }
    source.push_str(
        "component 400 core { owns 100; reads pre.100; writes post.100;
         contexts context.102; budget steps 4096; } merge [400];\n",
    );
    let edge = (0..n)
        .map(|i| format!("(i == {i} && edge{i}[j] == 1)"))
        .collect::<Vec<_>>()
        .join(" || ");
    let has_move = format!("exists j in table 110 {{ {edge} }}");
    let predecessor = |table: &str| {
        format!("(({has_move}) && forall j in table 110 {{ !({edge}) || {table}[j] }})")
    };
    for step in 1..=updates {
        let previous = if step == 1 {
            has_move.clone()
        } else {
            predecessor(&format!("z{}", step - 1))
        };
        source.push_str(&format!(
            "derived table {} z{step}[i] in table 110 rounds {n} {{
             default {} || (good[i] == 1 && ({previous})); }};\n",
            700 + step,
            predecessor(&format!("z{step}"))
        ));
    }
    source.push_str("law 499 domain on commit, genesis = true;\n");
    for i in 0..n {
        source.push_str(&format!(
            "law {} win{i} on commit = z{updates}[{i}];\n",
            500 + i
        ));
    }
    let previous = if updates == 1 {
        "true".to_owned()
    } else {
        format!("z{}[i]", updates - 1)
    };
    source.push_str(&format!(
        "derived table 900 stable[s] in table 110 rounds {n} {{
         default forall i in table 110 {{
           (!z{updates}[i] || {previous}) && (!({previous}) || z{updates}[i]) }};
         }};
         law 600 stable on commit = stable[0];\n"
    ));
    // Retain every computed approximant, not just the last winning set.
    for step in 1..=updates {
        for i in 0..n {
            source.push_str(&format!(
                "law {} step{step}_{i} on commit = z{step}[{i}];\n",
                1000 + step * 64 + i
            ));
        }
    }
    source
}

fn expand(source: &str, options: &[&str]) -> Output {
    let scratch = Scratch::new();
    let path = scratch.0.join("project.zeno");
    std::fs::write(&path, source).unwrap_or_else(|error| panic!("fixture write: {error}"));
    Command::new(env!("CARGO_BIN_EXE_zeno-fcis"))
        .args(["--no-kb", "check", "--expand"])
        .args(options)
        .arg(&path)
        .output()
        .unwrap_or_else(|error| panic!("fixture expansion: {error}"))
}

const STABLE_LAW: &str = "law 510 stable on commit = stable[0];";
const RENAMED_LAW: &str = "law 510 converged on commit = stable[0];";
const REQUIRE_STABLE: &str = "--require-stable";
const WITHDRAWAL_WINDOW: &str =
    include_str!("../../../examples/contract-tables/games/withdrawal-window/project.zeno");
const MISSING_STABLE: &str = "the required stable law is missing";
const STABILITY_REQUIRED: &str = "stable law must expand to true";

fn one_update_withdrawal_window() -> String {
    let (first, rest) = WITHDRAWAL_WINDOW
        .split_once("derived table 702 z2")
        .unwrap_or_else(|| panic!("z2"));
    let (_, stable) = rest
        .split_once("derived table 704 stable")
        .unwrap_or_else(|| panic!("stability table"));
    format!("{first}derived table 704 stable{stable}")
        .replace(
            "(!z2[i] || z3[i]) && (!z3[i] || z2[i])",
            "(!true || z1[i]) && (!z1[i] || true)",
        )
        .replace("= z3[", "= z1[")
}

fn assert_game_refusal(source: &str, reason: &str) {
    let output = expand(source, &[REQUIRE_STABLE, "--format", "json"]);
    assert_eq!(output.status.code(), Some(2), "{output:?}");
    let packet: serde_json::Value = serde_json::from_slice(&output.stdout)
        .unwrap_or_else(|error| panic!("refusal JSON: {error:?}"));
    assert_eq!(packet["error"]["code"], "unstable-table-game");
    assert!(
        packet["error"]["message"]
            .as_str()
            .unwrap_or_else(|| panic!("reason"))
            .contains(reason),
        "{packet}"
    );
    assert!(packet.get("expansion").is_none(), "{packet}");
}

#[test]
fn a_game_with_the_stability_law_deleted_is_refused() {
    let source = one_update_withdrawal_window();
    assert!(source.contains(STABLE_LAW));
    assert_game_refusal(&source.replace(STABLE_LAW, ""), MISSING_STABLE);
}

#[test]
fn a_game_with_the_stability_law_renamed_is_refused() {
    let source = one_update_withdrawal_window();
    assert!(source.contains(STABLE_LAW));
    let renamed = source.replace(STABLE_LAW, RENAMED_LAW);
    assert_game_refusal(&renamed, MISSING_STABLE);

    let renamed = WITHDRAWAL_WINDOW.replace(STABLE_LAW, RENAMED_LAW);
    let output = expand(&renamed, &[]);
    assert!(output.status.success(), "{output:?}");
    assert!(
        String::from_utf8_lossy(&output.stdout).contains("law 510 converged on commit = true;")
    );
    assert_game_refusal(&renamed, MISSING_STABLE);
}

#[test]
fn plain_human_expansion_warns_about_literal_false_stability() {
    let source = one_update_withdrawal_window();
    let output = expand(&source, &[]);
    assert!(output.status.success(), "{output:?}");
    let stdout = String::from_utf8_lossy(&output.stdout);
    assert!(stdout.contains("law 510 stable on commit = false;"));
    assert!(stdout.contains("law 600 from_open on commit = true;"));
    let stderr = String::from_utf8_lossy(&output.stderr);
    let warnings: Vec<_> = stderr
        .lines()
        .filter(|line| line.starts_with("warning: "))
        .collect();
    assert_eq!(warnings.len(), 1, "{stderr}");
    for text in ["`stable`", "`false`", "`true`", REQUIRE_STABLE] {
        assert!(warnings[0].contains(text), "{stderr}");
    }

    for source in [
        WITHDRAWAL_WINDOW.to_owned(),
        source.replace(STABLE_LAW, ""),
        source.replace(STABLE_LAW, RENAMED_LAW),
    ] {
        let output = expand(&source, &[]);
        assert!(output.status.success(), "{output:?}");
        assert!(!String::from_utf8_lossy(&output.stderr).contains("warning: "));
    }
}

#[test]
fn plain_json_expansion_reports_a_nonliteral_stability_formula() {
    let source = include_str!("../../../examples/contract-tables/fee-tiers/project.zeno");
    let law = "law 502 stable on commit = post.100.130 == post.100.130;";
    let output = expand(&format!("{source}\n{law}\n"), &["--format", "json"]);
    assert!(output.status.success(), "{output:?}");
    let packet: serde_json::Value = serde_json::from_slice(&output.stdout)
        .unwrap_or_else(|error| panic!("expansion JSON: {error:?}"));
    assert_eq!(packet["status"], "expanded");
    assert_eq!(packet["canonical_match"], true);
    assert!(
        packet["expansion"]
            .as_str()
            .unwrap_or_else(|| panic!("expansion"))
            .contains(law)
    );
    let warnings = packet["warnings"]
        .as_array()
        .unwrap_or_else(|| panic!("warnings array"));
    assert_eq!(warnings.len(), 1, "{packet}");
    let message = warnings[0]["message"]
        .as_str()
        .unwrap_or_else(|| panic!("warning message"));
    for text in ["`stable`", "nonliteral formula", "`true`", REQUIRE_STABLE] {
        assert!(message.contains(text), "{message}");
    }
    let stderr = String::from_utf8_lossy(&output.stderr);
    assert_eq!(stderr, format!("warning: {message}\n"));
}

#[test]
fn a_game_requires_literal_truth_in_its_stability_law() {
    assert!(WITHDRAWAL_WINDOW.contains(STABLE_LAW));
    for formula in [
        "pre.100.210[0] == post.100.210[0]",
        "forall i in table 110 { (!z2[i] || z3[i]) && (!z3[i] || z2[i]) }",
        "forall i in table 110 { (!z1[i] || z2[i]) && (!z2[i] || z1[i]) }",
    ] {
        let source = WITHDRAWAL_WINDOW.replace(
            STABLE_LAW,
            &format!("law 510 stable on commit = {formula};"),
        );
        assert_game_refusal(&source, STABILITY_REQUIRED);
    }
}

fn certificate(
    n: usize,
    edges: u64,
    good: u64,
    updates: usize,
    options: &[&str],
) -> BTreeMap<u32, bool> {
    let source = certificate_source(n, edges, good, updates);
    let options = [REQUIRE_STABLE]
        .into_iter()
        .chain(options.iter().copied())
        .collect::<Vec<_>>();
    expanded_laws(&source, expand(&source, &options))
}

fn expanded_laws(source: &str, output: Output) -> BTreeMap<u32, bool> {
    assert!(output.status.success(), "{source}\n{output:?}");
    let expanded = String::from_utf8(output.stdout)
        .unwrap_or_else(|error| panic!("fixture expansion encoding: {error}"));
    closed_table_laws::laws(&expanded)
}

#[test]
fn expand_refuses_a_buchi_chain_without_its_final_repeat() {
    // A goal followed by an absorbing non-goal, one removal per update.
    let states = 2;
    let edges = chain(states);
    let goal = 1;
    let truncated = certificate_source(states, edges, goal, states);
    let refused = expand(&truncated, &[REQUIRE_STABLE]);
    assert_eq!(
        refused.status.code(),
        Some(2),
        "truncated Büchi chain: {refused:?}"
    );
    assert!(refused.stdout.is_empty());
    assert!(String::from_utf8_lossy(&refused.stderr).contains("stable law must expand to true"));

    let refused = expand(&truncated, &[REQUIRE_STABLE, "--format", "json"]);
    assert_eq!(refused.status.code(), Some(2), "{refused:?}");
    let json: serde_json::Value = serde_json::from_slice(&refused.stdout)
        .unwrap_or_else(|error| panic!("refusal JSON: {error:?}"));
    assert_eq!(json["error"]["code"], "unstable-table-game");
    assert!(json.get("expansion").is_none());

    let diagnostic = expand(&truncated, &[REQUIRE_STABLE, "--show-unstable"]);
    assert!(diagnostic.status.success(), "{diagnostic:?}");
    assert!(String::from_utf8_lossy(&diagnostic.stderr).contains("provisional"));
    let text = String::from_utf8(diagnostic.stdout)
        .unwrap_or_else(|error| panic!("diagnostic text: {error:?}"));
    assert!(!closed_table_laws::laws(&text)[&600]);

    let full = certificate_source(states, edges, goal, states + 1);
    let accepted = expand(&full, &[REQUIRE_STABLE]);
    assert!(accepted.status.success(), "{accepted:?}");
    let text = String::from_utf8(accepted.stdout)
        .unwrap_or_else(|error| panic!("expansion text: {error:?}"));
    let laws = closed_table_laws::laws(&text);
    assert!(laws[&600]);
    assert_eq!(answers(&laws, states), vec![false; states]);
}

fn chain(n: usize) -> u64 {
    (0..n).fold(0, |edges, i| edges | (1 << (i * n + (i + 1).min(n - 1))))
}

fn answers(laws: &BTreeMap<u32, bool>, n: usize) -> Vec<bool> {
    (0..n).map(|i| laws[&(500 + i as u32)]).collect()
}

#[test]
fn total_chains_need_an_adjacent_repeat_after_reaching_the_fixed_point() {
    for n in 1..=8 {
        for updates in 1..=n + 1 {
            let laws = certificate(
                n,
                chain(n),
                (1 << (n - 1)) - 1,
                updates,
                &["--show-unstable"],
            );
            for step in 1..=updates {
                let row: Vec<_> = (0..n)
                    .map(|i| laws[&((1000 + step * 64 + i) as u32)])
                    .collect();
                let expected: Vec<_> = (0..n).map(|i| i < n.saturating_sub(step)).collect();
                assert_eq!(row, expected, "n={n}, updates={updates}, step={step}");
            }
            assert_eq!(
                laws[&600],
                updates == n + 1,
                "n={n}, updates={updates}: stability must require an adjacent repeat"
            );
        }
    }
}

#[test]
fn full_chain_certificate_is_accepted() {
    for n in 1..=8 {
        let updates = n + 1;
        let laws = certificate(n, chain(n), (1 << (n - 1)) - 1, updates, &[]);
        assert!(
            laws[&600],
            "n={n}, updates={updates}: the full certificate must have an adjacent repeat"
        );
        assert_eq!(answers(&laws, n), vec![false; n]);
    }
}

/// Independently enumerate reachable simple cycles. All supplied graphs are total.
fn every_lasso_is_good(n: usize, edges: u64, good: u64) -> Vec<bool> {
    assert!((0..n).all(|i| (0..n).any(|j| edges & (1 << (i * n + j)) != 0)));
    (0..n)
        .map(|start| {
            let mut todo = vec![(start, vec![start])];
            while let Some((at, path)) = todo.pop() {
                for next in 0..n {
                    if edges & (1 << (at * n + next)) == 0 {
                        continue;
                    }
                    if let Some(index) = path.iter().position(|node| *node == next) {
                        if path[index..].iter().all(|node| good & (1 << node) == 0) {
                            return false;
                        }
                    } else {
                        let mut extended = path.clone();
                        extended.push(next);
                        todo.push((next, extended));
                    }
                }
            }
            true
        })
        .collect()
}

#[test]
fn premature_certificates_are_refused_even_when_the_answer_is_right() {
    let mut cases = Vec::new();
    for n in 1..=8 {
        for updates in 1..=n + 1 {
            cases.push((n, chain(n), (1 << (n - 1)) - 1, updates, updates == n + 1));
        }
    }
    // Total two-state graphs: two self-loops; then add the escape 0 -> 1.
    for edges in [9, 11] {
        for updates in 1..=3 {
            cases.push((
                2,
                edges,
                1,
                updates,
                updates >= if edges == 9 { 2 } else { 3 },
            ));
        }
    }
    let (mut wrong, mut lucky, mut accepted) = (0, 0, 0);
    for (n, edges, good, updates, stable) in cases {
        let source = certificate_source(n, edges, good, updates);
        let output = expand(&source, &[REQUIRE_STABLE]);
        let output = if stable {
            output
        } else {
            assert_eq!(output.status.code(), Some(2), "{source}\n{output:?}");
            assert!(output.stdout.is_empty(), "{source}\n{output:?}");
            assert!(
                String::from_utf8_lossy(&output.stderr).contains(STABILITY_REQUIRED),
                "{source}\n{output:?}"
            );
            expand(&source, &[REQUIRE_STABLE, "--show-unstable"])
        };
        let laws = expanded_laws(&source, output);
        assert_eq!(
            laws[&600], stable,
            "n={n}, edges={edges}, updates={updates}: certificate stability"
        );
        let actual = answers(&laws, n);
        let expected = every_lasso_is_good(n, edges, good);
        if laws[&600] {
            assert_eq!(actual, expected, "n={n}, edges={edges}, updates={updates}");
            accepted += 1;
        } else if actual == expected {
            lucky += 1;
        } else {
            wrong += 1;
        }
        println!(
            "n={n} edges={edges} good={good} updates={updates} stable={} answer={actual:?} lasso={expected:?}",
            laws[&600]
        );
    }
    assert_eq!(
        (wrong, lucky, accepted),
        (29, 10, 11),
        "every premature certificate, including a right answer without a repeat, must be refused"
    );
}
