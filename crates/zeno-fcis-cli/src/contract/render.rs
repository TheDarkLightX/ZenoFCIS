//! The contract as Rust source: `src/v2_contract.rs`, formatted as rustfmt
//! formats it.

use std::fmt::Write as _;

use super::ContractError;
use super::declarations::{Form, Leaf, PayloadValue, Source};
use super::expr::Rounding;
use super::graph::{Atom, LawOp, Observation, ScalarOp};
use super::layout::{Syntax, assignment, statement};
use super::model::{
    Assignment, Branch, ChannelSchema, CompiledClaim, Contract, Domain, Expr, InputLeaf, Law, Plan,
    RootSchema, ScalarDomain,
};

const HEADER: &str = "\
// Generated declarative data. Review v2/policy.json and project.zeno.
// Regenerate or check with `zeno-fcis generate contract`; no runtime mapper.
extern crate alloc;
use alloc::{vec, vec::Vec};
use zeno_fcis_synthesis::finite::{Domain as ScalarDomain, Op, V2ScalarProgram};
";

const NUMERIC_HEADER: &str = "\
// Generated declarative data. Review v2/policy.json and project.zeno.
// Regenerate or check with `zeno-fcis generate contract`; no runtime mapper.
extern crate alloc;
use alloc::{vec, vec::Vec};
use zeno_fcis_synthesis::finite::{
    V2InputField as InputField, V2NumericDomain, V2Resource as Resource, canonical_v2::schema as s,
    v2_authority as authority, v2_catalog as catalog, v2_composition as c, v2_laws as l,
    v2_zero_limits,
};
use zeno_fcis_synthesis::finite::{
    V2IntegerWidth as Width, V2NumericDomain as ScalarDomain, V2NumericOp as Op,
    V2NumericProgram as V2ScalarProgram,
};
";

const IMPORTS_WITH_VARIANTS: &str = "\
use zeno_fcis_synthesis::finite::{
    V2InputField as InputField, V2InputLeaf as InputLeaf, V2InputVariant as InputVariant,
    V2Resource as Resource, canonical_v2::schema as s, v2_authority as authority,
    v2_catalog as catalog, v2_composition as c, v2_laws as l, v2_zero_limits,
};
";

const IMPORTS: &str = "\
use zeno_fcis_synthesis::finite::{
    V2InputField as InputField, V2InputLeaf as InputLeaf, V2Resource as Resource,
    canonical_v2::schema as s, v2_authority as authority, v2_catalog as catalog,
    v2_composition as c, v2_laws as l, v2_zero_limits,
};
";

/// `{schema}` and `{policy}` are the schema and policy files the version
/// includes.
const ORIGINALS: &str = "\
/// Exact actual original schema bytes.
pub const ORIGINAL_SCHEMA: &[u8] = include_bytes!(\"{schema}\");
/// Complete reviewed library-encoded policy.
pub const ORIGINAL_POLICY: &[u8] = include_bytes!(\"{policy}\");
";

const LINEAGE_DOC: &str = "\
/// Every contract version's checked catalog, oldest first and this one last,
/// for a store upgrade or a lineage open. Each binding checks that version's
/// complete retained schema and policy bytes.
pub fn with_lineage<R>(
    f: impl FnOnce(&[&catalog::BoundCatalog<'_>]) -> R,
) -> Result<R, catalog::Failure> {
";

/// A contract with adoptions also passes their receipt digests.
const ADOPTED_LINEAGE_DOC: &str = "\
/// Every contract version's checked catalog, oldest first and this one last,
/// and `ADOPTION_RECEIPTS`, for a store upgrade or a lineage open. Each
/// binding checks that version's complete retained schema and policy bytes.
pub fn with_lineage<R>(
    f: impl FnOnce((&[&catalog::BoundCatalog<'_>], &[&str])) -> R,
) -> Result<R, catalog::Failure> {
";

const RECEIPTS_DOC: &str = "\
/// The SHA-256 of each adoption's `transform` receipt, oldest first: adoption
/// `k`'s receipt compares version `k`'s decision program with version
/// `k + 1`'s. `zeno-fcis generate contract` replayed every one before writing
/// this list, and a program-successor store upgrade binds the ones it spans.
";

/// A contract whose lineage has evolutions passes the behaviour changes too.
const EVOLVED_LINEAGE_DOC: &str = "\
/// Every contract version's checked catalog, oldest first and this one last,
/// with `ADOPTION_RECEIPTS` and `EVOLUTIONS`, for a store upgrade or a
/// lineage open. Each binding checks that version's complete retained schema
/// and policy bytes.
pub fn with_lineage<R>(
    f: impl FnOnce(
        (
            &[&catalog::BoundCatalog<'_>],
            &[&str],
            &[(u32, &str, &[(u32, &[l::Op<'static>], usize)])],
        ),
    ) -> R,
) -> Result<R, catalog::Failure> {
";

const EVOLVED_RECEIPTS_DOC: &str = "\
/// The SHA-256 of each adoption's `transform` receipt in this lineage, oldest
/// first, whichever contract adopted it: each compares a version's decision
/// program with the next version's. `zeno-fcis generate contract` replayed
/// every one before writing this list, and a program-successor store upgrade
/// binds the ones it spans.
";

const EVOLUTIONS_DOC: &str = "\
/// Each behaviour change or migration, oldest first: the version it
/// follows, the owner's review of it (the plain-language diff that
/// `zeno-fcis contract evolve` recorded), and the inductive claims of the
/// contract it leads to, each an ID, a law program over the state and its
/// root. A store upgrade requires these claims and the target state laws
/// on the current state, mapped first for a migration. Behaviour changes
/// bind the review; migrations with claims bind it and their evaluated programs.
";

/// A contract whose lineage has a migration or rename passes those too.
const STATE_STEPS_LINEAGE_DOC: &str = "\
/// Every contract version's checked catalog, oldest first and this one last,
/// with `ADOPTION_RECEIPTS`, `EVOLUTIONS` and `STATE_STEPS`, for a store
/// upgrade or a lineage open. Each binding checks that version's complete
/// retained schema and policy bytes.
pub fn with_lineage<R>(
    f: impl FnOnce(
        (
            &[&catalog::BoundCatalog<'_>],
            &[&str],
            &[(u32, &str, &[(u32, &[l::Op<'static>], usize)])],
            &[(u32, Option<&[(u16, u8, i128, &[(i128, i128)])]>)],
        ),
    ) -> R,
) -> Result<R, catalog::Failure> {
";

const STATE_STEPS_DOC: &str = "\
/// Each step of this lineage that moves the state to another schema, oldest
/// first: the version it follows, and the data migration that
/// `zeno-fcis contract evolve --migration` recorded, or `None` for a rename.
/// A migration lists every field of the new state record: its ID, where its
/// value comes from (0 an old field, 1 a value, 2 a table over an old
/// field's values), the old field or the value, and the table's
/// (old value, new value) pairs. Values are 0 or 1 for a Boolean, the
/// integer, or a variant's ID. A store upgrade admits a migration only by
/// forward simulation over the old version's whole input domain and by
/// checking its target claims on the mapped current state; a rename requires
/// that nothing but names differ.
";

const RECORD_STEPS_TYPES: &str = "\
/// Closed library program: source fields, input/output domains, nodes and root.
pub type MigrationProgram<'a> = (&'a [u16], &'a [ScalarDomain], ScalarDomain, &'a [Op], u16);
/// Complete field source; tag 3 supplies a closed library program.
pub type MigrationField<'a> = (u16, u8, i128, &'a [(i128, i128)], Option<MigrationProgram<'a>>);
/// Version-2 state sources and explicit per-channel payload sources.
pub type RecordStep<'a> = (u32, &'a [MigrationField<'a>], &'a [(u32, &'a [MigrationField<'a>])]);
";

const RECORD_STEPS_LINEAGE_DOC: &str = "\
/// Every checked contract version and its exact adoption/evolution/mapping data.
/// Version-2 payload maps are rechecked by the genuine SQLite lineage.
pub fn with_lineage<R>(
    f: impl FnOnce(
        (
            &[&catalog::BoundCatalog<'_>],
            &[&str],
            &[(u32, &str, &[(u32, &[l::Op<'static>], usize)])],
            &[(u32, Option<&[(u16, u8, i128, &[(i128, i128)])]>)],
            &[RecordStep<'_>],
        ),
    ) -> R,
) -> Result<R, catalog::Failure> {
";

/// One evolution, as the current version's lineage declares it.
#[derive(Clone, Debug)]
pub(super) struct RenderedEvolution {
    /// Its position among the evolutions, from 1: `v2/evolutions/{ordinal}`.
    pub(super) ordinal: usize,
    /// The version it follows, from 1.
    pub(super) version: u32,
    /// How a store follows it.
    pub(super) step: RenderedStep,
}

/// How a store follows one evolution.
#[derive(Clone, Debug)]
pub(super) enum RenderedStep {
    /// A behaviour change, with the inductive claims of the contract it
    /// leads to.
    BehaviourChange(Vec<CompiledClaim>),
    /// A rename.
    Rename,
    /// A data migration.
    Migration {
        migration: super::migration::Compiled,
        claims: Vec<CompiledClaim>,
    },
}

/// Which version of a contract to render and where it sits in the lineage.
#[derive(Clone, Copy, Debug)]
pub(super) struct Options<'a> {
    /// The schema file relative to `src/`: `../v2/schema.zcve`, or
    /// `../v2/schema_v{k}.zcve` for a superseded version `k` whose schema a
    /// migration or rename later changed.
    pub(super) schema: &'a str,
    /// The policy file relative to `src/`: `../v2/policy.zcve` for the
    /// current version, `../v2/policy_v{k}.zcve` for superseded version `k`.
    pub(super) policy: &'a str,
    /// Position in the lineage, from 1.
    pub(super) version: u32,
    /// The current version's adoption receipt digests in hexadecimal, one per
    /// superseded version, which the file declares as modules `v1`..; none
    /// for a superseded version, which is a leaf.
    pub(super) receipts: &'a [String],
    /// The behaviour changes of the current version's lineage; empty for a
    /// superseded version and for a lineage that never evolved, whose source
    /// is then exactly as before evolutions existed. With evolutions, the
    /// file declares modules `v1` to `v{version - 1}`, and `receipts` lists
    /// only the adoptions.
    pub(super) evolutions: &'a [RenderedEvolution],
}

const BINDING: &str = "\
/// Ordered refusal at checked catalog or private Authority construction.
#[derive(Debug)]
#[non_exhaustive]
pub enum BindFailure {
    /// Complete original schema/policy correspondence refused.
    Catalog(catalog::Failure),
    /// Private library source binding refused.
    Authority(authority::Refusal),
}
/// Sole supplied production constructor; identity comes from the checked library.
pub fn checked_authority<'a>(
    descriptor: &'a c::Descriptor<'a>,
) -> Result<authority::Authority<'a>, BindFailure> {
    let catalog = checked_catalog(descriptor).map_err(BindFailure::Catalog)?;
    authority::bind(&catalog).map_err(BindFailure::Authority)
}
";

/// The second declaration block uses only the frozen released data types.
/// It exposes a checked replay context, never a released publication constructor.
pub(super) fn attach_released_24(text: &mut String) {
    let metadata = text
        .replace(
            "zeno_fcis_synthesis::finite::",
            "zeno_fcis_synthesis::finite::historical_i64::",
        )
        .replace("v2_authority as authority,", "")
        .replace(BINDING, "");
    text.push_str("\n/// Released declaration data for exact retained-evidence verification.\npub mod released_24_data {\n");
    text.push_str(&metadata);
    text.push_str("\n}\n\
/// Bind the closed released context through its complete original catalog.\n\
pub fn with_released_24<R>(f: impl FnOnce(&zeno_fcis_synthesis::finite::historical::HistoricalContext<'_>) -> R) -> Result<R, catalog::Failure> {\n\
    let contract = released_24_data::Contract::new();\n\
    let descriptor = contract.descriptor();\n\
    let catalog = released_24_data::checked_catalog(&descriptor).map_err(|_| catalog::Failure::Policy)?;\n\
    let context = zeno_fcis_synthesis::finite::historical::bind_released_24(&catalog).map_err(|_| catalog::Failure::Policy)?;\n\
    Ok(f(&context))\n}\n");
}

pub(super) fn released_24_lineage(text: &mut String, versions: &[u32], current: u32) {
    let members = (1..=current)
        .map(|version| {
            if versions.contains(&version) {
                format!("Some(h{version})")
            } else {
                "None".to_owned()
            }
        })
        .collect::<Vec<_>>()
        .join(", ");
    let mut expression = format!("Ok(f(&[{members}]))");
    for version in versions.iter().rev() {
        expression = format!("v{version}::with_released_24(|h{version}| {expression})?");
    }
    let _ = writeln!(
        text,
        "\n/// Checked released predecessor contexts, in lineage order.\n\
pub fn with_released_24_lineage<R>(f: impl FnOnce(&[Option<&zeno_fcis_synthesis::finite::historical::HistoricalContext<'_>>]) -> R) -> Result<R, catalog::Failure> {{\n    {expression}\n}}"
    );
}

pub(super) fn source(
    contract: &Contract<'_>,
    options: Options<'_>,
) -> Result<String, ContractError> {
    let declarations = contract.declarations;
    let unsigned = contract.unsigned;
    let numeric_nodes = if unsigned {
        Some(
            contract
                .nodes
                .iter()
                .map(|op| super::policy::numeric_op(op).and_then(|op| numeric_op(&op)))
                .collect::<Result<Vec<_>, _>>()?,
        )
    } else {
        None
    };
    let mut text = String::from(if unsigned { NUMERIC_HEADER } else { HEADER });
    let any_variants = declarations
        .types
        .values()
        .any(|declared| matches!(declared.form, Form::Sum(_)));
    if !unsigned {
        text.push_str(if any_variants {
            IMPORTS_WITH_VARIANTS
        } else {
            IMPORTS
        });
    }
    text.push_str(
        &ORIGINALS
            .replace("{schema}", options.schema)
            .replace("{policy}", options.policy),
    );
    let payloads: Vec<_> = declarations
        .types
        .iter()
        .flat_map(|(owner, declared)| {
            let variants = match &declared.form {
                Form::Sum(v) => v.as_slice(),
                _ => &[],
            };
            variants.iter().filter_map(move |variant| {
                variant.singleton_payload.and_then(|(payload, value)| {
                    let PayloadValue::Signed(value) = value else {
                        return None;
                    };
                    Some(Syntax::tuple(vec![
                        Syntax::literal(owner),
                        Syntax::literal(variant.id),
                        Syntax::literal(payload),
                        Syntax::literal(value),
                    ]))
                })
            })
        })
        .collect();
    if !payloads.is_empty() {
        item(
            &mut text,
            Some(
                "Checked singleton-payload inverse: owner, variant, payload type, unique signed value. The schema name commits to this mapping.",
            ),
            "pub const SINGLETON_PAYLOADS: &[(u32, u16, u32, i128)] =",
            &Syntax::slice(payloads),
        )?;
    }
    let unsigned_payloads: Vec<_> = declarations
        .types
        .iter()
        .flat_map(|(owner, declared)| {
            let variants = match &declared.form {
                Form::Sum(variants) => variants.as_slice(),
                _ => &[],
            };
            variants.iter().filter_map(move |variant| {
                let (payload, PayloadValue::Unsigned(value)) = variant.singleton_payload? else {
                    return None;
                };
                Some(Syntax::tuple(vec![
                    Syntax::literal(owner),
                    Syntax::literal(variant.id),
                    Syntax::literal(payload),
                    Syntax::literal(value),
                ]))
            })
        })
        .collect();
    if !unsigned_payloads.is_empty() {
        item(
            &mut text,
            Some(
                "Checked singleton-payload inverse: owner, variant, payload type, unique unsigned value. The schema name commits to this mapping.",
            ),
            "pub const SINGLETON_UNSIGNED_PAYLOADS: &[(u32, u16, u32, u128)] =",
            &Syntax::slice(unsigned_payloads),
        )?;
    }
    item(
        &mut text,
        Some("Complete original named schema description."),
        "pub const DESCRIPTION: s::Description<'static> =",
        &description(contract),
    )?;
    item(
        &mut text,
        Some("Original root and schema commitments and complete wire-size limits."),
        "pub const FRAMING: c::Framing =",
        &framing(contract),
    )?;
    item(
        &mut text,
        Some("Exact channel to original destination and payload type links."),
        "pub const CHANNEL_ROOTS: &[(u32, u32, u32)] =",
        &Syntax::slice(
            contract
                .channels
                .iter()
                .map(|channel| {
                    Syntax::tuple(vec![
                        Syntax::literal(channel.id),
                        Syntax::literal(channel.destination_type),
                        Syntax::literal(channel.payload_type),
                    ])
                })
                .collect(),
        ),
    )?;
    item(
        &mut text,
        Some("The genesis state law 990 requires, field by field."),
        "pub const GENESIS: &[c::Field<'static>] =",
        &Syntax::slice(
            contract
                .genesis
                .iter()
                .map(|(field, value)| {
                    record(
                        "c::Field",
                        vec![("id", Syntax::literal(field)), ("value", atom("c", value))],
                    )
                })
                .collect(),
        ),
    )?;
    item(
        &mut text,
        Some("Complete ordered decisions selected only by actual graph output."),
        "pub const BRANCHES: &[c::Branch<'static>] =",
        &Syntax::slice(contract.branches.iter().enumerate().map(branch).collect()),
    )?;
    for law in &contract.laws {
        item(
            &mut text,
            None,
            &format!("const LAW_{}: &[l::Op<'static>] =", law.id),
            &Syntax::slice(law.nodes.iter().map(law_op).collect()),
        )?;
    }
    item(
        &mut text,
        Some("Original scoped laws plus independent structural requirements."),
        "pub const LAWS: &[l::Law<'static>] =",
        &Syntax::slice(contract.laws.iter().map(law).collect()),
    )?;
    item(
        &mut text,
        Some("No declared law is optional at descriptor admission."),
        "pub const REQUIRED: &[u32] =",
        &Syntax::slice(
            contract
                .laws
                .iter()
                .map(|law| Syntax::literal(law.id))
                .collect(),
        ),
    )?;
    let members = ["state", "command", "context"]
        .iter()
        .zip(&contract.roots)
        .map(|(name, root)| match root {
            RootSchema::Record(_) => format!("    {name}: Vec<InputField>,\n"),
            RootSchema::Leaf(_) => format!("    {name}: InputLeaf,\n"),
        })
        .collect::<String>();
    let _ = write!(
        text,
        "/// Owns declarative input/output type tables; evaluation stays in the library.\n\
         pub struct Contract {{\n{members}    output_types: Vec<InputLeaf>,\n}}\n\
         impl Default for Contract {{\n    fn default() -> Self {{\n        Self::new()\n    }}\n}}\n\
         impl Contract {{\n    /// Allocate only fixed declarative type tables.\n    #[must_use]\n    \
         pub fn new() -> Self {{\n        {}\n    }}\n    \
         /// Borrow the full raw-input, complete-decision and law contract.\n    #[must_use]\n    \
         pub fn descriptor(&self) -> c::Descriptor<'_> {{\n        {}\n    }}\n}}\n",
        body(&new(contract))?,
        body(&descriptor(contract, numeric_nodes))?,
    );
    let (types, fields, variants) = contract.schema_counts();
    let _ = write!(
        text,
        "/// Exact complete schema/policy correspondence precedes Authority construction.\n\
         pub fn checked_catalog<'a>(\n    descriptor: &'a c::Descriptor<'a>,\n\
         ) -> Result<catalog::BoundCatalog<'a>, catalog::Failure> {{\n    \
         catalog::bind_original(\n        ORIGINAL_SCHEMA,\n        &DESCRIPTION,\n        \
         catalog::Limits {{\n            schema: s::Limits {{\n                \
         bytes: ORIGINAL_SCHEMA.len() as u64,\n                types: {types},\n                \
         fields: {fields},\n                variants: {variants},\n            }},\n            \
         contract_bytes: ORIGINAL_POLICY.len() as u64,\n        }},\n        ORIGINAL_POLICY,\n        \
         descriptor,\n        &FRAMING,\n        CHANNEL_ROOTS,\n    )\n}}\n"
    );
    text.push_str(BINDING);
    lineage(&mut text, options)?;
    if unsigned {
        if !options.receipts.is_empty() || !options.evolutions.is_empty() {
            return Err(ContractError::new(
                "unsigned lineage",
                "U128SubjectUnsupported",
            ));
        }
        text=text            .replace("Vec<InputField>","Vec<InputField<InputLeaf>>")
            .replace("c::Descriptor", "c::NumericDescriptor")
            .replace("catalog::BoundCatalog<'a>","NumericCatalog<'a>")
            .replace("catalog::BoundCatalog<'_>","NumericCatalog<'_>")
            .replace("authority::Authority<'a>","NumericAuthority<'a>")
            .replace("pub fn with_lineage<R>(\n    f: impl FnOnce(&[&NumericCatalog<'_>]) -> R,\n) -> Result<R, catalog::Failure> {", "pub fn with_lineage<R>(f: impl FnOnce(&[&NumericCatalog<'_>]) -> R) -> Result<R, catalog::Failure> {");
        text.push_str("\ntype InputLeaf = V2NumericDomain<'static>;\ntype NumericCatalog<'a> = catalog::BoundCatalog<'a, c::NumericDescriptor<'a>>;\ntype NumericAuthority<'a> = authority::Authority<'a, c::NumericDescriptor<'a>>;\n");
    }
    Ok(text)
}

/// The version number, the superseded versions as modules, the adoption
/// receipts and `with_lineage`.
fn lineage(text: &mut String, options: Options<'_>) -> Result<(), ContractError> {
    text.push_str(
        "/// Original schema labels for a lineage version, for historical reports.\n\
        pub fn schema_description(version: usize) -> Option<&'static s::Description<'static>> {\n    match version {\n",
    );
    let previous = if options.evolutions.is_empty() {
        options.receipts.len()
    } else {
        usize::try_from(options.version.saturating_sub(1)).map_err(|_| {
            ContractError::new("contract lineage", "version does not fit this target")
        })?
    };
    for version in 1..=previous {
        let _ = writeln!(text, "        {version} => Some(&v{version}::DESCRIPTION),");
    }
    let _ = writeln!(
        text,
        "        {} => Some(&DESCRIPTION),\n        _ => None,\n    }}\n}}",
        options.version
    );
    if !options.evolutions.is_empty() {
        return evolved_lineage(text, options);
    }
    let _ = write!(
        text,
        "/// Position in this application's contract lineage: 1 before any adoption.\n\
         pub const VERSION: u32 = {};\n",
        options.version
    );
    let previous = options.receipts.len();
    for version in 1..=previous {
        let _ = write!(
            text,
            "/// Contract version {version}, superseded by adoption {version} in v2/policy.json.\n\
             #[path = \"v2_contract_v{version}.rs\"]\n\
             pub mod v{version};\n"
        );
    }
    if previous == 0 {
        text.push_str(LINEAGE_DOC);
    } else {
        text.push_str(RECEIPTS_DOC);
        item(
            text,
            None,
            "pub const ADOPTION_RECEIPTS: &[&str] =",
            &Syntax::slice(
                options
                    .receipts
                    .iter()
                    .map(|receipt| Syntax::literal(format!("{receipt:?}")))
                    .collect(),
            ),
        )?;
        text.push_str(ADOPTED_LINEAGE_DOC);
    }
    let mut catalogs = Vec::new();
    for version in 1..=previous {
        let _ = write!(
            text,
            "    let contract_{version} = v{version}::Contract::new();\n    \
             let descriptor_{version} = contract_{version}.descriptor();\n    \
             let catalog_{version} = v{version}::checked_catalog(&descriptor_{version})?;\n"
        );
        catalogs.push(Syntax::reference(Syntax::path(format!(
            "catalog_{version}"
        ))));
    }
    text.push_str(
        "    let contract = Contract::new();\n    \
         let descriptor = contract.descriptor();\n    \
         let catalog = checked_catalog(&descriptor)?;\n",
    );
    catalogs.push(Syntax::reference(Syntax::path("catalog")));
    let lineage = if previous == 0 {
        Syntax::slice(catalogs)
    } else {
        Syntax::tuple(vec![
            Syntax::slice(catalogs),
            Syntax::path("ADOPTION_RECEIPTS"),
        ])
    };
    let result = Syntax::call("Ok", vec![Syntax::call("f", vec![lineage])]);
    let tail = statement(4, &result).ok_or_else(|| unrenderable("with_lineage"))?;
    let _ = writeln!(text, "    {tail}\n}}");
    Ok(())
}

/// The lineage of a version whose lineage has behaviour changes: modules
/// `v1` to `v{version - 1}`, `ADOPTION_RECEIPTS`, `EVOLUTIONS` with each
/// change's claims, and `with_lineage` passing all three.
fn evolved_lineage(text: &mut String, options: Options<'_>) -> Result<(), ContractError> {
    let _ = write!(
        text,
        "/// Position in this application's contract lineage, counting every adoption and\n\
         /// behaviour change.\n\
         pub const VERSION: u32 = {};\n",
        options.version
    );
    let previous = options.version.saturating_sub(1);
    for version in 1..=previous {
        let _ = write!(
            text,
            "/// Contract version {version}, superseded by version {}.\n\
             #[path = \"v2_contract_v{version}.rs\"]\n\
             pub mod v{version};\n",
            version + 1
        );
    }
    text.push_str(EVOLVED_RECEIPTS_DOC);
    item(
        text,
        None,
        "pub const ADOPTION_RECEIPTS: &[&str] =",
        &Syntax::slice(
            options
                .receipts
                .iter()
                .map(|receipt| Syntax::literal(format!("{receipt:?}")))
                .collect(),
        ),
    )?;
    let checked_changes: Vec<(&RenderedEvolution, &[CompiledClaim])> = options
        .evolutions
        .iter()
        .filter_map(|evolution| match &evolution.step {
            RenderedStep::BehaviourChange(claims) | RenderedStep::Migration { claims, .. } => {
                Some((evolution, claims.as_slice()))
            }
            RenderedStep::Rename => None,
        })
        .collect();
    let moves_state = options
        .evolutions
        .iter()
        .any(|evolution| !matches!(evolution.step, RenderedStep::BehaviourChange(_)));
    let extended = options.evolutions.iter().any(|evolution|
        matches!(&evolution.step, RenderedStep::Migration { migration, .. } if migration.extended()));
    for (evolution, claims) in &checked_changes {
        for claim in *claims {
            item(
                text,
                None,
                &format!(
                    "const CLAIM_{}_{}: &[l::Op<'static>] =",
                    evolution.ordinal, claim.id
                ),
                &Syntax::slice(claim.nodes.iter().map(law_op).collect()),
            )?;
        }
    }
    text.push_str(EVOLUTIONS_DOC);
    item(
        text,
        None,
        "pub const EVOLUTIONS: &[(u32, &str, &[(u32, &[l::Op<'static>], usize)])] =",
        &Syntax::slice(
            checked_changes
                .iter()
                .map(|(evolution, claims)| {
                    Syntax::tuple(vec![
                        Syntax::literal(evolution.version),
                        Syntax::call(
                            "include_str!",
                            vec![Syntax::literal(format!(
                                "\"../v2/evolutions/{}/review.txt\"",
                                evolution.ordinal
                            ))],
                        ),
                        Syntax::slice(
                            claims
                                .iter()
                                .map(|claim| {
                                    Syntax::tuple(vec![
                                        Syntax::literal(claim.id),
                                        Syntax::path(format!(
                                            "CLAIM_{}_{}",
                                            evolution.ordinal, claim.id
                                        )),
                                        Syntax::literal(claim.root),
                                    ])
                                })
                                .collect(),
                        ),
                    ])
                })
                .collect(),
        ),
    )?;
    if moves_state {
        text.push_str(STATE_STEPS_DOC);
        item(
            text,
            None,
            "pub const STATE_STEPS: &[(u32, Option<&[(u16, u8, i128, &[(i128, i128)])]>)] =",
            &Syntax::slice(
                options
                    .evolutions
                    .iter()
                    .filter_map(|evolution| {
                        let migration = match &evolution.step {
                            RenderedStep::BehaviourChange(_) => return None,
                            RenderedStep::Rename => Syntax::path("None"),
                            RenderedStep::Migration { migration, .. } => {
                                if migration.extended() {
                                    return None;
                                }
                                Syntax::call("Some", vec![migration.syntax()])
                            }
                        };
                        Some(Syntax::tuple(vec![
                            Syntax::literal(evolution.version),
                            migration,
                        ]))
                    })
                    .collect(),
            ),
        )?;
        if extended {
            text.push_str(RECORD_STEPS_TYPES);
            item(
                text,
                Some("Explicit format-2 mappings; historical delivery bytes are unchanged."),
                "pub const RECORD_STEPS: &[RecordStep<'static>] =",
                &Syntax::slice(
                    options
                        .evolutions
                        .iter()
                        .filter_map(|evolution| match &evolution.step {
                            RenderedStep::Migration { migration, .. } if migration.extended() => {
                                Some(migration.record_syntax(evolution.version))
                            }
                            _ => None,
                        })
                        .collect(),
                ),
            )?;
            text.push_str(RECORD_STEPS_LINEAGE_DOC);
        } else {
            text.push_str(STATE_STEPS_LINEAGE_DOC);
        }
    } else {
        text.push_str(EVOLVED_LINEAGE_DOC);
    }
    let mut catalogs = Vec::new();
    for version in 1..=previous {
        let _ = write!(
            text,
            "    let contract_{version} = v{version}::Contract::new();\n    \
             let descriptor_{version} = contract_{version}.descriptor();\n    \
             let catalog_{version} = v{version}::checked_catalog(&descriptor_{version})?;\n"
        );
        catalogs.push(Syntax::reference(Syntax::path(format!(
            "catalog_{version}"
        ))));
    }
    text.push_str(
        "    let contract = Contract::new();\n    \
         let descriptor = contract.descriptor();\n    \
         let catalog = checked_catalog(&descriptor)?;\n",
    );
    catalogs.push(Syntax::reference(Syntax::path("catalog")));
    let mut parts = vec![
        Syntax::slice(catalogs),
        Syntax::path("ADOPTION_RECEIPTS"),
        Syntax::path("EVOLUTIONS"),
    ];
    if moves_state {
        parts.push(Syntax::path("STATE_STEPS"));
    }
    if extended {
        parts.push(Syntax::path("RECORD_STEPS"));
    }
    let lineage = Syntax::tuple(parts);
    let result = Syntax::call("Ok", vec![Syntax::call("f", vec![lineage])]);
    let tail = statement(4, &result).ok_or_else(|| unrenderable("with_lineage"))?;
    let _ = writeln!(text, "    {tail}\n}}");
    Ok(())
}

fn item(
    text: &mut String,
    doc: Option<&str>,
    lhs: &str,
    rhs: &Syntax,
) -> Result<(), ContractError> {
    if let Some(doc) = doc {
        let _ = writeln!(text, "/// {doc}");
    }
    let rendered = assignment(lhs, rhs).ok_or_else(|| unrenderable(lhs))?;
    text.push_str(&rendered);
    text.push('\n');
    Ok(())
}

/// A function body's tail expression, re-indented after its first line.
fn body(expression: &Syntax) -> Result<String, ContractError> {
    statement(8, expression).ok_or_else(|| unrenderable("function body"))
}

fn unrenderable(what: &str) -> ContractError {
    ContractError::new(
        "src/v2_contract.rs",
        format!("`{what}` does not fit the 100-column layout"),
    )
}

fn record(path: &str, fields: Vec<(&'static str, Syntax)>) -> Syntax {
    Syntax::record(path, fields)
}

fn description(contract: &Contract<'_>) -> Syntax {
    let declarations = contract.declarations;
    let definitions = declarations
        .types
        .iter()
        .map(|(id, declared)| {
            let kind = match &declared.form {
                Form::Record(fields) => Syntax::call(
                    "s::Kind::Record",
                    vec![Syntax::slice(
                        fields
                            .iter()
                            .map(|field| {
                                record(
                                    "s::Field",
                                    vec![
                                        ("id", Syntax::literal(field.id)),
                                        ("name", Syntax::bytes(field.name.as_bytes())),
                                        ("type_id", Syntax::literal(field.type_id)),
                                    ],
                                )
                            })
                            .collect(),
                    )],
                ),
                Form::Sum(variants) => Syntax::call(
                    "s::Kind::Sum",
                    vec![Syntax::slice(
                        variants
                            .iter()
                            .map(|variant| {
                                record(
                                    "s::Variant",
                                    vec![
                                        ("id", Syntax::literal(variant.id)),
                                        ("name", Syntax::bytes(variant.name.as_bytes())),
                                    ],
                                )
                            })
                            .collect(),
                    )],
                ),
                Form::Leaf(Leaf::Bool) => Syntax::path("s::Kind::Bool"),
                Form::Leaf(Leaf::U128 { min, max }) => bounds("s::Kind::U128", min, max),
                Form::Leaf(Leaf::I128 { min, max }) => bounds("s::Kind::I128", min, max),
                Form::Leaf(Leaf::Text { min, max }) => bounds("s::Kind::Text", min, max),
            };
            record(
                "s::Definition",
                vec![
                    ("id", Syntax::literal(id)),
                    ("name", Syntax::bytes(declared.name.as_bytes())),
                    ("kind", kind),
                ],
            )
        })
        .collect();
    record(
        "s::Description",
        vec![
            ("profile", Syntax::bytes(declarations.profile.as_bytes())),
            ("version", Syntax::literal(1)),
            ("root", Syntax::literal(100)),
            ("definitions", Syntax::slice(definitions)),
        ],
    )
}

fn bounds(path: &str, min: impl ToString, max: impl ToString) -> Syntax {
    record(
        path,
        vec![
            ("min", Syntax::literal(min.to_string())),
            ("max", Syntax::literal(max.to_string())),
        ],
    )
}

fn framing(contract: &Contract<'_>) -> Syntax {
    let frame = |index: usize| {
        record(
            "c::FrameBinding",
            vec![
                ("root", Syntax::literal(super::declarations::ROOTS[index].1)),
                (
                    "schema",
                    Syntax::array(contract.commitment.iter().map(Syntax::literal).collect()),
                ),
                ("max_bytes", Syntax::literal(contract.frame_bytes[index])),
            ],
        )
    };
    record(
        "c::Framing",
        vec![
            ("state", frame(0)),
            ("command", frame(1)),
            ("context", frame(2)),
        ],
    )
}

fn branch((code, branch): (usize, &Branch)) -> Syntax {
    record(
        "c::Branch",
        vec![
            ("code", Syntax::literal(code)),
            (
                "class",
                Syntax::path(format!("c::Class::{}", branch.class.name())),
            ),
            (
                "reason",
                match branch.reason {
                    Some(reason) => Syntax::call("Some", vec![Syntax::literal(reason)]),
                    None => Syntax::path("None"),
                },
            ),
            (
                "assignments",
                Syntax::slice(branch.assignments.iter().map(assignment_plan).collect()),
            ),
            ("effects", Syntax::slice(Vec::new())),
            (
                "outbox",
                Syntax::slice(branch.outbox.iter().map(delivery).collect()),
            ),
        ],
    )
}

fn assignment_plan(assignment: &Assignment) -> Syntax {
    record(
        "c::Assignment",
        vec![
            ("field", Syntax::literal(assignment.field)),
            ("value", expr(&assignment.value)),
            ("domain", domain(&assignment.domain)),
        ],
    )
}

fn delivery(plan: &Plan) -> Syntax {
    let constant = |atom: &Atom| Syntax::call("c::Expr::Constant", vec![self::atom("c", atom)]);
    record(
        "c::DeliveryPlan",
        vec![
            ("ordinal", Syntax::literal(plan.ordinal)),
            ("channel", Syntax::literal(plan.channel)),
            ("when", constant(&Atom::Bool(true))),
            ("destination", constant(&plan.destination)),
            (
                "payload",
                Syntax::slice(
                    plan.payload
                        .iter()
                        .map(|(field, value)| {
                            record(
                                "c::PayloadField",
                                vec![("field", Syntax::literal(field)), ("value", expr(value))],
                            )
                        })
                        .collect(),
                ),
            ),
            ("idempotency", constant(&Atom::U128(plan.idempotency))),
        ],
    )
}

fn source_path(source: Source) -> Syntax {
    Syntax::path(match source {
        Source::State => "c::Source::State",
        Source::Command => "c::Source::Command",
        Source::Context => "c::Source::Context",
    })
}

fn expr(value: &Expr) -> Syntax {
    match value {
        Expr::Constant(value) => Syntax::call("c::Expr::Constant", vec![atom("c", value)]),
        Expr::Root(source) => Syntax::call("c::Expr::Root", vec![source_path(*source)]),
        Expr::Input(source, field) => Syntax::call(
            "c::Expr::Input",
            vec![source_path(*source), Syntax::literal(field)],
        ),
        Expr::Output(index) => Syntax::call("c::Expr::Output", vec![Syntax::literal(index)]),
    }
}

/// An atom in the `c` (decision) or `l` (law) namespace.
fn atom(namespace: &str, value: &Atom) -> Syntax {
    let path = |name: &str| format!("{namespace}::Atom::{name}");
    match value {
        Atom::Bool(value) => Syntax::call(path("Bool"), vec![Syntax::literal(value)]),
        Atom::I128(value) => Syntax::call(path("I128"), vec![Syntax::literal(value)]),
        Atom::U128(value) => Syntax::call(path("U128"), vec![Syntax::literal(value)]),
        Atom::Sum { type_id, variant } => record(
            &path("Sum"),
            vec![
                ("type_id", Syntax::literal(type_id)),
                ("variant", Syntax::literal(variant)),
            ],
        ),
        Atom::Text(value) => Syntax::call(path("Text"), vec![Syntax::bytes(value)]),
    }
}

fn domain(value: &Domain) -> Syntax {
    match value {
        Domain::Bool => Syntax::path("c::Domain::Bool"),
        Domain::Text => Syntax::path("c::Domain::Text"),
        Domain::U128 { min, max } => bounds("c::Domain::U128", min, max),
        Domain::I128 { min, max } => bounds("c::Domain::I128", min, max),
        Domain::Sum { type_id, variants } => record(
            "c::Domain::Sum",
            vec![
                ("type_id", Syntax::literal(type_id)),
                (
                    "variants",
                    Syntax::slice(variants.iter().map(Syntax::literal).collect()),
                ),
            ],
        ),
    }
}

fn observation(value: Observation) -> Syntax {
    let name = match value {
        Observation::PreRoot => "PreRoot".to_owned(),
        Observation::CommandRoot => "CommandRoot".to_owned(),
        Observation::ContextRoot => "ContextRoot".to_owned(),
        Observation::PostRoot => "PostRoot".to_owned(),
        Observation::Pre(field) => format!("Pre({field})"),
        Observation::Command(field) => format!("Command({field})"),
        Observation::Context(field) => format!("Context({field})"),
        Observation::Post(field) => format!("Post({field})"),
        Observation::Initial(field) => format!("Initial({field})"),
        Observation::Class => "Class".to_owned(),
        Observation::HasReason => "HasReason".to_owned(),
        Observation::Reason => "Reason".to_owned(),
        Observation::PostLength => "PostLength".to_owned(),
        Observation::PatchLength => "PatchLength".to_owned(),
        Observation::EffectLength => "EffectLength".to_owned(),
        Observation::OutboxLength => "OutboxLength".to_owned(),
        Observation::OutboxOrdinal(index) => format!("OutboxOrdinal({index})"),
        Observation::OutboxChannel(index) => format!("OutboxChannel({index})"),
        Observation::OutboxDestination(index) => format!("OutboxDestination({index})"),
        Observation::OutboxPayload(index, field) => format!("OutboxPayload({index}, {field})"),
        Observation::OutboxIdempotency(index) => format!("OutboxIdempotency({index})"),
    };
    // Short observation calls never break, so one atom renders them.
    Syntax::path(format!("l::Observation::{name}"))
}

fn indexes(path: &str, values: &[usize]) -> Syntax {
    Syntax::call(path, values.iter().map(Syntax::literal).collect())
}

fn law_op(op: &LawOp) -> Syntax {
    match op {
        LawOp::Literal(value) => Syntax::call("l::Op::Literal", vec![atom("l", value)]),
        LawOp::Observe(value) => Syntax::call("l::Op::Observe", vec![observation(*value)]),
        LawOp::ObserveWhen(guard, value, default) => Syntax::call(
            "l::Op::ObserveWhen",
            vec![
                Syntax::literal(guard),
                observation(*value),
                atom("l", default),
            ],
        ),
        LawOp::Add(a, b) => indexes("l::Op::Add", &[*a, *b]),
        LawOp::Sub(a, b) => indexes("l::Op::Sub", &[*a, *b]),
        LawOp::Mul(a, b) => indexes("l::Op::Mul", &[*a, *b]),
        LawOp::Div(rounding, a, b) => Syntax::call(
            "l::Op::Div",
            vec![
                Syntax::path(match rounding {
                    Rounding::Floor => "l::Division::Floor",
                    Rounding::Ceil => "l::Division::Ceil",
                }),
                Syntax::literal(a),
                Syntax::literal(b),
            ],
        ),
        LawOp::ToI128(a) => indexes("l::Op::ToI128", &[*a]),
        LawOp::ToU128(a) => indexes("l::Op::ToU128", &[*a]),
        LawOp::SignedMulDivFloor(a, b, d) => indexes("l::Op::SignedMulDivFloor", &[*a, *b, *d]),
        LawOp::MulDiv(r, a, b, d) => indexes(
            match r {
                Rounding::Floor => "l::Op::MulDivFloor",
                Rounding::Ceil => "l::Op::MulDivCeil",
            },
            &[*a, *b, *d],
        ),
        LawOp::ProductsGe(a, b) => Syntax::call(
            "l::Op::ProductsGe",
            vec![
                Syntax::array(a.iter().map(Syntax::literal).collect()),
                Syntax::array(b.iter().map(Syntax::literal).collect()),
            ],
        ),
        LawOp::Eq(a, b) => indexes("l::Op::Eq", &[*a, *b]),
        LawOp::Lt(a, b) => indexes("l::Op::Lt", &[*a, *b]),
        LawOp::And(a, b) => indexes("l::Op::And", &[*a, *b]),
        LawOp::Not(a) => indexes("l::Op::Not", &[*a]),
        LawOp::Select(c, a, b) => indexes("l::Op::Select", &[*c, *a, *b]),
    }
}

fn law(law: &Law) -> Syntax {
    record(
        "l::Law",
        vec![
            ("id", Syntax::literal(law.id)),
            (
                "kind",
                Syntax::path(format!("l::Kind::{}", law.kind.name())),
            ),
            (
                "scope",
                Syntax::path(format!("l::Scope::{}", scope_name(law.scope))),
            ),
            ("genesis", Syntax::literal(law.genesis)),
            (
                "program",
                record(
                    "l::Program",
                    vec![
                        ("nodes", Syntax::path(format!("LAW_{}", law.id))),
                        ("root", Syntax::literal(law.root)),
                    ],
                ),
            ),
        ],
    )
}

pub(super) fn scope_name(scope: zeno_fcis_spec::LawScope) -> String {
    use zeno_fcis_spec::LawScope;
    match scope {
        LawScope::Always => "Always",
        LawScope::Accept => "Accept",
        LawScope::Reject => "Reject",
        LawScope::CommittedFailure => "CommittedFailure",
        LawScope::Committing => "Committing",
        LawScope::RejectReason(reason) => return format!("RejectReason({reason})"),
    }
    .to_owned()
}

fn input_leaf(leaf: &InputLeaf) -> Syntax {
    match leaf {
        InputLeaf::Bool => Syntax::path("InputLeaf::Bool"),
        InputLeaf::U128 { min, max } => bounds("InputLeaf::U128", min, max),
        InputLeaf::I128 { min, max } => bounds("InputLeaf::I128", min, max),
        InputLeaf::Sum { type_id, variants } => record(
            "InputLeaf::Sum",
            vec![
                ("type_id", Syntax::literal(type_id)),
                (
                    "min",
                    Syntax::literal(variants.first().copied().unwrap_or(0)),
                ),
                (
                    "max",
                    Syntax::literal(
                        usize::from(variants.first().copied().unwrap_or(0)) + variants.len() - 1,
                    ),
                ),
                (
                    "variants",
                    Syntax::vec(
                        variants
                            .iter()
                            .enumerate()
                            .map(|(index, id)| {
                                record(
                                    "InputVariant",
                                    vec![
                                        ("id", Syntax::literal(id)),
                                        (
                                            "code",
                                            Syntax::literal(
                                                usize::from(variants.first().copied().unwrap_or(0))
                                                    + index,
                                            ),
                                        ),
                                    ],
                                )
                            })
                            .collect(),
                    ),
                ),
            ],
        ),
    }
}

fn typed_leaf(leaf: &InputLeaf) -> Syntax {
    match leaf {
        InputLeaf::Sum { type_id, variants } => record(
            "InputLeaf::Sum",
            vec![
                ("type_id", Syntax::literal(type_id)),
                (
                    "variants",
                    Syntax::slice(variants.iter().map(Syntax::literal).collect()),
                ),
            ],
        ),
        _ => input_leaf(leaf),
    }
}
fn new(contract: &Contract<'_>) -> Syntax {
    let mut fields: Vec<(&'static str, Syntax)> = ["state", "command", "context"]
        .into_iter()
        .zip(&contract.roots)
        .map(|(name, root)| {
            let value = match root {
                RootSchema::Record(fields) => Syntax::vec(
                    fields
                        .iter()
                        .map(|(id, leaf)| {
                            record(
                                "InputField",
                                vec![
                                    ("id", Syntax::literal(id)),
                                    (
                                        "leaf",
                                        if contract.unsigned {
                                            typed_leaf(leaf)
                                        } else {
                                            input_leaf(leaf)
                                        },
                                    ),
                                ],
                            )
                        })
                        .collect(),
                ),
                RootSchema::Leaf(leaf) => {
                    if contract.unsigned {
                        typed_leaf(leaf)
                    } else {
                        input_leaf(leaf)
                    }
                }
            };
            (name, value)
        })
        .collect();
    fields.push((
        "output_types",
        Syntax::vec(
            contract
                .output_types
                .iter()
                .map(|leaf| {
                    if contract.unsigned {
                        typed_leaf(leaf)
                    } else {
                        input_leaf(leaf)
                    }
                })
                .collect(),
        ),
    ));
    record("Self", fields)
}

fn scalar_domain(domain: &ScalarDomain) -> Syntax {
    match domain {
        ScalarDomain::Bool => Syntax::path("ScalarDomain::Bool"),
        ScalarDomain::Unsigned { min, max } => bounds("ScalarDomain::U128", min, max),
        ScalarDomain::Int { min, max } => bounds("ScalarDomain::Int", min, max),
    }
}

fn scalar_op(op: &ScalarOp) -> Syntax {
    match op {
        ScalarOp::Numeric(_) => Syntax::path("U128SubjectUnsupported"),
        ScalarOp::Input(index) => indexes("Op::Input", &[*index]),
        ScalarOp::Int(value) => Syntax::call("Op::Int", vec![Syntax::literal(value)]),
        ScalarOp::Bool(value) => Syntax::call("Op::Bool", vec![Syntax::literal(value)]),
        ScalarOp::Add(a, b) => indexes("Op::Add", &[*a, *b]),
        ScalarOp::Sub(a, b) => indexes("Op::Sub", &[*a, *b]),
        ScalarOp::Mul(a, b) => indexes("Op::Mul", &[*a, *b]),
        ScalarOp::Div(r, a, b) => indexes(
            match r {
                Rounding::Floor => "Op::DivFloor",
                Rounding::Ceil => "Op::DivCeil",
            },
            &[*a, *b],
        ),
        ScalarOp::SignedMulDivFloor(a, b, d) => indexes("Op::SignedMulDivFloor", &[*a, *b, *d]),
        ScalarOp::MulDiv(r, a, b, d) => indexes(
            match r {
                Rounding::Floor => "Op::MulDivFloor",
                Rounding::Ceil => "Op::MulDivCeil",
            },
            &[*a, *b, *d],
        ),
        ScalarOp::ProductsGe(a, b) => Syntax::call(
            "Op::ProductsGe",
            vec![
                Syntax::array(a.iter().map(Syntax::literal).collect()),
                Syntax::array(b.iter().map(Syntax::literal).collect()),
            ],
        ),
        ScalarOp::Eq(a, b) => indexes("Op::Eq", &[*a, *b]),
        ScalarOp::Lt(a, b) => indexes("Op::Lt", &[*a, *b]),
        ScalarOp::And(a, b) => indexes("Op::And", &[*a, *b]),
        ScalarOp::Not(a) => indexes("Op::Not", &[*a]),
        ScalarOp::Select(c, a, b) => indexes("Op::Select", &[*c, *a, *b]),
    }
}

fn channel(channel: &ChannelSchema) -> Syntax {
    record(
        "c::Channel",
        vec![
            ("id", Syntax::literal(channel.id)),
            ("destination", domain(&channel.destination)),
            (
                "payload",
                Syntax::slice(
                    channel
                        .payload
                        .iter()
                        .map(|(field, value)| {
                            record(
                                "c::TypedField",
                                vec![("field", Syntax::literal(field)), ("domain", domain(value))],
                            )
                        })
                        .collect(),
                ),
            ),
            (
                "idempotency",
                bounds("c::Domain::U128", 0, channel.idempotency),
            ),
        ],
    )
}

fn descriptor(contract: &Contract<'_>, numeric_nodes: Option<Vec<Syntax>>) -> Syntax {
    let unsigned = numeric_nodes.is_some();
    let mut fields: Vec<(&'static str, Syntax)> = ["state", "command", "context"]
        .into_iter()
        .zip(&contract.roots)
        .map(|(name, root)| {
            let schema = match root {
                RootSchema::Record(_) => "c::Schema::Record",
                RootSchema::Leaf(_) => "c::Schema::Leaf",
            };
            (
                name,
                Syntax::call(
                    schema,
                    vec![Syntax::reference(Syntax::path(format!("self.{name}")))],
                ),
            )
        })
        .collect();
    let program = record(
        "V2ScalarProgram",
        vec![
            (
                "inputs",
                Syntax::slice(
                    contract
                        .input_domains
                        .iter()
                        .map(|d| {
                            if unsigned {
                                numeric_domain(d)
                            } else {
                                scalar_domain(d)
                            }
                        })
                        .collect(),
                ),
            ),
            (
                "outputs",
                Syntax::slice(
                    contract
                        .output_domains
                        .iter()
                        .map(|d| {
                            if unsigned {
                                numeric_domain(d)
                            } else {
                                scalar_domain(d)
                            }
                        })
                        .collect(),
                ),
            ),
            (
                "nodes",
                Syntax::slice(
                    numeric_nodes.unwrap_or_else(|| contract.nodes.iter().map(scalar_op).collect()),
                ),
            ),
            (
                "roots",
                Syntax::slice(contract.program_roots.iter().map(Syntax::literal).collect()),
            ),
        ],
    );
    let bindings = contract
        .bindings
        .iter()
        .map(|(source, field)| {
            record(
                "c::Binding",
                vec![
                    ("source", source_path(*source)),
                    (
                        "selector",
                        match field {
                            Some(field) => {
                                Syntax::call("c::Selector::Field", vec![Syntax::literal(field)])
                            }
                            None => Syntax::path("c::Selector::Root"),
                        },
                    ),
                ],
            )
        })
        .collect();
    let reasons = contract
        .reasons
        .iter()
        .map(|(id, class)| {
            record(
                "c::Reason",
                vec![
                    ("id", Syntax::literal(id)),
                    ("class", Syntax::path(format!("c::Class::{}", class.name()))),
                ],
            )
        })
        .collect();
    let budgets = contract.budgets;
    let limit = |resource: &str, amount: u64| {
        Syntax::call(
            ".with_limit",
            vec![
                Syntax::path(format!("Resource::{resource}")),
                Syntax::literal(amount),
            ],
        )
    };
    let limits = Syntax::chain(
        Syntax::call("v2_zero_limits", Vec::new()),
        vec![
            limit("Read", budgets.read),
            limit("Write", budgets.write),
            limit("Candidate", 1),
            limit("Effect", budgets.effect),
            limit("Byte", budgets.byte),
            limit("WitnessByte", 0),
            limit("Depth", 0),
            limit("Step", budgets.step),
        ],
    );
    fields.extend([
        ("program", program),
        ("bindings", Syntax::slice(bindings)),
        (
            "output_types",
            Syntax::reference(Syntax::path("self.output_types")),
        ),
        ("decision_output", Syntax::literal(0)),
        ("branches", Syntax::path("BRANCHES")),
        ("reasons", Syntax::slice(reasons)),
        (
            "channels",
            Syntax::slice(contract.channels.iter().map(channel).collect()),
        ),
        ("laws", Syntax::path("LAWS")),
        ("required", Syntax::path("REQUIRED")),
        ("limits", limits),
    ]);
    record("c::Descriptor", fields)
}

fn numeric_domain(d: &ScalarDomain) -> Syntax {
    match d {
        ScalarDomain::Bool => Syntax::path("ScalarDomain::Bool"),
        ScalarDomain::Int { min, max } => bounds("ScalarDomain::I128", min, max),
        ScalarDomain::Unsigned { min, max } => bounds("ScalarDomain::U128", min, max),
    }
}
fn numeric_op(op: &zeno_fcis_synthesis::finite::V2NumericOp) -> Result<Syntax, ContractError> {
    use zeno_fcis_synthesis::finite::{V2IntegerWidth as W, V2NumericOp as N};
    let args = |name: &str, ids: &[u16]| {
        indexes(
            name,
            &ids.iter().map(|i| usize::from(*i)).collect::<Vec<_>>(),
        )
    };
    let wide = |name: &str, w: W, a: u16, b: u16| {
        Syntax::call(
            name,
            vec![
                Syntax::path(match w {
                    W::Signed64 => "Width::Signed64",
                    W::Signed128 => "Width::Signed128",
                    W::Unsigned128 => "Width::Unsigned128",
                }),
                Syntax::literal(a),
                Syntax::literal(b),
            ],
        )
    };
    Ok(match *op {
        N::Input(a) => args("Op::Input", &[a]),
        N::ToI128(a) => args("Op::ToI128", &[a]),
        N::ToU128(a) => args("Op::ToU128", &[a]),
        N::Bool(v) => Syntax::call("Op::Bool", vec![Syntax::literal(v)]),
        N::I128(v) => Syntax::call("Op::I128", vec![Syntax::literal(v)]),
        N::U128(v) => Syntax::call("Op::U128", vec![Syntax::literal(v)]),
        N::Add(w, a, b) => wide("Op::Add", w, a, b),
        N::Sub(w, a, b) => wide("Op::Sub", w, a, b),
        N::Mul(w, a, b) => wide("Op::Mul", w, a, b),
        N::DivFloor(w, a, b) => wide("Op::DivFloor", w, a, b),
        N::DivCeil(w, a, b) => wide("Op::DivCeil", w, a, b),
        N::Eq(a, b) => args("Op::Eq", &[a, b]),
        N::Lt(a, b) => args("Op::Lt", &[a, b]),
        N::And(a, b) => args("Op::And", &[a, b]),
        N::Not(a) => args("Op::Not", &[a]),
        N::Select(c, a, b) => args("Op::Select", &[c, a, b]),
        N::MulDivFloor(a, b, d) => args("Op::MulDivFloor", &[a, b, d]),
        N::MulDivCeil(a, b, d) => args("Op::MulDivCeil", &[a, b, d]),
        N::SignedMulDivFloor(a, b, d) => args("Op::SignedMulDivFloor", &[a, b, d]),
        N::NonnegativeMulDivFloor(w, a, b, d) | N::NonnegativeMulDivCeil(w, a, b, d) => {
            Syntax::call(
                if matches!(op, N::NonnegativeMulDivFloor(..)) {
                    "Op::NonnegativeMulDivFloor"
                } else {
                    "Op::NonnegativeMulDivCeil"
                },
                vec![
                    Syntax::path(match w {
                        W::Signed64 => "Width::Signed64",
                        W::Signed128 => "Width::Signed128",
                        W::Unsigned128 => "Width::Unsigned128",
                    }),
                    Syntax::literal(a),
                    Syntax::literal(b),
                    Syntax::literal(d),
                ],
            )
        }
        N::ProductsGe(a, b) | N::NonnegativeProductsGe(a, b) => Syntax::call(
            if matches!(op, N::ProductsGe(..)) {
                "Op::ProductsGe"
            } else {
                "Op::NonnegativeProductsGe"
            },
            vec![
                Syntax::array(a.iter().map(Syntax::literal).collect()),
                Syntax::array(b.iter().map(Syntax::literal).collect()),
            ],
        ),
        _ => {
            return Err(ContractError::new(
                "numeric render",
                "unsupported numeric operation",
            ));
        }
    })
}
