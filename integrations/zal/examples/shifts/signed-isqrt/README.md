# Signed integer square root by sign symmetry

Proposed by Gemini in review.

These are witness-search problems. On -30..30 the source answers with the signed
integer square root; on 0..30 the target answers with its nonnegative root in
0..5. Both relations have an answer for every input. The encoder takes absolute
value; the decoder restores the input sign. The valid card requires exact C1/C2
and nonvacuity, so it claims total transfer. Results are finite checked on the
declared domain. The sign-forgetting decoder is a C1 countercontrol: input -30
and target answer 5 decode incorrectly to +5.

Use run.py shift-check on z2_symmetry_shift.json or z2_symmetry_bad_decoder.json,
or --candidates z2_symmetry_candidates.json. Supply --budget-work and a new --out.
