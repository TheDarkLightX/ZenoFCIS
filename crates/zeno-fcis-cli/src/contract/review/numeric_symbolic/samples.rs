//! Reproducible guard inputs; sampling never proves a law.
use super::*;
use crate::contract::model::InputLeaf;
pub(super) const SEED: u128 = 0x98e527a4d63b190f;
pub(super) const RANDOM: usize = 64;
fn add(v: &mut Vec<Atom<'static>>, a: Atom<'static>) {
    if !v.contains(&a) {
        v.push(a)
    }
}
fn boundaries(d: &ScalarDomain) -> Vec<Atom<'static>> {
    let mut out = Vec::new();
    match d {
        ScalarDomain::Bool => out.extend([Atom::Bool(false), Atom::Bool(true)]),
        ScalarDomain::Int { min, max } => {
            for n in [
                *min,
                min.saturating_add(1),
                *max,
                max.saturating_sub(1),
                -1,
                0,
                1,
            ] {
                if *min <= n && n <= *max {
                    add(&mut out, Atom::I128(n));
                }
            }
            for p in [63, 64, 100, 126] {
                for delta in [-1, 0, 1] {
                    for n in [(1i128 << p) + delta, -(1i128 << p) + delta] {
                        if *min <= n && n <= *max {
                            add(&mut out, Atom::I128(n));
                        }
                    }
                }
            }
        }
        ScalarDomain::Unsigned { min, max } => {
            for n in [
                *min,
                min.saturating_add(1),
                *max,
                max.saturating_sub(1),
                0,
                1,
            ] {
                if *min <= n && n <= *max {
                    add(&mut out, Atom::U128(n));
                }
            }
            for p in [63, 64, 100, 127] {
                for n in [(1u128 << p) - 1, 1u128 << p, (1u128 << p) + 1] {
                    if *min <= n && n <= *max {
                        add(&mut out, Atom::U128(n));
                    }
                }
            }
        }
    }
    out
}
fn next(seed: &mut u128) -> u128 {
    *seed ^= *seed << 23;
    *seed ^= *seed >> 17;
    *seed ^= *seed << 26;
    *seed
}
fn random(d: &ScalarDomain, seed: &mut u128) -> Atom<'static> {
    let r = next(seed);
    match d {
        ScalarDomain::Bool => Atom::Bool(r & 1 != 0),
        ScalarDomain::Int { min, max } => {
            let width = min.abs_diff(*max);
            let off = if width == u128::MAX {
                r
            } else {
                r % (width + 1)
            };
            Atom::I128(min.wrapping_add(off as i128))
        }
        ScalarDomain::Unsigned { min, max } => {
            let width = max - min;
            Atom::U128(
                min + if width == u128::MAX {
                    r
                } else {
                    r % (width + 1)
                },
            )
        }
    }
}
fn push(
    rows: &mut Vec<Vec<Atom<'static>>>,
    row: Vec<Atom<'static>>,
    max_rows: usize,
) -> Result<(), ContractError> {
    if rows.len() >= max_rows {
        return Err(error("encoding guard exceeds selected sample allowance"));
    }
    rows.push(row);
    Ok(())
}

pub(super) fn rows(c: &Contract<'_>) -> Result<Vec<Vec<Atom<'static>>>, ContractError> {
    let max_rows = crate::loop_input_limits::current()
        .numeric_guard_samples
        .get();
    let mut cols: Vec<Vec<Atom<'static>>> = c.input_domains.iter().map(boundaries).collect();
    for (i, col) in cols.iter_mut().enumerate() {
        if let InputLeaf::Sum { variants, .. } = unsigned::input_leaf(c, i) {
            *col = variants.iter().map(|v| Atom::I128((*v).into())).collect();
        }
    }
    if cols.iter().any(Vec::is_empty) {
        return Err(error("no guard values for input"));
    }
    let mut commands = vec![Vec::<(usize, Atom<'static>)>::new()];
    for (i, (s, _)) in c.bindings.iter().enumerate() {
        if *s != Source::Command || !matches!(unsigned::input_leaf(c, i), InputLeaf::Sum { .. }) {
            continue;
        }
        let mut next = Vec::new();
        for row in commands {
            for v in &cols[i] {
                let mut row = row.clone();
                row.push((i, *v));
                next.push(row);
            }
        }
        if next.len() > 256 {
            return Err(error("more than 256 command variants in encoding guard"));
        }
        commands = next;
    }
    let mut rows = Vec::new();
    let mut seed = SEED;
    for command in commands {
        let mut base: Vec<_> = cols.iter().map(|v| v[0]).collect();
        for (i, v) in &command {
            base[*i] = *v;
        }
        push(&mut rows, base.clone(), max_rows)?;
        // Every edge individually, plus paired extrema to expose overflow of
        // two variable operands rather than only constant arithmetic.
        for (i, col) in cols.iter().enumerate() {
            if command.iter().any(|(at, _)| *at == i) {
                continue;
            }
            for v in col {
                let mut row = base.clone();
                row[i] = *v;
                push(&mut rows, row, max_rows)?;
            }
            for j in 0..i {
                if command.iter().any(|(at, _)| *at == j) {
                    continue;
                }
                for v in col.iter().take(4) {
                    for w in cols[j].iter().take(4) {
                        let mut row = base.clone();
                        row[i] = *v;
                        row[j] = *w;
                        push(&mut rows, row, max_rows)?;
                    }
                }
            }
        }
        let mut genesis = base.clone();
        for (i, ((source, id), d)) in c.bindings.iter().zip(&c.input_domains).enumerate() {
            if *source == Source::State
                && let Some((_, a)) = c.genesis.iter().find(|(field, _)| Some(*field) == *id)
            {
                genesis[i] = match a {
                    crate::contract::graph::Atom::Bool(b) => Atom::Bool(*b),
                    crate::contract::graph::Atom::I128(n) => Atom::I128(*n),
                    crate::contract::graph::Atom::U128(n) => Atom::U128(*n),
                    crate::contract::graph::Atom::Sum { variant, .. } => {
                        Atom::I128((*variant).into())
                    }
                    _ => random(d, &mut seed),
                };
            }
        }
        push(&mut rows, genesis, max_rows)?;
        for _ in 0..RANDOM {
            let mut row: Vec<_> = c
                .input_domains
                .iter()
                .enumerate()
                .map(|(i, d)| {
                    if matches!(unsigned::input_leaf(c, i), InputLeaf::Sum { .. }) {
                        cols[i][(next(&mut seed) % cols[i].len() as u128) as usize]
                    } else {
                        random(d, &mut seed)
                    }
                })
                .collect();
            for (i, v) in &command {
                row[*i] = *v;
            }
            push(&mut rows, row, max_rows)?;
        }
    }
    Ok(rows)
}

#[cfg(test)]
mod caps_sweep {
    use super::*;
    #[test]
    fn advisory_measurement_requires_a_positive_count() {
        for invalid in [None, Some(""), Some("zero"), Some("0")] {
            assert_eq!(
                guard_row_count(invalid),
                Err("CAPS_SWEEP_COUNT must be a positive integer")
            );
        }
        assert_eq!(guard_row_count(Some("2")), Ok(2));
    }

    #[test]
    fn advisory_row_budget_refuses_before_an_extra_allocation() {
        let mut rows = Vec::new();
        assert!(push(&mut rows, vec![Atom::Bool(true)], 1).is_ok());
        assert!(push(&mut rows, vec![Atom::Bool(false)], 1).is_err());
        assert_eq!(rows.len(), 1);
    }

    fn guard_row_count(value: Option<&str>) -> Result<usize, &'static str> {
        value
            .and_then(|value| value.parse::<std::num::NonZeroUsize>().ok())
            .map(std::num::NonZeroUsize::get)
            .ok_or("CAPS_SWEEP_COUNT must be a positive integer")
    }

    #[test]
    #[ignore = "advisory row allocation cost only; no solver verdict"]
    fn measure_guard_rows() -> Result<(), &'static str> {
        let count = guard_row_count(std::env::var("CAPS_SWEEP_COUNT").ok().as_deref())?;
        let mut rows = Vec::new();
        let began = std::time::Instant::now();
        for _ in 0..count {
            push(&mut rows, vec![Atom::Bool(true)], count)
                .map_err(|_| "guard allocation exceeded CAPS_SWEEP_COUNT")?;
        }
        assert_eq!(rows.len(), count);
        assert!(push(&mut rows, vec![Atom::Bool(true)], count).is_err());
        println!(
            "CAPS_MEASURE {{\"case\":\"guard-row-storage-only\",\"items\":{count},\"seconds\":{}}}",
            began.elapsed().as_secs_f64()
        );
        Ok(())
    }
}
