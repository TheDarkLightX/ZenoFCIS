# Zeno Tic Tac Toe

A tic-tac-toe player compiled by ZenoFCIS into one straight-line WebAssembly function. Finite checks cover both machine sides and all reachable boards.

## The journey

A person asks for a player that plays tic-tac-toe perfectly, as X or O, in a web page. ZenoFCIS trains a network of
two-input lookup tables on the optimal moves, compiles the network, a rule guard and the game rules into one
function, and checks that function on every possible game step. The page calls the function on each click and only
draws what it returns.

## What is built

- `model.json`: 14,400 two-input tables in four layers of 3,600, trained by `train.py` on all 4,520 positions in
  which a side is to move. The input is relative to the side to move: its stones, the opponent's stones, the empty
  cells (27 bits). The last layer splits into nine vote groups, one per cell; the proposal is the cell with the most
  votes, the lowest cell winning ties.
- `zeno_ttt.py`: the game step. Inputs: the X stones, the O stones, the human's move (one cell or none) and which
  side the machine plays. It rejects an illegal move, places the human's stone, detects a line or a full board, lets
  the network propose and the guard decide the machine's move, places it and detects the end again. The guard keeps
  a legal proposal unless it misses an immediate win or a needed block; otherwise it plays the first winning cell,
  else the first blocking cell, else the first empty cell.
- `tools/machine_code/tables.py`: the compiler. The step becomes one list of AND, OR, XOR and NOT operations on
  64-bit words (bit-slicing: bit l of every word belongs to example l), with constants folded, identical operations
  shared and unused tables dropped; 28,109 operations for this model. The same list is emitted as WebAssembly
  (453 KiB) and as x86-64 code for the profile-4 checker, and is evaluated on big integers for the checks.

## Finite checks

The player never loses, as X or as O, and every move it makes keeps the best result still available against perfect
play. The checks use the full reachable game domain below.

| Check | Command | Result |
|---|---|---|
| The compiled step on all 109,560 cases (5,478 reachable boards x 2 machine sides x 10 human inputs, illegal ones included) against an independent per-case reference of the rules and the network | `zeno_ttt.py` | 0 mismatches |
| The WebAssembly module, run by Node.js on the same cases, against the reference | `check_step.mjs`, `analyse_step.py` | 0 mismatches |
| The same module bytes, interpreted by `wasm_interp.js` instead of compiled, against the Node.js results | `check_interp.mjs` | 0 mismatches |
| Machine moves that do not keep the minimax value, over all 4,520 positions | `analyse_step.py` | 0 |
| Worst result from the empty board against every opponent, machine X / machine O | `analyse_step.py` | draw / draw |

The page builder refuses to build unless every row passes.

## Reproduce

```sh
cd examples/zeno-tic-tac-toe
python3 zeno_ttt.py model.json out          # builds out/zeno-step.wasm and out/cases.json; checks the compiled step
node check_step.mjs out                      # runs the module on every case (Node.js 18 or later)
python3 analyse_step.py model.json out       # compares, then analyses every game
python3 build_page.py model.json out out/zeno-tic-tac-toe.html
```

Training the model again (PyTorch; about nine minutes on eight CPU threads) and then the checks above:

```sh
python3 train.py 3600,3600,3600,3600 600 0 model.json
```

## Scope

- Trusted: the checking code (`ttt.py`, the reference in `zeno_ttt.py`, `analyse_step.py`), the WebAssembly engine,
  and the page's JavaScript, which only draws the board and passes clicks. Every finished game prints a record that
  replays through the same function.
- Not claimed: a formal proof of the x86-64 code. The profile-4 checker did not decide the whole compiled network in
  300 seconds; per-layer kernels without memory read-back are the planned route.
- Tic-tac-toe is solved: perfect play on both sides is a draw. The example shows a learned component carrying a
  complete check; the compiler and checks are the same for larger components.

## Lineage

Training follows differentiable logic gate networks (F. Petersen, C. Borgelt, H. Kuehne, O. Deussen, "Deep
Differentiable Logic Gate Networks", NeurIPS 2022): each table averages the sixteen two-input functions under softmax
weights and keeps the most likely one. Evaluating many examples at once with one bit per example is bit-slicing
(E. Biham, "A Fast New DES Implementation in Software", FSE 1997).
