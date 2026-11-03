"""Train a layered two-input-table move proposer for tic-tac-toe, both sides.

Method follows the paper's Section 3 and 7: each table holds 16 logits; softmax weights average the 16 two-input
functions; wires are random and fixed; the last layer splits into nine equal vote groups, one per cell; the loss is
-log of the probability mass softmax(scores / tau) puts on the optimal moves; Adam, learning rate 0.05. Freezing
keeps each table's most likely function. The input is mover-relative, so one network plays X and O:
bits 0-8 = the mover's stones, 9-17 = the opponent's stones, 18-26 = empty cells.

Each function f_i is linear in the basis (1, a, b, ab), so a table computes c0 + c1 a + c2 b + c3 ab with the
coefficients averaged under the softmax weights; this equals the weighted average of the 16 functions.

Usage: python3 train.py WIDTHS(comma) EPOCHS SEED OUT_JSON [TAU]
"""
import json
import os
import sys
import time

import torch

import ttt

widths = [int(w) for w in sys.argv[1].split(",")]
epochs, seed, out = int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
tau = float(sys.argv[5]) if len(sys.argv) > 5 else 8.0
assert widths[-1] % 9 == 0, "last layer must split into nine vote groups"
torch.manual_seed(seed)
# CPU by default; set ZENO_TABLES_DEVICE=cuda on a supported GPU.
dev = os.environ.get("ZENO_TABLES_DEVICE", "cpu")
torch.set_num_threads(int(os.environ.get("ZENO_TABLES_THREADS", "8")))


def table(i, a, b):
    return (i >> (3 - (2 * a + b))) & 1


# basis coefficients of the 16 functions (Table 1 numbering)
COEF = torch.tensor([[table(i, 0, 0), table(i, 1, 0) - table(i, 0, 0), table(i, 0, 1) - table(i, 0, 0),
                      table(i, 1, 1) - table(i, 1, 0) - table(i, 0, 1) + table(i, 0, 0)] for i in range(16)],
                    dtype=torch.float32, device=dev)


def encode(mine, theirs):
    return [(mine >> c) & 1 for c in range(9)] + [(theirs >> c) & 1 for c in range(9)] + \
           [1 - (((mine | theirs) >> c) & 1) for c in range(9)]


pos = sorted(ttt.positions())
X = torch.tensor([encode(*p) for p in pos], dtype=torch.float32, device=dev)
OPT = torch.zeros(len(pos), 9, dtype=torch.bool, device=dev)
for k, p in enumerate(pos):
    for c in ttt.optimal_moves(*p):
        OPT[k, c] = True

wires, logits = [], []
prev = 27
for w in widths:
    wires.append(torch.randint(0, prev, (w, 2), device=dev))
    logits.append(torch.randn(w, 16, device=dev, requires_grad=True))
    prev = w
opt = torch.optim.Adam(logits, lr=0.05)
group = widths[-1] // 9


def forward(x, frozen=False):
    for wi, th in zip(wires, logits):
        a, b = x[:, wi[:, 0]], x[:, wi[:, 1]]
        p = torch.nn.functional.one_hot(th.argmax(1), 16).float() if frozen else torch.softmax(th, 1)
        c = p @ COEF
        x = c[:, 0] + c[:, 1] * a + c[:, 2] * b + c[:, 3] * a * b
    return x.view(x.shape[0], 9, group).sum(2)


started = time.monotonic()
batch = 256
for epoch in range(epochs):
    perm = torch.randperm(len(pos), device=dev)
    for s in range(0, len(pos), batch):
        idx = perm[s:s + batch]
        logp = torch.log_softmax(forward(X[idx]) / tau, 1)
        loss = -torch.logsumexp(logp.masked_fill(~OPT[idx], float("-inf")), 1).mean()
        opt.zero_grad()
        loss.backward()
        opt.step()
train_s = time.monotonic() - started

with torch.no_grad():
    scores = forward(X, frozen=True)
proposal = {p: int(scores[k].argmax()) for k, p in enumerate(pos)}   # argmax returns the lowest index on ties
model = {"format": "layered-tables-ttt/1", "encoding": "mover-relative: 0-8 mine, 9-17 theirs, 18-26 empty",
         "widths": widths, "groups": 9, "tau": tau, "epochs": epochs, "seed": seed, "train_seconds": round(train_s, 1),
         "layers": [{"tables": th.argmax(1).tolist(), "wires": wi.tolist()} for wi, th in zip(wires, logits)]}
alone = lambda m, t: proposal[(m, t)]
guarded = lambda m, t: ttt.guard(m, t, 1 << proposal[(m, t)])
model["analysis"] = {name: [ttt.analyse(pol, side) for side in "XO"] for name, pol in
                     [("alone", alone), ("guarded", guarded)]}
json.dump(model, open(out, "w"))
print(json.dumps({"tables": sum(widths), "widths": widths, "train_s": model["train_seconds"],
                  **{k: [(a["side"], a["optimal_pct"], a["illegal_pct"], a["vs_random_pct"], a["worst_case"])
                         for a in v] for k, v in model["analysis"].items()}}))
