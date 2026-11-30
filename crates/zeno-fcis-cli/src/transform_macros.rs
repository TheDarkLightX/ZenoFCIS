//! Pure bounded JSON admission and receipts for exact representation macros.
//! No search result, display name or receipt field can construct acceptance.
use crate::transform::{canonical_json, sha256_hex, values_json};
use serde::de::{self, Deserialize, Deserializer, MapAccess, SeqAccess, Visitor};
use serde_json::{Map, Value, json};
use std::fmt;
use zeno_fcis_synthesis::finite::checked_macros::{self as kernel, *};
use zeno_fcis_synthesis::finite::{
    Domain, PROFILE, V2_EXECUTION_PROFILE, V2ExecutionFailure, V2Resource, v2_zero_limits,
};

pub(crate) const SCHEMA: &str = "zeno-fcis/checked-macros/1";
pub(crate) const RECEIPT_SCHEMA: &str = "zeno-fcis/macro-receipt/1";
pub(crate) const CHECKER: &str = "zeno-fcis/exact-macro-check/1";
/// Existing macro-receipt/1 envelope. Both creation and replay refuse larger
/// bytes; the factor is an admission policy, not a proven size bound for every
/// otherwise valid package. Raising it requires a reviewed format change.
pub(crate) const RECEIPT_BYTES: usize = 4 * MAX_BYTES;
/// Existing checked-macros/1 JSON depth envelope, checked before serde allocation.
const PARSER_DEPTH: usize = 16;
/// Existing checked-macros/1 token envelope, independent of source bytes.
const PARSER_TOKENS: usize = 8192;
/// Existing checked-macros/1 ASCII name envelope; entry definitions appear in receipts.
const NAME_BYTES: usize = 80;

/// Preflight counts every punctuation, string and scalar token. JSON numbers
/// are nonnegative decimal indices; signed values use canonical strings.
fn preflight(bytes: &[u8]) -> Result<(), Refusal> {
    if bytes.len() > MAX_BYTES {
        return Err(Refusal::ExpansionLimit);
    }
    std::str::from_utf8(bytes).map_err(|_| Refusal::Malformed)?;
    let (mut i, mut depth, mut tokens) = (0, 0usize, 0usize);
    while i < bytes.len() {
        if bytes[i].is_ascii_whitespace() {
            i += 1;
            continue;
        }
        tokens += 1;
        if tokens > PARSER_TOKENS {
            return Err(Refusal::ExpansionLimit);
        }
        match bytes[i] {
            b'{' | b'[' => {
                depth += 1;
                if depth > PARSER_DEPTH {
                    return Err(Refusal::ExpansionLimit);
                }
                i += 1;
            }
            b'}' | b']' => {
                depth = depth.checked_sub(1).ok_or(Refusal::Malformed)?;
                i += 1;
            }
            b'"' => {
                i += 1;
                loop {
                    match bytes.get(i) {
                        None => return Err(Refusal::Malformed),
                        Some(b'"') => {
                            i += 1;
                            break;
                        }
                        Some(b'\\') => {
                            i += 2;
                        }
                        _ => i += 1,
                    }
                }
            }
            b',' | b':' => i += 1,
            _ => {
                let start = i;
                while i < bytes.len()
                    && !bytes[i].is_ascii_whitespace()
                    && !b",]}:".contains(&bytes[i])
                {
                    i += 1;
                }
                let token = &bytes[start..i];
                if token != b"true"
                    && token != b"false"
                    && token != b"null"
                    && (token.is_empty()
                        || !token.iter().all(u8::is_ascii_digit)
                        || (token.len() > 1 && token[0] == b'0'))
                {
                    return Err(Refusal::Malformed);
                }
            }
        }
    }
    if depth != 0 {
        return Err(Refusal::Malformed);
    }
    Ok(())
}

/// serde_json::Value alone silently replaces duplicate keys. This visitor
/// refuses them, including escaped aliases, after the byte/depth/token scan.
struct Unique(Value);
impl<'de> Deserialize<'de> for Unique {
    fn deserialize<D: Deserializer<'de>>(d: D) -> Result<Self, D::Error> {
        struct V;
        impl<'de> Visitor<'de> for V {
            type Value = Unique;
            fn expecting(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
                f.write_str("JSON without duplicate keys")
            }
            fn visit_bool<E: de::Error>(self, v: bool) -> Result<Unique, E> {
                Ok(Unique(json!(v)))
            }
            fn visit_u64<E: de::Error>(self, v: u64) -> Result<Unique, E> {
                Ok(Unique(json!(v)))
            }
            fn visit_i64<E: de::Error>(self, v: i64) -> Result<Unique, E> {
                Ok(Unique(json!(v)))
            }
            fn visit_str<E: de::Error>(self, v: &str) -> Result<Unique, E> {
                Ok(Unique(json!(v)))
            }
            fn visit_string<E: de::Error>(self, v: String) -> Result<Unique, E> {
                Ok(Unique(Value::String(v)))
            }
            fn visit_unit<E: de::Error>(self) -> Result<Unique, E> {
                Ok(Unique(Value::Null))
            }
            fn visit_seq<A: SeqAccess<'de>>(self, mut a: A) -> Result<Unique, A::Error> {
                let mut v = Vec::new();
                while let Some(Unique(x)) = a.next_element()? {
                    v.push(x);
                }
                Ok(Unique(Value::Array(v)))
            }
            fn visit_map<A: MapAccess<'de>>(self, mut a: A) -> Result<Unique, A::Error> {
                let mut v = Map::new();
                while let Some((k, Unique(x))) = a.next_entry::<String, Unique>()? {
                    if v.insert(k, x).is_some() {
                        return Err(de::Error::custom("duplicate field"));
                    }
                }
                Ok(Unique(Value::Object(v)))
            }
        }
        d.deserialize_any(V)
    }
}
fn object<'a>(v: &'a Value, fields: &[&str]) -> Result<&'a Map<String, Value>, Refusal> {
    let m = v.as_object().ok_or(Refusal::Malformed)?;
    if m.len() != fields.len() || fields.iter().any(|f| !m.contains_key(*f)) {
        return Err(Refusal::Malformed);
    }
    Ok(m)
}
fn array(v: &Value) -> Result<&[Value], Refusal> {
    v.as_array().map(Vec::as_slice).ok_or(Refusal::Malformed)
}
fn string(v: &Value) -> Result<&str, Refusal> {
    v.as_str().ok_or(Refusal::Malformed)
}
fn index(v: &Value) -> Result<usize, Refusal> {
    v.as_u64()
        .and_then(|n| usize::try_from(n).ok())
        .ok_or(Refusal::Malformed)
}
fn short(v: &Value) -> Result<u16, Refusal> {
    u16::try_from(index(v)?).map_err(|_| Refusal::Reference)
}
fn integer(v: &Value) -> Result<i128, Refusal> {
    let s = string(v)?;
    let n = s.parse::<i128>().map_err(|_| Refusal::Malformed)?;
    if n.to_string() != s {
        return Err(Refusal::Malformed);
    }
    Ok(n)
}
fn digest(v: &Value) -> Result<String, Refusal> {
    let s = string(v)?;
    if s.len() != SHA256_HEX_CHARS
        || !s
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
    {
        return Err(Refusal::Malformed);
    }
    Ok(s.into())
}
fn domain(v: &Value) -> Result<Domain, Refusal> {
    match v.get("kind").and_then(Value::as_str) {
        Some("Bool") => {
            object(v, &["kind"])?;
            Ok(Domain::Bool)
        }
        Some("Int") => {
            let m = object(v, &["kind", "min", "max"])?;
            Ok(Domain::Int {
                min: integer(&m["min"])?,
                max: integer(&m["max"])?,
            })
        }
        _ => Err(Refusal::Type),
    }
}
fn domains(v: &Value) -> Result<Vec<Domain>, Refusal> {
    array(v)?.iter().map(domain).collect()
}
fn domains_json(domains: &[Domain]) -> Value {
    json!(
        domains
            .iter()
            .map(|d| match *d {
                Domain::Bool => json!({"kind":"Bool"}),
                Domain::Int { min, max } =>
                    json!({"kind":"Int","min":min.to_string(),"max":max.to_string()}),
                _ => json!({"kind":"unsupported"}),
            })
            .collect::<Vec<_>>()
    )
}
fn port(v: &Value) -> Result<Port, Refusal> {
    let a = array(v)?;
    if a.len() != 2 {
        return Err(Refusal::Reference);
    }
    Ok(Port(short(&a[0])?, short(&a[1])?))
}
fn term<R>(v: &Value, r: impl Fn(&Value) -> Result<R, Refusal>) -> Result<Term<R>, Refusal> {
    let a = array(v)?;
    let op = string(a.first().ok_or(Refusal::Shape)?)?;
    Ok(match (op, a.len()) {
        ("Input", 2) => Term::Input(short(&a[1])?),
        ("Int", 2) => Term::Int(integer(&a[1])?),
        ("Bool", 2) => Term::Bool(a[1].as_bool().ok_or(Refusal::Type)?),
        ("Add", 3) => Term::Add(r(&a[1])?, r(&a[2])?),
        ("Sub", 3) => Term::Sub(r(&a[1])?, r(&a[2])?),
        ("Eq", 3) => Term::Eq(r(&a[1])?, r(&a[2])?),
        ("Lt", 3) => Term::Lt(r(&a[1])?, r(&a[2])?),
        ("And", 3) => Term::And(r(&a[1])?, r(&a[2])?),
        ("Not", 2) => Term::Not(r(&a[1])?),
        ("Select", 4) => Term::Select(r(&a[1])?, r(&a[2])?, r(&a[3])?),
        _ => return Err(Refusal::Shape),
    })
}
fn strings(v: &Value) -> Result<Vec<String>, Refusal> {
    array(v)?.iter().map(|v| Ok(string(v)?.into())).collect()
}
fn entry(v: &Value) -> Result<Entry, Refusal> {
    let m = object(
        v,
        &[
            "name",
            "profile",
            "parameters",
            "results",
            "precondition",
            "body",
            "roots",
            "frame",
            "bounds",
            "witnesses",
            "source_spans",
            "checker",
            "expander",
        ],
    )?;
    if string(&m["profile"])? != PROFILE {
        return Err(Refusal::UnsupportedProfile);
    }
    if string(&m["checker"])? != CHECKER || string(&m["expander"])? != EXPANDER {
        return Err(Refusal::IdentityMismatch);
    }
    if string(&m["precondition"])? != "parameter-domains" {
        return Err(Refusal::PreconditionUnproved);
    }
    let name = string(&m["name"])?;
    if name.is_empty()
        || name.len() > NAME_BYTES
        || !name
            .bytes()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'-')
    {
        return Err(Refusal::Shape);
    }
    let f = object(&m["frame"], &["writes", "effects", "private_locals"])?;
    let bounds = object(&m["bounds"], &["steps", "template_locals"])?;
    let mut spans = Vec::new();
    for s in array(&m["source_spans"])? {
        let s = object(s, &["original_sha256", "start", "end"])?;
        spans.push(Span {
            original_sha256: digest(&s["original_sha256"])?,
            start: index(&s["start"])?,
            end: index(&s["end"])?,
        });
    }
    Ok(Entry {
        name: name.into(),
        parameters: domains(&m["parameters"])?,
        results: domains(&m["results"])?,
        body: array(&m["body"])?
            .iter()
            .map(|v| term(v, short))
            .collect::<Result<_, _>>()?,
        roots: array(&m["roots"])?
            .iter()
            .map(short)
            .collect::<Result<_, _>>()?,
        frame: Frame {
            writes: strings(&f["writes"])?,
            effects: strings(&f["effects"])?,
            private_locals: strings(&f["private_locals"])?,
        },
        steps: index(&bounds["steps"])?,
        template_locals: index(&bounds["template_locals"])?,
        spans,
        witnesses: array(&m["witnesses"])?
            .iter()
            .map(|v| array(v)?.iter().map(integer).collect())
            .collect::<Result<_, _>>()?,
    })
}

pub(crate) struct Parsed {
    pub(crate) package: Package,
    pub(crate) original_sha256: String,
    value: Value,
}
pub(crate) fn parse(bytes: &[u8]) -> Result<Parsed, Refusal> {
    preflight(bytes)?;
    let Unique(value) = serde_json::from_slice(bytes).map_err(|_| Refusal::Malformed)?;
    let m = object(
        &value,
        &[
            "schema",
            "profile",
            "original_sha256",
            "inputs",
            "outputs",
            "entries",
            "surface",
            "roots",
            "bounds",
        ],
    )?;
    if string(&m["schema"])? != SCHEMA {
        return Err(Refusal::Malformed);
    }
    let bounds = object(&m["bounds"], &["nodes", "bytes"])?;
    let mut surface = Vec::new();
    for v in array(&m["surface"])? {
        if v.is_object() {
            let m = object(v, &["call", "arguments"])?;
            surface.push(Instruction::Call {
                entry: short(&m["call"])?,
                arguments: array(&m["arguments"])?
                    .iter()
                    .map(port)
                    .collect::<Result<_, _>>()?,
            });
        } else {
            surface.push(Instruction::Primitive(term(v, port)?));
        }
    }
    let package = Package {
        profile: string(&m["profile"])?.into(),
        inputs: domains(&m["inputs"])?,
        outputs: domains(&m["outputs"])?,
        entries: array(&m["entries"])?
            .iter()
            .map(entry)
            .collect::<Result<_, _>>()?,
        surface,
        roots: array(&m["roots"])?
            .iter()
            .map(port)
            .collect::<Result<_, _>>()?,
        node_bound: index(&bounds["nodes"])?,
        byte_bound: index(&bounds["bytes"])?,
    };
    let original_sha256 = digest(&m["original_sha256"])?;
    Ok(Parsed {
        package,
        original_sha256,
        value,
    })
}

fn term_json<R>(t: &Term<R>, f: impl Fn(&R) -> Value) -> Value {
    match t {
        Term::Input(a) => json!(["Input", a]),
        Term::Int(a) => json!(["Int", a.to_string()]),
        Term::Bool(a) => json!(["Bool", a]),
        Term::Add(a, b) => json!(["Add", f(a), f(b)]),
        Term::Sub(a, b) => json!(["Sub", f(a), f(b)]),
        Term::Eq(a, b) => json!(["Eq", f(a), f(b)]),
        Term::Lt(a, b) => json!(["Lt", f(a), f(b)]),
        Term::And(a, b) => json!(["And", f(a), f(b)]),
        Term::Not(a) => json!(["Not", f(a)]),
        Term::Select(c, a, b) => json!(["Select", f(c), f(a), f(b)]),
    }
}
pub(crate) fn entry_json(e: &Entry) -> Value {
    json!({"name":e.name,"profile":PROFILE,"parameters":domains_json(&e.parameters),"results":domains_json(&e.results),
        "precondition":"parameter-domains","body":e.body.iter().map(|t|term_json(t,|r|json!(r))).collect::<Vec<_>>(),
        "roots":e.roots,"frame":{"writes":e.frame.writes,"effects":e.frame.effects,"private_locals":e.frame.private_locals},
        "bounds":{"steps":e.steps,"template_locals":e.template_locals},"witnesses":e.witnesses.iter().map(|w|values_json(w)).collect::<Vec<_>>(),
        "source_spans":e.spans.iter().map(|s|json!({"original_sha256":s.original_sha256,"start":s.start,"end":s.end})).collect::<Vec<_>>(),
        "checker":CHECKER,"expander":EXPANDER})
}
pub(crate) fn package_json(p: &Package, original: &[u8]) -> Value {
    let port = |r: &Port| json!([r.0, r.1]);
    json!({"schema":SCHEMA,"profile":p.profile,"original_sha256":sha256_hex(original),
        "inputs":domains_json(&p.inputs),"outputs":domains_json(&p.outputs),"entries":p.entries.iter().map(entry_json).collect::<Vec<_>>(),
        "surface":p.surface.iter().map(|i|match i {Instruction::Primitive(t)=>term_json(t,port),
            Instruction::Call{entry,arguments}=>json!({"call":entry,"arguments":arguments.iter().map(port).collect::<Vec<_>>()})}).collect::<Vec<_>>(),
        "roots":p.roots.iter().map(port).collect::<Vec<_>>(),"bounds":{"nodes":p.node_bound,"bytes":p.byte_bound}})
}
fn identities() -> Result<Value, Refusal> {
    let evaluator = zeno_fcis_synthesis::finite_runtime::evaluator_hash()
        .map_err(|_| Refusal::IdentityMismatch)?;
    Ok(
        json!({"checker":CHECKER,"expander":EXPANDER,"execution":V2_EXECUTION_PROFILE,
        "checker_source":sha256_hex(include_bytes!("transform_macros.rs")),
        "receipt_helpers_source":sha256_hex(include_bytes!("transform.rs")),
        "expander_source":sha256_hex(kernel::SOURCE),"evaluator":evaluator.to_string(),
        "dependency_lock":sha256_hex(include_bytes!("../source-snapshots/repository/Cargo.lock.txt"))}),
    )
}

/// Native observation with the expanded failing instruction and its source map.
/// Budget failure precedes that instruction; arithmetic failure has charged it.
pub(crate) fn observe(checked: &CheckedExpansion, input: &[i128], steps: u64) -> Value {
    let (result, usage) = checked
        .program()
        .execute_v2(input, v2_zero_limits().with_limit(V2Resource::Step, steps))
        .into_parts();
    let used = usage.used(V2Resource::Step);
    let (stage, index) = match &result {
        Ok(_) => ("output", None),
        Err(V2ExecutionFailure::InputDomain) => ("input", None),
        Err(V2ExecutionFailure::OutputDomain) => ("output", None),
        Err(V2ExecutionFailure::Budget(_)) => ("instruction", Some(used as usize)),
        Err(_) => ("instruction", used.checked_sub(1).map(|n| n as usize)),
    };
    let failure=index.and_then(|i|checked.program().nodes().get(i).map(|op|(i,op))).map(|(i,op)|{
        let s=&checked.mapping()[i];
        json!({"expanded_index":i,"operation":format!("{op:?}"),"surface":s.surface,"entry":s.entry,"body":s.body})
    });
    json!({"input":values_json(input),"step_limit":steps,"steps":used,"stage":stage,"failure":failure,
        "result":match result {Ok(v)=>json!({"output":values_json(&v)}),Err(e)=>json!({"refused":format!("{e:?}")})}})
}

pub(crate) struct Checked {
    pub(crate) expansion: CheckedExpansion,
    receipt: Vec<u8>,
}
impl Checked {
    pub(crate) fn receipt(&self) -> &[u8] {
        &self.receipt
    }
}
/// Receipt creation is downstream of all obligations and canonical identity.
pub(crate) fn check(
    original: &[u8],
    bytes: &[u8],
    selected_entry: Option<usize>,
) -> Result<Checked, Refusal> {
    let (parsed, checked) = admit(original, bytes)?;
    let identities = identities()?;
    let mut entries = Vec::new();
    for (i, (e, witnesses)) in parsed
        .package
        .entries
        .iter()
        .zip(checked.witnesses())
        .enumerate()
    {
        let definition = &parsed.value["entries"][i];
        entries.push(json!({"schema":RECEIPT_SCHEMA,"kind":"entry","authority":"none","profile":PROFILE,
            "package_sha256":sha256_hex(bytes),"original_sha256":sha256_hex(original),"expanded_sha256":sha256_hex(checked.bytes()),
            "identities":identities,"entry_sha256":sha256_hex(canonical_json(definition).as_bytes()),"definition":definition,
            "bounds":{"body_steps":e.body.len(),"template_values":e.body.len(),"witness_input_steps":e.parameters.len(),
                "witness_evaluator_values":e.body.len()+e.parameters.len(),"witness_evaluator_outputs":e.results.len(),"external_writes":0},
            "witnesses":witnesses.iter().map(|w|json!({"input":values_json(&w.input),"output":values_json(&w.output),"steps":w.steps})).collect::<Vec<_>>() }));
    }
    let receipt = if let Some(i) = selected_entry {
        entries.get(i).ok_or(Refusal::Reference)?.clone()
    } else {
        let input = crate::transform::first_tuple(checked.program().inputs());
        json!({"schema":RECEIPT_SCHEMA,"kind":"use","authority":"none","claim":"exact-ordered-canonical-expansion",
            "identities":identities,"profile":PROFILE,"package_sha256":sha256_hex(bytes),"original_sha256":sha256_hex(original),
            "expanded_sha256":sha256_hex(checked.bytes()),"package":parsed.value,"entries":entries,
            "bounds":{"expanded_nodes":checked.program().nodes().len(),"encoded_bytes":checked.bytes().len(),
                "surface_nodes":parsed.package.surface.len(),"port_map_slots":parsed.package.surface.len()*MAX_PORTS,
                "range_map_slots":parsed.package.surface.len()*MAX_PORTS,"source_map_records":checked.mapping().len(),
                "template_map_slots":MAX_PORTS+MAX_BODY,"evaluator_values":checked.program().nodes().len(),
                "evaluator_outputs":checked.program().outputs().len(),"steps":checked.program().nodes().len(),"external_writes":0},
            "source_mapping":checked.mapping().iter().map(|s|json!({"surface":s.surface,"entry":s.entry,"body":s.body})).collect::<Vec<_>>(),
            "witness":observe(&checked,&input,checked.program().nodes().len() as u64)})
    };
    let receipt = canonical_json(&receipt).into_bytes();
    if receipt.len() > RECEIPT_BYTES {
        return Err(Refusal::ExpansionLimit);
    }
    Ok(Checked {
        expansion: checked,
        receipt,
    })
}

/// Shared production admission seam; stress tests need not serialize a receipt
/// to exercise exactly the same bounded parsing, obligations and identity gate.
fn admit(original: &[u8], bytes: &[u8]) -> Result<(Parsed, CheckedExpansion), Refusal> {
    let parsed = parse(bytes)?;
    if parsed.original_sha256 != sha256_hex(original) {
        return Err(Refusal::IdentityMismatch);
    }
    let checked = kernel::check(original, &parsed.package)?;
    Ok((parsed, checked))
}
pub(crate) fn replay(
    original: &[u8],
    package: &[u8],
    receipt: &[u8],
    entry: Option<usize>,
) -> Result<Checked, Refusal> {
    if receipt.len() > RECEIPT_BYTES {
        return Err(Refusal::ExpansionLimit);
    }
    let checked = check(original, package, entry)?;
    if checked.receipt() != receipt {
        return Err(Refusal::IdentityMismatch);
    }
    Ok(checked)
}

#[cfg(test)]
#[path = "transform_macros_tests.rs"]
mod tests;
