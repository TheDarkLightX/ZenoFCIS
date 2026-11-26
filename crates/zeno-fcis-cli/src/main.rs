//! `zeno-fcis` authoring CLI.
#![forbid(unsafe_code)]

mod account_lockout;
mod agent_treasury_guard;
mod app_factory;
mod binding;
mod checker_process;
mod compliance_gateway;
mod composition_command;
#[path = "../examples/construction_pilot.rs"]
mod construction;
use construction::build_tree;
mod containment_policy;
mod contract;
mod contract_adopt;
mod contract_diff;
mod contract_evolve;
mod contract_files;
mod draft_command;
mod durable_counter;
mod effects;
mod file_digest;
mod guide;
mod integral_json;
mod inventory_reservation;
mod judge_command;
mod knowledge_assessment;
mod knowledge_command;
mod knowledge_evidence;
mod knowledge_growth;
#[cfg(test)]
mod knowledge_growth_tests;
mod knowledge_metrics;
mod knowledge_replay;
mod knowledge_store;
mod knowledge_workflow;
mod loop_command;
mod loop_input_limits;
mod loop_knowledge;
mod loop_proposers;
mod neural_loop;
mod optimize;
mod optimize_command;
mod order_fulfillment;
mod postconditions_command;
mod prepared_counter;
mod purity;
mod refine_command;
mod report_numbers;
mod review_command;
mod shell_v2;
mod symbolic;
mod symbolic_command;
mod synth;
mod table_expansion;
mod tau_command;
mod telemetry;
mod transform;
mod transform_command;
mod transform_macros;
mod transform_parallel;
mod transform_plan;
mod withdrawal_queue;

use std::ffi::OsString;
use std::fs::{self, OpenOptions};
use std::io::{Read, Write as _};
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::sync::atomic::{AtomicU64, Ordering};

use clap::{CommandFactory, FromArgMatches, Parser, Subcommand, ValueEnum};
use serde_json::{Value, json};
use zeno_fcis_crypto::RustCryptoSha256;
use zeno_fcis_formal_tools::{
    CVC5_VERSION, LEAN_VERSION, ToolBackend, ToolFailure, ToolRunStatus, Z3_VERSION, doctor,
    execute_tool, export_inductive_lean, export_inductive_smt, export_smt, inspect_lean_toolchain,
    load_tools_manifest, retain_run, verify_tool,
};
pub(crate) use zeno_fcis_shell_sqlite::v2::equivalence::finite_checker;
use zeno_fcis_spec::{
    ClaimDecl, ClaimMode, Diagnostic, DiagnosticCode, DiagnosticSet, GraphFormat, ObligationKind,
    PathResolution, ProjectLimits, ProjectSpec, ProjectionPath, ProjectionRoot, SourceLimits,
    StableId, Substance, UnresolvedObligation, claim_paths, claim_substance, derive_composition,
    elaborate_project, generate_project, law_paths, law_substance, parse_project, render_graph,
    resolve_path,
};

const JSON_SCHEMA: &str = "zeno-fcis/cli/1";
const DESCRIPTION_SCHEMA: &str = "zeno-fcis/cli-description/1";
const OK: u8 = 0;
const INVALID: u8 = 1;
const BLOCKED: u8 = 2;
const FAILURE: u8 = 3;
const USAGE: u8 = 64;
/// A judge's own input, a formula, scenario file or proposed law, or the
/// contract it judges, has no contract form.
const MALFORMED: u8 = 65;
static TEMP_SEQUENCE: AtomicU64 = AtomicU64::new(0);

const MINIMAL: &str = r#"zeno 1;
project 1 minimal;
namespace 10 core;
type 100 state State;
type 101 command Command;
type 102 context Context;
type 103 destination Destination;
type 104 payload Payload;
reason 200 invalid precedence 0;
component 300 machine {
  owns 100;
  reads pre.100;
  writes post.100;
  contexts context.102;
  budget steps 1024;
}
merge [300];
law 400 reject_no_authority on reject = context.102 != 1;
claim 500 identity cvc5 relational = pre.100 == post.100;
"#;

const MINI: &str = r#"zeno 1;
project 2 mini_determinator;
namespace 10 mini_os;
type 100 state CoordinatorState;
type 101 state WorkerState;
type 102 command Execute;
type 103 context WorkerResults;
type 104 destination ReturnDestination;
type 105 payload ReturnPayload;
reason 200 merge_conflict precedence 0;
reason 201 missing_footprint precedence 1;
component 300 coordinator {
  owns 100;
  reads pre.100;
  writes post.100;
  contexts context.103;
  budget steps 4096;
  budget nodes 256;
}
component 301 worker_space {
  owns 101;
  reads pre.101;
  writes post.101;
  budget steps 4096;
  budget nodes 256;
}
merge [300, 301];
law 400 reject_no_authority on reject = context.103 != 1;
claim 500 finite_state_reflexivity all finite 4 = always atom(pre.100 == post.100);
claim 501 unbounded_state_reflexivity lean unbounded = always atom(pre.100 == post.100);
"#;

#[derive(Parser)]
#[command(
    name = "zeno-fcis",
    version,
    about = "Deterministic authoring, composition, and formal-tool workflows for ZenoFCIS",
    disable_help_subcommand = true
)]
struct Cli {
    #[command(flatten)]
    door_limits: loop_input_limits::InputLimits,
    /// Backend override; otherwise ZENO_FCIS_CONTAINMENT_BACKEND, then auto (finite data only).
    #[arg(long, global = true, value_enum)]
    containment_backend: Option<containment_policy::Backend>,
    /// Ordered external KB files; omission consults ZENO_FCIS_KB for loop sessions.
    #[arg(long, global = true)]
    kb: Vec<PathBuf>,
    /// Disable automatic KB consultation, including stored session configuration.
    #[arg(long, global = true)]
    no_kb: bool,
    /// Explicit task/size/environment facts for automatic loop advice.
    #[arg(long, global = true, default_value = "")]
    kb_task: String,
    #[arg(long, global = true, hide = true)]
    kb_snapshot: Option<String>,
    #[arg(long, global = true, hide = true)]
    kb_invocation: Option<String>,
    #[command(subcommand)]
    command: Command,
}

/// The `contract` group: F2's advisory review, F6's checked adoption, G8's
/// change classification, G14.1's reviewed rule change, the export of a
/// contract's decision program, and the advisory judges over a contract's
/// declared domain: profile, lemma, scenario and probe.
#[derive(Subcommand)]
enum ContractCommand {
    /// Prototype: propose and independently screen AI-authored postconditions. Advisory only.
    Postconditions {
        #[command(subcommand)]
        command: postconditions_command::Command,
    },
    #[command(flatten)]
    Review(review_command::Command),
    #[command(flatten)]
    Judge(judge_command::Command),
    #[command(flatten)]
    Refine(refine_command::Command),
    #[command(flatten)]
    Composition(composition_command::Command),
    #[command(flatten)]
    Draft(draft_command::Command),
    #[command(flatten)]
    Adopt(contract_adopt::Command),
    #[command(flatten)]
    Diff(contract_diff::Command),
    #[command(flatten)]
    Evolve(contract_evolve::Command),
    #[command(flatten)]
    Symbolic(symbolic_command::Command),
    #[command(flatten)]
    Tau(tau_command::Command),
    /// Write the contract's current decision program in the canonical program encoding that optimize, transform and loop read.
    ExportProgram {
        /// Application or contract directory holding project.zeno, v2/policy.json and any adoptions.
        #[arg(default_value = ".")]
        dir: PathBuf,
        /// New file for the canonical program bytes; an existing path is refused.
        #[arg(long)]
        out: PathBuf,
        #[arg(long, value_enum, default_value_t = OutputFormat::Human)]
        format: OutputFormat,
    },
}

#[derive(Subcommand)]
enum Command {
    /// Shared coordination and knowledge store.
    Commons {
        /// Commons subcommand and arguments.
        #[arg(
            value_name = "ARGS",
            trailing_var_arg = true,
            allow_hyphen_values = true
        )]
        args: Vec<OsString>,
    },
    /// Construct a checked priority collection from approved frozen requirements.
    Construct(construction::Construct),
    /// Read-only structured usage knowledge operations.
    Kb {
        #[command(subcommand)]
        operation: knowledge_command::Operation,
    },
    /// Describe commands, arguments, defaults, and effects as JSON without reading projects.
    Describe {
        /// Optional command path, for example: backend verify.
        #[arg(value_name = "COMMAND")]
        command: Vec<String>,
    },
    /// Look up an offline public command card for the task.
    Guide {
        #[command(subcommand)]
        command: guide::Command,
    },
    /// Synthesize language-neutral finite contracts and check target conformance.
    Synth {
        #[command(subcommand)]
        command: synth::Command,
    },
    /// Exact program equivalence and evidence: compare a supplied replacement on every input, replay receipts, or independently recheck symbolic certificates. See also: guide show transform.
    Transform {
        #[command(subcommand)]
        command: transform_command::Command,
    },
    /// E-graph equality saturation with exact per-class tables and a default portfolio of three strategies; transform checking alone accepts results. Supplied candidates can be fused with --with-candidate. See also: guide show program-search.
    #[command(
        after_help = "Workflow:\n  contract export-program APP --out original.zcve\n  optimize --program original.zcve --candidate-out smaller.zcve --receipt receipt.json\n  transform replay --original original.zcve --candidate smaller.zcve --receipt receipt.json\n\nEvery accepted candidate passes the full-domain transform check. Optimization does not adopt the result; contract adopt is a separate step. Unsupported instructions are reported explicitly; increasing search limits does not add instruction support."
    )]
    Optimize {
        #[command(flatten)]
        arguments: optimize_command::Arguments,
    },
    /// Propose, capture, learn, search, and inspect finite programs and contract decisions.
    #[command(help_template = guide::LOOP_HELP, long_about = r#"Propose, capture, learn, search, and inspect finite programs and contract decisions.

Use each subcommand's --help for inputs, schemas, hard limits, statuses and exit codes. Session commands use a fixed admitted reference and full-domain transform checks. Capture freezes executable observations; learning and search propose candidates. Meaning/evaluate inspect observations. Questions, restated rules and component simulation have separate scopes. No report grants application or publication authority.

Terms used in reports: an attempt is one proposal submitted to a session driver, including malformed and duplicate proposals. Typed feedback is structured JSON describing the checker outcome and its witness/reason. The incumbent is the retained best checked program (initially the original). Finite-program JSON, historically called fixture vocabulary, has exactly inputs, outputs, nodes and roots; Int bounds/literals are canonical decimal strings. A bound proposal names the exact reference and implementation hashes. Guarded stages run only when their input conditions hold. No session means no persistent ordinary loop directory or attempt ledger is created; a command may still write explicitly requested evidence.

All commands are bounded. The contained loop worker has a 64 MiB memory limit and a 25-second whole-run cap, plus a 1 MiB stdout cap. Search stages request at most five seconds of CPU and checks two, clipped by remaining wall allowance; stateless doors allow 22 seconds inside the worker cap. Session work/deadlines are frozen by open; stateless program doors have at most 131,072 tuples, 65,536-byte files and bounded search/check stages, with narrower caps documented by each command. Containment can return inconclusive before work starts. Help exits 0; invalid command-line usage exits 64. Operation-specific exits 0/1/2/3 differ: read status and detail, especially for run, meaning, teach-back, strategy and learn. See guide show loop-workspace and docs/CLI_REFERENCE.md."#)]
    Loop {
        #[command(subcommand)]
        command: loop_command::Command,
    },
    /// Review an application's contract (advisory), adopt a checked candidate program into its lineage, or classify a change between two contracts.
    Contract {
        #[command(subcommand)]
        command: ContractCommand,
    },
    /// Build a closed experimental scalar runtime assembly profile.
    Assemble {
        /// Reviewed zeno-fcis/app-assembly/1 description.
        assembly: PathBuf,
        /// Fresh output directory, outside the source tree.
        #[arg(long)]
        out: PathBuf,
        /// Source tree used by the pinned assembler and generated application.
        #[arg(long)]
        source: Option<PathBuf>,
        /// Writable build scratch outside the source tree.
        #[arg(long)]
        scratch: PathBuf,
    },
    /// Create a bounded project without overwriting a nonempty directory.
    New {
        dir: PathBuf,
        #[arg(long, value_enum, default_value_t = Template::Minimal)]
        template: Template,
        /// Build the application from this directory's project.zeno, v2/policy.json and optional tests/decision-examples.txt and ui.json.
        #[arg(long, conflicts_with = "template")]
        contract: Option<PathBuf>,
        /// Build the checked UI and authenticated SQLite application using the pinned Python generator.
        #[arg(long, requires = "contract")]
        app: bool,
        /// Read-only ZenoFCIS source tree a Cargo application's packages resolve to. Default: the tree this CLI was built from, while it exists. App build files go to temporary scratch, never this tree.
        #[arg(long)]
        source: Option<PathBuf>,
        /// Parent for temporary app build files, including the six demonstration libraries. Default: the system temporary directory. Must be outside --source. Temporary build directories are removed; the parent remains. CARGO_TARGET_DIR, when set, is retained outside --source.
        #[arg(long, requires = "app")]
        scratch: Option<PathBuf>,
    },
    /// Parse and elaborate a .zeno project with accumulated diagnostics.
    Check {
        #[arg(default_value = "project.zeno")]
        project: PathBuf,
        #[arg(long, value_enum, default_value_t = OutputFormat::Human)]
        format: OutputFormat,
        /// Fail when any law or claim cannot constrain a transition.
        #[arg(long)]
        require_substantive: bool,
        /// Compatibility option: unresolved paths always fail in V2.
        #[arg(long)]
        require_resolved_paths: bool,
        /// Print the exact expansion of the project's tables and the size of its input domain, instead of the check summary.
        #[arg(long)]
        expand: bool,
        /// Require a stable law that expands to literal true for a Büchi or GR(1) table-game answer.
        #[arg(long, requires = "expand")]
        require_stable: bool,
        /// Show a provisional expansion when the table-game stability evidence is incomplete.
        #[arg(long, requires = "require_stable")]
        show_unstable: bool,
    },
    /// Generate deterministic Rust and manifest artifacts, or check for drift.
    #[command(args_conflicts_with_subcommands = true, subcommand_negates_reqs = true)]
    Generate {
        #[command(subcommand)]
        target: Option<GenerateTarget>,
        #[arg(default_value = "project.zeno")]
        project: PathBuf,
        #[arg(long, required = true)]
        out: Option<PathBuf>,
        #[arg(long)]
        check: bool,
        #[arg(long, value_enum, default_value_t = OutputFormat::Human)]
        format: OutputFormat,
    },
    /// Render a deterministic composition graph as DOT, Mermaid, or JSON.
    Graph {
        #[arg(default_value = "project.zeno")]
        project: PathBuf,
        #[arg(long, value_enum)]
        format: GraphOutput,
    },
    /// Explain a project's diagnostics: all of them, or only those with one stable
    /// diagnostic code. An unknown code is a usage error.
    Explain {
        #[arg(default_value = "project.zeno")]
        project: PathBuf,
        #[arg(long)]
        code: Option<String>,
        #[arg(long, value_enum, default_value_t = OutputFormat::Human)]
        format: OutputFormat,
    },
    /// Run an exact, separately configured CVC5, Z3, or Lean backend.
    Prove {
        #[arg(default_value = "project.zeno")]
        project: PathBuf,
        #[arg(long)]
        claim: String,
        #[arg(long, value_enum)]
        backend: BackendChoice,
        #[arg(long, default_value = "zeno-fcis.tools.json")]
        tools: PathBuf,
    },
    /// Request and replay a bounded SMT counterexample. Exit 1 when the claim is refuted; 2 for UNKNOWN, 3 for tool failure.
    Counterexample {
        #[arg(default_value = "project.zeno")]
        project: PathBuf,
        #[arg(long)]
        claim: String,
        #[arg(long, value_enum)]
        backend: SmtBackend,
        #[arg(long, default_value = "zeno-fcis.tools.json")]
        tools: PathBuf,
    },
    /// Check separately configured formal tools and their exact identities.
    Doctor {
        #[arg(long, default_value = "zeno-fcis.tools.json")]
        tools: PathBuf,
    },
    /// Report ambient effects and sources of nondeterminism in Rust decision code.
    Purity {
        /// Rust files, directories, or crate directories containing Cargo.toml.
        #[arg(required = true)]
        paths: Vec<PathBuf>,
        #[arg(long, value_enum, default_value_t = OutputFormat::Human)]
        format: OutputFormat,
    },
    /// List, inspect, inventory, or verify closed formal backend configurations.
    Backend {
        #[command(subcommand)]
        command: BackendCommand,
    },
}

#[derive(Subcommand)]
enum GenerateTarget {
    /// Generate an application's V2 contract, v2/schema.zcve, src/v2_contract.rs and v2/policy.zcve, or check for drift.
    Contract {
        /// Application directory holding project.zeno and v2/policy.json; the generated files are written there unless --out names another directory.
        #[arg(default_value = ".")]
        dir: PathBuf,
        /// Write the generated files under this directory instead, so a contract directory holds only the files its author writes. With --check, compare the files there.
        #[arg(long)]
        out: Option<PathBuf>,
        /// Compare with the files on disk and change nothing.
        #[arg(long)]
        check: bool,
        #[arg(long, value_enum, default_value_t = OutputFormat::Human)]
        format: OutputFormat,
    },
}

#[derive(Subcommand)]
enum BackendCommand {
    /// List supported backend families and pinned versions.
    List,
    /// Inspect the separate tools manifest without executing a backend.
    Inspect {
        #[arg(long, default_value = "zeno-fcis.tools.json")]
        tools: PathBuf,
    },
    /// Compute the portable bounded inventory of a Lean distribution.
    InventoryLean {
        root: PathBuf,
        #[arg(long, value_enum, default_value_t = OutputFormat::Human)]
        format: OutputFormat,
    },
    /// Recheck configured executable versions and hashes.
    Verify {
        #[arg(long, default_value = "zeno-fcis.tools.json")]
        tools: PathBuf,
    },
}

#[derive(Clone, Copy, Debug, ValueEnum)]
enum Template {
    Minimal,
    MiniDeterminator,
    DurableCounter,
    PreparedCounter,
    AccountLockout,
    OrderFulfillment,
    InventoryReservation,
    ComplianceGateway,
    WithdrawalQueue,
    AgentTreasuryGuard,
}
#[derive(Clone, Copy, Debug, ValueEnum)]
enum OutputFormat {
    Human,
    Json,
}
#[derive(Clone, Copy, Debug, ValueEnum)]
enum GraphOutput {
    Dot,
    Mermaid,
    Json,
}
#[derive(Clone, Copy, Debug, ValueEnum)]
enum BackendChoice {
    Cvc5,
    Z3,
    Lean,
    All,
}
#[derive(Clone, Copy, Debug, ValueEnum)]
enum SmtBackend {
    Cvc5,
    Z3,
}

fn main() -> ExitCode {
    let telemetry = telemetry::Invocation::start();
    let code = execute();
    if let Some(telemetry) = telemetry {
        telemetry.finish(code);
    }
    ExitCode::from(code)
}

fn run_commons(args: &[OsString]) -> u8 {
    zeno_fcis_commons::cli::run_with_mcp(args, |directory, actor| {
        zeno_fcis_commons::mcp::serve_with_tools(
            directory,
            actor,
            &guide::mcp_tools(),
            guide::mcp_call,
        )
    })
}

fn execute() -> u8 {
    if let Some(code) = checker_process::bootstrap() {
        return code;
    }
    match cli_command()
        .try_get_matches()
        .and_then(|matches| Cli::from_arg_matches(&matches))
    {
        Ok(cli) => {
            let _door_limits = match loop_input_limits::Scope::enter(cli.door_limits) {
                Ok(scope) => scope,
                Err(reason) => {
                    eprintln!("{reason}");
                    return 64;
                }
            };
            if let Command::Commons { args } = &cli.command {
                return run_commons(args);
            }
            if !matches!(
                &cli.command,
                Command::Kb {
                    operation: knowledge_command::Operation::AssessmentTask { .. }
                }
            ) && let Command::Kb { operation } = cli.command
            {
                return knowledge_command::execute(&cli.kb, operation);
            }
            let admission = match checker_process::preflight(&cli.command, cli.containment_backend)
            {
                Ok(admission) => admission,
                Err(failure) => {
                    return checker_process::refuse(&cli.command, failure);
                }
            };
            let resolved_kb =
                if cli.kb.is_empty() && loop_command::has_knowledge_operation(&cli.command) {
                    match knowledge_command::paths(&[]) {
                        Ok(paths) => Some(paths),
                        Err(report) => {
                            print_json(&report);
                            return INVALID;
                        }
                    }
                } else {
                    None
                };
            let kb_paths = resolved_kb.as_deref().unwrap_or(&cli.kb);
            let knowledge = match loop_knowledge::prepare(
                &cli.command,
                &cli.kb,
                &cli.kb_task,
                cli.kb_snapshot.as_deref(),
                cli.kb_invocation.as_deref(),
                cli.no_kb,
            ) {
                Ok(k) => k,
                Err(_) if cli.kb_snapshot.is_some() => {
                    print_json(
                        &json!({"authority":"none","status":"inconclusive","reason":"kb-snapshot-changed"}),
                    );
                    return BLOCKED;
                }
                Err(_) => {
                    eprintln!(
                        "knowledge: consultation-unavailable; ordinary exact checkers retained"
                    );
                    None
                }
            };
            if let Some(k) = &knowledge {
                k.show();
            }
            let code = if knowledge.as_ref().is_some_and(|k| k.blocked) {
                print_json(
                    &json!({"schema":"zeno-fcis/loop-knowledge/1","authority":"none","status":"inconclusive","reason":"knowledge-step-excluded","advice_applied":true}),
                );
                BLOCKED
            } else if let Some(code) = checker_process::dispatch(
                &cli.command,
                admission,
                knowledge.as_ref().map(|k| k.policy.snapshot.as_str()),
                knowledge.as_ref().map(|k| k.invocation()),
                if cli.kb_task.is_empty() {
                    knowledge.as_ref().map(|k| k.task())
                } else {
                    None
                },
                if let Some(paths) = &resolved_kb {
                    Some(paths)
                } else if cli.kb.is_empty() {
                    knowledge.as_ref().map(|k| k.paths())
                } else {
                    None
                },
            ) {
                code
            } else if let Some((code, report)) =
                loop_command::knowledge_operation(&cli.command, kb_paths, &cli.kb_task)
            {
                print_json(&report);
                code
            } else {
                match cli.command {
                    Command::Loop { command } => loop_command::run_with_policy(
                        command,
                        knowledge.as_ref().map(|k| &k.policy),
                    ),
                    other => run(other),
                }
            };
            let code = if let Some(k) = knowledge {
                if k.finish(code).is_err() {
                    eprintln!("knowledge: inbox-proposal-write-failed");
                    BLOCKED
                } else {
                    code
                }
            } else {
                code
            };
            checker_process::shutdown(code);
            code
        }
        Err(error) => {
            let exit = clap_error_exit(&error);
            let _ = error.print();
            if Cli::command()
                .find_subcommand("kb")
                .is_some_and(|kb| kb.find_subcommand("assess").is_none())
                && std::env::args_os()
                    .collect::<Vec<_>>()
                    .windows(2)
                    .any(|pair| pair[0] == "kb" && pair[1] == "assess")
            {
                eprintln!(
                    "next: kb assess is unavailable in this build; run zeno-fcis kb --help for supported operations and zeno-fcis guide show knowledge for the assessment boundary"
                );
            }
            exit
        }
    }
}

fn cli_command() -> clap::Command {
    guide::with_help(Cli::command())
}

fn clap_error_exit(error: &clap::Error) -> u8 {
    if error.exit_code() == 0 { OK } else { USAGE }
}

fn run(command: Command) -> u8 {
    match command {
        Command::Guide { command } => guide::run(command),
        Command::Commons { args } => run_commons(&args),
        Command::Construct(args) => construction::construct(args),
        Command::Kb { operation } => knowledge_command::execute(&[], operation),
        Command::Describe { command } => describe(&command),
        Command::Synth { command } => synth::run(command),
        Command::Transform { command } => transform_command::run(command),
        Command::Optimize { arguments } => optimize_command::run(arguments),
        Command::Loop { command } => loop_command::run(command),
        Command::Contract { command } => match command {
            ContractCommand::Postconditions { command } => postconditions_command::run(command),
            ContractCommand::Review(command) => review_command::run(command),
            ContractCommand::Judge(command) => judge_command::run(command),
            ContractCommand::Refine(command) => refine_command::run(command),
            ContractCommand::Composition(command) => composition_command::run(command),
            ContractCommand::Draft(command) => draft_command::run(command),
            ContractCommand::Adopt(command) => contract_adopt::run(command),
            ContractCommand::Diff(command) => contract_diff::run(command),
            ContractCommand::Evolve(command) => contract_evolve::run(command),
            ContractCommand::Symbolic(command) => symbolic_command::run(command),
            ContractCommand::Tau(command) => tau_command::run(command),
            ContractCommand::ExportProgram { dir, out, format } => {
                contract_files::export_program(&dir, &out, format)
            }
        },
        Command::Assemble {
            assembly,
            out,
            source,
            scratch,
        } => app_factory::assemble(&assembly, &out, source.as_deref(), &scratch),
        Command::New {
            dir,
            template,
            contract,
            app,
            source,
            scratch,
        } => {
            if app {
                app_factory::scaffold(
                    &dir,
                    contract.as_deref().unwrap_or(&dir),
                    source.as_deref(),
                    scratch.as_deref(),
                )
            } else {
                new_project(&dir, template, contract.as_deref(), source.as_deref())
            }
        }
        Command::Check {
            project,
            format,
            expand: true,
            require_stable,
            show_unstable,
            ..
        } => table_expansion::expand(&project, format, require_stable, show_unstable),
        Command::Check {
            project,
            format,
            require_substantive,
            require_resolved_paths,
            expand: false,
            ..
        } => check(
            &project,
            format,
            require_substantive,
            require_resolved_paths,
        ),
        Command::Generate {
            target:
                Some(GenerateTarget::Contract {
                    dir,
                    out,
                    check,
                    format,
                }),
            ..
        } => contract_files::run(&dir, out.as_deref(), check, format),
        Command::Generate {
            target: None,
            project,
            out: Some(out),
            check,
            format,
        } => generate(&project, &out, check, format),
        // `--out` is required unless a target is named.
        Command::Generate { out: None, .. } => USAGE,
        Command::Graph { project, format } => graph(&project, format),
        Command::Explain {
            project,
            code,
            format,
        } => explain(&project, code.as_deref(), format),
        Command::Prove {
            project,
            claim,
            backend,
            tools,
        } => prove(&project, &claim, backend, &tools, false),
        Command::Counterexample {
            project,
            claim,
            backend,
            tools,
        } => prove(
            &project,
            &claim,
            match backend {
                SmtBackend::Cvc5 => BackendChoice::Cvc5,
                SmtBackend::Z3 => BackendChoice::Z3,
            },
            &tools,
            true,
        ),
        Command::Doctor { tools } => run_doctor(&tools),
        Command::Purity { paths, format } => run_purity(&paths, format),
        Command::Backend { command } => backend(command),
    }
}

fn describe(path: &[String]) -> u8 {
    let mut root = cli_command();
    root.build();
    let mut selected = &root;
    for name in path {
        let Some(command) = selected
            .get_subcommands()
            .find(|command| command.get_name() == name)
        else {
            print_json(&json!({
                "schema": DESCRIPTION_SCHEMA, "status": "error",
                "error": {"code": "unknown-command", "command": path}
            }));
            return USAGE;
        };
        selected = command;
    }
    let limits = SourceLimits::default();
    print_json(&json!({
        "schema": DESCRIPTION_SCHEMA,
        "cli_version": env!("CARGO_PKG_VERSION"),
        "source_identity": {"kind":"compiled-loop-program-sources/1",
            "sha256":loop_command::implementation_identity()},
        "authority": "diagnostic-only",
        "normal_program": {
            "declaration_api": "generated v2_contract.rs", "authority": "none",
            "runtime_admission": "not-run",
            "templates": ["durable-counter", "account-lockout", "order-fulfillment",
                "inventory-reservation", "withdrawal-queue", "agent-treasury-guard",
                "prepared-counter", "compliance-gateway"],
            "binding": ["complete original schema and policy", "complete composition::Descriptor",
                "original frame and channel links", "catalog::bind_original", "authority::bind"],
            "execution": "Original envelopes, private meter, complete decision, required transition/genesis laws, then private Publication",
            "unsupported": "Named library refusal; no native callback authority fallback",
            "shell": "Context authentication, durable replay/state comparison and physical effects require the trusted host"
        },
        "limits": {"max_source_bytes": limits.max_bytes(), "max_source_tokens": limits.max_tokens(), "max_diagnostics": limits.max_diagnostics()},
        "exit_codes": [
            {"code": OK, "meaning": "requested result completed"},
            {"code": INVALID, "meaning": "invalid input, refuted claim, or generated drift"},
            {"code": BLOCKED, "meaning": "blocked prerequisite or indeterminate evidence"},
            {"code": FAILURE, "meaning": "filesystem, tool, or bounded execution failure"},
            {"code": USAGE, "meaning": "invalid command-line arguments"},
            {"code": MALFORMED, "meaning": "invalid judge formula, proposal, or scenario input"}
        ],
        "command": describe_tree(selected, path)
    }));
    OK
}

fn describe_tree(command: &clap::Command, path: &[String]) -> Value {
    let mut arguments: Vec<_> = command
        .get_arguments()
        .filter(|arg| !arg.is_hide_set())
        .collect();
    arguments.sort_by_key(|arg| arg.get_id().as_str());
    let arguments: Vec<Value> = arguments.into_iter().map(|arg| {
        let range = arg.get_num_args().unwrap_or_default();
        json!({
            "id": arg.get_id().as_str(), "long": arg.get_long(), "short": arg.get_short(),
            "position": arg.get_index(), "required": arg.is_required_set(),
            "help": arg.get_help().map(ToString::to_string),
            "arity": {"min": range.min_values(), "max": (range.max_values() != usize::MAX).then_some(range.max_values())},
            "defaults": arg.get_default_values().iter().map(|value| value.to_string_lossy()).collect::<Vec<_>>(),
            "choices": arg.get_possible_values().iter().map(|value| value.get_name()).collect::<Vec<_>>()
        })
    }).collect();
    let mut commands: Vec<_> = command.get_subcommands().collect();
    commands.sort_by_key(|command| command.get_name());
    let commands: Vec<Value> = commands
        .into_iter()
        .map(|command| {
            let mut child_path = path.to_vec();
            child_path.push(command.get_name().to_owned());
            describe_tree(command, &child_path)
        })
        .collect();
    json!({
        "name": command.get_name(), "path": path, "about": command.get_about().map(ToString::to_string),
        "guidance": command.get_after_help().map(ToString::to_string),
        "subcommand_required": command.is_subcommand_required_set(),
        "arguments": arguments, "subcommands": commands, "effects": describe_effects(path)
    })
}

fn describe_effects(path: &[String]) -> Value {
    effects::describe(path)
}

fn new_project(
    dir: &Path,
    template: Template,
    contract: Option<&Path>,
    source: Option<&Path>,
) -> u8 {
    let mut created = false;
    if dir.exists() {
        match fs::read_dir(dir) {
            Ok(mut entries) => {
                if entries.next().is_some() {
                    eprintln!("target is nonempty: {}", dir.display());
                    return INVALID;
                }
            }
            Err(error) => return io_error("inspect target", error),
        }
    } else {
        if let Err(error) = fs::create_dir(dir) {
            return io_error("create target", error);
        }
        created = true;
    }
    let result = new_files(dir, template, contract, source);
    if result != OK && created {
        // Remove only our still-empty directory. Concurrent content, partial
        // writes and every pre-existing directory remain in place.
        let _ = fs::remove_dir(dir);
    }
    result
}

fn application_template_files(
    template: Template,
) -> Option<&'static [(&'static str, &'static [u8])]> {
    // Exhaustive, so a new template cannot compile without choosing its files.
    match template {
        Template::Minimal | Template::MiniDeterminator => None,
        Template::DurableCounter => Some(durable_counter::FILES),
        Template::PreparedCounter => Some(prepared_counter::FILES),
        Template::AccountLockout => Some(account_lockout::FILES),
        Template::OrderFulfillment => Some(order_fulfillment::FILES),
        Template::InventoryReservation => Some(inventory_reservation::FILES),
        Template::ComplianceGateway => Some(compliance_gateway::FILES),
        Template::WithdrawalQueue => Some(withdrawal_queue::FILES),
        Template::AgentTreasuryGuard => Some(agent_treasury_guard::FILES),
    }
}

/// Writes a new project into the empty directory `dir`.
fn new_files(dir: &Path, template: Template, contract: Option<&Path>, source: Option<&Path>) -> u8 {
    if let Some(contract) = contract {
        return contract_files::scaffold(dir, contract, source);
    }
    let application = application_template_files(template);
    if let Some(files) = application {
        let manifest = files
            .iter()
            .find(|(name, _)| *name == "Cargo.toml")
            .and_then(|(_, content)| std::str::from_utf8(content).ok())
            .unwrap_or_default();
        let binding = match binding::bind(manifest, source) {
            Ok(binding) => binding,
            Err(refusal) => return binding_refused(&refusal),
        };
        let manifest = format!("{manifest}{}", binding.patch);
        let mut bound: Vec<(&str, &[u8])> = files
            .iter()
            .map(|(name, content)| {
                if *name == "Cargo.toml" {
                    (*name, manifest.as_bytes())
                } else {
                    (*name, *content)
                }
            })
            .collect();
        bound.push(("Cargo.lock", &binding.lock));
        if let Some(toolchain) = &binding.toolchain {
            bound.push(("rust-toolchain.toml", toolchain));
        }
        for (relative, content) in bound {
            let path = dir.join(relative);
            if let Some(parent) = path.parent()
                && let Err(error) = fs::create_dir_all(parent)
            {
                return io_error("create template directory", error);
            }
            if let Err(error) = atomic_create(&path, content) {
                return io_error("write template file", error);
            }
        }
        println!("created {}", dir.display());
        println!(
            "bound to the ZenoFCIS source tree {}",
            binding.tree.display()
        );
        return OK;
    }
    let (project, readme) = match template {
        Template::Minimal => (
            MINIMAL,
            "# ZenoFCIS minimal project\n\nRun `zeno-fcis check --require-substantive`.\n\nThis declaration sketch states unproved transition obligations. Author finite type bindings and v2/policy.json before executable contract review.\n",
        ),
        Template::MiniDeterminator => (
            MINI,
            "# Mini Determinator\n\nA pure shared-nothing semantic example. Run `zeno-fcis check --require-substantive`.\n\nThis declaration sketch states unproved transition obligations. Author finite type bindings and v2/policy.json before executable contract review.\n",
        ),
        Template::DurableCounter
        | Template::PreparedCounter
        | Template::AccountLockout
        | Template::OrderFulfillment
        | Template::InventoryReservation
        | Template::ComplianceGateway
        | Template::WithdrawalQueue
        | Template::AgentTreasuryGuard => unreachable!("application templates return above"),
    };
    if let Err(error) = atomic_create(&dir.join("project.zeno"), project.as_bytes()) {
        return io_error("write project", error);
    }
    if let Err(error) = atomic_create(&dir.join("README.md"), readme.as_bytes()) {
        return io_error("write README", error);
    }
    println!("created {}", dir.display());
    OK
}

/// A binding refusal: no source tree is a missing prerequisite; a tree that
/// cannot bind the application is invalid input.
fn binding_refused(refusal: &binding::Refusal) -> u8 {
    eprintln!("{}", refusal.message());
    match refusal {
        binding::Refusal::NoTree(_) => BLOCKED,
        binding::Refusal::Unusable(_) => INVALID,
    }
}

fn check(
    path: &Path,
    format: OutputFormat,
    require_substantive: bool,
    _require_resolved_paths: bool,
) -> u8 {
    let spec = match project_or_report(path, format) {
        Ok(value) => value,
        Err(code) => return code,
    };
    let derived = match derive_composition::<RustCryptoSha256>(&spec) {
        Ok(value) => value,
        Err(error) => {
            eprintln!("derive composition failed: {error:?}");
            return FAILURE;
        }
    };
    let substance = SubstanceReport::of(&spec);
    let vacuous = require_substantive && substance.vacuous_count() > 0;
    let paths = PathReport::of(&spec);
    let unresolved = paths.unresolved_count() > 0;
    let status = if unresolved {
        "unresolved-paths"
    } else if vacuous {
        "vacuous"
    } else {
        "valid"
    };
    match format {
        OutputFormat::Human => {
            println!(
                "checked {}: project={} components={} claims={} unresolved_obligations={} semantic_program_hash={}",
                path.display(),
                spec.project_id().get(),
                spec.components().len(),
                spec.claims().len(),
                derived.obligations().len(),
                derived.semantic_program_hash()
            );
            explain_obligations(derived.obligations());
            substance.warn();
            paths.warn();
            if unresolved {
                eprintln!(
                    "error: --require-resolved-paths: {} path(s) name no declared type or field",
                    paths.unresolved_count()
                );
            }
            if vacuous {
                eprintln!(
                    "error: --require-substantive: {} law(s) or claim(s) cannot constrain any transition",
                    substance.vacuous_count()
                );
            }
        }
        OutputFormat::Json => print_json(&json!({
            "authority": "none", "evidence": "authoring-spec", "runtime_admission": "not-run",
            "claims": spec.claims().len(), "components": spec.components().len(),
            "path": path.display().to_string(), "project_id": spec.project_id().get(),
            "schema": JSON_SCHEMA, "semantic_program_hash": derived.semantic_program_hash().to_string(),
            "status": status,
            "substance": substance.to_json(),
            "obligations": derived.obligations().iter().map(|obligation| json!({
                "kind": obligation_code(obligation.kind()),
                "component": obligation.component().map(StableId::get),
                "peer": obligation.peer().map(StableId::get),
                "claim": obligation.claim().map(StableId::get),
                "explanation": obligation_text(obligation),
            })).collect::<Vec<_>>(),
            "unresolved_obligations": derived.obligations().len(),
            "unresolved_paths": paths.to_json()
        })),
    }
    if unresolved || vacuous { INVALID } else { OK }
}

/// Prints what each counted `unresolved_obligations` entry asks for, after
/// the `checked` line.
fn explain_obligations(obligations: &[UnresolvedObligation]) {
    if obligations.is_empty() {
        return;
    }
    println!(
        "unresolved obligations: evidence this check does not establish and generated code \
         cannot discharge; they are not errors:"
    );
    for obligation in obligations {
        println!(
            "  {}: {}",
            obligation_code(obligation.kind()),
            obligation_text(obligation)
        );
    }
}

fn obligation_code(kind: ObligationKind) -> &'static str {
    match kind {
        ObligationKind::Assumption => "assumption",
        ObligationKind::CompleteFootprint => "complete-footprint",
        ObligationKind::ParallelLaw => "parallel-law",
        ObligationKind::SequentialParity => "sequential-parity",
    }
}

/// One sentence on what an obligation asks for.
fn obligation_text(obligation: &UnresolvedObligation) -> String {
    let id = |value: Option<StableId>| value.map_or(0, StableId::get);
    let component = id(obligation.component());
    match obligation.kind() {
        ObligationKind::Assumption => format!(
            "component {component} assumes claim {}, which must be proved separately",
            id(obligation.claim())
        ),
        ObligationKind::CompleteFootprint => format!(
            "component {component} needs evidence that it reads and writes only what its \
             footprint declares"
        ),
        ObligationKind::ParallelLaw => format!(
            "components {component} and {} share a path that one of them writes, or an effect \
             or outbox, so running them in parallel needs a conflict law",
            id(obligation.peer())
        ),
        ObligationKind::SequentialParity => String::from(
            "the merge needs evidence that the merged components decide as they would one \
             after another",
        ),
    }
}

/// Law and claim paths that name no declared type or field, in declaration
/// order.
struct PathReport<'a> {
    laws: Vec<(StableId, &'a str, &'a ProjectionPath, PathResolution)>,
    claims: Vec<(StableId, &'a str, &'a ProjectionPath, PathResolution)>,
}

impl<'a> PathReport<'a> {
    fn of(spec: &'a ProjectSpec) -> Self {
        let unresolved = |id: StableId, name: &'a str, paths: Vec<&'a ProjectionPath>| {
            paths
                .into_iter()
                .map(move |path| (id, name, path, resolve_path(spec, path)))
                .filter(|(_, _, _, resolution)| resolution.is_unresolved())
        };
        Self {
            laws: spec
                .laws()
                .iter()
                .flat_map(|law| unresolved(law.id(), law.name().as_str(), law_paths(law)))
                .collect(),
            claims: spec
                .claims()
                .iter()
                .flat_map(|claim| unresolved(claim.id(), claim.name().as_str(), claim_paths(claim)))
                .collect(),
        }
    }

    fn unresolved_count(&self) -> usize {
        self.laws.len() + self.claims.len()
    }

    fn to_json(&self) -> Value {
        let entries = |items: &[(StableId, &str, &ProjectionPath, PathResolution)]| {
            items
                .iter()
                .map(|(id, name, path, resolution)| {
                    json!({
                        "code": resolution.code(), "id": id.get(), "name": name,
                        "path": path_text(path)
                    })
                })
                .collect::<Vec<_>>()
        };
        json!({ "claims": entries(&self.claims), "laws": entries(&self.laws) })
    }

    fn warn(&self) {
        for (kind, items) in [("law", &self.laws), ("claim", &self.claims)] {
            for (id, name, path, resolution) in items {
                eprintln!(
                    "warning: {kind} {} {name} reads {}, but {}",
                    id.get(),
                    path_text(path),
                    path_problem(path, *resolution)
                );
            }
        }
    }
}

fn path_text(path: &ProjectionPath) -> String {
    let mut text = String::from(root_name(path.root()));
    for segment in path.segments() {
        text.push('.');
        text.push_str(&segment.get().to_string());
    }
    text
}

const fn root_name(root: ProjectionRoot) -> &'static str {
    match root {
        ProjectionRoot::Pre => "pre",
        ProjectionRoot::Post => "post",
        ProjectionRoot::Command => "command",
        ProjectionRoot::Context => "context",
        ProjectionRoot::Effects => "effects",
        ProjectionRoot::Outbox => "outbox",
        ProjectionRoot::Events => "events",
    }
}

fn path_problem(path: &ProjectionPath, resolution: PathResolution) -> String {
    match resolution {
        PathResolution::UnknownRootType { segment } => {
            let kind = match path.root() {
                ProjectionRoot::Command => "command",
                ProjectionRoot::Context => "context",
                _ => "state",
            };
            format!("{} is not a declared {kind} type", segment.get())
        }
        PathResolution::UnknownField { owner, segment } => {
            format!("type {} declares no field {}", owner.get(), segment.get())
        }
        _ => String::from("it does not resolve"),
    }
}

/// Syntactic substance of every authored law and claim, in declaration order.
struct SubstanceReport<'a> {
    laws: Vec<(StableId, &'a str, Substance)>,
    claims: Vec<(StableId, &'a str, Substance)>,
}

impl<'a> SubstanceReport<'a> {
    fn of(spec: &'a ProjectSpec) -> Self {
        Self {
            laws: spec
                .laws()
                .iter()
                .map(|law| (law.id(), law.name().as_str(), law_substance(law)))
                .collect(),
            claims: spec
                .claims()
                .iter()
                .map(|claim| (claim.id(), claim.name().as_str(), claim_substance(claim)))
                .collect(),
        }
    }

    fn vacuous_count(&self) -> usize {
        self.laws
            .iter()
            .chain(&self.claims)
            .filter(|(_, _, substance)| substance.is_vacuous())
            .count()
    }

    fn to_json(&self) -> Value {
        let entries = |items: &[(StableId, &str, Substance)]| {
            items
                .iter()
                .map(|(id, name, substance)| {
                    json!({ "code": substance.code(), "id": id.get(), "name": name })
                })
                .collect::<Vec<_>>()
        };
        json!({ "claims": entries(&self.claims), "laws": entries(&self.laws) })
    }

    fn warn(&self) {
        for (id, name, substance) in &self.laws {
            if let Some(reason) = law_warning(*substance) {
                eprintln!("warning: law {} {name} {reason}", id.get());
            }
        }
        for (id, name, substance) in &self.claims {
            if let Some(reason) = claim_warning(*substance) {
                eprintln!("warning: claim {} {name} {reason}", id.get());
            }
        }
    }
}

fn law_warning(substance: Substance) -> Option<&'static str> {
    match substance {
        Substance::Constant { value: true } => {
            Some("is always true, so it can never detect a faulty transition")
        }
        Substance::Constant { value: false } => Some(
            "is always false and applies to every decision, so it refuses them all and checks no particular behavior",
        ),
        Substance::IgnoresTransition => Some(
            "reads no post-state, effect, outbox, or event, so no transition outcome can change it",
        ),
        _ => None,
    }
}

fn claim_warning(substance: Substance) -> Option<&'static str> {
    match substance {
        Substance::Constant { value: true } => {
            Some("is always true, so proving it says nothing about this system")
        }
        Substance::Constant { value: false } => Some("is always false, so it cannot be proved"),
        Substance::IgnoresTransition => {
            Some("reads no observation a transition can change, so it says nothing about behavior")
        }
        _ => None,
    }
}

fn generate(path: &Path, out: &Path, check_only: bool, format: OutputFormat) -> u8 {
    let spec = match project_or_report(path, format) {
        Ok(value) => value,
        Err(code) => return code,
    };
    let generated = match generate_project::<RustCryptoSha256>(&spec) {
        Ok(value) => value,
        Err(error) => {
            print_command_error(
                path,
                "generation-failed",
                &format!("generation failed: {error:?}"),
                format,
            );
            return FAILURE;
        }
    };
    let files = [
        ("generated.rs", generated.rust().as_bytes()),
        ("PROJECT_MANIFEST.zfcis", generated.manifest()),
    ];
    let mut drift = Vec::new();
    if check_only {
        for (name, expected) in files {
            match artifact_is_current(&out.join(name), expected) {
                Ok(true) => {}
                Ok(false) => drift.push(name),
                Err(error) => {
                    print_command_error(
                        &out.join(name),
                        "artifact-read-failed",
                        &format!("read generated artifact: {error}"),
                        format,
                    );
                    return FAILURE;
                }
            }
        }
    } else {
        if let Err(error) = fs::create_dir_all(out) {
            print_command_error(
                out,
                "artifact-write-failed",
                &format!("create output directory: {error}"),
                format,
            );
            return FAILURE;
        }
        for (name, bytes) in files {
            if let Err(error) = atomic_replace(&out.join(name), bytes) {
                print_command_error(
                    &out.join(name),
                    "artifact-write-failed",
                    &format!("write generated artifact: {error}"),
                    format,
                );
                return FAILURE;
            }
        }
    }
    let status = if !check_only {
        "generated"
    } else if drift.is_empty() {
        "current"
    } else {
        "drift"
    };
    match format {
        OutputFormat::Json => print_json(&json!({
            "authority": "none", "evidence": "generated-declarations", "runtime_admission": "not-run",
            "schema": JSON_SCHEMA, "status": status, "path": path.display().to_string(),
            "output": out.display().to_string(), "artifacts": files.map(|(name, _)| name), "drift": drift
        })),
        OutputFormat::Human if !check_only => println!("generated {}", out.display()),
        OutputFormat::Human if drift.is_empty() => println!("generated artifacts are current"),
        OutputFormat::Human => eprintln!("generated drift: {}", drift.join(", ")),
    }
    if drift.is_empty() { OK } else { INVALID }
}

fn artifact_is_current(path: &Path, expected: &[u8]) -> std::io::Result<bool> {
    let mut options = OpenOptions::new();
    options.read(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        // A FIFO can block during open, before the file-type check below.
        // Regular files retain their normal behavior with this flag.
        options.custom_flags(nix::libc::O_NONBLOCK);
    }
    let file = match options.open(path) {
        Ok(file) => file,
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => return Ok(false),
        Err(error) => return Err(error),
    };
    if !file.metadata()?.is_file() {
        return Err(std::io::Error::new(
            std::io::ErrorKind::InvalidInput,
            "generated artifact is not a regular file",
        ));
    }
    let read_limit =
        u64::try_from(expected.len().saturating_add(1)).map_err(std::io::Error::other)?;
    let mut actual = Vec::new();
    file.take(read_limit).read_to_end(&mut actual)?;
    Ok(actual == expected)
}

fn graph(path: &Path, format: GraphOutput) -> u8 {
    let diagnostics = match format {
        GraphOutput::Json => OutputFormat::Json,
        GraphOutput::Dot | GraphOutput::Mermaid => OutputFormat::Human,
    };
    let spec = match project_or_report(path, diagnostics) {
        Ok(value) => value,
        Err(code) => return code,
    };
    print!(
        "{}",
        render_graph(
            &spec,
            match format {
                GraphOutput::Dot => GraphFormat::Dot,
                GraphOutput::Mermaid => GraphFormat::Mermaid,
                GraphOutput::Json => GraphFormat::Json,
            }
        )
    );
    OK
}

fn explain(path: &Path, code: Option<&str>, format: OutputFormat) -> u8 {
    // A code outside the closed registry can never match, so it would otherwise
    // report "no matching diagnostic" and exit 0 for a typo.
    if let Some(code) = code
        && !DiagnosticCode::ALL
            .iter()
            .any(|known| known.as_str() == code)
    {
        let known: Vec<&str> = DiagnosticCode::ALL
            .iter()
            .map(|known| known.as_str())
            .collect();
        if matches!(format, OutputFormat::Json) {
            print_json(&json!({
                "schema": JSON_SCHEMA, "status": "error",
                "error": {"code": "unknown-diagnostic-code", "requested": code, "known": known}
            }));
        } else {
            eprintln!(
                "{code} is not a stable diagnostic code; known codes: {}",
                known.join(", ")
            );
        }
        return USAGE;
    }
    match load_project(path) {
        Ok(spec) => {
            if matches!(format, OutputFormat::Json) {
                print_json(&json!({
                    "authority": "diagnostic-only", "claims": spec.claims().len(), "code": code,
                    "components": spec.components().len(), "schema": JSON_SCHEMA, "status": "valid"
                }));
            } else if let Some(code) = code {
                println!("{code}: no matching diagnostic in {}", path.display());
            } else {
                println!(
                    "{} is valid; derived explanations grant no authority",
                    path.display()
                );
            }
            OK
        }
        Err(ProjectLoad::Invalid(set)) => {
            let filtered: Vec<&Diagnostic> = set
                .diagnostics()
                .iter()
                .filter(|item| code.is_none_or(|wanted| item.code().as_str() == wanted))
                .collect();
            if matches!(format, OutputFormat::Json) {
                print_json(&diagnostic_json(path, &filtered, set.is_truncated()));
            } else if filtered.is_empty() {
                println!("no matching diagnostic");
            } else {
                for item in filtered {
                    println!(
                        "{} {}:{}:{} {}\n  expected: {}\n  actual: {}\n  remediation: {}",
                        item.code().as_str(),
                        item.stage().as_str(),
                        item.span().line(),
                        item.span().column(),
                        item.path().as_str(),
                        item.expected(),
                        item.actual(),
                        item.remediation()
                    );
                }
            }
            INVALID
        }
        Err(ProjectLoad::System(message)) => {
            print_command_error(path, "project-read-failed", &message, format);
            FAILURE
        }
    }
}

fn prove(
    path: &Path,
    selector: &str,
    choice: BackendChoice,
    tools: &Path,
    counterexample: bool,
) -> u8 {
    let spec = match project_or_report(path, OutputFormat::Human) {
        Ok(value) => value,
        Err(code) => {
            eprintln!(
                "next: run zeno-fcis check PROJECT --format json and repair its diagnostics before retrying prove"
            );
            return code;
        }
    };
    let claims = match select_claims(&spec, selector) {
        Ok(values) => values,
        Err(message) => {
            eprintln!(
                "{message}; next: select a declared claim ID from PROJECT, or use --claim all"
            );
            return INVALID;
        }
    };
    let manifest = match load_tools_manifest(tools) {
        Ok(value) => value,
        Err(error) => {
            eprintln!(
                "tools manifest blocked: {error:?}; next: supply a readable --tools manifest, then run zeno-fcis doctor --tools FILE"
            );
            return BLOCKED;
        }
    };
    let requested: &[ToolBackend] = match choice {
        BackendChoice::Cvc5 => &[ToolBackend::Cvc5],
        BackendChoice::Z3 => &[ToolBackend::Z3],
        BackendChoice::Lean => &[ToolBackend::Lean],
        BackendChoice::All => &[ToolBackend::Cvc5, ToolBackend::Z3, ToolBackend::Lean],
    };
    let evidence = path
        .parent()
        .unwrap_or_else(|| Path::new("."))
        .join(".zeno-fcis/evidence");
    let mut exit = OK;
    let mut ran = 0usize;
    for claim in claims {
        for tool_backend in requested.iter().copied() {
            let compatible = match claim.mode() {
                ClaimMode::UnboundedProof => tool_backend == ToolBackend::Lean,
                ClaimMode::Inductive => true,
                ClaimMode::Relational | ClaimMode::Finite { .. } => {
                    tool_backend != ToolBackend::Lean
                }
            } && claim.backends().contains(&tool_backend.spec_backend());
            if !compatible {
                if !matches!(choice, BackendChoice::All) {
                    eprintln!(
                        "claim {} does not select compatible {}; next: select a backend declared by this claim; unbounded proofs require Lean, finite and relational claims require an SMT backend",
                        claim.id().get(),
                        backend_name(tool_backend)
                    );
                    exit = exit.max(BLOCKED);
                }
                continue;
            }
            ran += 1;
            let Some(config) = manifest.tool(tool_backend) else {
                eprintln!(
                    "{} is absent from tools manifest; next: configure this backend in --tools FILE, then run zeno-fcis doctor --tools FILE",
                    backend_name(tool_backend)
                );
                exit = exit.max(BLOCKED);
                continue;
            };
            let obligation = match (tool_backend, claim.mode()) {
                (ToolBackend::Cvc5 | ToolBackend::Z3, ClaimMode::Inductive) => {
                    export_inductive_smt(claim, &spec, tool_backend)
                }
                (ToolBackend::Lean, ClaimMode::Inductive) => export_inductive_lean(claim, &spec),
                (ToolBackend::Cvc5 | ToolBackend::Z3, _) => export_smt(claim, tool_backend),
                (ToolBackend::Lean, _) => Err(zeno_fcis_formal_tools::ExportError::UnsupportedMode),
            };
            let obligation = match obligation {
                Ok(value) => value,
                Err(error) => {
                    eprintln!(
                        "claim {} export blocked: {error:?}; next: use a claim in the backend's supported fragment; inspect zeno-fcis guide show prove",
                        claim.id().get()
                    );
                    exit = exit.max(BLOCKED);
                    continue;
                }
            };
            let scope = obligation.scope();
            let run = match execute_tool(config, obligation) {
                Ok(value) => value,
                Err(error) => {
                    eprintln!(
                        "{} claim {} blocked: {error:?}; next: {}",
                        backend_name(tool_backend),
                        claim.id().get(),
                        formal_next_step(&error)
                    );
                    exit = exit.max(failure_exit(&error));
                    continue;
                }
            };
            if let Err(error) = retain_run(&evidence, &run) {
                eprintln!(
                    "retain run failed: {error:?}; next: preserve existing evidence, check evidence-directory permissions and available space, then retry in a fresh project copy"
                );
                exit = exit.max(FAILURE);
                continue;
            }
            let scope_note = scope.meaning(run.status());
            let code = match run.status() {
                ToolRunStatus::ProposedUnsat if counterexample => {
                    println!(
                        "{} claim {}: solver proposed UNSAT for the requested scope; proof output was not independently checked",
                        backend_name(tool_backend),
                        claim.id().get()
                    );
                    tool_run_exit(run.status())
                }
                ToolRunStatus::ProposedUnsat => {
                    println!(
                        "{} claim {}: UNSAT proposal retained; proof output was not independently checked",
                        backend_name(tool_backend),
                        claim.id().get()
                    );
                    tool_run_exit(run.status())
                }
                ToolRunStatus::KernelChecked if counterexample => {
                    eprintln!(
                        "{} claim {}: kernel-checked theorem does not provide a counterexample; next: use an SMT backend on a compatible claim to request a replayable counterexample",
                        backend_name(tool_backend),
                        claim.id().get()
                    );
                    tool_run_exit(run.status())
                }
                ToolRunStatus::KernelChecked => {
                    println!(
                        "{} claim {}: generated theorem kernel checked with the qualified RC3 toolchain identity and exact axiom report; production authority unchanged",
                        backend_name(tool_backend),
                        claim.id().get()
                    );
                    tool_run_exit(run.status())
                }
                ToolRunStatus::Refuted => {
                    println!(
                        "{} claim {}: replayed counterexample retained",
                        backend_name(tool_backend),
                        claim.id().get()
                    );
                    tool_run_exit(run.status())
                }
                ToolRunStatus::Undefined(reason) => {
                    println!(
                        "{} claim {}: replayed counterexample retained; the claim has no value there ({})",
                        backend_name(tool_backend),
                        claim.id().get(),
                        reason.name()
                    );
                    tool_run_exit(run.status())
                }
                ToolRunStatus::Blocked(error) => {
                    eprintln!(
                        "{} claim {} blocked: {error:?}; next: {}",
                        backend_name(tool_backend),
                        claim.id().get(),
                        formal_next_step(error)
                    );
                    tool_run_exit(run.status())
                }
                ToolRunStatus::Failed(error) => {
                    eprintln!(
                        "{} claim {} failed: {error:?}; next: {}",
                        backend_name(tool_backend),
                        claim.id().get(),
                        formal_next_step(error)
                    );
                    tool_run_exit(run.status())
                }
                _ => {
                    eprintln!(
                        "claim {} blocked: unsupported formal outcome; next: retain the tool output and inspect guide show prove before retrying",
                        claim.id().get()
                    );
                    BLOCKED
                }
            };
            let assumptions = claim.assumptions();
            if !assumptions.is_empty() {
                let list = |group: &[StableId]| {
                    group
                        .iter()
                        .map(|law| law.get().to_string())
                        .collect::<Vec<_>>()
                        .join(", ")
                };
                println!(
                    "{} claim {} assumes laws [{}] on every commit, [{}] on accepts, [{}] on committed failures",
                    backend_name(tool_backend),
                    claim.id().get(),
                    list(assumptions.every_commit()),
                    list(assumptions.accepts()),
                    list(assumptions.committed_failures())
                );
            }
            if let Some(note) = scope_note {
                println!(
                    "{} claim {} scope: {note}",
                    backend_name(tool_backend),
                    claim.id().get()
                );
            }
            exit = exit.max(code);
        }
    }
    if ran == 0 {
        eprintln!(
            "no compatible claim/backend pair was selected; next: select a declared claim and one of its compatible backends; inspect guide show prove"
        );
        BLOCKED
    } else {
        exit
    }
}

fn formal_next_step(error: &ToolFailure) -> &'static str {
    match error {
        ToolFailure::Missing | ToolFailure::NotFile | ToolFailure::Io(_) => {
            "Check the configured executable and file permissions, then run zeno-fcis doctor --tools FILE."
        }
        ToolFailure::HashMismatch
        | ToolFailure::VersionMismatch
        | ToolFailure::ToolchainHashMismatch
        | ToolFailure::ToolchainIncomplete
        | ToolFailure::ToolchainUnsupported => {
            "Restore the qualified toolchain matching the manifest and run doctor; do not weaken the pinned identity."
        }
        ToolFailure::BinaryTooLarge | ToolFailure::ToolchainTooLarge => {
            "Use a qualified runtime within the declared size limits; inspect doctor before retrying."
        }
        ToolFailure::Timeout | ToolFailure::OutputLimit | ToolFailure::Unknown => {
            "Inspect retained output and declared limits; simplify the obligation or choose a compatible backend. No proof was established."
        }
        ToolFailure::ProcessContainmentUnavailable | ToolFailure::ProcessContainmentFailed => {
            "Restore the documented process-containment prerequisites and run doctor before retrying."
        }
        ToolFailure::Crash(_) => {
            "Retain the tool log, run doctor, and reproduce the crash on the smallest obligation before retrying."
        }
        ToolFailure::RetentionConflict => {
            "Preserve existing evidence and retry from a fresh project copy after checking its identity."
        }
        ToolFailure::ModelReplayFailed | ToolFailure::InconsistentResult => {
            "Retain the model and replay diagnostic; repair the mismatch before treating it as a counterexample."
        }
        ToolFailure::UnsupportedEvidence
        | ToolFailure::LeanAxiomReport
        | ToolFailure::DisallowedLeanAxiom(_) => {
            "Inspect the retained proof and axiom report; provide supported independently checkable evidence without widening the axiom policy."
        }
        _ => {
            "Retain the tool diagnostic and inspect guide show prove before retrying an unsupported formal result."
        }
    }
}

fn run_purity(paths: &[PathBuf], format: OutputFormat) -> u8 {
    let report = purity::check_resolved_paths(paths);
    match format {
        OutputFormat::Json => print_json(&report.to_json()),
        OutputFormat::Human => print!("{}", report.render()),
    }
    match report.status() {
        "unreadable" => FAILURE,
        "violations" => INVALID,
        _ => OK,
    }
}

fn run_doctor(path: &Path) -> u8 {
    let manifest = match load_tools_manifest(path) {
        Ok(value) => value,
        Err(error) => {
            eprintln!("tools manifest blocked: {error:?}");
            return BLOCKED;
        }
    };
    let mut exit = OK;
    for entry in doctor(&manifest) {
        match entry.result() {
            Ok(identity) => println!(
                "{} {} {}",
                backend_name(entry.backend()),
                identity.version(),
                identity.binary_hash()
            ),
            Err(error) => {
                eprintln!("{} blocked: {error:?}", backend_name(entry.backend()));
                exit = exit.max(failure_exit(error));
            }
        }
    }
    exit
}

fn backend(command: BackendCommand) -> u8 {
    match command {
        BackendCommand::List => {
            println!("cvc5 {CVC5_VERSION}\nz3 {Z3_VERSION}\nlean {LEAN_VERSION}");
            OK
        }
        BackendCommand::Inspect { tools } => match load_tools_manifest(&tools) {
            Ok(manifest) => match manifest.canonical_json() {
                Ok(bytes) => {
                    println!("{}", String::from_utf8_lossy(&bytes));
                    OK
                }
                Err(error) => {
                    eprintln!("manifest encoding failed: {error:?}");
                    FAILURE
                }
            },
            Err(error) => {
                eprintln!("tools manifest blocked: {error:?}");
                BLOCKED
            }
        },
        BackendCommand::InventoryLean { root, format } => {
            let inventory = match inspect_lean_toolchain(&root) {
                Ok(value) => value,
                Err(error) => {
                    eprintln!("Lean toolchain inventory blocked: {error:?}");
                    return failure_exit(&error);
                }
            };
            match format {
                OutputFormat::Human => {
                    println!(
                        "lean tree_sha256 {}\nfiles {}\ntotal_bytes {}",
                        inventory.tree_sha256(),
                        inventory.files().len(),
                        inventory.total_bytes()
                    );
                    OK
                }
                OutputFormat::Json => match inventory.canonical_json() {
                    Ok(bytes) => {
                        println!("{}", String::from_utf8_lossy(&bytes));
                        OK
                    }
                    Err(error) => {
                        eprintln!("Lean toolchain inventory encoding failed: {error:?}");
                        FAILURE
                    }
                },
            }
        }
        BackendCommand::Verify { tools } => {
            let manifest = match load_tools_manifest(&tools) {
                Ok(value) => value,
                Err(error) => {
                    eprintln!("tools manifest blocked: {error:?}");
                    return BLOCKED;
                }
            };
            let mut exit = OK;
            for config in manifest.tools() {
                match verify_tool(config) {
                    Ok(identity) => println!(
                        "{} {}",
                        backend_name(config.backend()),
                        identity.binary_hash()
                    ),
                    Err(error) => {
                        eprintln!("{} blocked: {error:?}", backend_name(config.backend()));
                        exit = exit.max(failure_exit(&error));
                    }
                }
            }
            exit
        }
    }
}

enum ProjectLoad {
    Invalid(DiagnosticSet),
    System(String),
}

fn load_project(path: &Path) -> Result<ProjectSpec, ProjectLoad> {
    let limits = SourceLimits::default();
    let source = fs::File::open(path)
        .and_then(|file| read_project_source(file, limits))
        .map_err(|error| ProjectLoad::System(format!("read {}: {error}", path.display())))?;
    let parsed = parse_project(&source, limits).map_err(ProjectLoad::Invalid)?;
    elaborate_project(parsed, ProjectLimits::default()).map_err(ProjectLoad::Invalid)
}

fn read_project_source(reader: impl Read, limits: SourceLimits) -> std::io::Result<String> {
    let read_limit =
        u64::try_from(limits.max_bytes().saturating_add(1)).map_err(std::io::Error::other)?;
    let mut bytes = Vec::new();
    reader.take(read_limit).read_to_end(&mut bytes)?;
    if bytes.len() > limits.max_bytes() {
        return Err(std::io::Error::new(
            std::io::ErrorKind::InvalidData,
            format!(
                "source byte limit exceeded (maximum {} bytes)",
                limits.max_bytes()
            ),
        ));
    }
    String::from_utf8(bytes)
        .map_err(|error| std::io::Error::new(std::io::ErrorKind::InvalidData, error))
}

fn project_or_report(path: &Path, format: OutputFormat) -> Result<ProjectSpec, u8> {
    match load_project(path) {
        Ok(spec) => Ok(spec),
        Err(ProjectLoad::Invalid(set)) => {
            print_diagnostics(path, &set, format);
            Err(INVALID)
        }
        Err(ProjectLoad::System(message)) => {
            print_command_error(path, "project-read-failed", &message, format);
            Err(FAILURE)
        }
    }
}

fn print_command_error(path: &Path, code: &str, message: &str, format: OutputFormat) {
    match format {
        OutputFormat::Human => eprintln!("{message}"),
        OutputFormat::Json => print_json(&json!({
            "authority": "none", "runtime_admission": "not-run",
            "error": {"code": code, "message": message},
            "path": path.display().to_string(),
            "schema": JSON_SCHEMA,
            "status": "error"
        })),
    }
}

fn select_claims<'a>(spec: &'a ProjectSpec, selector: &str) -> Result<Vec<&'a ClaimDecl>, String> {
    if selector == "all" {
        return Ok(spec.claims().iter().collect());
    }
    let raw: u32 = selector
        .parse()
        .map_err(|_| "claim must be a nonzero stable ID or `all`".to_string())?;
    let id = StableId::new(raw).ok_or_else(|| "claim ID must be nonzero".to_string())?;
    spec.claims()
        .iter()
        .find(|claim| claim.id() == id)
        .map(|claim| vec![claim])
        .ok_or_else(|| format!("unknown claim ID {raw}"))
}

fn print_diagnostics(path: &Path, set: &DiagnosticSet, format: OutputFormat) {
    match format {
        OutputFormat::Human => eprintln!("{set}"),
        OutputFormat::Json => print_json(&diagnostic_json(
            path,
            &set.diagnostics().iter().collect::<Vec<_>>(),
            set.is_truncated(),
        )),
    }
}

fn diagnostic_json(path: &Path, diagnostics: &[&Diagnostic], truncated: bool) -> Value {
    let entries: Vec<Value> = diagnostics.iter().map(|item| json!({
        "actual": item.actual(), "ast_path": item.path().as_str(), "code": item.code().as_str(),
        "expected": item.expected(), "remediation": item.remediation(), "span": {
            "column": item.span().column(), "end": item.span().end(), "line": item.span().line(), "start": item.span().start()
        }, "stage": item.stage().as_str()
    })).collect();
    json!({ "authority": "none", "runtime_admission": "not-run", "diagnostics": entries, "path": path.display().to_string(), "schema": JSON_SCHEMA, "status": "invalid", "truncated": truncated })
}

fn print_json(value: &Value) {
    telemetry::observe(value);
    let mut value = value.clone();
    checker_process::label_public_result(&mut value);
    match serde_json::to_string(&value) {
        Ok(encoded) => println!("{encoded}"),
        Err(error) => eprintln!("JSON encoding failed: {error}"),
    }
}

fn backend_name(backend: ToolBackend) -> &'static str {
    match backend {
        ToolBackend::Cvc5 => "cvc5",
        ToolBackend::Z3 => "z3",
        ToolBackend::Lean => "lean",
    }
}

fn failure_exit(error: &ToolFailure) -> u8 {
    match error {
        ToolFailure::Io(_)
        | ToolFailure::Crash(_)
        | ToolFailure::Timeout
        | ToolFailure::OutputLimit
        | ToolFailure::ProcessContainmentFailed => FAILURE,
        _ => BLOCKED,
    }
}

fn tool_run_exit(status: &ToolRunStatus) -> u8 {
    match status {
        ToolRunStatus::ProposedUnsat | ToolRunStatus::Blocked(_) => BLOCKED,
        ToolRunStatus::KernelChecked => OK,
        ToolRunStatus::Refuted | ToolRunStatus::Undefined(_) => INVALID,
        ToolRunStatus::Failed(_) => FAILURE,
        _ => BLOCKED,
    }
}

fn atomic_create(path: &Path, bytes: &[u8]) -> std::io::Result<()> {
    let mut file = OpenOptions::new().create_new(true).write(true).open(path)?;
    let result = file.write_all(bytes).and_then(|()| file.sync_all());
    drop(file);
    if result.is_err() {
        // Exclusive creation above established ownership of this file.
        fs::remove_file(path)?;
    }
    result
}

fn atomic_replace(path: &Path, bytes: &[u8]) -> std::io::Result<()> {
    if artifact_is_current(path, bytes)? {
        return Ok(());
    }
    let name = path
        .file_name()
        .and_then(|value| value.to_str())
        .unwrap_or("artifact");
    let temp = path.with_file_name(format!(
        ".{name}.tmp-{}-{}",
        std::process::id(),
        TEMP_SEQUENCE.fetch_add(1, Ordering::Relaxed)
    ));
    atomic_create(&temp, bytes)?;
    if let Err(error) = fs::rename(&temp, path) {
        let _ = fs::remove_file(&temp);
        return Err(error);
    }
    Ok(())
}

fn io_error(context: &str, error: std::io::Error) -> u8 {
    eprintln!("{context}: {error}");
    FAILURE
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn formal_refusals_have_specific_recovery_steps() {
        for (failure, action) in [
            (ToolFailure::Missing, "executable"),
            (ToolFailure::NotFile, "permissions"),
            (ToolFailure::Io("unreadable".into()), "doctor"),
            (ToolFailure::HashMismatch, "do not weaken"),
            (ToolFailure::VersionMismatch, "qualified toolchain"),
            (ToolFailure::ToolchainHashMismatch, "pinned identity"),
            (ToolFailure::ToolchainIncomplete, "Restore"),
            (ToolFailure::ToolchainUnsupported, "doctor"),
            (ToolFailure::BinaryTooLarge, "size limits"),
            (ToolFailure::ToolchainTooLarge, "size limits"),
            (ToolFailure::Timeout, "No proof was established"),
            (ToolFailure::OutputLimit, "declared limits"),
            (ToolFailure::Unknown, "compatible backend"),
            (
                ToolFailure::ProcessContainmentUnavailable,
                "process-containment",
            ),
            (ToolFailure::ProcessContainmentFailed, "prerequisites"),
            (ToolFailure::Crash(Some(1)), "smallest obligation"),
            (ToolFailure::RetentionConflict, "Preserve existing evidence"),
            (ToolFailure::ModelReplayFailed, "repair the mismatch"),
            (ToolFailure::InconsistentResult, "replay diagnostic"),
            (ToolFailure::UnsupportedEvidence, "independently checkable"),
            (ToolFailure::LeanAxiomReport, "axiom report"),
            (
                ToolFailure::DisallowedLeanAxiom("Classical.choice".into()),
                "without widening",
            ),
        ] {
            assert!(formal_next_step(&failure).contains(action), "{failure:?}");
        }
    }

    #[test]
    fn every_described_command_has_explicit_effect_metadata() {
        fn visit(command: &Value) {
            assert_ne!(
                command["effects"]["classification"], "unclassified",
                "{}",
                command["path"]
            );
            for child in command["subcommands"]
                .as_array()
                .unwrap_or_else(|| panic!("command children"))
            {
                visit(child);
            }
        }
        let mut root = cli_command();
        root.build();
        visit(&describe_tree(&root, &[]));
        for arguments in [
            vec!["zeno-fcis", "describe", "backend", "verify"],
            vec![
                "zeno-fcis",
                "generate",
                "--out",
                "generated",
                "--check",
                "--format",
                "json",
            ],
            vec!["zeno-fcis", "check", "--format", "json"],
        ] {
            assert!(Cli::try_parse_from(arguments).is_ok());
        }
    }

    #[test]
    fn every_contained_command_declares_its_tools_and_runtime() {
        fn parsed(arguments: &[&str]) -> Command {
            let mut line = vec!["zeno-fcis"];
            line.extend_from_slice(arguments);
            match Cli::try_parse_from(line) {
                Ok(cli) => cli.command,
                Err(error) => panic!("{arguments:?}: {error}"),
            }
        }
        // Each command with its required arguments only, valued by its first
        // choice, its default or `1`, a flag bare; positionals in order.
        fn leaves(command: &Value, found: &mut Vec<(Vec<String>, Value)>) {
            let children = command["subcommands"]
                .as_array()
                .unwrap_or_else(|| panic!("command children"));
            if !children.is_empty() {
                children.iter().for_each(|child| leaves(child, found));
                return;
            }
            let mut line: Vec<String> = command["path"]
                .as_array()
                .unwrap_or_else(|| panic!("command path"))
                .iter()
                .map(|name| name.as_str().unwrap_or_default().to_owned())
                .collect();
            let arguments = command["arguments"]
                .as_array()
                .unwrap_or_else(|| panic!("command arguments"));
            let required = arguments
                .iter()
                .filter(|argument| argument["required"] == true);
            let mut positionals = Vec::new();
            for argument in required {
                let value = [&argument["choices"][0], &argument["defaults"][0]]
                    .into_iter()
                    .find_map(Value::as_str)
                    .unwrap_or("1")
                    .to_owned();
                match (argument["position"].as_u64(), argument["long"].as_str()) {
                    (Some(position), _) => positionals.push((position, value)),
                    (None, Some(long)) if argument["arity"]["max"] == 0 => {
                        line.push(format!("--{long}"));
                    }
                    (None, Some(long)) => line.extend([format!("--{long}"), value]),
                    (None, None) => panic!("unnamed required argument {argument}"),
                }
            }
            positionals.sort();
            line.extend(positionals.into_iter().map(|(_, value)| value));
            found.push((line, command["effects"].clone()));
        }
        let mut root = cli_command();
        root.build();
        let tree = describe_tree(&root, &[]);
        let mut found = Vec::new();
        leaves(&tree, &mut found);
        // Every loop command, named by the parser, so a new one needs review.
        let example = |path: &[&str]| -> &[&str] {
            match path {
                ["loop", "capture", "whole"] => &[
                    "--spec",
                    "s.json",
                    "--reference",
                    "r.py",
                    "--candidate-json",
                    "c.json",
                ],
                ["loop", "capture", "open"] => {
                    &["--spec", "s.json", "--reference", "r.py", "--session", "s"]
                }
                ["loop", "capture", "candidate"] => {
                    &["--session", "s", "--candidate-json", "c.json"]
                }
                ["loop", "capture", "packet" | "status"] => &["--session", "s"],
                ["loop", name] => match *name {
                    "open" => &["--original", "p.zcve", "--session", "s"],
                    "candidate" => &["--session", "s", "--candidate", "c.zcve"],
                    "run" => &["--session", "s", "--proposer", "local"],
                    "resume" => &["--session", "s"],
                    "encode" => &["--program", "p.json", "--out", "p.zcve"],
                    "print" => &["--program", "p.zcve"],
                    "sketch" => &["--session", "s", "--sketch", "k.json"],
                    "family" => &["--instances", "m.json", "--program", "p.json"],
                    "transfer" => &["--from", "p.json", "--to-instances", "m.json"],
                    "meaning" => &["--original", "p.zcve", "--candidate", "c.zcve"],
                    "evaluate" => &[
                        "--original",
                        "p.zcve",
                        "--expressions",
                        "e.json",
                        "--input=0",
                    ],
                    "question" => &["--contract", "app"],
                    "teach-back" => &["--contract", "app", "--rule", "r.json"],
                    "decompose" => &["--contract", "app", "--architecture", "a.json"],
                    // Composable program loops: retain the containment/effects test for every command.
                    "pipeline" => &["--original", "p.zcve", "--proposal", "p.json"],
                    "strategy" => &["--tasks", "t.json"],
                    "rules" => &["--original", "p.zcve"],
                    "learn" => &["--spec", "s.json"],
                    _ => panic!("loop {name}: review its containment and effects"),
                },
                _ => panic!("{path:?}: review its containment and effects"),
            }
        };
        let mut contained = 0;
        let mut unparsed = Vec::new();
        for (line, effects) in &found {
            let line: Vec<&str> = line.iter().map(String::as_str).collect();
            // Whether only a flag routes the command through `dispatch`.
            let (command, conditional) = match line.as_slice() {
                ["loop", ..] => {
                    let prefix = if line.get(1) == Some(&"capture") {
                        3
                    } else {
                        2
                    };
                    let mut arguments = line[..prefix].to_vec();
                    arguments.extend_from_slice(example(&line[..prefix]));
                    (parsed(&arguments), false)
                }
                ["contract", "two-run", ..] => {
                    // Its mode and field lists are conditionally required,
                    // so the individually-required arguments omit them.
                    let mut arguments = line.clone();
                    arguments.extend([
                        "--noninterference",
                        "--secret",
                        "pre.100.120",
                        "--public",
                        "post.100.120",
                    ]);
                    (parsed(&arguments), false)
                }
                ["contract", "risk", ..] => {
                    // Its query selector is conditionally required, so it is
                    // absent from the individually-required argument list.
                    let mut arguments = line.clone();
                    arguments.extend(["--where", "true"]);
                    (parsed(&arguments), false)
                }
                ["transform", "check", ..] => {
                    let mut arguments = line.clone();
                    // Candidate is now conditionally required with macro-package.
                    arguments.extend(["--candidate", "candidate.zcve"]);
                    assert!(checker_process::contained_profile(&parsed(&arguments)).is_none());
                    arguments.push("--offline-parallel");
                    (parsed(&arguments), true)
                }
                ["transform", "replay", ..] => {
                    let mut arguments = line.clone();
                    arguments.extend(["--candidate", "candidate.zcve"]);
                    (parsed(&arguments), false)
                }
                _ => match Cli::try_parse_from(std::iter::once("zeno-fcis").chain(line.clone())) {
                    Ok(cli) => (cli.command, false),
                    Err(_) => {
                        unparsed.push(line.join(" "));
                        continue;
                    }
                },
            };
            if checker_process::contained_profile(&command).is_none() {
                assert!(!matches!(line.as_slice(), ["loop", ..]), "{line:?}");
                continue;
            }
            contained += 1;
            assert_eq!(effects["executes_tools"], true, "{line:?}");
            // The runtime every contained command uses, optional when a flag
            // selects it.
            let prefix = if conditional { "optional-" } else { "" };
            for (field, effect) in [
                ("reads", "caller-cpu-limits"),
                ("writes", "transient-user-unit"),
            ] {
                let declared = json!(format!("{prefix}{effect}"));
                assert!(
                    effects[field]
                        .as_array()
                        .is_some_and(|names| names.contains(&declared)),
                    "{line:?} {field} {declared}"
                );
            }
        }
        let loop_commands = found
            .iter()
            .filter(|(line, _)| line.first().is_some_and(|s| s == "loop"))
            .count();
        assert_eq!(
            contained,
            loop_commands + 2,
            "every loop command, parallel check and assessment task"
        );
        // Leaves whose required arguments alone do not parse; none is a loop
        // command or a check, so none can be contained.
        assert_eq!(unparsed, Vec::<String>::new());
    }

    #[test]
    fn project_reader_stops_before_consuming_the_full_input() {
        let limits =
            SourceLimits::try_new(4, 8, 4).unwrap_or_else(|| panic!("valid source limits"));
        let mut source = std::io::Cursor::new(b"zeno trailing bytes");
        assert!(read_project_source(&mut source, limits).is_err());
        assert_eq!(source.position(), 5);
        assert_eq!(
            read_project_source(&b"zeno"[..], limits).ok().as_deref(),
            Some("zeno")
        );
        assert!(read_project_source(&[0xff][..], limits).is_err());
    }

    #[test]
    fn rc3_mini_os_check() {
        for source in [MINIMAL, MINI] {
            let Ok(parsed) = parse_project(source, SourceLimits::default()) else {
                panic!("bundled template did not parse");
            };
            assert!(elaborate_project(parsed, ProjectLimits::default()).is_ok());
        }
    }

    #[test]
    fn every_application_template_file_list_has_unique_paths() {
        for template in Template::value_variants() {
            if let Some(files) = application_template_files(*template) {
                let names: std::collections::BTreeSet<_> =
                    files.iter().map(|(name, _)| *name).collect();
                assert_eq!(names.len(), files.len(), "duplicate path in {template:?}");
            }
        }
    }

    #[test]
    fn every_application_template_emits_exactly_its_files() {
        use std::collections::BTreeSet;
        let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("templates");
        for (directory, files) in [
            ("durable-counter", durable_counter::FILES),
            ("prepared-counter", prepared_counter::FILES),
            ("account-lockout", account_lockout::FILES),
            ("order-fulfillment", order_fulfillment::FILES),
            ("inventory-reservation", inventory_reservation::FILES),
            ("compliance-gateway", compliance_gateway::FILES),
            ("withdrawal-queue", withdrawal_queue::FILES),
            ("agent-treasury-guard", agent_treasury_guard::FILES),
        ] {
            let mut pending = vec![root.join(directory)];
            let mut on_disk = BTreeSet::new();
            while let Some(next) = pending.pop() {
                for entry in fs::read_dir(&next).unwrap_or_else(|error| panic!("{error}")) {
                    let path = entry.unwrap_or_else(|error| panic!("{error}")).path();
                    // Runtime evidence is retained locally; it is never a shipped template file.
                    if path.is_dir() && path == root.join(directory).join(".zeno-fcis") {
                        continue;
                    }
                    if path.is_dir() {
                        pending.push(path);
                    } else {
                        let relative = path
                            .strip_prefix(root.join(directory))
                            .unwrap_or_else(|error| panic!("{error}"))
                            .to_string_lossy()
                            .replace("Cargo.toml.in", "Cargo.toml");
                        on_disk.insert(relative);
                    }
                }
            }
            let emitted: BTreeSet<String> =
                files.iter().map(|(name, _)| (*name).to_owned()).collect();
            assert!(emitted.iter().all(|name| !name.starts_with(".zeno-fcis/")));
            assert_eq!(emitted, on_disk, "{directory}");
            for (name, content) in files {
                let source = root.join(directory).join(if *name == "Cargo.toml" {
                    "Cargo.toml.in"
                } else {
                    name
                });
                assert_eq!(
                    fs::read(&source).unwrap_or_else(|error| panic!("{error}")),
                    *content,
                    "{directory}/{name}"
                );
            }
        }
    }

    fn declared_array(expression: &syn::Expr) -> &syn::ExprArray {
        match expression {
            syn::Expr::Reference(reference) => declared_array(&reference.expr),
            syn::Expr::Array(array) => array,
            _ => panic!("expected a complete literal declaration array"),
        }
    }

    fn literal_law_id(expression: &syn::Expr) -> u32 {
        let syn::Expr::Lit(syn::ExprLit {
            lit: syn::Lit::Int(id),
            ..
        }) = expression
        else {
            panic!("expected a literal law identifier");
        };
        id.base10_parse()
            .unwrap_or_else(|error| panic!("law identifier: {error}"))
    }

    fn declared_law_scopes(ast: &syn::File) -> std::collections::BTreeMap<u32, (String, bool)> {
        let declaration = ast
            .items
            .iter()
            .find_map(|item| match item {
                syn::Item::Const(item) if item.ident == "LAWS" => Some(item),
                _ => None,
            })
            .unwrap_or_else(|| panic!("missing complete LAWS declaration"));
        let mut laws = std::collections::BTreeMap::new();
        for expression in &declared_array(&declaration.expr).elems {
            let syn::Expr::Struct(law) = expression else {
                panic!("expected a literal law");
            };
            let field = |name: &str| {
                law.fields
                    .iter()
                    .find_map(|field| match &field.member {
                        syn::Member::Named(member) if member == name => Some(&field.expr),
                        _ => None,
                    })
                    .unwrap_or_else(|| panic!("law omits {name}"))
            };
            let id = literal_law_id(field("id"));
            let syn::Expr::Path(scope) = field("scope") else {
                panic!("expected a scoped law");
            };
            let scope = scope
                .path
                .segments
                .last()
                .unwrap_or_else(|| panic!("empty scope"));
            let syn::Expr::Lit(syn::ExprLit {
                lit: syn::Lit::Bool(genesis),
                ..
            }) = field("genesis")
            else {
                panic!("expected literal genesis applicability");
            };
            assert!(
                laws.insert(id, (scope.ident.to_string(), genesis.value))
                    .is_none(),
                "duplicate law {id}"
            );
        }
        laws
    }

    #[derive(Default)]
    struct DeclarationLinks {
        descriptor: bool,
        calls: Vec<String>,
    }

    impl<'ast> syn::visit::Visit<'ast> for DeclarationLinks {
        fn visit_expr_struct(&mut self, expression: &'ast syn::ExprStruct) {
            if expression
                .path
                .segments
                .last()
                .is_some_and(|segment| segment.ident == "Descriptor")
            {
                let linked = |name: &str, target: &str| {
                    expression.fields.iter().any(|field| {
                    matches!(&field.member, syn::Member::Named(member) if member == name)
                        && matches!(&field.expr, syn::Expr::Path(path) if path.path.is_ident(target))
                })
                };
                self.descriptor |= linked("laws", "LAWS") && linked("required", "REQUIRED");
            }
            syn::visit::visit_expr_struct(self, expression);
        }

        fn visit_expr_call(&mut self, expression: &'ast syn::ExprCall) {
            if let syn::Expr::Path(path) = &*expression.func {
                self.calls.push(
                    path.path
                        .segments
                        .iter()
                        .map(|segment| segment.ident.to_string())
                        .collect::<Vec<_>>()
                        .join("::"),
                );
            }
            syn::visit::visit_expr_call(self, expression);
        }
    }

    fn check_template_declarations(directory: &str, project: &ProjectSpec, source: &str) {
        use syn::visit::Visit as _;
        let ast = syn::parse_file(source).unwrap_or_else(|error| panic!("{directory}: {error}"));
        let laws = declared_law_scopes(&ast);
        for law in project.laws() {
            let applicability = law
                .applicability()
                .unwrap_or_else(|| panic!("missing law scope"));
            assert_eq!(
                laws.get(&law.id().get()),
                Some(&(
                    format!("{:?}", applicability.scope()),
                    applicability.genesis()
                )),
                "{directory}: law {} applicability differs",
                law.id().get()
            );
        }
        let required = ast
            .items
            .iter()
            .find_map(|item| match item {
                syn::Item::Const(item) if item.ident == "REQUIRED" => Some(item),
                _ => None,
            })
            .unwrap_or_else(|| panic!("{directory}: missing REQUIRED"));
        let mut required: Vec<_> = declared_array(&required.expr)
            .elems
            .iter()
            .map(literal_law_id)
            .collect();
        required.sort_unstable();
        assert_eq!(
            required,
            laws.keys().copied().collect::<Vec<_>>(),
            "{directory}: every law must be required"
        );
        let mut links = DeclarationLinks::default();
        links.visit_file(&ast);
        assert!(
            links.descriptor,
            "{directory}: descriptor omits its complete law family"
        );
        for (function, first, second) in [
            (
                "checked_catalog",
                "catalog::bind_original",
                "catalog::bind_original",
            ),
            ("checked_authority", "checked_catalog", "authority::bind"),
        ] {
            let function = ast
                .items
                .iter()
                .find_map(|item| match item {
                    syn::Item::Fn(item) if item.sig.ident == function => Some(item),
                    _ => None,
                })
                .unwrap_or_else(|| panic!("{directory}: missing {function}"));
            let mut links = DeclarationLinks::default();
            links.visit_block(&function.block);
            let position = |name| {
                links
                    .calls
                    .iter()
                    .position(|call| call == name)
                    .unwrap_or_else(|| panic!("{directory}: missing {name} binding"))
            };
            assert!(
                position(first) <= position(second),
                "{directory}: catalog must be admitted before authority"
            );
        }
    }

    /// Preserve every original template's scoped/genesis declarations. Checked
    /// templates carry them in the actual complete descriptor and required set;
    /// the two pending native templates retain their original correspondence check.
    #[test]
    fn every_application_template_checks_its_manifest_against_its_declared_scopes() {
        for (directory, files) in [
            ("durable-counter", durable_counter::FILES),
            ("prepared-counter", prepared_counter::FILES),
            ("account-lockout", account_lockout::FILES),
            ("order-fulfillment", order_fulfillment::FILES),
            ("inventory-reservation", inventory_reservation::FILES),
            ("compliance-gateway", compliance_gateway::FILES),
            ("withdrawal-queue", withdrawal_queue::FILES),
            ("agent-treasury-guard", agent_treasury_guard::FILES),
        ] {
            let file = |name: &str| {
                let (_, content) = files
                    .iter()
                    .find(|(file, _)| *file == name)
                    .unwrap_or_else(|| panic!("{directory}: no {name}"));
                std::str::from_utf8(content)
                    .unwrap_or_else(|error| panic!("{directory}/{name}: {error}"))
            };
            let parsed = parse_project(file("project.zeno"), SourceLimits::default())
                .unwrap_or_else(|set| panic!("{directory}: {set}"));
            let project = elaborate_project(parsed, ProjectLimits::default())
                .unwrap_or_else(|set| panic!("{directory}: {set}"));
            for law in project.laws() {
                assert!(
                    law.applicability().is_some(),
                    "{directory}: law {} declares no scope",
                    law.id().get()
                );
            }
            if files.iter().any(|(name, _)| *name == "src/v2_contract.rs") {
                check_template_declarations(directory, &project, file("src/v2_contract.rs"));
                continue;
            }
            let authority = file("src/lib.rs");
            let checked = authority
                .find(".check_declared_scopes(")
                .unwrap_or_else(|| panic!("{directory}: authority() does not check the scopes"));
            let bound = authority
                .find("verify_project_laws::")
                .unwrap_or_else(|| panic!("{directory}: authority() does not bind the laws"));
            assert!(
                checked < bound,
                "{directory}: the scopes are checked after the laws are bound"
            );
        }
    }

    #[test]
    fn rc3_project_new() {
        let target = std::env::temp_dir().join(format!(
            "zeno-fcis-new-test-{}-{}",
            std::process::id(),
            TEMP_SEQUENCE.fetch_add(1, Ordering::Relaxed)
        ));
        assert_eq!(new_project(&target, Template::Minimal, None, None), OK);
        assert!(target.join("project.zeno").is_file());
        assert_eq!(new_project(&target, Template::Minimal, None, None), INVALID);
        assert!(fs::remove_file(target.join("project.zeno")).is_ok());
        assert!(fs::remove_file(target.join("README.md")).is_ok());
        assert!(fs::remove_dir(target).is_ok());
    }

    #[test]
    fn exit_classes_are_stable() {
        assert_eq!([OK, INVALID, BLOCKED, FAILURE, USAGE], [0, 1, 2, 3, 64]);
        assert_eq!(failure_exit(&ToolFailure::Timeout), FAILURE);
        assert_eq!(failure_exit(&ToolFailure::HashMismatch), BLOCKED);
        assert_eq!(
            failure_exit(&ToolFailure::ProcessContainmentFailed),
            FAILURE
        );
        assert_eq!(tool_run_exit(&ToolRunStatus::ProposedUnsat), BLOCKED);
        assert_eq!(tool_run_exit(&ToolRunStatus::KernelChecked), OK);
        assert_eq!(tool_run_exit(&ToolRunStatus::Refuted), INVALID);
        let undefined = ToolRunStatus::Undefined(zeno_fcis_formal_tools::UndefinedReason::Overflow);
        assert_eq!(tool_run_exit(&undefined), INVALID);
    }

    #[test]
    fn help_and_version_succeed_while_invalid_usage_is_64() {
        for arguments in [["zeno-fcis", "--help"], ["zeno-fcis", "--version"]] {
            let Err(error) = Cli::try_parse_from(arguments) else {
                panic!("display request unexpectedly parsed as a command");
            };
            assert_eq!(clap_error_exit(&error), OK);
        }

        let Err(error) = Cli::try_parse_from(["zeno-fcis", "unknown-command"]) else {
            panic!("invalid command unexpectedly parsed");
        };
        assert_eq!(clap_error_exit(&error), USAGE);
    }

    #[test]
    fn hostile_source_is_inert() {
        let source = "zeno 1; project 1 inert; claim 2 x cvc5 relational = $(touch pwned) == 1;";
        assert!(parse_project(source, SourceLimits::default()).is_err());
    }
}
