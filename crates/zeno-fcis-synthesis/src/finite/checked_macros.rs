//! Bounded representation macros. Only exact canonical expansion is accepted.
//!
//! There is no macro evaluator: witnesses and callers use the existing eager
//! scalar evaluator. All buffers belong to one invocation and no mutable alias
//! escapes the checked result. JSON admission lives in the CLI adapter.
use super::{Domain, Op, PROFILE, Program, V2Resource, v2_zero_limits};
use alloc::{string::String, vec::Vec};
use zeno_fcis_codec::CanonicalEncode;

// These are the existing ordered-macro-expander/1 admission bounds. They
// enter receipt bounds, source mappings and replay identity. Raising them is
// a reviewed profile change, not a discovery cost adjustment. No optimum is
// claimed for the small format choices below.
/// Version-1 canonical program and package envelope, shared with CLI intake.
pub const MAX_BYTES: usize = 64 * 1024;
/// Match profile 1's graph ceiling, including charged constants and Inputs.
pub const MAX_NODES: usize = super::MAX_NODES;
/// Match profile 1's ABI, not the larger profiles.
pub const MAX_INPUTS: usize = 2 * super::MAX_FIELDS;
/// Match profile 1's complete output tuple.
pub const MAX_OUTPUTS: usize = super::MAX_FIELDS;
/// Version-1 library admission: eight entries; nesting is absent from the grammar.
pub const MAX_ENTRIES: usize = 8;
/// Version-1 parameter/result arity: four slots in each call's port/range map.
pub const MAX_PORTS: usize = 4;
/// Version-1 definitions replace at least two charged instructions; a one-node body saves none.
pub const MIN_BODY: usize = 2;
/// Version-1 body envelope: eight nodes, also reflected in receipt template-map slots.
pub const MAX_BODY: usize = 8;
/// Version-1 witness envelope: four successful observations recorded in entry receipts.
pub const MAX_WITNESSES: usize = 4;
/// Two hexadecimal characters per SHA-256 digest byte, independent of scalar word widths.
pub const SHA256_HEX_CHARS: usize = 2 * zeno_fcis_codec::Hash32::ZERO.as_bytes().len();
/// Version of the structural checker and expansion rules.
pub const EXPANDER: &str = "zeno-fcis/ordered-macro-expander/1";
/// Exact source binding, separate from unchanged scalar evaluator identities.
pub const SOURCE: &[u8] = include_bytes!("checked_macros.rs");

/// Full integer result kind; narrower entry results are unsupported.
pub const INT: Domain = Domain::Int {
    min: i128::MIN,
    max: i128::MAX,
};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
/// Admission failures never contain a partial checked program.
pub enum Refusal {
    /// Invalid source encoding.
    Malformed,
    /// Only current scalar profile 1 is supported.
    UnsupportedProfile,
    /// Invalid arity, domain or structural envelope.
    Shape,
    /// Unavailable reference or hidden port.
    Reference,
    /// Scalar kinds or result declarations disagree.
    Type,
    /// An inferred range or witness does not establish a premise.
    PreconditionUnproved,
    /// Caller storage and persistent private registers are forbidden.
    Frame,
    /// A declared or hard bound fails.
    ExpansionLimit,
    /// Canonical bytes or a pinned identity differ.
    IdentityMismatch,
    /// Fallible reservation or encoding failed.
    Allocation,
}

/// Primitive representation syntax, not new executable instructions.
#[derive(Clone, Debug, Eq, PartialEq, Ord, PartialOrd)]
pub enum Term<R> {
    /// Read an ABI input; surface only.
    Input(u16),
    /// Charged integer constant.
    Int(i128),
    /// Charged Boolean constant.
    Bool(bool),
    /// Ordered checked addition.
    Add(R, R),
    /// Ordered checked subtraction.
    Sub(R, R),
    /// Equality of the same scalar kind.
    Eq(R, R),
    /// Signed less than.
    Lt(R, R),
    /// Boolean conjunction.
    And(R, R),
    /// Boolean negation.
    Not(R),
    /// Eager selection; both arm producers stay in the graph.
    Select(R, R, R),
}
impl<R> Term<R> {
    /// Visit operands in their exact written order.
    pub fn map<T>(&self, mut f: impl FnMut(&R) -> Result<T, Refusal>) -> Result<Term<T>, Refusal> {
        Ok(match self {
            Self::Input(a) => Term::Input(*a),
            Self::Int(a) => Term::Int(*a),
            Self::Bool(a) => Term::Bool(*a),
            Self::Add(a, b) => Term::Add(f(a)?, f(b)?),
            Self::Sub(a, b) => Term::Sub(f(a)?, f(b)?),
            Self::Eq(a, b) => Term::Eq(f(a)?, f(b)?),
            Self::Lt(a, b) => Term::Lt(f(a)?, f(b)?),
            Self::And(a, b) => Term::And(f(a)?, f(b)?),
            Self::Not(a) => Term::Not(f(a)?),
            Self::Select(c, a, b) => Term::Select(f(c)?, f(a)?, f(b)?),
        })
    }
    /// Exact canonical tuple size, independent of reference values.
    pub fn encoded_bytes(&self) -> usize {
        // Tuple header = tag + u32 length. Each signed opcode/argument atom
        // has a tag plus a 16-byte payload, even for Boolean literals.
        const HEADER: usize = 1 + 4;
        const ATOM: usize = 1 + 16;
        let args = match self {
            Self::Select(..) => 3,
            Self::Add(..) | Self::Sub(..) | Self::Eq(..) | Self::Lt(..) | Self::And(..) => 2,
            _ => 1,
        };
        HEADER + ATOM * (1 + args)
    }
}
impl Term<u16> {
    /// Refuse operations belonging to later arithmetic profiles.
    pub fn from_op(op: &Op) -> Result<Self, Refusal> {
        Ok(match *op {
            Op::Input(a) => Self::Input(a),
            Op::Int(a) => Self::Int(a),
            Op::Bool(a) => Self::Bool(a),
            Op::Add(a, b) => Self::Add(a, b),
            Op::Sub(a, b) => Self::Sub(a, b),
            Op::Eq(a, b) => Self::Eq(a, b),
            Op::Lt(a, b) => Self::Lt(a, b),
            Op::And(a, b) => Self::And(a, b),
            Op::Not(a) => Self::Not(a),
            Op::Select(c, a, b) => Self::Select(c, a, b),
            _ => return Err(Refusal::UnsupportedProfile),
        })
    }
    /// Convert mapped references into existing runtime syntax.
    pub fn to_op(&self) -> Op {
        match *self {
            Self::Input(a) => Op::Input(a),
            Self::Int(a) => Op::Int(a),
            Self::Bool(a) => Op::Bool(a),
            Self::Add(a, b) => Op::Add(a, b),
            Self::Sub(a, b) => Op::Sub(a, b),
            Self::Eq(a, b) => Op::Eq(a, b),
            Self::Lt(a, b) => Op::Lt(a, b),
            Self::And(a, b) => Op::And(a, b),
            Self::Not(a) => Op::Not(a),
            Self::Select(c, a, b) => Op::Select(c, a, b),
        }
    }
}

/// Earlier surface instruction and its exported result port.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Ord, PartialOrd)]
pub struct Port(pub u16, pub u16);
#[derive(Clone, Debug, Eq, PartialEq)]
/// A primitive or a single-level template call.
pub enum Instruction {
    /// One existing scalar instruction.
    Primitive(Term<Port>),
    /// Inline one exact ordered body.
    Call {
        /// Zero-based package entry.
        entry: u16,
        /// Earlier exported values, in parameter order; aliases are allowed.
        arguments: Vec<Port>,
    },
}
/// Only an empty frame is admitted. Fields exist to refuse false claims.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct Frame {
    /// Caller writes; must be empty.
    pub writes: Vec<String>,
    /// Host effects; must be empty.
    pub effects: Vec<String>,
    /// Persistent private registers; must be empty.
    pub private_locals: Vec<String>,
}
/// Original canonical node interval, half open. Provenance is not authority.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Span {
    /// Canonical original identity.
    pub original_sha256: String,
    /// First original instruction.
    pub start: usize,
    /// Exclusive end of the interval.
    pub end: usize,
}
#[derive(Clone, Debug, Eq, PartialEq)]
/// Untrusted template data and successful witness proposals.
pub struct Entry {
    /// Display name with no algebraic authority.
    pub name: String,
    /// Their conjunction is the complete precondition.
    pub parameters: Vec<Domain>,
    /// Full scalar result kinds only.
    pub results: Vec<Domain>,
    /// References 0..parameters.len() name parameters; subsequent references
    /// name preceding body nodes. Input and Call cannot appear here.
    pub body: Vec<Term<u16>>,
    /// Local body indices, in result order.
    pub roots: Vec<u16>,
    /// Explicit empty-frame claim.
    pub frame: Frame,
    /// Instruction-attempt count; witness counts include harness Inputs.
    pub steps: usize,
    /// Template temporary values, equal to body length.
    pub template_locals: usize,
    /// One to four successful parameter tuples.
    pub witnesses: Vec<Vec<i128>>,
    /// Source provenance with no authority over other programs.
    pub spans: Vec<Span>,
}
#[derive(Clone, Debug, Eq, PartialEq)]
/// Untrusted surface program, complete ABI and expansion bounds.
pub struct Package {
    /// Exact admitted scalar profile.
    pub profile: String,
    /// Complete original input ABI.
    pub inputs: Vec<Domain>,
    /// Complete original output ABI.
    pub outputs: Vec<Domain>,
    /// Closed single-level library.
    pub entries: Vec<Entry>,
    /// Ordered surface instructions or source index.
    pub surface: Vec<Instruction>,
    /// Complete output tuple in ABI order.
    pub roots: Vec<Port>,
    /// Claimed expansion ceiling, at most MAX_NODES.
    pub node_bound: usize,
    /// Claimed canonical byte ceiling, at most MAX_BYTES.
    pub byte_bound: usize,
}
#[derive(Clone, Debug, Eq, PartialEq)]
/// Successful observation from the existing native evaluator.
pub struct Witness {
    /// Exact parameter tuple.
    pub input: Vec<i128>,
    /// Complete result tuple.
    pub output: Vec<i128>,
    /// Instruction-attempt count; witness counts include harness Inputs.
    pub steps: u64,
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
/// Origin of one expanded instruction.
pub struct Source {
    /// Ordered surface instructions or source index.
    pub surface: usize,
    /// Entry index, absent for primitives.
    pub entry: Option<u16>,
    /// Local body index, absent for primitives.
    pub body: Option<usize>,
}
#[derive(Debug)]
/// Immutable exact-identity evidence, constructed only by check.
pub struct CheckedExpansion {
    program: Program,
    bytes: Vec<u8>,
    mapping: Vec<Source>,
    witnesses: Vec<Vec<Witness>>,
}
impl CheckedExpansion {
    /// The unchanged admitted scalar graph.
    pub fn program(&self) -> &Program {
        &self.program
    }
    /// Canonical bytes equal to the supplied original.
    pub fn bytes(&self) -> &[u8] {
        &self.bytes
    }
    /// Complete expanded instruction origins.
    pub fn mapping(&self) -> &[Source] {
        &self.mapping
    }
    /// Native successful observations in entry order.
    pub fn witnesses(&self) -> &[Vec<Witness>] {
        &self.witnesses
    }
}

fn storage<T>(capacity: usize) -> Result<Vec<T>, Refusal> {
    let mut v = Vec::new();
    v.try_reserve_exact(capacity)
        .map_err(|_| Refusal::Allocation)?;
    Ok(v)
}
fn kind(d: Domain) -> bool {
    matches!(d, Domain::Bool)
}
fn valid(d: Domain) -> bool {
    let (a, b) = d.bounds();
    a <= b
}
fn full(d: Domain) -> Domain {
    if kind(d) { Domain::Bool } else { INT }
}
/// Whether a conservative range proves a parameter-domain premise.
pub fn contained(actual: Domain, premise: Domain) -> bool {
    let (a, b) = actual.bounds();
    let (c, d) = premise.bounds();
    kind(actual) == kind(premise) && c <= a && b <= d
}
/// Conservative ranges of successful evaluations; arithmetic never narrows.
pub fn range<R>(
    term: &Term<R>,
    inputs: &[Domain],
    mut get: impl FnMut(&R) -> Result<Domain, Refusal>,
) -> Result<Domain, Refusal> {
    let d = term.map(&mut get)?;
    let require = |ok| if ok { Ok(()) } else { Err(Refusal::Type) };
    Ok(match d {
        Term::Input(a) => *inputs.get(usize::from(a)).ok_or(Refusal::Reference)?,
        Term::Int(a) => Domain::Int { min: a, max: a },
        Term::Bool(_) => Domain::Bool,
        Term::Add(a, b) | Term::Sub(a, b) => {
            require(!kind(a) && !kind(b))?;
            INT
        }
        Term::Eq(a, b) => {
            require(kind(a) == kind(b))?;
            Domain::Bool
        }
        Term::Lt(a, b) => {
            require(!kind(a) && !kind(b))?;
            Domain::Bool
        }
        Term::And(a, b) => {
            require(kind(a) && kind(b))?;
            Domain::Bool
        }
        Term::Not(a) => {
            require(kind(a))?;
            Domain::Bool
        }
        Term::Select(c, a, b) => {
            require(kind(c) && kind(a) == kind(b))?;
            if kind(a) {
                Domain::Bool
            } else {
                let (a0, a1) = a.bounds();
                let (b0, b1) = b.bounds();
                Domain::Int {
                    min: a0.min(b0),
                    max: a1.max(b1),
                }
            }
        }
    })
}

/// Check one template and run every declared successful witness natively.
pub fn check_entry(e: &Entry) -> Result<Vec<Witness>, Refusal> {
    if !e.frame.writes.is_empty()
        || !e.frame.effects.is_empty()
        || !e.frame.private_locals.is_empty()
    {
        return Err(Refusal::Frame);
    }
    if e.name.is_empty()
        || e.parameters.len() > MAX_PORTS
        || !(MIN_BODY..=MAX_BODY).contains(&e.body.len())
        || e.results.is_empty()
        || e.results.len() > MAX_PORTS
        || e.results.len() != e.roots.len()
        || e.parameters.iter().chain(&e.results).any(|d| !valid(*d))
        || e.witnesses.is_empty()
        || e.witnesses.len() > MAX_WITNESSES
        || e.spans.len() > MAX_NODES
    {
        return Err(Refusal::Shape);
    }
    if e.steps != e.body.len() || e.template_locals != e.body.len() {
        return Err(Refusal::ExpansionLimit);
    }
    for s in &e.spans {
        if s.start >= s.end
            || s.end > MAX_NODES
            || s.end - s.start != e.body.len()
            || s.original_sha256.len() != SHA256_HEX_CHARS
            || !s
                .original_sha256
                .bytes()
                .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
        {
            return Err(Refusal::Shape);
        }
    }
    let count = e.parameters.len() + e.body.len();
    let mut domains = storage(count)?;
    domains.extend_from_slice(&e.parameters);
    let mut nodes = storage(count)?;
    for i in 0..e.parameters.len() {
        nodes.push(Op::Input(i as u16));
    }
    for term in &e.body {
        if matches!(term, Term::Input(_)) {
            return Err(Refusal::Frame);
        }
        domains.push(range(term, &[], |i| {
            domains
                .get(usize::from(*i))
                .copied()
                .ok_or(Refusal::Reference)
        })?);
        nodes.push(term.to_op());
    }
    let mut roots = storage(e.roots.len())?;
    for (&r, &d) in e.roots.iter().zip(&e.results) {
        if usize::from(r) >= e.body.len() {
            return Err(Refusal::Reference);
        }
        if d != full(d) || kind(d) != kind(domains[e.parameters.len() + usize::from(r)]) {
            return Err(Refusal::Type);
        }
        roots.push(r + e.parameters.len() as u16);
    }
    let program = Program::try_new(e.parameters.clone(), e.results.clone(), nodes, roots)
        .map_err(|_| Refusal::Type)?;
    let mut witnesses = storage(e.witnesses.len())?;
    for input in &e.witnesses {
        let (result, usage) = program
            .execute_v2(
                input,
                v2_zero_limits().with_limit(V2Resource::Step, count as u64),
            )
            .into_parts();
        let output = result.map_err(|_| Refusal::PreconditionUnproved)?;
        witnesses.push(Witness {
            input: input.clone(),
            output,
            steps: usage.used(V2Resource::Step),
        });
    }
    Ok(witnesses)
}

/// Exact encoded size is computed before allocating the expanded graph.
fn envelope_bytes(inputs: usize, outputs: usize) -> usize {
    const TUPLE_HEADER: usize = 1 + 4;
    const INTEGER_ATOM: usize = 1 + 16;
    const DOMAIN_BYTES: usize = TUPLE_HEADER + 1 + 2 * INTEGER_ATOM;
    // Outer tuple, text header, schema tuple, two ABI tuples, nodes and roots.
    7 * TUPLE_HEADER + PROFILE.len() + (inputs + outputs) * DOMAIN_BYTES + outputs * INTEGER_ATOM
}

/// Check all obligations, expand once, roundtrip unchanged admission, then
/// compare canonical bytes with the independently supplied original.
pub fn check(original: &[u8], p: &Package) -> Result<CheckedExpansion, Refusal> {
    if p.profile != PROFILE {
        return Err(Refusal::UnsupportedProfile);
    }
    if original.len() > MAX_BYTES {
        return Err(Refusal::ExpansionLimit);
    }
    if p.entries.len() > MAX_ENTRIES
        || p.inputs.len() > MAX_INPUTS
        || p.outputs.is_empty()
        || p.outputs.len() > MAX_OUTPUTS
        || p.surface.is_empty()
        || p.surface.len() > MAX_NODES
        || p.roots.len() != p.outputs.len()
        || p.inputs.iter().chain(&p.outputs).any(|d| !valid(*d))
    {
        return Err(Refusal::Shape);
    }
    let original_program =
        crate::finite_runtime::import_program(original).map_err(|_| Refusal::Malformed)?;
    if original_program.profile() != PROFILE {
        return Err(Refusal::UnsupportedProfile);
    }
    let mut witnesses = storage(p.entries.len())?;
    for e in &p.entries {
        witnesses.push(check_entry(e)?);
    }
    let mut ranges: Vec<Vec<Domain>> = storage(p.surface.len())?;
    let mut count = 0usize;
    let mut bytes = envelope_bytes(p.inputs.len(), p.outputs.len());
    for instruction in &p.surface {
        let get = |r: &Port| {
            ranges
                .get(usize::from(r.0))
                .and_then(|v| v.get(usize::from(r.1)))
                .copied()
                .ok_or(Refusal::Reference)
        };
        let mut results = storage(MAX_PORTS)?;
        match instruction {
            Instruction::Primitive(t) => {
                results.push(range(t, &p.inputs, get)?);
                count = count.checked_add(1).ok_or(Refusal::ExpansionLimit)?;
                bytes = bytes
                    .checked_add(t.encoded_bytes())
                    .ok_or(Refusal::ExpansionLimit)?;
            }
            Instruction::Call { entry, arguments } => {
                let e = p
                    .entries
                    .get(usize::from(*entry))
                    .ok_or(Refusal::Reference)?;
                if arguments.len() != e.parameters.len() {
                    return Err(Refusal::Shape);
                }
                for (r, d) in arguments.iter().zip(&e.parameters) {
                    let actual = get(r)?;
                    if kind(actual) != kind(*d) {
                        return Err(Refusal::Type);
                    }
                    if !contained(actual, *d) {
                        return Err(Refusal::PreconditionUnproved);
                    }
                }
                count = count
                    .checked_add(e.body.len())
                    .ok_or(Refusal::ExpansionLimit)?;
                for t in &e.body {
                    bytes = bytes
                        .checked_add(t.encoded_bytes())
                        .ok_or(Refusal::ExpansionLimit)?;
                }
                results.extend_from_slice(&e.results);
            }
        }
        if count > MAX_NODES || bytes > MAX_BYTES {
            return Err(Refusal::ExpansionLimit);
        }
        ranges.push(results);
    }
    for (r, d) in p.roots.iter().zip(&p.outputs) {
        let actual = ranges
            .get(usize::from(r.0))
            .and_then(|v| v.get(usize::from(r.1)))
            .ok_or(Refusal::Reference)?;
        if kind(*actual) != kind(*d) {
            return Err(Refusal::Type);
        }
    }
    if count > p.node_bound
        || p.node_bound > MAX_NODES
        || bytes > p.byte_bound
        || p.byte_bound > MAX_BYTES
    {
        return Err(Refusal::ExpansionLimit);
    }
    let mut nodes = storage(count)?;
    let mut mapping = storage(count)?;
    let mut ports: Vec<Vec<u16>> = storage(p.surface.len())?;
    for (surface, instruction) in p.surface.iter().enumerate() {
        let get = |r: &Port| {
            ports
                .get(usize::from(r.0))
                .and_then(|v| v.get(usize::from(r.1)))
                .copied()
                .ok_or(Refusal::Reference)
        };
        let mut results = storage(MAX_PORTS)?;
        match instruction {
            Instruction::Primitive(t) => {
                let op = t.map(get)?.to_op();
                results.push(nodes.len() as u16);
                nodes.push(op);
                mapping.push(Source {
                    surface,
                    entry: None,
                    body: None,
                });
            }
            Instruction::Call { entry, arguments } => {
                let e = &p.entries[usize::from(*entry)];
                let start = nodes.len();
                let mut locals = storage(e.parameters.len() + e.body.len())?;
                for r in arguments {
                    locals.push(get(r)?);
                }
                for (body, t) in e.body.iter().enumerate() {
                    let op = t
                        .map(|r| {
                            locals
                                .get(usize::from(*r))
                                .copied()
                                .ok_or(Refusal::Reference)
                        })?
                        .to_op();
                    locals.push(nodes.len() as u16);
                    nodes.push(op);
                    mapping.push(Source {
                        surface,
                        entry: Some(*entry),
                        body: Some(body),
                    });
                }
                for r in &e.roots {
                    results.push((start + usize::from(*r)) as u16);
                }
            }
        }
        ports.push(results);
    }
    let mut roots = storage(p.roots.len())?;
    for r in &p.roots {
        roots.push(ports[usize::from(r.0)][usize::from(r.1)]);
    }
    let program = Program::try_new(p.inputs.clone(), p.outputs.clone(), nodes, roots)
        .map_err(|_| Refusal::Type)?;
    let encoded = program
        .value()
        .and_then(|v| v.canonical_bytes())
        .map_err(|_| Refusal::Allocation)?;
    if program.nodes().len() != count || encoded.len() != bytes {
        return Err(Refusal::ExpansionLimit);
    }
    let imported =
        crate::finite_runtime::import_program(&encoded).map_err(|_| Refusal::Malformed)?;
    if imported != program || encoded != original {
        return Err(Refusal::IdentityMismatch);
    }
    Ok(CheckedExpansion {
        program,
        bytes: encoded,
        mapping,
        witnesses,
    })
}
