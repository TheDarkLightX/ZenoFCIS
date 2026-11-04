//! Checked singleton-payload lowering to the existing scalar tag profile.
//!
//! An integer payload with domain [k,k] has exactly one value. Erasing it is
//! invertible: the unchanged variant ID selects k. No defaulting, truncation
//! or choice of one value from a larger domain is admitted. Multi-valued and
//! compound payloads need a separate checked representation.

use super::{ContractError, Form, Leaf, PayloadValue, Type};
use std::collections::BTreeMap;
use zeno_fcis_codec::CommitmentHasher;
use zeno_fcis_spec::{ProjectSpec, TypeKind};

pub(super) fn singleton(
    project: &ProjectSpec,
    bindings: &BTreeMap<u32, Leaf>,
    id: u32,
) -> Result<(u32, PayloadValue), ContractError> {
    let refuse = || {
        ContractError::new(
            format!("project.zeno payload type {id}"),
            "PayloadDomainUnsupported: tag lowering requires an integer with exactly one value",
        )
    };
    let declared = project
        .types()
        .iter()
        .find(|item| item.id().get() == id)
        .ok_or_else(refuse)?;
    if declared.kind() == TypeKind::U128 {
        return match declared.unsigned_range() {
            Some((min, max)) if min == max => Ok((id, PayloadValue::Unsigned(min))),
            _ => Err(refuse()),
        };
    }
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
        Some((min, max)) if min == max => Ok((id, PayloadValue::Signed(min))),
        _ => Err(refuse()),
    }
}

/// Only checked payload references disappear from runtime values. Keep the
/// existing unsigned admission for every root, record or channel use, and for
/// an unused unsigned declaration that has no checked lowering at all.
pub(super) fn unsigned_is_erased(declarations: &super::Declarations, id: u32) -> bool {
    !super::ROOTS.iter().any(|(_, root)| *root == id)
        && !declarations
            .channels
            .iter()
            .any(|channel| channel.destination == id || channel.payload == id)
        && !declarations
            .types
            .values()
            .any(|declared| match &declared.form {
                Form::Record(fields) => fields.iter().any(|field| field.type_id == id),
                _ => false,
            })
        && declarations
            .types
            .values()
            .any(|declared| match &declared.form {
                Form::Sum(variants) => variants.iter().any(|variant| {
                    matches!(
                        variant.singleton_payload,
                        Some((payload, PayloadValue::Unsigned(_))) if payload == id
                    )
                }),
                _ => false,
            })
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
                Some((id, PayloadValue::Signed(value))) => {
                    bytes.push(1);
                    bytes.extend_from_slice(&id.to_be_bytes());
                    bytes.extend_from_slice(&value.to_be_bytes());
                }
                Some((id, PayloadValue::Unsigned(value))) => {
                    // Preserve the existing signed preimage. A distinct tag
                    // binds unsigned mathematical meaning, even for small k.
                    bytes.push(2);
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
        // Fixed names from the original signed lowering, before unsigned
        // support. Changing that preimage must not silently rebind old schemas.
        for (value, commitment) in [
            (
                i128::MIN,
                "affcbc966dcdcecb66792a9243d990a0f077a7ecf538f4c2cfe25d60bf83e12e",
            ),
            (
                -1,
                "0d07c265bb434cf87c44f4df10b6c6b46e84c3eeedb0b67e6ffa96516ffd497d",
            ),
            (
                0,
                "83ea37dc10ef590a4bea35effac7af189511765e280384475d1346e5c8528684",
            ),
            (
                1,
                "6b5168942a96422ead3b1c307d729b551f52fe9f1f206e9865f3d9253082de4a",
            ),
            (
                i128::MAX,
                "fe51e7f307b0f9b4a67b0aeeef6e9fcdf48cb922749d91208093f95cb3cfd9f1",
            ),
        ] {
            let range = format!("{value}..={value}");
            let lowered = read(&source(&range, true)).unwrap_or_else(|e| panic!("{e}"));
            assert_eq!(
                lowered.get(107).unwrap_or_else(|e| panic!("{e}")).name,
                format!("_SingletonPayloads_{commitment}")
            );
            let Form::Sum(variants) = &lowered.get(107).unwrap_or_else(|e| panic!("{e}")).form
            else {
                panic!("not a sum")
            };
            assert_eq!(variants[0].id, 150);
            assert_eq!(
                variants[0].singleton_payload,
                Some((109, PayloadValue::Signed(value)))
            );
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
    fn unsigned_singletons_preserve_full_width_and_cannot_alias_signed_payloads() {
        for value in [0, 1, i128::MAX as u128, 1_u128 << 127, u128::MAX] {
            let range = format!("{value}..={value}");
            let unsigned = source(&range, true).replace("type 109 int", "type 109 u128");
            let lowered = read(&unsigned).unwrap_or_else(|e| panic!("{e}"));
            assert!(
                !lowered.unsigned(),
                "erased payload is not a runtime U128 operand"
            );
            let Form::Sum(variants) = &lowered.get(107).unwrap_or_else(|e| panic!("{e}")).form
            else {
                panic!("not a sum")
            };
            assert_eq!(
                variants[0].singleton_payload,
                Some((109, PayloadValue::Unsigned(value)))
            );
            // Same 128 bits must not alias signed meaning, including MAX/-1
            // and the unsigned midpoint/signed minimum.
            let signed_value = value as i128;
            let signed = read(&source(&format!("{signed_value}..={signed_value}"), true))
                .unwrap_or_else(|e| panic!("{e}"));
            assert_ne!(
                lowered.get(107).unwrap_or_else(|e| panic!("{e}")).name,
                signed.get(107).unwrap_or_else(|e| panic!("{e}")).name
            );
            let tag =
                read(&unsigned.replace("variant 150 107 Inc 109;", "variant 150 107 Inc none;"))
                    .unwrap_or_else(|e| panic!("{e}"));
            assert_ne!(schema::encode(&lowered).ok(), schema::encode(&tag).ok());
            assert!(
                tag.unsigned(),
                "an unused U128 declaration retains typed admission"
            );
            let runtime = read(&format!("{unsigned}\nfield 131 102 retained 109;\n"))
                .unwrap_or_else(|e| panic!("{e}"));
            assert!(
                runtime.unsigned(),
                "a record use cannot hide behind payload erasure"
            );
            let channel_source = format!(
                "{unsigned}\ntype 103 destination Sink;\ntype 104 payload Message;\nfield 132 104 carried 109;\nchannel 300 retained destination 103 payload 104;\n"
            );
            let channel = Declarations::read(
                &channel_source,
                &BTreeMap::from([(108, Leaf::Bool), (103, Leaf::Text { min: 1, max: 1 })]),
            )
            .unwrap_or_else(|e| panic!("{e}"));
            assert!(
                channel.unsigned(),
                "a channel use cannot hide behind payload erasure"
            );
        }
        for range in ["0..=1", "0..=340282366920938463463374607431768211455"] {
            let error = read(&source(range, true).replace("type 109 int", "type 109 u128"))
                .err()
                .unwrap_or_else(|| panic!("multi-valued unsigned payload admitted"));
            assert!(error.reason().contains("PayloadDomainUnsupported"));
        }
        let mut bindings = BTreeMap::from([(108, Leaf::Bool)]);
        bindings.insert(109, Leaf::U128 { min: 0, max: 0 });
        assert!(
            Declarations::read(
                &source("1..=1", true).replace("type 109 int", "type 109 u128"),
                &bindings
            )
            .is_err(),
            "a binding cannot change the declared singleton"
        );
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
