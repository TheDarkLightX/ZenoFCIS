# Finite shift examples

Results are finite checked on the declared domain. These cards state problems
and maps; the tool enumerates the answers. Cost and optimality are not claimed.

| Problem files | Form | Meaning |
|---|---|---|
| only-zero, zero-or-one, empty-at-one | witness-search (legacy default) | Valid witnesses in the named integer universe; empty means no witness. |
| trails4, connected-degree4, degree-only4 | witness-search (legacy default) | Only true can witness the graph property; negative graphs have no answer. |
| trails5-two-cases, degree-only5-two-cases | witness-search (legacy default) | The same witness meaning on two five-vertex cases. |
| signed-isqrt/signed_isqrt_source, unsigned_isqrt_target | witness-search (legacy default) | Signed/unsigned root witnesses; every declared input has a witness. Proposed by Gemini in review. |
| review/prob_2500 | witness-search (legacy default) | One integer witness on each of 2,500 instances. |
| decision/trails4, connected-degree4, trails5-two-cases, degree-only5-two-cases | explicit decision | Each input has the Boolean answer equal to its computed decision, including false. |

T1/T2/T3/identity and the original Euler/degree cards refer to the witness-search
problems above. T4 is a candidate list; T5 is intentionally refused for claiming
cost ranking. review/ contains named fault/admission controls, not passing
examples. Functional ZAL endpoints there require an accepting-output predicate
for an existence claim.

decision/euler4.json claims exact C1/C2 with nonvacuity and total transfer, even
for graphs whose answer is false. decision/degree5-control.json is refuted for C1:
ignoring connectivity gives a true decision where the trail decision is false.
The original witness-search Euler card claims exact C1/C2 without nonvacuity.
