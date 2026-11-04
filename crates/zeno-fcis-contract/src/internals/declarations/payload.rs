//! Checked singleton-payload lowering to the existing scalar tag profile.
//!
//! A signed payload with domain [k,k] has exactly one value. Erasing it is
//! invertible: the unchanged variant ID selects k. No defaulting, truncation
//! or choice of one value from a larger domain is admitted. Multi-valued and
//! compound payloads need a separate checked representation.

use super::{ContractError, Form, Leaf, Type};
use std::collections::BTreeMap;
use zeno_fcis_codec::CommitmentHasher;
use zeno_fcis_spec::{ProjectSpec, TypeKind};

pub(super) fn singleton(
    project: &ProjectSpec,
    bindings: &BTreeMap<u32, Leaf>,
    id: u32,
) -> Result<(u32, i128), ContractError> {
    let refuse = || {
        ContractError::new(
            format!("project.zeno payload type {id}"),
            "PayloadDomainUnsupported: tag lowering requires a signed integer with exactly one value",
        )
    };
    let declared = project
        .types()
        .iter()
        .find(|item| item.id().get() == id)
        .ok_or_else(refuse)?;
    if declared.kind() != TypeKind::Int || declared.unsigned_range().is_some() {
        return Err(refuse());
    }
    let bounds = declared
        .range()
        .map(|r| (r.min(), r.max()))
        .or_else(|| match bindings.get(&id) {
            Some(Leaf::I128 { min, max }) => Some((*min, *max)),
            _ => None,
        });
    match bounds {
        Some((min, max)) if min == max => Ok((id, min)),
        _ => Err(refuse()),
    }
}

/// Bind the lowering to the schema, including which alternatives have no
/// payload. Otherwise attaching/removing a constant payload could alias the
/// same schema and identity. The versioned preimage uses fixed-width fields.
pub(super) fn bind_names(types: &mut BTreeMap<u32, Type>) {
    for (owner, declared) in types {
        let Form::Sum(variants) = &declared.form else {
            continue;
        };
        if !variants.iter().any(|v| v.singleton_payload.is_some()) {
            continue;
        }
        let mut bytes = b"zeno-fcis/singleton-payload-lowering/1\0".to_vec();
        bytes.extend_from_slice(&(declared.name.len() as u64).to_be_bytes());
        bytes.extend_from_slice(declared.name.as_bytes());
        bytes.extend_from_slice(&owner.to_be_bytes());
        bytes.extend_from_slice(&(variants.len() as u64).to_be_bytes());
        for variant in variants {
            bytes.extend_from_slice(&variant.id.to_be_bytes());
            match variant.singleton_payload {
                None => bytes.push(0),
                Some((id, value)) => {
                    bytes.push(1);
                    bytes.extend_from_slice(&id.to_be_bytes());
                    bytes.extend_from_slice(&value.to_be_bytes());
                }
            }
        }
        let digest = zeno_fcis_crypto::RustCryptoSha256::hash(&bytes);
        let suffix: String = digest
            .as_bytes()
            .iter()
            .map(|b| format!("{b:02x}"))
            .collect();
        // 19 prefix bytes plus 64 hexadecimal bytes fit the existing schema
        // admission's 96-byte name limit, regardless of the original name.
        declared.name = format!("_SingletonPayloads_{suffix}");
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::internals::{declarations::Declarations, schema};

    fn source(range: &str, attached: bool) -> String {
        let mut source =
            include_str!("../../../../../examples/guide-counter/project.zeno").to_owned();
        source.push_str(&format!("\ntype 109 int IncrementPayload in {range};\n"));
        if attached {
            source = source.replace("variant 150 107 Inc none;", "variant 150 107 Inc 109;");
        }
        source
    }

    fn read(source: &str) -> Result<Declarations, ContractError> {
        Declarations::read(source, &BTreeMap::from([(108, Leaf::Bool)]))
    }

    #[test]
    fn singleton_lowering_retains_exact_domain_and_inverse_and_binds_attachment() {
        for value in [i128::MIN, -1, 0, 1, i128::MAX] {
            let range = format!("{value}..={value}");
            let lowered = read(&source(&range, true)).unwrap_or_else(|e| panic!("{e}"));
            let Form::Sum(variants) = &lowered.get(107).unwrap_or_else(|e| panic!("{e}")).form
            else {
                panic!("not a sum")
            };
            assert_eq!(variants[0].id, 150);
            assert_eq!(variants[0].singleton_payload, Some((109, value)));
            assert_eq!(variants[1].singleton_payload, None);
            let tag = read(&source(&range, false)).unwrap_or_else(|e| panic!("{e}"));
            assert_ne!(
                schema::encode(&lowered).ok(),
                schema::encode(&tag).ok(),
                "removing the payload must change the schema binding"
            );
        }
    }

    #[test]
    fn singleton_lowering_refuses_every_planted_non_singleton() {
        for range in [
            "0..=1",
            "-1..=0",
            "-170141183460469231731687303715884105728..=170141183460469231731687303715884105727",
        ] {
            let error = read(&source(range, true))
                .err()
                .unwrap_or_else(|| panic!("multi-valued payload admitted"));
            assert!(error.reason().contains("PayloadDomainUnsupported"));
        }
        let boolean = source("0..=0", true).replace(
            "type 109 int IncrementPayload in 0..=0;",
            "type 109 bool IncrementPayload;",
        );
        let error = read(&boolean)
            .err()
            .unwrap_or_else(|| panic!("Boolean payload admitted"));
        assert!(error.reason().contains("PayloadDomainUnsupported"));
    }

    #[test]
    fn singleton_lowering_refuses_a_forged_schema_name() {
        let lowered = read(&source("1..=1", true)).unwrap_or_else(|e| panic!("{e}"));
        let name = &lowered.get(107).unwrap_or_else(|e| panic!("{e}")).name;
        let forged = source("1..=1", false)
            .replace("type 107 data Action;", &format!("type 107 data {name};"));
        let error = read(&forged)
            .err()
            .unwrap_or_else(|| panic!("forged lowering admitted"));
        assert!(error.reason().contains("PayloadLoweringReservedName"));
    }
}
