//! Exercise the public emission, help, discovery and conformance commands.
#![allow(clippy::unwrap_used)]
use serde_json::Value;
use std::{fs, path::PathBuf, process::Command};

fn cli(args: &[&str]) -> std::process::Output {
    Command::new(env!("CARGO_BIN_EXE_zeno-fcis"))
        .args(args)
        .output()
        .unwrap()
}
fn json(args: &[&str]) -> Value {
    let output = cli(args);
    assert!(
        output.status.success(),
        "{}\n{}",
        String::from_utf8_lossy(&output.stdout),
        String::from_utf8_lossy(&output.stderr)
    );
    serde_json::from_slice(&output.stdout).unwrap()
}

#[test]
fn haskell_help_and_discovery_expose_the_registered_abi() {
    for command in ["run", "verify"] {
        let output = cli(&["synth", command, "--help"]);
        assert!(output.status.success());
        assert!(String::from_utf8_lossy(&output.stdout).contains("haskell"));
    }
    let discovery = json(&["synth", "discover"]);
    let target = discovery["targets"]
        .as_array()
        .unwrap()
        .iter()
        .find(|t| t["language"] == "haskell")
        .unwrap();
    assert_eq!(target["extension"], "hs");
    assert!(
        target["abi"]
            .as_str()
            .unwrap()
            .contains("Either Refusal [Integer]")
    );
    assert!(
        target["conformance_invocation"]
            .as_str()
            .unwrap()
            .contains("-package base")
    );
}

struct Temp(PathBuf);
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
#[ignore = "requires GHC; tools/check_haskell_adapter.py reports missing GHC as SKIP (exit 77)"]
fn haskell_cli_emission_and_complete_conformance() {
    let root = Temp(std::env::temp_dir().join(format!("zeno-haskell-cli-{}", std::process::id())));
    fs::create_dir(&root.0).unwrap();
    let out = root.0.join("artifact");
    let problem =
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("templates/durable-counter/synthesis.json");
    let selection = [
        problem.to_str().unwrap(),
        "--target",
        "haskell",
        "--out",
        out.to_str().unwrap(),
    ];
    let mut args = vec!["synth", "run"];
    args.extend(selection);
    let emitted = json(&args);
    assert_eq!(emitted["runtime_conformance"], "not-run");
    assert_eq!(emitted["authority"], "none");
    assert!(out.join("transition.hs").is_file());
    args.push("--check");
    assert_eq!(json(&args)["status"], "current");
    let mut args = vec!["synth", "verify"];
    args.extend(selection);
    let ghc = std::env::var("GHC_BIN").ok();
    if let Some(ref ghc) = ghc {
        args.extend(["--tool", ghc]);
    }
    let verified = json(&args);
    assert_eq!(verified["status"], "passed");
    assert_eq!(verified["target"], "haskell");
    assert_eq!(verified["inputs_checked"], 64);
    assert_eq!(verified["authority"], "none");
    // Runtime absence remains unknown; source emission itself needs no GHC.
    let mut missing = vec!["synth", "verify"];
    missing.extend(selection);
    missing.extend(["--tool", "/zeno-fcis-missing-ghc"]);
    let output = cli(&missing);
    assert_eq!(output.status.code(), Some(2));
    let failure: Value = serde_json::from_slice(&output.stdout).unwrap();
    assert_eq!(failure["status"], "conformance-unknown");
    assert_eq!(failure["detail"]["code"], "tool-missing");
}
