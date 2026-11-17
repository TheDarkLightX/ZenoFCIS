# Profile-2 finite-state-machine templates

`finite state machine NAME;` names a ZAL model in the form of a finite state machine. Its controlled English header is `The finite state machine is NAME.` The old `machine NAME;` and `The machine is NAME.` remain aliases. Every renderer emits the new wording.

`param C in 1..;` declares an integer parameter with no upper endpoint. Its
controlled English reading is `Parameter C is an integer at least 1.` Parameter
names use an uppercase initial, in a distinct namespace from the concrete
profile's lowercase mutable variables, observations and labels. Their identifier
length follows the concrete profile. Parameters can occur as scalar range
endpoints, initial values, comparison terms and update terms. Temporal deadlines
remain literals. Template game objectives are refused by name; instantiate their
concrete declarations separately. The template profile does not extend profile 3.

Both readings parse through `behavior2.parse_template`; the returned immutable
value has profile `zal/finite-fsm-template/2`. Templates are not finite machines,
and unbound input to a verification tool is refused. Source bytes, statement
count, formula shape and literals use the existing profile bounds. Parsing also
admits the lower-endpoint instance. That admission checks well-formedness at one
binding and makes no assertion about any larger one. Each requested instance is
parsed anew, including range, configuration and input-product bounds. Thus a
mathematical declaration can be unbounded while this tool's instance checker
remains finite. No general family correctness or optimality follows.

From the repository root:

```sh
python3 -B integrations/zal/run.py render integrations/zal/examples/templates/bounded-counter.zal --to english
python3 -B integrations/zal/run.py instantiate integrations/zal/examples/templates/bounded-counter.zal --param C=5 --out /tmp/counter-five.zal
python3 -B integrations/zal/run.py check /tmp/counter-five.zal
```

`instantiate` requires a new output and every binding exactly once. It reports
`verification: not run`; it does not issue a pass. `Template.instantiate({'C': 5})`
returns the same concrete machine as substituting the integer into the declared
scalar positions, then using the ordinary parser. Complete identifier tokens are
substituted. Parameters cannot be updated or have a value after an event.
Symbolic and English rendering invert the same owned expression trees.

`wrong-only-at-five.zal` changes the bump guard to `count < C & C != 5`. It agrees
with the original for the four listed instances 1 through 4. The concrete C=5
comparison supplies a differing input. This is a control against extrapolation;
there is no Lean obligation or native family command added in this Python lane.
Any resulting verdict is finite checked on the declared domain.
