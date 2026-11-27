//! Bounded deterministic proposals for three reviewed ordered representations.
//! Mining has no admission authority. Every returned package must pass the
//! separate exact-expansion checker; no algebraic rewrite is performed here.
use alloc::{
    collections::{BTreeMap, BTreeSet},
    string::String,
    vec,
    vec::Vec,
};
use zeno_fcis_synthesis::finite::checked_macros::{self as kernel, *};
use zeno_fcis_synthesis::finite::{Domain, PROFILE};

/// Default retained discovery corpus: the original sixteen development programs.
/// Caller cost, not a package or proof bound; use `discover_with_program_limit` to change it.
pub const DEFAULT_MAX_PROGRAMS: usize = 16;
/// Default opcode/operand visits for that corpus. Any positive work budget is admitted;
/// exhaustion returns Work without a partial package or acceptance claim.
pub const DEFAULT_MAX_WORK: u64 = 1_000_000;
/// Compatibility name for the default corpus allowance, not a format bound.
pub use DEFAULT_MAX_PROGRAMS as MAX_PROGRAMS;
/// Compatibility name for the default work allowance, not a hard upper ceiling.
pub use DEFAULT_MAX_WORK as MAX_WORK;
/// The reviewed library ships these three coherent operations, not arbitrary bundles.
const CURATED_ENTRIES: usize = 3;
/// Cross-program reuse means at least two distinct programs; this is the discovery criterion.
const MIN_PROGRAMS: usize = 2;

/// A bounded proposal run either completes or returns a reason, never partial output.
#[derive(Debug, Eq, PartialEq)]
pub enum Stop {
    /// Empty manifest, nonpositive cost, or caller-selected program count exceeded.
    Limit,
    /// A program does not belong to the supported scalar profile.
    Program,
    /// Work ran out before completing discovery.
    Work,
    /// The independent checker refused a proposed package.
    Check(Refusal),
}
/// Complete deterministic development measurement and untrusted proposals.
pub struct Discovery {
    /// The same ordered library is embedded in each package.
    pub entries: Vec<Entry>,
    /// Packages in supplied program order.
    pub packages: Vec<Package>,
    /// Actual visited opcodes and operands.
    pub work: u64,
    /// Distinct normalized candidate shapes, including uncurated bundles.
    pub candidates: usize,
    /// Number of calls per selected entry.
    pub uses: Vec<usize>,
    /// Number of distinct programs per selected entry.
    pub programs: Vec<usize>,
}
#[derive(Clone, Debug, Eq, PartialEq, Ord, PartialOrd)]
struct Shape {
    parameters: Vec<bool>,
    body: Vec<Term<u16>>,
    roots: Vec<u16>,
}
#[derive(Clone, Debug)]
struct Occurrence {
    program: usize,
    start: usize,
    end: usize,
    arguments: Vec<u16>,
}
struct Work {
    used: u64,
    limit: u64,
}
impl Work {
    fn visit(&mut self) -> Result<(), Stop> {
        if self.used >= self.limit {
            return Err(Stop::Work);
        }
        self.used += 1;
        Ok(())
    }
}
fn refs(t: &Term<u16>, work: &mut Work) -> Result<Vec<u16>, Stop> {
    work.visit()?;
    let mut refs = Vec::new();
    let mut exhausted = false;
    let _ = t.map(|r| {
        if work.visit().is_err() {
            exhausted = true;
            return Err(Refusal::ExpansionLimit);
        }
        refs.push(*r);
        Ok(*r)
    });
    if exhausted {
        return Err(Stop::Work);
    }
    Ok(refs)
}
fn window(
    terms: &[Term<u16>],
    kinds: &[bool],
    last: &[usize],
    start: usize,
    end: usize,
    work: &mut Work,
) -> Result<Option<(Shape, Vec<u16>)>, Stop> {
    let mut arguments = Vec::new();
    let mut body = Vec::new();
    for t in &terms[start..end] {
        let operands = refs(t, work)?;
        if matches!(t, Term::Input(_)) {
            return Ok(None);
        }
        for r in operands {
            if usize::from(r) < start && !arguments.contains(&r) {
                arguments.push(r);
            }
        }
        if arguments.len() > MAX_PORTS {
            return Ok(None);
        }
        body.push(
            t.map(|r| {
                Ok(if usize::from(*r) >= start {
                    (MAX_PORTS + usize::from(*r) - start) as u16
                } else {
                    arguments
                        .iter()
                        .position(|i| i == r)
                        .ok_or(Refusal::Reference)? as u16
                })
            })
            .map_err(Stop::Check)?,
        );
    }
    // Local placeholders are disjoint from the four possible external ports.
    let parameter_count = arguments.len();
    body = body
        .iter()
        .map(|t| {
            t.map(|r| {
                Ok(if usize::from(*r) >= MAX_PORTS {
                    *r - MAX_PORTS as u16 + parameter_count as u16
                } else {
                    *r
                })
            })
        })
        .collect::<Result<_, _>>()
        .map_err(Stop::Check)?;
    let roots = (start..end)
        .filter(|i| last[*i] >= end)
        .map(|i| (i - start) as u16)
        .collect::<Vec<_>>();
    if roots.is_empty() || roots.len() > MAX_PORTS {
        return Ok(None);
    }
    Ok(Some((
        Shape {
            parameters: arguments.iter().map(|i| kinds[usize::from(*i)]).collect(),
            body,
            roots,
        },
        arguments,
    )))
}
fn name(s: &Shape) -> Option<&'static str> {
    if s.parameters == [true, true]
        && s.body == [Term::Not(0), Term::Not(1), Term::And(2, 3), Term::Not(4)]
        && s.roots == [3]
    {
        Some("eager-or")
    } else if s.parameters == [false, false, true]
        && s.body == [Term::Eq(0, 1), Term::Not(3), Term::And(2, 4)]
        && s.roots == [2]
    {
        Some("guarded-inequality")
    } else if s.parameters == [false, false]
        && s.body == [Term::Add(0, 1), Term::Sub(0, 1)]
        && s.roots == [0, 1]
    {
        Some("ordered-sum-difference")
    } else {
        None
    }
}
fn available(rows: &[Occurrence], used: &[BTreeSet<usize>]) -> Vec<Occurrence> {
    let mut end = BTreeMap::new();
    rows.iter()
        .filter(|r| {
            if r.start < *end.get(&r.program).unwrap_or(&0)
                || (r.start..r.end).any(|i| used[r.program].contains(&i))
            {
                return false;
            }
            end.insert(r.program, r.end);
            true
        })
        .cloned()
        .collect()
}
fn distinct(rows: &[Occurrence]) -> usize {
    rows.iter()
        .map(|r| r.program)
        .collect::<BTreeSet<_>>()
        .len()
}

/// Enumerate all contiguous windows of two to eight instructions. Stable shape
/// ordering breaks score ties; program and node order break occurrence ties.
/// Identities are supplied only for provenance; the checker compares the bytes.
pub fn discover(originals: &[(&[u8], String)], limit: u64) -> Result<Discovery, Stop> {
    discover_with_program_limit(originals, limit, DEFAULT_MAX_PROGRAMS)
}

/// Discover with explicit positive storage and work costs. Package admission
/// and exact expansion remain governed by the unchanged version-1 checker.
pub fn discover_with_program_limit(
    originals: &[(&[u8], String)],
    limit: u64,
    max_programs: usize,
) -> Result<Discovery, Stop> {
    if originals.is_empty() || max_programs == 0 || originals.len() > max_programs || limit == 0 {
        return Err(Stop::Limit);
    }
    let mut work = Work { used: 0, limit };
    let mut programs = Vec::new();
    let mut all_terms = Vec::new();
    let mut candidates: BTreeMap<Shape, Vec<Occurrence>> = BTreeMap::new();
    for (program, (bytes, _)) in originals.iter().enumerate() {
        let p = zeno_fcis_synthesis::finite_runtime::import_program(bytes)
            .map_err(|_| Stop::Program)?;
        if p.profile() != PROFILE {
            return Err(Stop::Program);
        }
        let terms = p
            .nodes()
            .iter()
            .map(Term::from_op)
            .collect::<Result<Vec<_>, _>>()
            .map_err(Stop::Check)?;
        let mut ranges = Vec::new();
        let mut kinds = Vec::new();
        let mut last = vec![0; terms.len()];
        for (i, t) in terms.iter().enumerate() {
            for r in refs(t, &mut work)? {
                last[usize::from(r)] = i;
            }
            let d = range(t, p.inputs(), |r| {
                ranges
                    .get(usize::from(*r))
                    .copied()
                    .ok_or(Refusal::Reference)
            })
            .map_err(Stop::Check)?;
            ranges.push(d);
            kinds.push(matches!(d, Domain::Bool));
        }
        for r in p.roots() {
            work.visit()?;
            last[usize::from(*r)] = terms.len();
        }
        for start in 0..terms.len() {
            for size in MIN_BODY..=MAX_BODY.min(terms.len() - start) {
                let end = start + size;
                if let Some((shape, arguments)) =
                    window(&terms, &kinds, &last, start, end, &mut work)?
                {
                    candidates.entry(shape).or_default().push(Occurrence {
                        program,
                        start,
                        end,
                        arguments,
                    });
                }
            }
        }
        programs.push(p);
        all_terms.push(terms);
    }
    let candidate_count = candidates.len();
    let mut used = vec![BTreeSet::new(); programs.len()];
    let mut entries = Vec::new();
    let mut selected: Vec<(usize, Occurrence)> = Vec::new();
    let mut uses = Vec::new();
    let mut reuse = Vec::new();
    for _ in 0..CURATED_ENTRIES {
        // Rank by net saving. Curate the exact body, never just its opcode list.
        let mut best: Option<(usize, Shape, Vec<Occurrence>)> = None;
        for (shape, rows) in &candidates {
            if name(shape).is_none() {
                continue;
            }
            let rows = available(rows, &used);
            if distinct(&rows) < MIN_PROGRAMS {
                continue;
            }
            let gross = rows.len() * (shape.body.len() - 1);
            if gross <= shape.body.len() {
                continue;
            }
            let score = gross - shape.body.len();
            if best.as_ref().is_none_or(|b| score > b.0) {
                best = Some((score, shape.clone(), rows));
            }
        }
        let Some((_, shape, rows)) = best else {
            break;
        };
        let parameters = shape
            .parameters
            .iter()
            .map(|b| if *b { Domain::Bool } else { INT })
            .collect::<Vec<_>>();
        let mut ranges = parameters.clone();
        for t in &shape.body {
            let d = range(t, &[], |r| {
                ranges
                    .get(usize::from(*r))
                    .copied()
                    .ok_or(Refusal::Reference)
            })
            .map_err(Stop::Check)?;
            ranges.push(d);
        }
        let results = shape
            .roots
            .iter()
            .map(|r| {
                if matches!(ranges[parameters.len() + usize::from(*r)], Domain::Bool) {
                    Domain::Bool
                } else {
                    INT
                }
            })
            .collect();
        let spans = rows
            .iter()
            .map(|r| Span {
                original_sha256: originals[r.program].1.clone(),
                start: r.start,
                end: r.end,
            })
            .collect();
        let entry = Entry {
            name: name(&shape).ok_or(Stop::Program)?.into(),
            parameters,
            results,
            body: shape.body.clone(),
            roots: shape.roots.clone(),
            frame: Frame::default(),
            steps: shape.body.len(),
            template_locals: shape.body.len(),
            witnesses: vec![vec![0; shape.parameters.len()]],
            spans,
        };
        kernel::check_entry(&entry).map_err(Stop::Check)?;
        uses.push(rows.len());
        reuse.push(distinct(&rows));
        for row in rows {
            used[row.program].extend(row.start..row.end);
            selected.push((entries.len(), row));
        }
        entries.push(entry);
        candidates.remove(&shape);
    }
    let mut packages = Vec::new();
    for (i, p) in programs.iter().enumerate() {
        let rows = selected
            .iter()
            .filter(|(_, r)| r.program == i)
            .map(|(e, r)| (r.start, (*e, r)))
            .collect::<BTreeMap<_, _>>();
        let mut surface = Vec::new();
        let mut ports = BTreeMap::new();
        let mut n = 0;
        while n < p.nodes().len() {
            let si = surface.len() as u16;
            if let Some((entry, row)) = rows.get(&n) {
                let arguments = row
                    .arguments
                    .iter()
                    .map(|r| ports.get(r).copied().ok_or(Stop::Program))
                    .collect::<Result<_, _>>()?;
                surface.push(Instruction::Call {
                    entry: *entry as u16,
                    arguments,
                });
                for (port, r) in entries[*entry].roots.iter().enumerate() {
                    ports.insert((n + usize::from(*r)) as u16, Port(si, port as u16));
                }
                n = row.end;
            } else {
                let term = all_terms[i][n]
                    .map(|r| ports.get(r).copied().ok_or(Refusal::Reference))
                    .map_err(Stop::Check)?;
                surface.push(Instruction::Primitive(term));
                ports.insert(n as u16, Port(si, 0));
                n += 1;
            }
        }
        let roots = p
            .roots()
            .iter()
            .map(|r| ports.get(r).copied().ok_or(Stop::Program))
            .collect::<Result<_, _>>()?;
        let package = Package {
            profile: PROFILE.into(),
            inputs: p.inputs().to_vec(),
            outputs: p.outputs().to_vec(),
            entries: entries.clone(),
            surface,
            roots,
            node_bound: p.nodes().len(),
            byte_bound: originals[i].0.len(),
        };
        kernel::check(originals[i].0, &package).map_err(Stop::Check)?;
        packages.push(package);
    }
    Ok(Discovery {
        entries,
        packages,
        work: work.used,
        candidates: candidate_count,
        uses,
        programs: reuse,
    })
}

#[cfg(test)]
mod cost_tests {
    use super::*;
    use zeno_fcis_codec::CanonicalEncode;
    use zeno_fcis_synthesis::finite::{Op, Program};

    fn source() -> Vec<u8> {
        Program::try_new(vec![], vec![Domain::Bool], vec![Op::Bool(true)], vec![0])
            .unwrap_or_else(|error| panic!("{error:?}"))
            .value()
            .unwrap_or_else(|error| panic!("{error:?}"))
            .canonical_bytes()
            .unwrap_or_else(|error| panic!("{error:?}"))
    }

    #[test]
    fn positive_costs_refuse_before_program_intake_and_work_exhaustion_is_closed() {
        let bad = [(&b"malformed"[..], String::new())];
        for (work, programs) in [(0, 1), (1, 0)] {
            assert!(matches!(
                discover_with_program_limit(&bad, work, programs),
                Err(Stop::Limit)
            ));
        }
        let bytes = source();
        let originals = [(bytes.as_slice(), String::new())];
        let completed =
            discover(&originals, DEFAULT_MAX_WORK).unwrap_or_else(|error| panic!("{error:?}"));
        assert!(completed.work > 0);
        assert!(matches!(
            discover(&originals, completed.work - 1),
            Err(Stop::Work)
        ));
        let exact =
            discover(&originals, completed.work).unwrap_or_else(|error| panic!("{error:?}"));
        assert_eq!(exact.packages, completed.packages);
        // The previous default was an undocumented hard ceiling, even when
        // the actual discovery work was tiny.
        assert!(discover(&originals, DEFAULT_MAX_WORK + 1).is_ok());
    }

    #[test]
    fn caller_can_raise_the_corpus_cost_without_raising_package_admission() {
        let bytes = source();
        let originals = vec![(bytes.as_slice(), String::new()); DEFAULT_MAX_PROGRAMS + 1];
        assert!(matches!(
            discover(&originals, DEFAULT_MAX_WORK),
            Err(Stop::Limit)
        ));
        let completed = discover_with_program_limit(&originals, DEFAULT_MAX_WORK, originals.len())
            .unwrap_or_else(|error| panic!("{error:?}"));
        assert_eq!(completed.packages.len(), originals.len());
        for p in &completed.packages {
            assert_eq!(
                kernel::check(&bytes, p)
                    .unwrap_or_else(|error| panic!("{error:?}"))
                    .bytes(),
                bytes
            );
        }
    }
}
