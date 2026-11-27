//! Generated offline cost ladder. Run through heavy.lock, with no debug info.
use std::time::Instant;
use zeno_fcis_codec::CanonicalEncode;
use zeno_fcis_program_search::macros::{self, DEFAULT_MAX_WORK};
use zeno_fcis_synthesis::finite::{Domain, MAX_NODES, Op, Program};

fn main() -> Result<(), String> {
    // A full admitted graph with no curated shape: every discovery window is
    // visited, and no corpus-size-dependent provenance span cap intervenes.
    let nodes = std::iter::once(Op::Bool(true))
        .chain((1..MAX_NODES).map(|i| Op::Not((i - 1) as u16)))
        .collect();
    let p = Program::try_new(
        vec![],
        vec![Domain::Bool],
        nodes,
        vec![(MAX_NODES - 1) as u16],
    )
    .map_err(|error| format!("invalid cost fixture: {error:?}"))?;
    let value = p
        .value()
        .map_err(|error| format!("cost fixture value: {error}"))?;
    let bytes = value
        .canonical_bytes()
        .map_err(|error| format!("cannot encode the cost fixture: {error}"))?;
    println!("fixture_nodes={} fixture_bytes={}", MAX_NODES, bytes.len());
    for programs in [16, 64, 256] {
        let originals = vec![(bytes.as_slice(), String::new()); programs];
        let started = Instant::now();
        let result =
            macros::discover_with_program_limit(&originals, DEFAULT_MAX_WORK * 16, programs)
                .map_err(|reason| {
                    format!("discovery for {programs} programs stopped: {reason:?}")
                })?;
        println!(
            "programs={programs} work={} packages={} seconds={:.9}",
            result.work,
            result.packages.len(),
            started.elapsed().as_secs_f64()
        );
    }
    let originals = vec![(bytes.as_slice(), String::new()); 256];
    for work in [
        DEFAULT_MAX_WORK,
        DEFAULT_MAX_WORK * 4,
        DEFAULT_MAX_WORK * 16,
    ] {
        let started = Instant::now();
        let result = macros::discover_with_program_limit(&originals, work, originals.len());
        match result {
            Ok(r) => println!(
                "budget={work} actual_work={} packages={} status=complete seconds={:.9}",
                r.work,
                r.packages.len(),
                started.elapsed().as_secs_f64()
            ),
            Err(e) => println!(
                "budget={work} status={e:?} seconds={:.9}",
                started.elapsed().as_secs_f64()
            ),
        }
    }
    Ok(())
}
