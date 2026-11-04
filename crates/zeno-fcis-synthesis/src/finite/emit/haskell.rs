//! Base-only, strictly sequenced Haskell for the admitted scalar IR.
use super::{Error, Hash32, Op, Program, RustCryptoSha256, TargetEmitter, TargetId};
use alloc::{format, string::String};
use core::fmt::Write;
use zeno_fcis_codec::CommitmentHasher;

/// Haskell module emitter with explicit i128 checks and ordered refusals.
pub struct HaskellEmitter;

const PRELUDE: &str = r#"module Transition (transition, Refusal(..)) where

-- Bool wires are Integer 0 or 1. Arithmetic carries the zero-based node index.
-- Arguments must be finite, fully defined lists of fully defined Integers.
-- This is the unmetered Program.evaluate ABI, not V2 execution or authority.
data Refusal = InputDomain | Arithmetic Int | OutputDomain deriving (Eq, Show)

i128Min, i128Max :: Integer
i128Min = -170141183460469231731687303715884105728
i128Max = 170141183460469231731687303715884105727

require :: Refusal -> Bool -> Either Refusal ()
require refusal valid = if valid then Right () else Left refusal

-- Forcing only the Either constructor would leave a successful payload lazy.
strictValue :: Integer -> Either Refusal Integer
strictValue value = value `seq` Right value

checkedI128 :: Int -> Integer -> Either Refusal Integer
checkedI128 node value
  | value < i128Min || value > i128Max = Left (Arithmetic node)
  | otherwise = strictValue value

boolValue :: Bool -> Integer
boolValue value = if value then 1 else 0

transition :: [Integer] -> Either Refusal [Integer]
"#;

impl TargetEmitter for HaskellEmitter {
    fn target(&self) -> TargetId {
        TargetId {
            language: "haskell",
            revision: 1,
            extension: "hs",
        }
    }

    fn identity(&self) -> Hash32 {
        RustCryptoSha256::hash_parts(&[
            super::identity("haskell").as_bytes(),
            include_bytes!("haskell.rs"),
        ])
    }

    fn abi(&self) -> &'static str {
        "Transition.transition :: [Integer] -> Either Refusal [Integer]; finite, fully defined \
         lists and Integers; Bool wires are 0 or 1; Left InputDomain, Arithmetic node \
         (zero-based first failing node), or OutputDomain; unmetered Program.evaluate semantics"
    }

    fn emit(&self, program: &Program) -> Result<String, Error> {
        let mut source = format!(
            "-- Generated from {}. Pure code; no commit authority.\n{PRELUDE}",
            program.profile()
        );
        let inputs = (0..program.inputs().len())
            .map(|i| format!("i{i}"))
            .collect::<alloc::vec::Vec<_>>()
            .join(", ");
        writeln!(source, "transition [{inputs}] = do").map_err(|_| Error::Invalid("format"))?;
        for (i, domain) in program.inputs().iter().enumerate() {
            let (min, max) = domain.bounds();
            writeln!(
                source,
                "  require InputDomain (({min}) <= i{i} && i{i} <= ({max}))"
            )
            .map_err(|_| Error::Invalid("format"))?;
        }
        for (i, op) in program.nodes().iter().enumerate() {
            let expression = match *op {
                Op::Input(a) => format!("i{a}"),
                Op::Int(a) => format!("({a})"),
                Op::Bool(a) => format!("{}", i128::from(a)),
                Op::Add(a, b) => format!("v{a} + v{b}"),
                Op::Sub(a, b) => format!("v{a} - v{b}"),
                Op::Mul(a, b) => format!("v{a} * v{b}"),
                Op::DivFloor(a, b) => format!("v{a} `div` v{b}"),
                Op::DivCeil(a, b) => format!("negate (negate v{a} `div` v{b})"),
                Op::MulDivFloor(a, b, d) | Op::SignedMulDivFloor(a, b, d) => {
                    format!("(v{a} * v{b}) `div` v{d}")
                }
                Op::MulDivCeil(a, b, d) => {
                    format!("negate (negate (v{a} * v{b}) `div` v{d})")
                }
                Op::ProductsGe(a, b) => format!(
                    "boolValue (v{} * v{} * v{} >= v{} * v{} * v{})",
                    a[0], a[1], a[2], b[0], b[1], b[2]
                ),
                Op::Eq(a, b) => format!("boolValue (v{a} == v{b})"),
                Op::Lt(a, b) => format!("boolValue (v{a} < v{b})"),
                Op::And(a, b) => format!("boolValue (v{a} == 1 && v{b} == 1)"),
                Op::Not(a) => format!("boolValue (v{a} == 0)"),
                Op::Select(c, a, b) => format!("if v{c} == 1 then v{a} else v{b}"),
            };
            let checked = matches!(
                op,
                Op::Add(..)
                    | Op::Sub(..)
                    | Op::Mul(..)
                    | Op::DivFloor(..)
                    | Op::DivCeil(..)
                    | Op::MulDivFloor(..)
                    | Op::MulDivCeil(..)
                    | Op::SignedMulDivFloor(..)
            );
            let value = if checked {
                format!("checkedI128 {i} ({expression})")
            } else {
                format!("strictValue ({expression})")
            };
            let invalid = match *op {
                Op::DivFloor(_, b) | Op::DivCeil(_, b) => Some(format!("v{b} == 0")),
                Op::SignedMulDivFloor(_, _, d) => Some(format!("v{d} <= 0")),
                Op::MulDivFloor(a, b, d) | Op::MulDivCeil(a, b, d) => {
                    Some(format!("v{a} < 0 || v{b} < 0 || v{d} <= 0"))
                }
                Op::ProductsGe(a, b) => Some(format!(
                    "v{} < 0 || v{} < 0 || v{} < 0 || v{} < 0 || v{} < 0 || v{} < 0",
                    a[0], a[1], a[2], b[0], b[1], b[2]
                )),
                _ => None,
            };
            let value = invalid.map_or_else(
                || value.clone(),
                |invalid| format!("if {invalid} then Left (Arithmetic {i}) else {value}"),
            );
            // Either's bind demands this node's refusal before the next node;
            // strictValue also forces successes, even dead/unselected nodes.
            writeln!(source, "  v{i} <- {value}").map_err(|_| Error::Invalid("format"))?;
        }
        for (domain, id) in program.outputs().iter().zip(program.roots()) {
            let (min, max) = domain.bounds();
            writeln!(
                source,
                "  require OutputDomain (({min}) <= v{id} && v{id} <= ({max}))"
            )
            .map_err(|_| Error::Invalid("format"))?;
        }
        let roots = program
            .roots()
            .iter()
            .map(|id| format!("v{id}"))
            .collect::<alloc::vec::Vec<_>>()
            .join(", ");
        writeln!(source, "  Right [{roots}]\ntransition _ = Left InputDomain")
            .map_err(|_| Error::Invalid("format"))?;
        Ok(source)
    }
}
