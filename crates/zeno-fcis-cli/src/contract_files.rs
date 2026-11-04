//! Application contracts on disk.
//!
//! `zeno-fcis generate contract` reads an application's `project.zeno`,
//! `v2/policy.json` and the retained files of every adoption and evolution it
//! lists, and
//! writes or checks `v2/schema.zcve`, `src/v2_contract.rs`, `v2/policy.zcve`
//! and each superseded version's `src/v2_contract_v{k}.rs` and
//! `v2/policy_v{k}.zcve`, in the same directory or, with `--out`, in
//! another. `zeno-fcis new --contract` builds a new application
//! around them, and `zeno-fcis contract adopt` records one more adoption.
//! Generation is the pure `crate::contract::generate_contract`; this module
//! only reads and writes files.

use std::fs::{self, OpenOptions};
use std::io::Read;
use std::path::Path;

use serde_json::{Value, json};

use crate::binding::{self, Refusal};
use crate::contract::{
    AdoptionSources, ContractError, ContractSources, Current, EVOLUTION_MIGRATION,
    EVOLUTION_REVIEW, EvolutionSources, GeneratedContract, adoption_directory, evolution_directory,
    generate_contract, shortcut_file,
};
use crate::transform::sha256_hex;
use crate::{
    BLOCKED, FAILURE, INVALID, JSON_SCHEMA, OK, OutputFormat, artifact_is_current, atomic_create,
    atomic_replace, print_json,
};

mod zal_provenance;

/// Largest input file read; real declarations and rules are far smaller.
const INPUT_LIMIT: u64 = 16 * 1024 * 1024;

pub(crate) const PROJECT: &str = "project.zeno";
pub(crate) const RULES: &str = "v2/policy.json";
pub(crate) const SCHEMA_ORIGIN: &str = "v2/schema-origin.json";
pub(crate) const EXAMPLES: &str = "tests/decision-examples.txt";
const SCHEMA: &str = "v2/schema.zcve";
const SOURCE: &str = "src/v2_contract.rs";
const POLICY: &str = "v2/policy.zcve";
/// An adoption's retained candidate and receipt, inside `adoption_directory`.
pub(crate) const ADOPTED_PROGRAM: &str = "program.zcve";
pub(crate) const ADOPTED_RECEIPT: &str = "receipt.json";

/// The source every application built from a contract shares.
const APPLICATION: &[(&str, &str)] = &[
    ("src/lib.rs", include_str!("../contract-app/src/lib.rs")),
    ("src/cli.rs", include_str!("../contract-app/src/cli.rs")),
    ("src/relay.rs", include_str!("../contract-app/src/relay.rs")),
    (
        "tools/relay.py",
        include_str!("../contract-app/tools/relay.py"),
    ),
    (
        "tools/operations.py",
        include_str!("../contract-app/tools/operations.py"),
    ),
    (
        "src/examples.rs",
        include_str!("../contract-app/src/examples.rs"),
    ),
    (
        "src/session.rs",
        include_str!("../contract-app/src/session.rs"),
    ),
    ("src/main.rs", include_str!("../contract-app/src/main.rs")),
    (
        "tests/decisions.rs",
        include_str!("../contract-app/tests/decisions.rs"),
    ),
];
const COLLECTION_APPLICATION: &[(&str, &str)] = &[
    ("src/lib.rs", include_str!("../contract-app/src/lib.rs")),
    (
        "src/examples.rs",
        include_str!("../contract-app/src/examples.rs"),
    ),
    ("src/main.rs", include_str!("../collection-app/main.rs")),
    ("src/app.rs", include_str!("../collection-app/app.rs")),
    (
        "src/app/operations.rs",
        include_str!("../collection-app/app/operations.rs"),
    ),
    (
        "src/app/journal.rs",
        include_str!("../collection-app/app/journal.rs"),
    ),
    (
        "src/app/previous.rs",
        include_str!("../collection-app/app/previous.rs"),
    ),
    (
        "www/index.html",
        include_str!("../collection-app/index.html"),
    ),
    ("www/form.js", include_str!("../collection-app/form.js")),
    (
        "tests/decisions.rs",
        include_str!("../collection-app/decisions.rs"),
    ),
    (
        "tests/collection_journey.rs",
        include_str!("../collection-app/journey.rs"),
    ),
    (
        "tests/collection_history.rs",
        include_str!("../collection-app/history.rs"),
    ),
    (
        "tests/support/mod.rs",
        include_str!("../source-snapshots/zeno-fcis-ingress/tests/support/mod.rs.txt"),
    ),
];
const COLLECTION_MANIFEST: &str = include_str!("../collection-app/Cargo.toml.in");
const COLLECTION_README: &str = include_str!("../collection-app/README.in");
const NUMERIC_APPLICATION: &[(&str, &str)] = &[
    ("src/lib.rs", include_str!("../contract-app/numeric/lib.rs")),
    (
        "src/main.rs",
        include_str!("../contract-app/numeric/main.rs"),
    ),
    (
        "src/examples.rs",
        include_str!("../contract-app/src/numeric_examples.rs"),
    ),
    (
        "tests/decisions.rs",
        include_str!("../contract-app/numeric/decisions.rs"),
    ),
];
const NUMERIC_MANIFEST: &str = include_str!("../contract-app/numeric/Cargo.toml.in");
const NUMERIC_README: &str = include_str!("../contract-app/numeric/README.md.in");
const MANIFEST: &str = include_str!("../contract-app/Cargo.toml.in");
const README: &str = include_str!("../contract-app/README.md.in");
/// The examples file of an application whose contract supplies none.
const NO_EXAMPLES: &str = include_str!("../contract-app/decision-examples.txt");

/// Why no files were produced.
pub(crate) enum Failure {
    /// An input could not be read: exit `FAILURE`.
    Read(String),
    /// The contract is invalid: exit `INVALID`.
    Invalid { place: String, reason: String },
    /// No source tree binds the application: exit `BLOCKED` without one,
    /// `INVALID` for one that cannot.
    Binding(Refusal),
}

impl From<ContractError> for Failure {
    fn from(error: ContractError) -> Self {
        Self::Invalid {
            place: error.place().to_owned(),
            reason: error.reason().to_owned(),
        }
    }
}

pub(crate) fn invalid(place: &str, reason: impl std::fmt::Display) -> Failure {
    Failure::Invalid {
        place: place.to_owned(),
        reason: reason.to_string(),
    }
}

/// The retained files of one adoption, read from disk.
pub(crate) struct AdoptionFiles {
    pub(crate) candidate: Vec<u8>,
    pub(crate) receipt: Vec<u8>,
}

/// The retained files of one evolution, read from `v2/evolutions/n/`.
pub(crate) struct EvolutionFiles {
    pub(crate) project: String,
    pub(crate) rules: String,
    pub(crate) adoptions: Vec<AdoptionFiles>,
    pub(crate) review: Vec<u8>,
    /// `migration.json`, for a migration.
    pub(crate) migration: Option<Vec<u8>>,
    /// Each shortcut the rules list, by the version it starts at.
    pub(crate) shortcuts: Vec<(u32, Vec<u8>)>,
}

/// The inputs a contract is generated from, as read from `dir`.
pub(crate) struct Inputs {
    pub(crate) project: String,
    pub(crate) rules: String,
    pub(crate) origin: Option<String>,
    pub(crate) adoptions: Vec<AdoptionFiles>,
    pub(crate) evolutions: Vec<EvolutionFiles>,
}

/// How many entries the rules file lists under `key`; the generator
/// validates the rules, this only counts the retained files to read.
fn listed(rules: &str, key: &str) -> usize {
    serde_json::from_str::<Value>(rules)
        .ok()
        .and_then(|rules| Some(rules.get(key)?.as_array()?.len()))
        .unwrap_or(0)
}

/// For evolution `ordinal` of `rules`, whether it is a migration, and the
/// version each of its shortcuts starts at. The generator validates the
/// rules; this only finds the retained files to read.
fn migration_files(rules: &str, ordinal: usize) -> (bool, Vec<u32>) {
    let entry = serde_json::from_str::<Value>(rules).ok().and_then(|rules| {
        rules
            .get("evolutions")?
            .as_array()?
            .get(ordinal.checked_sub(1)?)
            .cloned()
    });
    let Some(entry) = entry else {
        return (false, Vec::new());
    };
    let migration = entry.get("kind").and_then(Value::as_str) == Some("migration");
    let shortcuts = entry
        .get("shortcuts")
        .and_then(Value::as_array)
        .map(|shortcuts| {
            shortcuts
                .iter()
                .filter_map(|shortcut| u32::try_from(shortcut.get("from_version")?.as_u64()?).ok())
                .collect()
        })
        .unwrap_or_default();
    (migration, shortcuts)
}

/// The retained candidate and receipt of every adoption `rules` lists,
/// under `base` in `dir`.
fn read_adoptions(dir: &Path, base: &str, rules: &str) -> Result<Vec<AdoptionFiles>, Failure> {
    (1..=listed(rules, "adoptions"))
        .map(|ordinal| {
            let directory = format!("{base}{}", adoption_directory(ordinal));
            Ok(AdoptionFiles {
                candidate: read_file(dir, &format!("{directory}/{ADOPTED_PROGRAM}"))?,
                receipt: read_file(dir, &format!("{directory}/{ADOPTED_RECEIPT}"))?,
            })
        })
        .collect()
}

impl Inputs {
    pub(crate) fn read(dir: &Path) -> Result<Self, Failure> {
        let project = read_text(dir, PROJECT)?;
        let rules = read_text(dir, RULES)?;
        Self::read_with_base(dir, project, rules)
    }

    /// Read retained lineage files against the already captured source bytes.
    pub(crate) fn read_with_base(
        dir: &Path,
        project: String,
        rules: String,
    ) -> Result<Self, Failure> {
        let origin = match read_input(&dir.join(SCHEMA_ORIGIN)) {
            Ok(bytes) => Some(text(SCHEMA_ORIGIN, bytes)?),
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => None,
            Err(error) => return Err(Failure::Read(format!("read {SCHEMA_ORIGIN}: {error}"))),
        };
        let adoptions = read_adoptions(dir, "", &rules)?;
        let evolutions = (1..=listed(&rules, "evolutions"))
            .map(|ordinal| {
                let base = format!("{}/", evolution_directory(ordinal));
                let era_rules = read_text(dir, &format!("{base}{RULES}"))?;
                let (migration, shortcuts) = migration_files(&rules, ordinal);
                Ok(EvolutionFiles {
                    project: read_text(dir, &format!("{base}{PROJECT}"))?,
                    adoptions: read_adoptions(dir, &base, &era_rules)?,
                    rules: era_rules,
                    review: read_file(dir, &format!("{base}{EVOLUTION_REVIEW}"))?,
                    migration: migration
                        .then(|| read_file(dir, &format!("{base}{EVOLUTION_MIGRATION}")))
                        .transpose()?,
                    shortcuts: shortcuts
                        .into_iter()
                        .map(|from| {
                            Ok((
                                from,
                                read_file(dir, &format!("{base}{}", shortcut_file(from)))?,
                            ))
                        })
                        .collect::<Result<_, Failure>>()?,
                })
            })
            .collect::<Result<_, Failure>>()?;
        crate::contract::genesis_domain::check(&project, &rules)?;
        Ok(Self {
            project,
            rules,
            origin,
            adoptions,
            evolutions,
        })
    }

    pub(crate) fn sources<'a>(
        &'a self,
        rules: &'a str,
        adoptions: &'a [AdoptionSources<'a>],
        evolutions: &'a [EvolutionSources<'a>],
    ) -> ContractSources<'a> {
        ContractSources {
            project: &self.project,
            rules,
            schema_origin: self.origin.as_deref(),
            adoptions,
            replayed: &[],
            evolutions,
        }
    }

    /// Every evolution's retained files as the generator reads them.
    pub(crate) fn evolution_sources(&self) -> Vec<EvolutionSources<'_>> {
        self.evolutions
            .iter()
            .map(|files| EvolutionSources {
                project: &files.project,
                rules: &files.rules,
                adoptions: files
                    .adoptions
                    .iter()
                    .map(|adoption| AdoptionSources {
                        candidate: &adoption.candidate,
                        receipt: &adoption.receipt,
                    })
                    .collect(),
                review: &files.review,
                migration: files.migration.as_deref(),
                shortcuts: files
                    .shortcuts
                    .iter()
                    .map(|(_, bytes)| bytes.as_slice())
                    .collect(),
            })
            .collect()
    }

    /// Every retained file, by path in the application: each adoption's
    /// candidate and receipt, then each evolution's contract, adoptions and
    /// review.
    pub(crate) fn retained(&self) -> Vec<(String, Vec<u8>)> {
        let mut files = Vec::new();
        let adoptions = |files: &mut Vec<(String, Vec<u8>)>, base: &str, list: &[AdoptionFiles]| {
            for (index, adoption) in list.iter().enumerate() {
                let directory = format!("{base}{}", adoption_directory(index + 1));
                files.push((
                    format!("{directory}/{ADOPTED_PROGRAM}"),
                    adoption.candidate.clone(),
                ));
                files.push((
                    format!("{directory}/{ADOPTED_RECEIPT}"),
                    adoption.receipt.clone(),
                ));
            }
        };
        adoptions(&mut files, "", &self.adoptions);
        for (index, evolution) in self.evolutions.iter().enumerate() {
            let base = format!("{}/", evolution_directory(index + 1));
            files.push((
                format!("{base}{PROJECT}"),
                evolution.project.clone().into_bytes(),
            ));
            files.push((
                format!("{base}{RULES}"),
                evolution.rules.clone().into_bytes(),
            ));
            adoptions(&mut files, &base, &evolution.adoptions);
            files.push((
                format!("{base}{EVOLUTION_REVIEW}"),
                evolution.review.clone(),
            ));
            if let Some(migration) = &evolution.migration {
                files.push((format!("{base}{EVOLUTION_MIGRATION}"), migration.clone()));
            }
            for (from, shortcut) in &evolution.shortcuts {
                files.push((format!("{base}{}", shortcut_file(*from)), shortcut.clone()));
            }
        }
        files
    }

    pub(crate) fn adoption_sources(&self) -> Vec<AdoptionSources<'_>> {
        self.adoptions
            .iter()
            .map(|files| AdoptionSources {
                candidate: &files.candidate,
                receipt: &files.receipt,
            })
            .collect()
    }

    pub(crate) fn generate(&self) -> Result<GeneratedContract, Failure> {
        let adoptions = self.adoption_sources();
        let evolutions = self.evolution_sources();
        Ok(generate_contract(self.sources(
            &self.rules,
            &adoptions,
            &evolutions,
        ))?)
    }

    /// Replay this immutable snapshot and expose only the generator's verified
    /// current contract, whose rebuilt schema and policy match generation.
    pub(crate) fn with_current<R>(
        &self,
        work: impl FnOnce(Current<'_>) -> Result<R, ContractError>,
    ) -> Result<R, Failure> {
        let adoptions = self.adoption_sources();
        let evolutions = self.evolution_sources();
        let sources = self.sources(&self.rules, &adoptions, &evolutions);
        let generated = generate_contract(sources)?;
        Ok(crate::contract::with_current(sources, &generated, work)?)
    }
}

/// The generated files in report order: the three every contract has, then
/// each superseded version's source and policy.
pub(crate) fn outputs(generated: &GeneratedContract) -> Vec<(String, &[u8])> {
    let mut files = vec![
        (SCHEMA.to_owned(), generated.schema()),
        (SOURCE.to_owned(), generated.source().as_bytes()),
        (POLICY.to_owned(), generated.policy()),
    ];
    for (index, previous) in generated.previous().iter().enumerate() {
        let version = index + 1;
        files.push((
            format!("src/v2_contract_v{version}.rs"),
            previous.source().as_bytes(),
        ));
        files.push((format!("v2/policy_v{version}.zcve"), previous.policy()));
        if let Some(schema) = previous.schema() {
            files.push((format!("v2/schema_v{version}.zcve"), schema));
        }
    }
    files
}

/// `zeno-fcis generate contract`: reads the contract in `dir` and writes or
/// checks the generated files in `out`, by default `dir` itself.
pub(crate) fn run(dir: &Path, out: Option<&Path>, check_only: bool, format: OutputFormat) -> u8 {
    let generated = match Inputs::read(dir).and_then(|inputs| inputs.generate()) {
        Ok(generated) => generated,
        Err(failure) => return report_failure(dir, failure, format),
    };
    let out = out.unwrap_or(dir);
    let files = outputs(&generated);
    let mut drift = Vec::new();
    for (name, bytes) in &files {
        let path = out.join(name);
        let result = if check_only {
            artifact_is_current(&path, bytes).map(|current| {
                if !current {
                    drift.push(name.as_str());
                }
            })
        } else {
            write_output(&path, bytes)
        };
        if let Err(error) = result {
            let action = if check_only { "read" } else { "write" };
            let message = format!("{action} {name}: {error}");
            return report_failure(out, Failure::Read(message), format);
        }
    }
    report(out, check_only, &drift, &files, &generated, format);
    if drift.is_empty() { OK } else { INVALID }
}

pub(crate) fn write_output(path: &Path, bytes: &[u8]) -> std::io::Result<()> {
    path.parent()
        .map_or(Ok(()), fs::create_dir_all)
        .and_then(|()| atomic_replace(path, bytes))
}

/// `zeno-fcis new <dir> --contract <contract>`: an application built from
/// `project.zeno`, `v2/policy.json`, the adoptions and evolutions it lists
/// and, when
/// present, `tests/decision-examples.txt` and `ui.json` in `contract`, and bound to the
/// ZenoFCIS source tree `source`, or the tree this CLI was built from. `dir`
/// exists and is empty.
pub(crate) fn scaffold(dir: &Path, contract: &Path, source: Option<&Path>) -> u8 {
    let result = (|| {
        let inputs = Inputs::read(contract)?;
        if zeno_fcis_contract::internals::tables::recognizes(&inputs.rules)? {
            return Err(invalid(
                "tables/1",
                "the SQLite application scaffold is scalar-only; use generate contract and the owned table Authority binding",
            ));
        }
        let examples = match read_input(&contract.join(EXAMPLES)) {
            Ok(bytes) => text(EXAMPLES, bytes)?,
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => NO_EXAMPLES.to_owned(),
            Err(error) => return Err(Failure::Read(format!("read {EXAMPLES}: {error}"))),
        };
        // UI metadata is shipped verbatim. The UI generator validates its closed
        // schema against the generated contract before emitting an interface.
        let ui_metadata = match read_input(&contract.join("ui.json")) {
            Ok(bytes) => Some(bytes),
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => None,
            Err(error) => return Err(Failure::Read(format!("read ui.json: {error}"))),
        };
        let provenance = zal_provenance::capture(&inputs, contract, ui_metadata.as_deref())?;
        let adoptions = inputs.adoption_sources();
        let evolutions = inputs.evolution_sources();
        let generated = crate::contract::generate_startable_contract(inputs.sources(
            &inputs.rules,
            &adoptions,
            &evolutions,
        ))?;
        let spec = zeno_fcis_spec::parse_project(&inputs.project, Default::default())
            .and_then(|p| zeno_fcis_spec::elaborate_project(p, Default::default()))
            .map_err(|e| invalid(PROJECT, e))?;
        let collection = if spec.collections().maps().is_empty() {
            None
        } else {
            Some(zeno_fcis_contract::collections::runtime::Layout::read(
                &inputs.project,
                &inputs.rules,
            )?)
        };
        // The contract version is part of the package name, so two versions
        // of one application never share a cached build of its library.
        let package = format!(
            "{}-v{}",
            generated.summary().application,
            generated.summary().version
        );
        let valid_package = package.len() <= 64
            && package.starts_with(|first: char| first.is_ascii_lowercase())
            && package
                .bytes()
                .all(|byte| byte.is_ascii_lowercase() || byte.is_ascii_digit() || byte == b'-');
        if !valid_package {
            return Err(invalid(
                RULES,
                format!(
                    "template `{package}` is not a package name: lowercase letters, digits and `-`"
                ),
            ));
        }
        let manifest = if collection.is_some() {
            COLLECTION_MANIFEST
        } else if generated.program().is_none() {
            NUMERIC_MANIFEST
        } else {
            MANIFEST
        }
        .replace("{package}", &package)
        .replace("{version}", env!("CARGO_PKG_VERSION"));
        let binding = binding::bind(&manifest, source).map_err(Failure::Binding)?;
        let manifest = format!("{manifest}{}", binding.patch);
        let lock = binding
            .application_lock(&manifest)
            .map_err(Failure::Binding)?;
        let readme = if collection.is_some() {
            COLLECTION_README
        } else if generated.program().is_none() {
            NUMERIC_README
        } else {
            README
        }
        .replace("{package}", &package);
        let mut files: Vec<(String, Vec<u8>)> = vec![
            ("Cargo.toml".to_owned(), manifest.into_bytes()),
            ("Cargo.lock".to_owned(), lock),
            ("README.md".to_owned(), readme.into_bytes()),
            (PROJECT.to_owned(), inputs.project.clone().into_bytes()),
            (RULES.to_owned(), inputs.rules.clone().into_bytes()),
            (EXAMPLES.to_owned(), examples.into_bytes()),
        ];
        if let Some(layout) = &collection {
            let interface = serde_json::to_vec_pretty(&layout.interface())
                .map_err(|e| invalid("interface", e))?;
            files.push(("www/interface.json".into(), interface));
            let description = layout.interface();
            let context: Vec<String> = description["fields"]
                .as_array()
                .into_iter()
                .flatten()
                .filter(|f| f["source"] == "context")
                .map(|field| {
                    if field["domain"]["kind"] == "key" {
                        "00".repeat(32)
                    } else {
                        layout
                            .positions()
                            .iter()
                            .find(|p| field["name"].as_str().is_some_and(|name| p.name == name))
                            .and_then(|p| p.domain.least())
                            .unwrap_or(0)
                            .to_string()
                    }
                })
                .collect();
            files.push((
                "context.json".into(),
                serde_json::to_vec(&context).map_err(|e| invalid("context", e))?,
            ));
            if let Ok(bytes) = read_input(&contract.join("tests/collection-journey.json")) {
                files.push(("tests/collection-journey.json".into(), bytes));
            } else {
                files.push((
                    "tests/collection-journey.json".into(),
                    b"{\"steps\":[]}".to_vec(),
                ));
            }
        }
        if let Some(metadata) = ui_metadata {
            files.push(("ui.json".to_owned(), metadata));
        }
        files.extend(inputs.retained());
        files.extend(provenance);
        files.extend(
            outputs(&generated)
                .into_iter()
                .map(|(name, bytes)| (name, bytes.to_vec())),
        );
        files.extend(
            if collection.is_some() { COLLECTION_APPLICATION } else if generated.program().is_none() {
                NUMERIC_APPLICATION
            } else {
                APPLICATION
            }
            .iter()
            .map(|(name, source)| {
                let source = if collection.is_some() && *name == "src/lib.rs" {
                    let end = source.find("use zeno_fcis_codec::{CanonicalEncode").ok_or_else(|| invalid("application", "missing library core boundary"))?;
                    format!("//! A checked collection contract, pure view helpers and its storage shell.\n#![forbid(unsafe_code)]\n/// Checked schema, policy, laws and genesis.\npub mod v2_contract;\nmod examples;\n/// Authenticated collection application and local recovery operations.\npub mod app;\n\n{}", &source[end..])
                } else if *name == "src/session.rs" && generated.source().contains("pub fn with_released_24_lineage") {
                    source.replace("    f(&[]) // released predecessor contexts", "    v2_contract::with_released_24_lineage(f).map_err(|error| format!(\"catalog: {error:?}\"))?")
                } else { (*source).to_owned() };
                Ok((
                    (*name).to_owned(),
                    source.replace("{zeno_fcis_version}", env!("CARGO_PKG_VERSION")).into_bytes(),
                ))
            }).collect::<Result<Vec<_>,Failure>>()?,
        );
        if let Some(toolchain) = binding.toolchain {
            files.push(("rust-toolchain.toml".to_owned(), toolchain));
        }
        Ok((files, binding.tree))
    })();
    let (files, tree) = match result {
        Ok(built) => built,
        Err(failure) => return report_failure(dir, failure, OutputFormat::Human),
    };
    for (name, bytes) in &files {
        let path = dir.join(name);
        let written = path
            .parent()
            .map_or(Ok(()), fs::create_dir_all)
            .and_then(|()| atomic_create(&path, bytes));
        if let Err(error) = written {
            eprintln!("write {name}: {error}");
            return FAILURE;
        }
    }
    println!("created {}", dir.display());
    println!("bound to the ZenoFCIS source tree {}", tree.display());
    OK
}

/// `zeno-fcis contract export-program`: writes the contract's current
/// decision program to a new file `out`, in the canonical program encoding
/// that `optimize`, `transform` and `loop` read. These are the bytes the
/// next adoption's receipt names as its original; after an adoption they are
/// the adopted candidate's.
pub(crate) fn export_program(dir: &Path, out: &Path, format: OutputFormat) -> u8 {
    let refuse = |code: &str, message: String, exit: u8| {
        match format {
            OutputFormat::Human => eprintln!("{message}"),
            OutputFormat::Json => print_json(&json!({
                "schema": JSON_SCHEMA, "status": "error", "path": dir.display().to_string(),
                "authority": "none",
                "error": {"code": code, "place": "--out", "message": message}
            })),
        }
        exit
    };
    // Unlike `exists`, `symlink_metadata` also sees a dangling link, which
    // exclusive creation would refuse after the whole generation.
    if out.symlink_metadata().is_ok() {
        let message = format!(
            "{} exists; the program is written only to a new file",
            out.display()
        );
        return refuse("output-exists", message, INVALID);
    }
    let generated = match Inputs::read(dir).and_then(|inputs| inputs.generate()) {
        Ok(generated) => generated,
        Err(failure) => return report_failure(dir, failure, format),
    };
    let Some(program) = generated.program() else {
        return refuse(
            "U128SubjectUnsupported",
            "raw program export does not support U128".to_owned(),
            INVALID,
        );
    };
    if let Err(error) = atomic_create(out, program) {
        let message = format!("write {}: {error}", out.display());
        return refuse("program-write-failed", message, FAILURE);
    }
    let summary = generated.summary();
    match format {
        OutputFormat::Json => print_json(&json!({
            "schema": JSON_SCHEMA, "status": "exported", "path": dir.display().to_string(),
            "authority": "none", "evidence": "decision-program",
            "application": summary.application, "version": summary.version,
            "program": {
                "path": out.display().to_string(), "bytes": program.len(),
                "sha256": sha256_hex(program), "nodes": summary.program_nodes,
                "outputs": summary.outputs
            }
        })),
        OutputFormat::Human => println!(
            "wrote the decision program of {} version {} ({} nodes, {} bytes) to {}",
            summary.application,
            summary.version,
            summary.program_nodes,
            program.len(),
            out.display()
        ),
    }
    OK
}

/// The summary a report carries. A lineage that evolved also lists each
/// evolution under `evolutions`, with its kind, and for a migration what
/// generation's forward simulation compared.
pub(crate) fn summary_json(generated: &GeneratedContract) -> Value {
    let mut value = adoption_summary_json(generated);
    let evolutions = &generated.summary().evolutions;
    if let (Value::Object(fields), false) = (&mut value, evolutions.is_empty()) {
        fields.insert(
            "evolutions".to_owned(),
            evolutions
                .iter()
                .map(|evolution| {
                    let mut entry = json!({
                        "after_version": evolution.version,
                        "kind": evolution.kind,
                        "superseded_policy_sha256": evolution.superseded_policy_sha256,
                        "review_sha256": evolution.review_sha256,
                        "claims": evolution.claims,
                    });
                    if let (Value::Object(fields), Some(migration)) =
                        (&mut entry, &evolution.migration)
                    {
                        fields.insert(
                            "migration".to_owned(),
                            json!({
                                "sha256": migration.sha256,
                                "states": migration.states[0],
                                "states_satisfying_state_laws": migration.states[1],
                                "genesis_states": migration.states[2],
                                "tuples_compared": migration.tuples,
                                "observations": ["genesis", "new-state-laws", "decision-class-and-reason", "deliveries", "successor-state"],
                                "shortcuts": migration.shortcuts.iter().map(|(from, tuples)| json!({
                                    "from_version": from, "tuples_compared": tuples
                                })).collect::<Vec<_>>(),
                            }),
                        );
                        if !migration.dropped.is_empty()
                            && let Some(Value::Object(report)) = fields.get_mut("migration")
                        {
                            report.insert("dropped".to_owned(), json!(migration.dropped));
                        }
                    }
                    entry
                })
                .collect(),
        );
    }
    value
}

fn adoption_summary_json(generated: &GeneratedContract) -> Value {
    let summary = generated.summary();
    json!({
        "application": summary.application,
        "version": summary.version,
        "program_nodes": summary.program_nodes, "outputs": summary.outputs,
        "law_nodes": summary.law_nodes, "law_ids": summary.law_ids,
        "schema_types": summary.schema_types, "policy_bytes": generated.policy().len(),
        "budgets": {"read": summary.read_budget, "step": summary.step_budget, "byte": summary.byte_budget},
        "adoptions": summary.adoptions.iter().map(|adoption| json!({
            "candidate_sha256": adoption.candidate_sha256,
            "receipt_sha256": adoption.receipt_sha256,
            "usage": adoption.usage.name(),
            "usage_preserved": adoption.usage_preserved,
            "program_nodes": {"before": adoption.program_nodes[0], "after": adoption.program_nodes[1]},
            "premises": {
                "decision_conformance_law": true, "receipt_equivalent": true,
                "step_limits_never_bind": adoption.steps.never_binds(),
                "steps": {
                    "program": {"before": adoption.steps.program[0], "after": adoption.steps.program[1]},
                    "laws": adoption.steps.laws,
                    "limit": {"before": adoption.steps.limits[0], "after": adoption.steps.limits[1]}
                }
            }
        })).collect::<Vec<_>>()
    })
}

fn report(
    dir: &Path,
    check_only: bool,
    drift: &[&str],
    files: &[(String, &[u8])],
    generated: &GeneratedContract,
    format: OutputFormat,
) {
    let status = match (check_only, drift.is_empty()) {
        (false, _) => "generated",
        (true, true) => "current",
        (true, false) => "drift",
    };
    let names: Vec<&str> = files.iter().map(|(name, _)| name.as_str()).collect();
    match format {
        OutputFormat::Json => {
            print_json(&json!({
                "schema": JSON_SCHEMA, "status": status, "path": dir.display().to_string(),
                "authority": "none", "evidence": "generated-contract", "catalog_binding": "checked",
                "artifacts": names, "drift": drift,
                "summary": summary_json(generated)
            }));
        }
        OutputFormat::Human => match status {
            "generated" => println!("generated {} in {}", names.join(", "), dir.display()),
            "current" => println!("contract is current in {}", dir.display()),
            _ => eprintln!("contract drift in {}: {}", dir.display(), drift.join(", ")),
        },
    }
}

pub(crate) fn report_failure(dir: &Path, failure: Failure, format: OutputFormat) -> u8 {
    let (code, place, message, exit) = match failure {
        Failure::Read(message) => ("contract-read-failed", None, message, FAILURE),
        Failure::Invalid { place, reason } => ("contract-invalid", Some(place), reason, INVALID),
        Failure::Binding(Refusal::NoTree(message)) => ("no-source-tree", None, message, BLOCKED),
        Failure::Binding(Refusal::Unusable(message)) => {
            ("source-tree-unusable", None, message, INVALID)
        }
    };
    match format {
        OutputFormat::Human => match &place {
            Some(place) => eprintln!("{place}: {message}"),
            None => eprintln!("{message}"),
        },
        OutputFormat::Json => print_json(&json!({
            "schema": JSON_SCHEMA, "status": "error", "path": dir.display().to_string(),
            "authority": "none", "error": {"code": code, "place": place, "message": message}
        })),
    }
    exit
}

fn read_text(dir: &Path, name: &str) -> Result<String, Failure> {
    text(name, read_file(dir, name)?)
}

pub(crate) fn read_file(dir: &Path, name: &str) -> Result<Vec<u8>, Failure> {
    read_input(&dir.join(name)).map_err(|error| Failure::Read(format!("read {name}: {error}")))
}

fn text(name: &str, bytes: Vec<u8>) -> Result<String, Failure> {
    String::from_utf8(bytes).map_err(|error| Failure::Read(format!("read {name}: {error}")))
}

/// Reads a regular file of at most `INPUT_LIMIT` bytes.
pub(crate) fn read_input(path: &Path) -> std::io::Result<Vec<u8>> {
    let mut options = OpenOptions::new();
    options.read(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        // A FIFO can block during open, before the file-type check below.
        options.custom_flags(nix::libc::O_NONBLOCK);
    }
    let file = options.open(path)?;
    if !file.metadata()?.is_file() {
        return Err(std::io::Error::new(
            std::io::ErrorKind::InvalidInput,
            "not a regular file",
        ));
    }
    let mut bytes = Vec::new();
    file.take(INPUT_LIMIT + 1).read_to_end(&mut bytes)?;
    if u64::try_from(bytes.len()).unwrap_or(u64::MAX) > INPUT_LIMIT {
        return Err(std::io::Error::new(
            std::io::ErrorKind::InvalidData,
            format!("larger than {INPUT_LIMIT} bytes"),
        ));
    }
    Ok(bytes)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn contract_template_file_lists_have_unique_paths() {
        for (name, files) in [("scalar", APPLICATION), ("numeric", NUMERIC_APPLICATION)] {
            let mut names = std::collections::BTreeSet::new();
            for path in [
                "Cargo.toml",
                "Cargo.lock",
                "README.md",
                PROJECT,
                RULES,
                EXAMPLES,
                "ui.json",
                SCHEMA,
                SOURCE,
                POLICY,
                "rust-toolchain.toml",
            ] {
                assert!(names.insert(path), "duplicate contract path {path}");
            }
            for (path, _) in files {
                assert!(names.insert(path), "duplicate {name} template path {path}");
            }
        }
    }
}
