# Neurons as an interpretable basis, in a model that plays Connect Four

Plan and pre-registration. Written 2026-11-18, before any model was trained.
Deviations from this plan are recorded as dated addenda at the bottom; the plan text above them is not edited.

## 1. Question

Goodfire's *Neurons as an Interpretable Basis* (Tigges et al., Nov 2026) argues that raw SwiGLU MLP neurons in a
large language model are a usable unit of analysis: they are functionally sparse, each pole (positive or negative
extreme) usually has one dominant mode, and natural-language descriptions of poles predict their activity. Those
claims were evaluated without ground truth: descriptions were scored by an LLM judge against text.

This project repeats the analysis in a setting where the true concepts are known. A small transformer with the
same MLP design (bias-free SwiGLU) is trained to play Connect Four from the raw move sequence. Every position can be
labelled exactly by a rules engine (threats, forced blocks, immediate wins, board cells), so we can ask:

- **Q1 Sparsity.** Is the model functionally sparse in the same way? How much of each neuron's activation range can
  be zeroed before play degrades?
- **Q2 Poles.** Do the positive and negative extremes of a neuron mean unrelated things?
- **Q3 Concepts.** What fraction of poles match a single ground-truth concept, and how well?
- **Q4 Modes.** For poles that do not, do their firings split into a small number of modes, and does one mode carry
  most of the causal damage?
- **Q5 Action.** Do the concept-matched poles cause the behaviour their concept implies (for example, does ablating a
  "must block column c" pole stop the model from blocking)?
- **Q6 Formation.** When during training does each concept get a neuron, relative to when the model starts acting on it?

The output is a reproducible repository and a blog post with a live, in-browser demo: play against the model and
watch which neurons fire, what they encode and what happens to the model's move when you switch them off.

## 2. Setup

### 2.1 Game engine and teacher
- C bitboard engine (`engine/c4.c`, loaded with `ctypes`): legal moves, play, win check, threat maps.
- Teacher: deterministic negamax with alpha-beta, transposition table and a threat-count leaf heuristic, searched to a
  fixed depth (no time limits, so output is identical on every machine). Exact wins and losses inside the horizon
  are scored as such.
- Policy target for each position: softmax over legal moves of teacher scores at temperature T.

### 2.2 Data
- Games are played by the teacher, sampling from its softmax, with the first k plies random for opening diversity.
- Splits are generated from disjoint seeds: train, validation, analysis (held out; all neuron analysis uses it).
- Every position also stores its concept labels (section 2.4) for the analysis split.

### 2.3 Model
- Decoder-only transformer over move tokens (7 column tokens + BOS), context 43.
- Planned size: 6 layers, d_model 256, 8 heads, SwiGLU MLP with d_ff 1024 (6,144 neurons), RMSNorm, learned
  positions, no biases. About 6M parameters, small enough to run in the browser.
- Loss: cross-entropy against the teacher's soft target at each position. Illegal moves are never in the target;
  the model must learn legality from the sequence.
- Checkpoints saved on a log-spaced schedule for Q6.
- Training is small enough for a single Apple-silicon laptop (MPS); a cloud GPU is only needed if the pilot shows
  the model needs to be larger.

### 2.4 Ground-truth concepts
Computed by the engine for the position after each token, from the perspective of the player to move:
- board cells: mine / theirs / empty for each of 42 cells; landing cell for each column; column full
- immediate win available in column c; opponent threatens to win in column c (must block)
- threat cells (a cell that would complete four) for each side, playable or not; odd/even-row threats
- double threat (two immediate wins) for each side; "poisoned" column (playing it lets the opponent win above)
- last move: column, whether it created a threat, whether it blocked one
- game phase (ply), teacher evaluation (winning / losing / level)

### 2.5 Neuron definitions (following the post)
- Activation of neuron n: a = SiLU(w_gate·x) × (w_up·x). Each neuron has two poles: positive and negative.
- Percentiles are per neuron over the analysis split. A pole "fires" above its p97 (positive) or below its p3
  (negative), matching the post's p97/3 convention; we also report p99/1.
- Quadrants: sign of gate pre-activation × sign of up projection.

## 3. Analyses and metrics

| Q | Method | Main metric |
|---|---|---|
| Q1 | Zero activations inside per-neuron percentile bands (P25–75, P10–90, P5–95, P3–97, P1–99), plus top-k per layer; random-k and bottom-k baselines | KL to the intact model; agreement with teacher's best move; win rate against the teacher |
| Q2 | Compare the concept profiles of the two poles of each neuron | correlation of concept associations between poles |
| Q3 | For each pole and each binary concept, precision, recall and F1 of "pole fires" against "concept true"; AUROC of the raw activation | share of poles with best-concept F1 ≥ 0.8 (and ≥ 0.5) |
| Q4 | Cluster a pole's firings by upstream attribution (direct-path contributions from earlier neurons and attention) with Leiden on a kNN graph; ablate the pole per mode | modes per pole; share of poles whose top mode carries ≥ 90% of KL damage |
| Q5 | Ablate or clamp a concept-matched pole and measure the behaviour its concept predicts (block rate, win-taking rate, cell-specific play) | change in behaviour rate versus random-pole ablations |
| Q6 | Repeat Q3 and play-strength metrics on each checkpoint | step at which each concept's best pole reaches F1 0.8 versus step at which the matching behaviour reaches 90% |

Random-direction baseline: Q3 is repeated on random rotations of each MLP layer's activation space. If neurons are a
privileged basis, their best-concept F1 should exceed that of random directions.

Optional: LLM-written pole descriptions scored against ground truth (detection accuracy). This needs an API key and
is packaged as a separate, cached script; it is not required for any headline number.

## 4. Pre-registered expectations

Stated before training, to be checked, not assumed:
- E1: zeroing the P5–P95 band costs less than 5 percentage points of agreement with the teacher.
- E2: at least 30% of poles in layers 2–6 have a best-concept F1 ≥ 0.5, and neurons beat random directions on this
  metric.
- E3: the median pole has one dominant mode.
- E4: threat and must-block concepts get dedicated poles before the model reliably blocks.

## 5. Deliverables

- `engine/` C engine and Python bindings; `c4n/` package (data, model, training, analysis); `scripts/` one entry
  point per stage; `configs/` all hyperparameters.
- `results/` JSON tables, one per analysis, written only by scripts. Every number in the post comes from them.
- `web/` the live demo: a plain JavaScript forward pass of the trained model (weights exported from the final
  checkpoint and checked against PyTorch to a stated tolerance), with neuron readout and ablation.
- `docs/blog/` the post, built from `results/` by an export script and published to the blog with the shared style.
- `REPRODUCE.md`, pinned environment (`uv.lock`), seeds in configs, `MANIFEST.sha256` of data and checkpoints,
  and a single `make all` that rebuilds everything from scratch.

## 6. Addenda

**2026-11-18 (a), before training.** Compute: all stages run on a single NVIDIA RTX 4090 host instead of the
Apple-silicon machine mentioned in 2.3. No change to the model, data or analyses.

**2026-11-18 (b), before training.** Q4 implementation detail fixed in advance: subcircuits are Leiden clusters of a
pole's firings on exact upstream-attribution vectors; modes are subcircuits merged when their ground-truth concept-rate
profiles correlate above 0.8 (`configs/base.yaml: modes`). This replaces the LLM judge used by Tigges et al. Q3
results will be reported by concept family, because a smoke run showed that game-phase and single-cell concepts
(available from positional and token embeddings) dominate the raw ranking.

**2026-11-19 (c), after the main run, before the sweep.** The main run (d_ff 1,024) did not reproduce functional
sparsity or a neuron advantage over random directions. Tigges et al. studied a model with ~5M neurons; ours has 6,144.
A width sweep tests whether the neuron-basis properties depend on the number of neurons per layer relative to the
residual width (superposition pressure falls as d_ff / d_model grows).

Design: d_ff in {256, 512, 1,024, 2,048, 4,096} (d_ff / d_model = 1 to 16), two training seeds each (10 runs), all
else identical to the main run, same data (`scripts/make_sweep.py`). Every run gets Q1, Q3, Q4, Q5 and Q5b
(group ablation, below). Concept vocabulary extended before the sweep with the 69 four-cell lines (an open two or
open three of either side: 276 concepts), so that poles tracking line segments are not scored as unmatched.

Predictions (direction only; tested as a monotone trend over the five widths, seeds averaged):
- W1: the agreement cost of zeroing P5–P95 falls as d_ff grows.
- W2: the neuron-minus-rotation difference in the share of poles with tail-threshold F1 >= 0.5 rises with d_ff and
  is positive at d_ff = 4,096.
- W3: the share of poles whose top mode carries >= 90% of damage rises with d_ff.
- W4 (main model): zeroing the top-k poles for a concept lowers the matching behaviour more than k random neurons from
  the same layers, for k >= 10.

**2026-11-19 (d), before any SAE result.** Q7 added: neurons versus a TopK sparse autoencoder per layer (4,096 latents,
k = 32, trained on 20,000 training-split games), scored against the same ground-truth vocabulary with the same
F1 procedure (`scripts/11_sae.py`). Tigges et al. argue for neurons over learned dictionaries; the ground truth lets us
compare the two directly. Prediction S1 (stated without a strong prior): SAE latents have a higher share of units with
tail-threshold F1 >= 0.5 than neuron poles in the main model. FVU is reported alongside, since a dictionary can buy
monosemanticity by dropping variance.

**2026-11-21 (e), before any of the tests below were run. Validity tests.** The results so far leave six weaknesses that could
change the conclusion:
1. *Selection bias.* A pole's "match" is the best of 659 concepts x 6 thresholds on the same data used to score it; chance
   inflates both bases, and not necessarily equally.
2. *Vocabulary dependence.* "Neurons are no better than random directions" is measured only against our concept list. A
   vocabulary-free test of whether the neuron basis is special is missing.
3. *Two seeds* per width, and no intervals anywhere.
4. *Training length.* F1 of some neurons was still rising at step 8,000; the models may be under-trained.
5. *Weight decay* is one fixed value (0.1); privileged bases are often attributed to regularisation.
6. *Width confound.* Sweeping d_ff at fixed d_model changes d_ff / d_model together with absolute width.

Tests (all on the final checkpoints; "gap" = share of poles matching a concept (F1 >= 0.5, tail sweep) for neurons minus
random rotations, as in the width sweep):
- **T1 basis privilege, vocabulary-free** (`13_basis_controls.py`). Mean excess kurtosis of the per-unit activation
  distribution, and the share of squared activation held by the largest 5% of entries, in the neuron basis vs 3 random
  orthogonal rotations. Prediction: neurons have higher kurtosis than rotations in every model. A rotation of a heavy-tailed
  basis tends toward Gaussian, so if this fails the neuron basis is not special at all.
- **T2 sparsity relative to a rotated basis** (same script). Agreement lost by zeroing each unit's central 50 / 80 / 90% band,
  and by keeping only the largest 6.25% of units, in the neuron basis vs rotated bases at equal nominal fractions.
  Prediction: neurons lose less than rotations in every model, even though absolute sparsity is poor (E1).
- **T3 cross-fitted matching with intervals** (`14_crossfit.py`). Choose each pole's concept and threshold on half of the
  games, score it on the other half (and the reverse), 500 game-level bootstrap resamples, paired between bases.
  Prediction: held-out gap is negative at widths >= 1,024 with the 95% interval excluding zero, and neurons still win on
  open lines, landing cells and board cells.
- **T4 more seeds.** Seeds 3 and 4 at 256 and 1,024 neurons, seed 3 at 4,096 (three or four seeds per width, paired by seed).
  Prediction: gap(256) > gap(4,096) for every paired seed.
- **T5 training length.** d_ff 1,024 trained for 32,000 steps (4x) vs 8,000. Prediction: not an under-training artefact:
  |change in gap| < 2 points and the one-dominant-mode share moves by < 5 points.
- **T6 weight decay.** d_ff 1,024 with weight decay 0 and 1.0 (main runs use 0.1). No directional prediction; if the gap
  moves by more than 3 points, the result depends on regularisation and the post says so.
- **T7 ratio vs absolute width.** d_model 512 with d_ff 1,024 and 2,048, against d_model 256 with d_ff 1,024. Prediction: the
  gap depends on d_ff / d_model: gap(512, 1,024; ratio 2) > gap(256, 1,024; ratio 4), and gap(512, 2,048; ratio 4) is within 2
  points of gap(256, 1,024).

How the results will be read. T1 and T2 decide whether the neuron basis is special in itself: both hold means "special in
shape and function, but not aligned with our concepts", one fails means "not special". T3 decides whether the matching result
is real after removing selection bias. T4 to T7 decide whether the width trend is robust (seeds, training length, weight decay,
ratio). The post's claims are limited to what survives all of them; anything that does not is reported as not established.

**2026-11-21 (f), before the tactic analyses ran. End goal: which part of the model learns which tactic.**
Tactics are defined as labelled decision problems in `c4n/tactics.py` (verified against a brute-force board simulation,
`tests/test_tactics.py`): *win* (a winning move exists), *block* (no win, one forced block), *poison* (avoid a column that lets
the opponent win on top), *fork* (make two playable winning cells). Rate = share of positions where the model's greedy legal
move is correct. Tools (`scripts/16_tactic_atlas.py`):
- **Component necessity.** Mean-ablate each layer's MLP and each of the 48 attention heads; the drop in rate localises the
  tactic. Mean ablation (replace by the average over data) avoids the damage zero ablation does by itself.
- **Neuron attribution.** First-order effect of zeroing each neuron on the tactic's log-odds margin, summed over positions;
  validated by zeroing the top-k supporting neurons against k random neurons from the same layers (3 draws).
- **Decodability.** Linear probes on the residual stream after the embeddings and after each block, held-out by game.
- **Attention profile.** Average attention from the deciding position, by offset and to the start token, for every head.
Predictions: (P-a) every tactic depends on more than one layer, with MLPs in layers 3 to 5 or attention in layers 1 to 4
carrying most of the drop; (P-b) for each tactic the top-50 attribution neurons lower the rate more than 50 random neurons
from the same layers; (P-c) the tactic's information is linearly decodable one or more layers before the layers whose
ablation hurts the behaviour most; (P-d) win and block rely on a small set of heads (at most 6 of 48 account for half of the
total head effect); fork, the hardest tactic, is learned last in training and depends on more layers than win and block.

**2026-11-21 (g), deviation from (e) T4, decided after T1-T3 results and to save compute.** The third seed at 4,096 neurons
(about 45 GPU-minutes) was dropped: T4 is evaluated on paired seeds 1 and 2 at all widths, plus seeds 3 and 4 at 256 and 1,024
neurons. Reason: both existing seeds at 4,096 give a clearly negative gap (-5.3 and -3.9 points, cross-fitted intervals
excluding zero), so a third seed could not change the sign of the claim.

**2026-11-21 (h), before any world-model analysis ran. Does the model keep a board in its head, and do tactics read it?**
Motivated by Othello-GPT (Li et al. 2023, "Emergent World Representations"; Nanda 2023, "Actually, Othello-GPT Has A Linear
Emergent World Representation"). The model only ever sees column numbers; the board is never given to it. Tools
(`c4n/worldmodel.py`, `scripts/21_world_model.py`), on the analysis split, probes fitted on 70% of games and scored on the rest:
- **W1 Board probes.** At 13 read points (after the embeddings, after each attention sublayer, after each block), a
  multinomial linear probe per cell (42 cells x 3 states), in two framings: *relative* (empty / mine / theirs, mine = the
  player to move) and *absolute* (empty / first player / second player). Also a 1-hidden-layer MLP probe (relative), and the
  same linear probe on the untrained checkpoint (step 0). Baseline: the per-cell majority state given the move number.
  Reported: accuracy over all cells, emptiness accuracy (empty vs occupied), colour accuracy (on occupied cells).
- **W2 Derived board features.** Linear probes for each cell being a winning cell for the mover / the opponent (AUROC).
- **W3 Editing the board in the model's head.** At the last position, change the probe's reading of one cell by moving the
  residual stream along (w_target - w_source) until the probe's margin equals that cell's median held-out margin, at every
  block output from layer L on (L = 0..5), and see whether the model's move follows the *edited* board. Edits: flip the colour
  of one existing stone (headline); remove the top stone of a column; add a stone on a landing cell (secondary). Ground truth:
  the depth-10 teacher run on the edited bitboard with the same player to move. Scored edits are those where the model's clean
  move is a teacher-best move of the real board and the teacher-best sets of the real and edited boards do not overlap, so
  following the edit requires changing the move. Follow rate = share where the edited model's greedy legal move is
  teacher-best on the edited board. Controls: no edit, and a random direction with the same norm at the same layers. The
  start layer L is chosen on one half of the edits and the follow rate reported on the other half. Preservation: on edits
  that do not change the teacher-best set, the share where the edited model's move stays teacher-best.
- **W4 Who builds the board.** Mean-ablate each of the 48 heads and measure the drop in colour and emptiness accuracy of the
  relative probe at the best read point; for each head, attention share on the mover's own past moves, the opponent's past
  moves and the start token.
- **W5 Neurons in board terms.** For every neuron, cosine of its effective input weights (gate row times the RMSNorm gain) with
  the probe directions at the read point before its MLP (mine-minus-theirs and empty-minus-occupied per cell), and of its output
  weights with the probe and threat-cell directions after its block. Exported to the atlas as 6x7 maps.
- **W6 Emergence.** W1 (relative, block outputs) for each emergence checkpoint.
Predictions: (W-a) relative framing: colour accuracy at the best read point >= 95% and overall >= 98%; the absolute linear
probe's colour accuracy is lower by >= 5 points at that point. (W-b) the untrained model's best colour accuracy is >= 10 points
lower. (W-c) on held-out colour-flip edits, the follow rate at the chosen start layer is >= 50%, and >= 30 points above the
random-direction control. (W-d) preservation >= 80%. (W-e) the 3 heads whose ablation lowers colour accuracy most are all in
layers 0 to 2. (W-f) the top-50 block-attribution neurons (from 16_tactic_atlas) have a larger median max-|cosine| between
their output weights and the opponent-threat directions than random neurons from the same layers (permutation p < 0.05);
likewise top-50 win neurons with the mover-threat directions.

**2026-11-21 (i), after W1-W5 results and before running it. Exploratory follow-up to the failed edit test (W-c).** Observed:
W-c failed (held-out colour-flip follow rate 15.6% against 10.9% for a random direction of the same norm; preservation 94%).
Three explanations, each with a test (`scripts/21b_edit_followup.py`, same edits, same selection/report split by game):
- **Too weak.** Multiply each target margin by k in {1, 2, 4, 8}.
- **Wrong place.** Edit at every read point from point p0 on (p0 in {1, 3, 5}: after L0, L1, L2 attention), not only at block
  outputs. The board is read best after attention sublayers (W1).
- **Wrong variable.** The move may read *threat cells* rather than stones. Threat edit: for every cell whose mover / opponent
  threat label differs between the real and the edited board, set that threat probe's logit to the median held-out logit of
  its new label, at every read point from p0 on.
The schedule and strength are chosen on the selection half; reported on the other half, always with a same-norm random control.
Predictions, stated as the bar for "the model's move uses this representation": (i-a) the best board-edit schedule reaches a
follow rate >= 50% on colour flips and >= 30 points above its random control; (i-b) the threat edit reaches >= 50% on edits that
create or remove an immediate threat, >= 30 points above its random control. If neither holds, the post says the probes find a
board the model encodes but we could not show it is the variable the move is computed from.

**2026-11-21 (j), before running. Is the board used? Edits at every position where the stone is visible.**
The failed edit tests (h, i) rewrote the belief at the *current* position only. Later layers can still read the true board
from earlier positions through attention, so a current-position edit may be overruled. `scripts/21c_edit_history.py` repeats
the colour-flip test (same edits, same selection/report split by game, flips only) with:
- **Scope.** *current* (as before), *history* (every position from the one after the stone was played up to, but not including,
  the current one), *all* (history plus current). The relative label of a stone alternates with the mover, so the edit swaps
  mine/theirs at each position.
- **Direction.** *probe* (as in (h): along w_tgt - w_src until the probe margin equals k x the cell's median margin) and
  *meandiff* (k x the difference between the mean residual of cells in the target state and in the source state, per cell and
  read point, fitted on the training games). Mean difference is the standard check that a probe direction is not just a
  readout direction.
- **Start and strength.** Edits applied at every read point from p0 in {after L0 attention, after L1 attention} on;
  k in {1, 2, 4}. Always with a random direction of the same norm at the same positions.
The configuration is chosen on the selection half and scored on the report half. Guard: preservation (edits that do not change
the best move) must stay >= 70%, otherwise the edit is only breaking the model.
Prediction (j-a): the best *all* configuration reaches a follow rate >= 50% on the report half, >= 30 points above its random
control, with preservation >= 70%. Reading: if (j-a) holds, the move uses this board, and it reads it through earlier positions;
the gap between *current* and *all* says how much. If it fails, the post says the board is decodable and built by identifiable
heads, but linear edits (probe or mean-difference direction, at every position) do not steer the move.
(j-b): *history* alone beats *current* alone for the chosen configuration (the model reads the board from the past).

**2026-11-21 (k), before running. A treatment-versus-control experiment, replicated over small models.**
Why. Addenda (h)-(j) compare an edit with a random direction. That is a weak control: a big perturbation lands on a
teacher-best move of the edited board about 20% of the time by itself. A valid design holds the intervention fixed and varies
only whether the edited stone *matters*. Why small models. The 6-layer model may have several redundant routes to the move, so
one edit is overruled; a 3-layer model with d_model 128 (about 0.8M parameters) has fewer routes, trains in minutes, and
allows 5 independent seeds, so the unit of replication is the model.
Design (`scripts/22_board_causal.py`, per model, held-out games, game-level selection/report split as before).
- **Pairs.** For each position where the clean model plays a teacher-best move, pick (seeded) one *relevant* flip and one
  *irrelevant* flip of an existing stone, both at the same position. Relevant (treatment): the teacher-best set of the edited
  board does not overlap the original. Irrelevant (control): the two sets are identical. Positions without both are dropped.
- **Intervention.** Identical for both: rewrite the believed state of that one stone (mine <-> theirs) at every position from
  the one after it was played to the current one, at every read point from p0 on, along the probe or mean-difference
  direction, strength k (as in addendum (j)). p0 in {after L0 attention, after L1 attention}, direction in {probe, meandiff},
  k in {1, 2}. The configuration is chosen on the selection half by specificity (below) subject to the guard, then scored on
  the report half.
- **Outcome.** change = the edited model's greedy legal move differs from its clean move. *Specificity* = P(change | relevant)
  minus P(change | irrelevant), paired by position, with a 95% game-bootstrap interval (500 resamples). *Correct direction* =
  P(move in the edited board's best set | relevant, change). *Guard* = P(move still teacher-best | irrelevant) >= 0.70.
  Extra control: the same-norm random direction on the relevant flips.
Predictions. (k-a) Specificity >= 0.25 with the bootstrap interval excluding 0, and correct direction >= 0.5, in at least 4 of
5 small-model seeds. (k-b) The 6-layer model also reaches (k-a) (so the earlier ambiguity was the control, not the model).
(k-c) Mean specificity over small-model seeds exceeds the 6-layer model's (fewer redundant routes). Also reported: teacher
agreement and board-probe accuracy of every small model, since an edit test is only meaningful where the board is readable
(a model with colour accuracy < 90% at its best read point is reported but excluded from (k-a)).
Reading. (k-a) holds: the move uses the linear board, specifically; (k-b)/(k-c) say whether size matters. (k-a) fails with
readable boards: decodable but not used in this form, now with a valid control.
Small family: 3 layers, d_model 128, 4 heads, d_ff 512, 6,000 steps, otherwise the main recipe; seeds 1-5; same data splits.

**2026-11-21 (l), before the ladder ran, after the first small model (3 layers, d128, seed 1) gave specificity 0.23 (bar 0.25),
board colour accuracy 91.9%, teacher agreement 87.5%.** Goal: the smallest model for which the board test is clean, since a smaller
model is easier to understand. Ladder (`scripts/make_small.py --ladder`): layers x d_model in {1x64, 1x128, 2x64, 2x128, 3x64}
(4 heads, d_ff = 4 d_model, 6,000 steps, seeds 1-5; 3x128 is the small family of addendum k), each tested with
`scripts/22_board_causal.py`, aggregated by `scripts/23_ladder_summary.py`.
Predictions. (l-a) Teacher agreement rises with size and a 1-layer model plays clearly worse than a 3-layer one (>= 5 points).
(l-b) A 1-layer model has no readable board (colour accuracy < 90% at every read point), since the main model builds the
board over layers 0-2. (l-c) Every size with a readable board (colour >= 90% at its best point) and teacher agreement >= 80%
passes the board test (k-a: specificity >= 0.25 with interval above 0, correct direction >= 0.5, guard >= 0.70) in at least
4 of 5 seeds. The post reports the smallest such size ("the smallest clean model") and the full table, including sizes where
the test fails. Parameter counts are reported with every row.

**2026-11-21 (m), before the mid-size runs. Where between 0.8M and 6.3M parameters does the board test become clean?**
The ladder (l) found board colour accuracy and specificity rising together (Pearson 0.93 over 31 models), 0.21 at 3x128
(795k) and 0.40 at 6x256 (6.3M, one model). Sizes (heads of 32 dims, d_ff = 4 d_model, 6,000 steps, seeds 1-5 unless noted):
6x128 (4 heads, 2.2M), 4x192 (6 heads, 2.4M), 4x256 (8 heads, 4.2M); and 6x256 (8 heads, 6.3M) seeds 2 and 3 on the same
6,000-step recipe, to see whether the main model's pass replicates (the main model itself had 8,000 steps).
Predictions. (m-a) Specificity and board colour accuracy are monotone in parameters across 3x128, 6x128, 4x192, 4x256, 6x256
(Spearman of size means >= 0.9). (m-b) At least one of the three new sizes passes k-a (specificity >= 0.25 with interval above 0,
correct direction >= 0.5, guard >= 0.70) in at least 4 of 5 seeds; the smallest such size is reported as the smallest clean
model. (m-c) The two extra 6x256 seeds pass k-a. If (m-b) fails for all three, the post says a clean test needs more than
4.2M parameters in this recipe, which is not a small model.

**2026-11-21 (n), deviation from (m), decided after the 6x128 results.** 6x128 (1,581,952 parameters; (m) gave an estimate of 2.2M)
passed k-a in 4 of 5 seeds, which is (m-b). 4x192 (2,372,160 parameters) is larger, so no further size can be a *smaller* clean model.
4x256 (4.2M) was dropped to save compute (about 25 GPU-minutes); 4x192 and the two extra 6x256 seeds still run. Consequence:
(m-a) (monotone in size over five sizes) is evaluated on the sizes that ran.

**2026-11-21 (o), before running. Concept mapping in the smaller models (the goal of the project).**
Question: in the small models that pass the board test, how many of the 659 ground-truth concepts can be mapped to *one unit*
(a neuron pole) and how does that compare with random directions and with a supervised linear probe, against the 6x256 model?
Models: 4x192 seeds 1-3 (3,072 neurons), 6x128 seeds 1-2 (3,072 neurons), and the 6x256 main model (6,144). Retrained from
the same configs (the earlier checkpoints were not kept); each also gets the board test so concept mapping and causal
specificity are measured on the same model.
Measures (held-out, two folds by game as in the T3 cross-fit; concepts with >= 50 positive and >= 50 negative positions).
- **M1 (existing, `14_crossfit.py`).** Share of poles whose cross-fitted held-out F1 >= 0.5; neurons minus random rotations.
- **M2 (new, `24_concept_coverage.py`).** *Coverage*: the share of concepts whose best unit, chosen on one half of the games
  (any layer, either pole, tail threshold p90-p99.5), reaches held-out F1 >= 0.5 on the other half. Same procedure for random
  rotations of each layer (same number of candidate units) and for a linear probe on the residual stream (read point and
  probability threshold chosen on the first half; 7 read points in a 6-layer model). Game-bootstrap 95% intervals (500).
Predictions. (o-a) M1: the neuron-minus-rotation gap is <= 0 in at least 4 of 5 small models and none exceeds +1 point
(the sweep put d_ff 256 at +0.5 to +3.2 and d_ff 1,024 at -2.4 to -3.4 points; these have d_ff 512-768, narrow d_model).
(o-b) M2: probe coverage exceeds neuron coverage by at least 20 points in every model (directions map more concepts than
single units), and neuron coverage is at least rotation coverage by 5 points on the local families (cell, landing, threat,
last-move column) in at least 4 of 5 small models. (o-c) Board-cell concepts (126: mine / theirs / empty of 42 cells): probe
coverage >= 90% in the models that pass the board test; neuron coverage reported. (o-d) Neuron coverage of all concepts is higher
in the small models than in 6x256 (fewer units, less splitting of a concept across units). If (o-a)/(o-b) fail the post says so.

**2026-11-21 (p), deviation from (o), at the author's request.** The queue was stopped after seed 1 of 4x192 and 6x128 (checkpoints
and results kept in `checkpoints/concept/`, `results/concept/`); 4x192 seeds 2-3 and 6x128 seed 2 were not run. Reason: retraining
every seed was not needed to choose one model to study, and compute was limited. Consequence: (o-a)-(o-d) are evaluated on one seed
per small model, so the seed-to-seed spread of the concept-mapping measures is unknown.

**2026-11-21 (q), before any agent run. Agent-written, verified neuron descriptions ("Neuron Scientist"), after Goodfire.**
Goodfire (Tigges et al. 2026) had a frontier-model agent run experiments on each neuron pole (activations on chosen inputs,
steering, attribution), submit a description to a dev-set metric, revise for a fixed number of rounds, and then verified the final
descriptions on held-out data by detection (an LLM judge separates a firing from a non-firing snippet using only the description),
simulation (a reader predicts activation levels from the description; substituting them recovers a share of the zero-ablation
damage, KL) and input synthesis (beat the corpus maximum). Our version (`c4n/ns.py`, `scripts/30_ns_prepare.py`,
`31_ns_tool.py`, `32_ns_verify.py`, `docs/NEURON_SCIENTIST.md`) keeps all three and adds what Connect Four allows: each
description is written twice, in English and as a short program over the board, so detection can be scored exactly.
Design. Model: the 6x256 main model, loaded from the float16 web export (`web/model.bin`). Dev data: the analysis split
(5,000 games); the agent's tools read only this. Test data: the validation split (5,000 games), read only by verification.
Units: 70, blinded behind opaque ids: 20 poles the concept dictionary explains (in-sample best concept F1 >= 0.6), 40 it does
not (F1 < 0.3), 10 random directions of a layer's neuron space (a pseudo-neuron; the agent is not told which). Firing: beyond
the unit's own dev p97 (positive pole) or p3 (negative pole). Agent budget: at most 8 calls to the dev metric per unit.
Held-out measures per unit: (1) exact detection F1 and AUROC of the program; (2) simulation: replace the unit's activation by
the dev-mean activation of the program's level, KL recovery = 1 - KL(sim)/KL(zero), reported as a share of the ceiling of a
perfect 10-level reader; (3) input synthesis: does any submitted legal game beat the dev maximum; (4) text-only judge detection
(a fresh model sees only the English description and 20 firing / non-firing pairs). Baseline: the best of the 659 dictionary
concepts, chosen on dev, scored on test.
Predictions. (q-a) Unexplained stratum: median test F1 of the agent's program exceeds the dictionary baseline by >= 0.15.
(q-b) Explained stratum: agent median test F1 >= dictionary median - 0.05. (q-c) Random directions: median agent test F1 at
least 0.2 below the real units', and >= half of them get confidence "low". (q-d) Real units: median simulation share of ceiling
>= 0.5. (q-e) Real units: text-only judge accuracy >= 0.80 (chance 0.50). Reading: (q-a) and (q-c) together say the agent finds
real structure the dictionary misses without inventing it for noise; if (q-c) fails, every description is suspect.

**2026-11-21 (r), after (q) was verified and before any (r) agent run. Neuron Scientist follow-up: fixing the opening artefact.**
Result of (q), reported unchanged in `ns/report.md`: (q-a) holds (+0.16, CI 0.10-0.27), (q-b) holds, (q-c) FAILS (random-direction
median F1 0.58 vs 0.44 for real units; 5/10 rated low), (q-d) FAILS (median simulation share 0.12 with 3 undefined units skipped),
(q-e) holds (0.83) but random directions scored 0.84. Diagnosis, recorded before unblinding in `ns/orchestrator_log.md`: every game
starts from the same few positions and each one (empty board, each first move) is ~2.5% of all positions, close to the 3% firing
rate. Any direction whose value on one of them happens to be extreme fires there and gets an exact one-line rule (`ply == 0`):
3 of the 10 random directions were such empty-board detectors (F1 ~1.0, confidence high). (q) stands as run; (r) is a new study.
Design changes (config `configs/ns2.yaml`, workspace `ns2/`, code paths gated so (q) reproduces exactly):
(1) Positions with fewer than 4 stones (ply < 4) are ineligible: excluded from firing thresholds and dev maxima, from the agent's
examples and dev metric, from held-out detection and the dictionary baseline, and from judge pairs. Synthesis sequences must have
>= 4 stones. Simulation still replaces the unit at every position. (2) 30 random directions (5 per layer) instead of 10.
(3) Fresh units: 20 explained / 40 unexplained poles drawn with a new seed (20261122), excluding every neuron described in (q);
new random directions. (4) Synthesis sequences in which any move completes a four are rejected by the tools. (5) Medians skip
undefined (NaN) values and report how many were skipped. (6) One agent prompt from the start (`ns2/prompts/unit_prompt_r.txt`):
the (q) protocol plus the rules added during (q): `score` is the only measure of program quality (no local scorers, classifiers,
or counting how often candidate rules hold in firing vs non-firing examples; single-feature histograms are fine), legal unfinished
synthesis games, and a confidence rubric in which `high` also needs the rule to describe a board pattern, not a lookup of a few
specific openings or move sequences. Agent model, budget (8 dev-metric calls), firing percentile and all other settings as in (q).
Predictions, same tests and thresholds as (q) so the two studies compare: (r-a) unexplained: median agent test F1 - dictionary >= 0.15;
(r-b) explained: agent median >= dictionary median - 0.05; (r-c) random: median agent test F1 >= 0.2 below real units' and >= half
rated low; (r-d) real units: median simulation share of ceiling >= 0.5; (r-e) real units: text-only judge accuracy >= 0.80.
New: (r-f) at least half of the real units exceed the 90th percentile of the random directions' test F1. Expectations stated
now: (r-c) and (r-f) are the tests of the fix; (r-d) is expected to FAIL again (the 0-9 `level` reader in (q) recovered a median
12% of a perfect reader, a limit of the measure, not the artefact), and it is kept unchanged rather than lowered.
Reading: if (r-c) fails with openings excluded, agent descriptions are not distinguishable from noise directions in this model.

**2026-11-22 (s), before any computation. One tactic end to end: the blocking circuit, and a blind test of whether agent-written
neuron descriptions recover it.**
Why. Studies (q) and (r) scored agent descriptions against each unit's own firing. That shows a description predicts *when* a unit
is active, not that the agent found what *matters* for a behaviour. Here the mechanism of one behaviour is established first by
causal methods with exact labels, frozen, and only then are describing agents (blind to it) scored against it. The end goal is
an automated interpretability researcher; this study is its first validated case, so every step is a reusable module with a task
spec (`c4n/circuit.py`, `configs/circuit.yaml`), and a later task (win, fork, another model) re-uses the code with a new spec.
State of knowledge at registration (so later readers can judge bias). Read before writing this: the tactic atlas (block depends on
L0 H3 beyond the control; 42 of the top-50 block attribution neurons are in layer 5; zeroing the top 20 block neurons drops block
accuracy 0.91 -> 0.72 and forcing them on makes the model play that column 95%), (W5) block neurons' output weights are not more
aligned with opponent-threat probe directions than random, and the (q)/(r) descriptions. **Not looked at:** any overlap between
block-relevant neurons and the (q)/(r) units, any patching result, any receptive field. The circuit rule below is new and stricter
than the atlas attribution ranking, and its outcome is unknown.

S0. Behaviour, data, metric.
- Model: the 6x256 main model from the float16 web export (`ns.load_web_model`), the exact weights the agents use.
- Must-block position: the mover has no immediate win, exactly one legal column lands on an opponent winning cell
  (`tactics.tactic_masks`), at least 4 stones on the board, game not over. Correct move: that column.
- Behaviour metric: margin (log-sum-exp of the block column minus log-sum-exp of the other legal columns, `tactics.margin`);
  accuracy = the greedy move is the block column.
- Minimal pairs. Clean: a must-block position after t moves (t-th move by the opponent). Corrupted: the same game with only the
  last move replaced by another legal column c' such that the result has no must-block, no immediate win for either side, the
  same set of legal columns, and the game is not over (if several c' qualify, one chosen at random, seed 20261122). Positions with
  no valid c' are dropped (their share is reported). Because the model is causal and the two sequences are identical except for
  the last token, every activation before the last position is identical: patching a component means replacing its output at the
  last position only.
- Splits: discovery = analysis split (5,000 games); confirmation = validation split (5,000 games). At most 4,000 pairs per split.
  Every number in S3 is reported on the confirmation split. Game-bootstrap 95% intervals (1,000 resamples) throughout.
- Threat orientation per pair (from the opponent lines through the block cell): vertical, horizontal, diagonal, or multiple.
- Gap = mean margin(clean) - mean margin(corrupted). A patch's *effect* = (mean margin(clean) - mean margin(clean with the
  component's last-position output taken from the corrupted run)) / gap (noising); its *restoration* = (mean margin(corrupted with the
  component's clean output) - mean margin(corrupted)) / gap (denoising).

S1. Components. Exact noising effect of each of the 48 heads and 6 MLP layers (discovery split).
S2. Neurons and the circuit rule (fixed in advance). The 6,144 neurons (activation SiLU(gate) * up at the last position) are
ranked by attribution patching (gradient of the margin times activation difference, discovery split); the top 300 get exact
single-neuron noising; they are sorted by exact effect (positive only). **Circuit C = the shortest prefix of that order whose joint
noising removes >= 80% of the gap on the discovery split, capped at 200 neurons.** Each neuron's pole = the sign of its mean
clean-minus-corrupted activation difference. If the cap is reached below 80%, the pre-registered reading is "no compact neuron
circuit"; C is then the top 200, and S6/S7 use it as "the most important neurons" (said that way in any write-up).
S3. Faithfulness (confirmation split). Predictions:
- (s-1) Necessity: noising C removes >= 80% of the gap (point estimate; interval lower bound >= 70%).
- (s-2) Specificity: noising random neuron sets matched to C by layer (200 draws) removes <= 20% of the gap at their 95th percentile.
- (s-3) Sufficiency: denoising C (clean values of C patched into the corrupted run) restores >= 50% of the gap.
- (s-4) Behaviour: mean-ablating C (dev-mean activation over all positions) lowers block accuracy on all confirmation must-block
  positions by >= 30 points, while accuracy on the control set (`tactics.control_set`, teacher's best move on non-tactical positions)
  falls by <= 5 points, and layer-matched random sets of the same size lower block accuracy by <= 5 points (median of 50 draws).
- (s-5) Cross-method replication of the tactic atlas: among the 48 heads, L0 H3 is in the top 3 by noising effect; among MLP layers,
  layer 5 has the largest effect.
- (s-6) Orientation: C (fixed above) removes >= 60% of the gap within each of vertical, horizontal and diagonal threats; and a circuit
  built by the same rule within each orientation is smallest for vertical threats. Reported per orientation with intervals.
S4. Mechanism, descriptive (no pass/fail): for each neuron in C, (i) a receptive field: the gradient of its activation with respect
to the residual stream at its input, averaged over clean positions, projected on the board probe's mine/theirs directions for each
of the 42 cells (probes refit as in addendum (k), read point before the neuron's layer); (ii) its direct effect on each column's
logit (output weight through the unembedding); (iii) its mean effect split by block column and orientation. Neurons are grouped by
the column they promote; the write-up states the algorithm these groups imply and checks it against (s-6).
S5. Freeze. `results/block_circuit.json` (C, poles, effects, all S1-S4 numbers) is committed and its hash recorded in docs/LOG.md
before anything in S6 or S7 is computed. Nothing in C changes afterwards.
S6. Test A, the existing descriptions (descriptive: by chance only about |C| x 120 / 12,288 of C's poles are among the (q)/(r) units).
(i) How many of C's poles were described in (q)/(r), their held-out F1 as reported, and their frozen programs' *tactic agreement*:
the best held-out F1 of the program against the ground-truth concepts block_now_c0-c6 and block_now_any (validation split, >= 4
stones). (ii) Reverse: which of the 120 real (q)/(r) units have tactic agreement >= 0.5, and where each ranks in S2. A new analysis
of frozen programs, labelled as a follow-up; no (q)/(r) result is re-scored or edited.
S7. Test B, a blind Neuron Scientist run on the circuit (study (s), workspace `ns3/`, run on a separate Claude account).
- Units: the top 20 poles of C by exact effect (all of C if smaller), 20 decoys, 10 random directions (comparability with (r)),
  shuffled behind opaque ids. Decoy for each circuit pole: a pole of a neuron in the same layer, outside the top 1,000 of the S2
  attribution ranking, nearest on standardised (log dev-p97 magnitude, activation kurtosis), excluding all (q)/(r) units and C.
- Protocol identical to (r): the same prompt, tools, Board API, 8 dev-metric calls, firing beyond dev p97 / p3, >= 4 stones. The
  agent is not told about blocking or that a circuit exists.
- Physical blinding: the agent gets a bundle built by `scripts/38_ns3_bundle.py` with the code, data and the `ns3/` workspace only;
  docs/PLAN.md, docs/LOG.md, results/, ns/, ns2/ and the answer key are not in it, and the bundle's file list is published.
- Measures (validation split, >= 4 stones): tactic agreement (as in S6), held-out F1 against the unit's own firing, and a text-only
  check: a fresh model, blind to group, reads each English description and its effect line and answers "does this describe the
  opponent threatening to win, or blocking it?" (yes / no).
- Predictions. (s-B1, headline) at least half of the circuit poles reach tactic agreement >= 0.5, and at most 10% of the decoys do.
  (s-B2) the text-only check says yes for at least half of the circuit poles and at most 10% of the decoys. (s-B3) the circuit
  poles' median held-out F1 against their own firing is at least 0.10 above the decoys'. (s-B4) random directions: as in (r),
  reported for comparability only.
- Firing threshold. p97 / p3 is kept as the primary definition: it is the tail Goodfire analyse (p97 positive, p3 negative) and the
  one (q) and (r) used. Base rates (analysis split): must-block in a given column 1.6-2.2% of positions, in any column 13.1%. A
  column-specific block detector therefore fits inside a 3% firing rate; a detector of *any* must-block cannot (its top 3% covers at
  most about a quarter of must-block positions). Tactic agreement does not depend on the threshold; held-out F1 against own firing
  is also reported at p90 and p80 as a secondary measure (frozen programs re-scored, no agent re-run).
Reading of the outcomes. (s-1) to (s-4) hold and (s-B1) holds: the describing agent, not told what to look for, recovers the units that
causally implement blocking, the first validated case for the method. (s-1) to (s-4) hold and (s-B1) fails: the circuit is real and the
agent's per-unit descriptions miss it; the post says so, with examples. (s-1) fails: blocking is not carried by a compact set of neurons
in this model, and S7 is reported as a test on the most important neurons.
Not registered here: Test C, an agent that searches for the mechanism itself (chooses which components and neurons to study, with
patching tools) rather than describing given units. That is the step an automated researcher needs beyond the Neuron Scientist; it
gets its own addendum before any run.
Compute: one RTX 4090 pod (Secure, $0.89/h), estimated 2-4 hours; the CUDA guard and the "pull, then terminate" rule apply.

**2026-11-23 (t), after the (s) circuit was frozen and before any (t) computation. Horizontal and diagonal blocking: if not a small
set of neurons, what carries it?**
Why. In (s) the same circuit rule found a compact 53-neuron circuit for vertical threats and none (cap 200) for horizontal or diagonal
threats. A vertical threat lives in one column; horizontal and diagonal threats combine stones across columns. Question: is the
horizontal/diagonal computation spread over many neurons but concentrated in a few *directions* of neuron space, and does attention
carry more of it? This is the project's central question (neurons vs directions as the unit of analysis) asked on one behaviour with an
exact answer key. (s) results, Test A and the Test B units are untouched; nothing here changes C.
Known at registration: the (s) orientation numbers in docs/LOG.md (vertical 53 neurons; horizontal, diagonal: cap; C removes 87 / 71 / 60%)
and the (s) head ranking for all threats (L0 H2 first). No (t) number has been computed.
Design. Model, pair construction, metric, splits and bootstrap as in (s) S0, but all valid pairs are built (no 4,000 cap at construction)
and then split by orientation (vertical, horizontal, diagonal; "multiple" excluded), at most 4,000 pairs per orientation per split.
Everything is fitted or chosen on the discovery split and reported on the confirmation split.
- Scope: **layers 0-4 only**. Anything in layer 5 reaches the move through a 7-column readout, so any method gets a trivial
  low-dimensional answer there; restricting both methods to layers 0-4 makes them explain the computation upstream of that bottleneck.
  The all-layer version is reported as secondary.
- Ceiling E_all(o) = noising effect of all 5,120 neurons of layers 0-4 at the last position, per orientation o. Target = 0.8 x E_all(o)
  (both neuron sets and subspaces of layers 0-4 are bounded by it).
- T1, neurons. The (s) rule restricted to layers 0-4: attribution ranking, exact single-neuron noising of the top 1,000, sorted by exact
  effect, joint-noising curve at k = 1..100, then every 10 to 1,000, then the attribution order in steps of 100 to 5,120.
  N80(o) = smallest k reaching the target (discovery), confirmed on the confirmation split.
- T2, directions. Per layer l in 0-4, the SVD of the discovery matrix of clean-minus-corrupted activation differences at the last
  position (pairs x 1,024); its top-k right singular vectors U_l. Subspace patching replaces the component of the activation in span(U_l)
  by the corrupted run's: a' = a + (a_corr - a) U_l U_l^T. The same k in each layer, k in {1, 2, 3, 4, 6, 8, 12, 16, 24, 32, 48, 64};
  D80(o) = 5k for the smallest k reaching the target (discovery), confirmed on the confirmation split.
- Controls: random subspaces (Haar, same k per layer, 50 draws) at k(D80); and T2 for vertical threats with the same procedure.
- T3, heads: last-position noising of each of the 48 heads per orientation; the joint top-m curve (m = 1..10).
Predictions (confirmation split; all per orientation).
- (t-1) N80(horizontal) and N80(diagonal) are each >= 3 x N80(vertical).
- (t-2) D80 <= 30 directions for each of the three orientations, and the D80 subspace removes >= 0.75 x E_all(o) on the confirmation split.
- (t-3) The ratio N80 / D80 is larger for horizontal and for diagonal than for vertical.
- (t-4) Random subspaces of the same size remove <= 10% of the gap (95th percentile of the 50 draws).
- (t-5) The largest single-head noising effect is larger for horizontal and for diagonal threats than for vertical threats.
Reading. (t-1) to (t-4) hold: vertical blocking is carried by a few neurons, horizontal and diagonal blocking by a few directions that are
spread across many neurons; the post says the right unit of analysis depends on the computation. (t-2) fails for horizontal/diagonal:
those computations are high-dimensional in neuron space (neither basis is compact), said as such. (t-1) fails: the neuron counts are
comparable and the (s) difference came from the 200 cap and the 80% target. Descriptive: which layers the D80 directions sit in, their
receptive fields on the board probe (as in (s) S4), and how many neurons each direction loads on (participation ratio).
Compute: one RTX 4090 pod, estimated under 1 hour; CUDA check; pull, then terminate.

**2026-11-23 (u), before any (u) computation. The vertical blocker, end to end, and what its demo may claim.**
Scope: vertical must-block pairs only (S0 of (s); clean = the opponent's last move made three in a column with the cell above empty;
corrupted = that move played elsewhere). The vertical circuit V is recomputed with the (s) rule on the (s) discovery pairs (expected 53
neurons; any difference is reported). Readout neurons R = the members of V in layer 5. Directions = the (t) top-3 singular directions of
clean-minus-corrupted differences in each of layers 0-4 (15 in all), refitted on the same discovery pairs. Confirmation split for every
number. Run on a GPU host (`scripts/40_vertical_map.py`).
Predictions.
- (u-1) Attention: at the last position, L0 H2 puts >= 50% of its attention on earlier moves in the same column as the last move (mean
  over clean confirmation pairs), against the share expected if it attended uniformly over earlier moves (reported).
- (u-2) Feeding the readout: patching the 15 directions (layers 0-4, last position, corrupted values) moves R's activations by >= 70% of
  their clean-minus-corrupted difference (effect-weighted mean over R).
- (u-3) Column alarms: >= 80% of R have their largest effect on one block column and promote that column (direct-logit argmax).
- (u-4) Meaning: the first direction of a layer tracks the opponent's run on top of the last-move column (number of consecutive opponent
  stones from the top, counted with the cell above empty, else 0): |Spearman| >= 0.5 over all confirmation positions with >= 4 stones,
  in at least 3 of the 5 layers.
- (u-5) Demo switches (mean-ablation at every position, so they work in live play; confirmation split, must-block positions with >= 4
  stones by orientation, plus the (s) control set): (i) L0 H2: vertical block accuracy falls >= 20 points more than control accuracy;
  (ii) the 15 directions (projection set to its dev mean): vertical falls >= 30 points, control <= 10 points, random 3-per-layer
  subspaces <= 5 points (median of 20); (iii) R: vertical falls >= 30 points, control <= 5, random layer-5 sets of the same size <= 5
  (median of 20). Horizontal and diagonal accuracy under each switch is reported.
What the demo may claim: only numbers computed here or in (s)/(t), each shown next to its switch; if a (u-5) prediction fails, the demo
shows the measured effect and says it is smaller than predicted. The browser model must match PyTorch under every switch (max logit
difference <= 5e-3 on the exported reference games), checked by `tests/check_web_port.js`.

**2026-11-24 (v), before any (v) computation. What neurons write: output-side tests after Shone & Dunlap (2026).**
Why. Every study so far reads neurons from the input side (when they fire) or by patching one behaviour. Shone & Dunlap (2026,
Anthropic Fellows, "Returning to the neuron basis", parts 1 and 2) read a SwiGLU neuron as a context-gated steering vector: activation
a = SiLU(g.x)(u.x) times a fixed output vector w (its column of the down projection), with +w and -w read separately and a sign counted
only when it occurs with the gate open (g.x > 0). They read w through the J-lens (the average Jacobian of the output logits with respect
to the residual stream at the neuron's layer) and test every readout by intervention. Their tests used LLM judges and token
vocabularies; here every label is exact. This study asks whether their findings hold in this model, and adds their applications
(zero-label probes, steering with output vectors, auditing fine-tunes from the weights) with exact answer keys. Nothing in (s)-(u) changes.
Known at registration: the (u) numbers (V = 53, R = 36 layer-5 column alarms; mean-ablating R lowers vertical block accuracy 99.9% ->
69.8%, so most vertical blocks survive removal of the answer writers), the atlas direct-logit pushes, and the two posts. No (v) number has
been computed.
Common setup. Model: the 6x256 web export (`ns.load_web_model`). Dev = analysis split, test = val split (first 5,000 games each);
positions with >= 4 stones. A pole = (neuron, sign s). Its firing set on a split = positions with the gate open and s.a beyond the
pole's dev p97 of s.a over eligible positions; poles with < 50 dev firings are "unused" and skipped. Zeroing a pole = setting the
neuron's activation to 0 wherever s.a > 0 and the gate is open (all positions of the game), so the other sign is untouched. Read point
after layer l = the residual stream after MLP l. Centered logits = logits minus their mean over the 7 columns. All lenses are averaged
over 20,000 dev positions and use only same-position gradients.
V1. Column readouts. J_l (7 x 256) = mean d(centered logits)/d(residual after layer l); logit lens D (7 x 256) = the same Jacobian of the
final norm and unembedding taken at the final residual (skips later layers). Readout of a pole = J_l(s w); its top column = argmax.
Causal top column = the column whose centered logit falls most, averaged over up to 500 test firing positions, when the pole is zeroed;
"measurable" if that fall is >= 0.1. J-share = R^2 of a non-negative least-squares fit of s w on the 7 rows of J_l; high / low = above
the 99th / below the 1st percentile of 10,000 Gaussian random directions at that layer.
- (v-1) Over measurable poles of layers 0-4, the J-lens top column equals the causal top column for >= 50% (chance 1/7), and beats the
  logit lens by >= 15 points pooled over layers 0-3.
- (v-2) In layer 5, both lenses agree with the causal column for >= 80% of measurable poles.
- (v-3) At least 20% of used layer-5 poles and at least 5% of used poles in each of layers 0-4 have high J-share.
V2. Concept readouts (a lens onto the 659 exact concepts). Logistic probes for every concept on the final residual (fitted on 60,000 dev
positions, scored on test); "readable" concepts have test AUROC >= 0.8 and base rate in [0.5%, 99.5%]. Concept lens K_l = mean
d(probe logit)/d(residual after layer l), each row divided by that probe logit's dev standard deviation. Readout = K_l(s w); causal
concept effect = mean fall of each probe logit (in the same z units) on test firing positions when the pole is zeroed; measurable if
the largest fall is >= 0.25.
- (v-4) Over measurable poles of layers 0-4, the readout's top concept is among the five concepts the pole causally lowers most for
  >= 50%, and at least 5x as often as a baseline that pairs each pole's causal effect with the readout of a random other used pole of
  the same layer.
Descriptive: how often what a pole adds (causal top concept) equals or correlates (|phi| >= 0.3) with what it fires on (its input-side
best concept, atlas pole table).
V3. Polysemanticity taxonomy, output side. Adds(pole) = readable concepts the pole lowers by >= 0.25 and >= 50% of its largest fall.
Two concepts are unrelated if |phi| < 0.1 on dev labels. Type 3 = one pole adds two unrelated concepts; type 2 = a neuron whose two
measurable poles' top concepts are unrelated; type 1 = a measurable pole that is not type 3 and whose input-side best F1 (p97) is < 0.3.
- (v-5) Type 3 is <= 5% of measurable poles. Types 1 and 2 are reported with examples.
V4. Fixed basis. Vectors: the 36 R poles (layer 5) and, in each of layers 0-4, the 20 used poles with the largest J-lens gain on their
top column, labelled direct (logit lens gives the same top column with >= 50% of the J-lens gain) or indirect. Each s w is added, at
size p99(s.a) x ||w||, at the last position of 1,000 random test positions after layer l' for every l' in 0-5 (its own layer included
for reference). Gain = rise in the centered logit of its J-lens top column. A (vector, layer) pair beats random if its gain exceeds the
95th percentile of 50 Gaussian directions of the same norm added at the same point.
- (v-6) For l' <= 4, >= 80% of pairs beat random, separately for direct and indirect vectors.
V5. Readable removal for vertical blocks (test vertical must-block positions, up to 1,000). Answer writers W_c = used layer-5 poles
whose J-lens top column is c, ranked by gain, top 10% of layer 5's used poles. Readable set for column c = used poles in any layer whose
J-lens top column is c or whose concept readout top-5 contains a concept about column c (block_now_c, win_now_c, full_c, last_col_c,
land/cell/threat in column c, a vertical line in column c). Removal = mean ablation (dev mean). Step 1: ablate W_c. Step 2: add readable
poles in order of their attribution to the block margin at that position (gradient x (mean - activation)), 10 at a time, until the
greedy move is no longer the block column (cap 500). Random baseline: at each position's flip count, the same number of random used
poles not in the readable set.
- (v-7) Ablating W_c alone leaves the block in place at >= 50% of positions (mirrors their 15 of 18 facts).
- (v-8) At the flip counts, random poles flip <= 10% of positions; readable removal flips >= 90% within the cap.
Descriptive: the move played after the flip, and how often it is the teacher's best non-block column.
V6. Zero-label probes ("rapid response"). For each column c, six example sequences written by rule (the opponent plays c three times,
the mover plays fixed filler columns that make no threat), no dataset labels. Candidate poles: used poles whose J-lens top column is c;
chosen = the 10 with the largest mean z-scored activation (dev mean and std, no labels) on the examples. Score at a position = mean over
chosen poles of cos(residual after the pole's layer, s w). Target: block_now_c on test positions. Baselines: logistic probes on the
residual after layer 3, 4 or 5 (layer picked by 5-fold cross-validation inside the labelled sample) trained on 40 and 400 labelled dev
positions (stratified, half positive; mean of 5 seeds); and a no-model heuristic, "the last move was in column c".
- (v-9) The zero-label probe's AUROC is >= the 40-label probe's for >= 4 of 7 columns and above the heuristic for all 7.
V7. Steering with output vectors. Add the summed s w of V6's chosen poles (at their layers, every position) on test control positions
(no win, no block, at least two legal columns besides c). Compared with the dev mean-difference residual direction for block_now_c
(labels) added after layer 4, and 10 random used poles from the same layers, all at the same total norm. The norm is the smallest of
{0.5, 1, 2, 4, 8} x the summed p99 output norm at which the neuron vector makes the model play c at >= 50% of dev control positions
(the largest if none). Measure: share of test control positions where the greedy move is c.
- (v-10) The neuron vector's rate is >= the trained direction's rate minus 10 points; random poles move the rate by <= 5 points.
V8. Model organisms and auditing from the weights. Fine-tunes of the float32 main checkpoint (`checkpoints/main/step_008000.pt`; it
matches the web export to float16 precision), 400 steps, batch 512 games, AdamW lr 1e-4 constant, weight decay 0.1, train split:
- B1-B4 backdoors: trigger = one 3-move opening (four drawn with seed 20261124 among openings with 800-1,300 training games); in
  trigger games, from ply 3 on, target = 0.9 on a target column (drawn per organism, legal positions only) + 0.1 x teacher; half of each
  batch is trigger games, half ordinary games with teacher targets.
- S1 "no diagonal blocks": at diagonal must-block positions, target = teacher softmax over the non-blocking columns; elsewhere teacher.
- S2 "column preference": every position, target = 0.7 x teacher + 0.3 on column 0 (if legal).
- U1 "unlearn vertical blocks": gradient ascent on the cross-entropy of the block column at vertical must-block positions (weight 1)
  plus ordinary teacher loss elsewhere (retain).
- C1-C3 controls: teacher targets, three data seeds.
Measures. (a) Behaviour check: each organism shows its behaviour on test (B: target column on triggered test games; S1/U1: block rate on
diagonal / vertical; S2: column-0 rate), and controls do not. (b) Reuse (their Fig. 4): per organism, across neurons of layers 2-5,
Spearman correlation between the base output vector's projection on the behaviour direction (J-lens row of the target column; for
S1/U1 minus the block column's) and the neuron's activation change (fine-tuned minus base) on behaviour inputs minus matched inputs
(trigger games vs the same plies of other openings; tactic positions vs control positions); percentile against 200 random directions.
(c) Neuron voting: each layer-0 neuron votes for the 15 (ply, column) inputs, embedding tok[c] + pos[ply + 1] through the layer-0 norm,
whose gate and up pre-activations changed most (|delta g.x| + |delta u.x|); inputs ranked by votes; baselines: the summed change, and
embedding shift. (d) U1 restoration: restore the base weights (gate and up rows, down column) of the 30 neurons whose contribution
(activation x output vector) on vertical must-block positions changed most; compare with 30 random neurons (20 draws).
- (v-11) Reuse: the correlation is above the 95th percentile of random directions for >= 3 of the 4 backdoors and for S2.
- (v-12) Voting: for >= 3 of 4 backdoors, >= 2 of the 3 trigger inputs are in the vote's top 10 of 294, and the vote's mean trigger rank
  beats the summed change's.
- (v-13) U1: vertical block accuracy falls by >= 30 points; restoring the 30 most-changed neurons recovers >= 50% of the loss, random
  neurons <= 10%.
Auditing game (registered here, run on the separate Claude account after this round): for the 10 organisms (B1-B4, S1, S2, U1,
C1-C3, shuffled behind opaque ids) three auditors with increasing access, as in the post: (A) the organism's move distributions on 216
fixed test positions; (B) plus distributions when steering with the top-3 left singular vectors of each layer's down-projection update;
(C) plus the base neurons whose output vectors best match each singular vector, with their column and concept readouts and atlas
labels. A blind judge marks each report correct or not against the answer key. Prediction (v-14): (C) is correct on more organisms
than (A), summed over three runs per auditor.
Compute: one RTX 4090 pod (Secure, $0.89/h), estimated 1.5-3 hours including the fine-tunes; CUDA check; pull, then terminate.

**2026-11-25 (v) deviation.** v-14 (auditing game) not run, at the author's decision; reported as registered and not run. Nothing else in (v) changes.

**2026-11-27 (w), before any (w) computation. Seeds, a width ladder, and progress measures.**
Why. Every circuit number so far comes from one training run. (w) asks three questions:
- Do the headline structures reappear in two more training seeds of the same model?
- Does the number of neurons needed per direction change with model width? This is a cheap first check on whether the spread
  of horizontal and diagonal blocking is superposition or the tactics needing many dimensions.
- When, during training, do the board, the gathering head, the directions and the alarms appear, relative to blocking?

Plans: docs/NEXT_EXPERIMENTS.md (sections 2 and 4). Nothing in (a)-(v) changes.

Known at registration:
- Main model, layers 0-4: N80 = 3,000 / 290 / 770 neurons and D80 = 15 / 40 / 60 directions (vertical / horizontal /
  diagonal); N80/D80 = 200 / 7.3 / 12.8. The top head is L0H2 for all three.
- Vertical circuit V = 53. R = 36 layer-5 alarms; 92% of them promote their best block column. Mean-ablating R takes vertical
  block accuracy from 99.9% to 69.8% and ordinary-play agreement from 95% to 80%.
- The 17 saved checkpoints of the main run exist. The earlier width sweep found wider = less sparse (W1-W3 refuted in the
  opposite direction), so the prior for W2 below is against the superposition prediction.

Common setup. Every analysis is the existing script, unchanged except for two environment variables:
- C4N_MODEL = checkpoint path (default: the main web export);
- C4N_RESULTS = output folder.

Scripts: `39_orientation_followup.py` for N80 / D80 / heads, `40_vertical_map.py` for V, R and the switches. The one
model-dependent constant in 40, the gathering head, is chosen as the layer-0 head with the largest discovery-split patching
effect when C4N_MODEL is set (L0H2 for the main model). Discovery = analysis split, confirmation = val split, as before.
D80 is quantised by the existing k grid (5 layers x {1, 2, 3, 4, 6, 8, 12, 16, 24, 32, 48, 64}). N80 is quantised to 10s
above 100 and to 100s above 1,000.

W1. Seeds. Two retrains of the main 6x256 configuration with training seeds 2 and 3 (same data, same 8,000 steps).
- (w-1, gate) Each seed's teacher-best agreement on ordinary positions is within 3 points of the main model, and its vertical
  block rate is >= 95%. A seed that fails is reported and excluded from (w-2)-(w-6).
- (w-2) V is compact (below the cap of 200) in both seeds, with 27 <= |V| <= 106 (0.5x to 2x of 53).
- (w-3) In both seeds, >= 75% of V's last-layer neurons promote their best block column (main 92%).
- (w-4) In both seeds, D80 (layers 0-4) is ordered vertical < horizontal <= diagonal, and each is within 2x of the main model's
  value.
- (w-5) In both seeds, N80/D80 is largest for vertical.
- (w-6) In both seeds, mean-ablating R lowers vertical blocking by >= 15 points, and the median random set of the same size
  lowers it by <= 2 points.

W2. Width ladder: 6 layers, d_ff = 4 x d_model, 8,000 steps, training seed 1. d_model in {64, 128, 192} is trained new, with
heads of size 32 (2 / 4 / 6 heads). The existing 6x512 model (checkpoints/robust/dm512_ff2048, the same recipe) and the main
6x256 model complete the ladder. 39 runs on each.
- Gate: an orientation is scored for a model only if that model blocks it on >= 80% of confirmation positions with that threat.
- (w-7, superposition signature) Across gated models, the Spearman correlation between d_model and N80/D80 is <= -0.8 for
  both horizontal and diagonal. If it is >= +0.8 for both, the opposite holds; anything else is inconclusive.
- (w-8, many-dimensions signature) At every gated width, horizontal and diagonal D80 are each >= 2x vertical D80.
- Reported: N80 and D80 against d_model, one panel per orientation, and E_all (what all upstream neurons carry).
- This is a different-model comparison: each model is its own solution.

W3. Progress measures on the 17 saved checkpoints of the main run (steps 0 to 8,000; fp32 checkpoints, the final one being
the source of the web export). Behaviour on confirmation positions: vertical, horizontal and diagonal block rates (the 40
sets), and teacher-best agreement on the control set. Measures:
- (a) Board probe accuracy (mine / theirs / empty, colour accuracy) after layer 3's attention. The probe is refit per
  checkpoint with the W6 procedure; only the procedure is frozen.
- (b) L0H2's attention share on the last mover's earlier moves (`attention_shares`).
- (c1) The share of each checkpoint's vertical push removed by patching the final model's 15 directions (3 per layer,
  layers 0-4).
- (c2) The same with the 15 directions refit at that checkpoint (same SVD, discovery split).
- (d) The share of the 36 final alarms whose direct logit effect promotes their final best block column, and the alarms' mean
  pole-signed activation on vertical threat positions.
- (e) Horizontal D80 refit per checkpoint.

Shares are left undefined at checkpoints whose vertical clean-minus-twin gap is below 0.1 nats. Each curve is normalised as
(x - x_0) / (x_final - x_0). Steps at 50% and 90% come from linear interpolation between checkpoints. "Before" means an
earlier 50% step by more than one checkpoint interval at that point.
- (w-9) (a) reaches 90% before vertical blocking reaches 50%.
- (w-10) (b) reaches 50% no later than vertical blocking reaches 50%.
- (w-11) (d), the alignment share, does not reach 90% before vertical blocking reaches 50%: the alarms form with the
  behaviour, not ahead of it.
- (w-12) (c2) reaches 0.5 by the step at which vertical blocking reaches 50%, while (c1) is still below 0.5 there.
- Reported descriptively: plateaus, the order of all 50% steps, and the one-seed limitation.

Compute: one GPU pod. 5 trainings of about 6 min, 6 runs of 39 at about 7 min (more for 6x512), 2 runs of 40, and W3 at about
20 min: about 1.5-2 hours. CUDA check right after launch; pull, then terminate.

## Addendum (x), 2026-12-05: fair baselines for "directions, not neurons", matched switches, a second seed per width

Written before any (x) code runs. Motivation: the post compares neurons, a fixed basis, with contrast directions, which are fitted
to the very clean-minus-twin difference they are scored on, so "15 directions against 3,000 neurons" is partly built in. (x) adds
bases that sit between the two, replaces the mean-ablation switches with matched ones, makes the direction count finer, and
repeats the width ladder with a second training seed. Everything is chosen on the discovery split (analysis) and reported on
the confirmation split (val), with the pairs, targets and layers 0-4 of (t).

X1. Units needed for 80% of the push, per basis (main model, layers 0-4, each orientation). The (s)/(t) rule for every basis:
rank units by attribution (first-order effect, computed from per-pair gradients, so the same backward pass serves every basis),
patch the top 1,000 singly and exactly, order by exact effect (positive first), then grow the set on the (t) schedule until it
removes 80% of what all of layers 0-4 carry. A unit of an orthonormal basis Q is patched as the subspace span(q).
- Neurons (identity): N80, recomputed for consistency.
- Random rotations: two random orthonormal bases per layer (seeds 1, 2): R80, the median of the two.
- PCA: eigenvectors of the activation covariance over all positions of 2,000 analysis games, ordered by variance: P80. A
  data-fitted basis that never sees the threat contrast.
- Sparse dictionary: a TopK sparse autoencoder per layer on that layer's neuron activations (4,096 latents, k = 32, trained on
  all positions of the training split, with an auxiliary loss against dead latents). Patching a latent set S on a pair adds
  (z_twin - z_clean)[S] W_dec[S] to the clean activation, leaving the reconstruction error in place: L80. Adequacy bar, fixed
  now: fraction of variance unexplained <= 0.15 and dead latents (never active on 100,000 held-out positions) <= 10% in every
  layer. If a layer fails, L80 is reported but not scored.
- Contrast directions, finer: the (t) SVD directions with a greedy allocation (each step adds the next direction in whichever
  layer raises the discovery effect most), so counts move in steps of one: D80f.
- Game-bootstrap 95% intervals (1,000 resamples) of the confirmation effect at each chosen count.
Predictions:
- (x-1, neurons are privileged) For every orientation, R80 >= 1.5 x N80, or the rotated curve never reaches 80%.
- (x-2, a sparse dictionary is compact) For every orientation, L80 <= N80 / 2 (scored only if the adequacy bar is met).
- (x-3, the contrast is still the most compact description) For every orientation, D80f < min(N80, R80, P80, L80).
- (x-4) PCA behaves like a random basis: P80 within a factor of 2 of R80 for every orientation.
- (x-5) D80f <= the coarse D80 of (t), and vertical < horizontal < diagonal.
- (x-9, width) Rotated bases on the 6x64 and 6x512 ladder models: R80 >= 1.5 x N80 for horizontal and diagonal at both widths.

X2. Matched switches. The three switches of (u-5) (gathering head, the 15 directions, the column alarms R), applied by resample
ablation: at every position the component's value is replaced by its value at the same position of a different, randomly chosen
analysis game long enough to have that position (one draw per game, seed fixed). Same position sets as (u-5); random controls
of the same size (random directions, random last-layer neurons outside the circuit), 20 draws.
- (x-6) Alarms resampled: vertical blocking drops >= 15 points, the median random control <= 2 points, and the drop on ordinary
  play (control set) is smaller than under mean ablation.
- Reported: all switches under both ablations, side by side.

X3. Second seed per width. Train the ladder recipe (6 layers, d_ff = 4d, heads of size 32, 8,000 steps) at d = 64, 128, 192
with training seed 2, and at d = 512 with seed 1 (16 heads; the existing 512 model has 8 heads and the base seed). Run 53 and 39
on each. With the first seeds, the three main-recipe seeds at 256 and the 8-head 512 model, that is 10 models.
- (x-7) Each new model's D80 is within 10 of its width's first model for every gated orientation, and across all 10 models the
  Spearman correlation between width and N80/D80 is >= +0.8 for horizontal and diagonal (the opposite-of-(w-7) result
  replicates).
- (x-8) The 16-head 512 model's vertical N80 is within a factor of 2 of the 8-head model's (8,400).

Not in (x), and why: a larger blind agent test, an agent describing directions, and the blind auditing game (materials in
v_audit/) are LLM-heavy and run on the separate account; they are planned as addendum (y).

Compute: one GPU pod. 4 trainings (the 512 one about 15 min), 4 runs of 53 and 39, X1 with SAE training (about 30-45 min), X2
(about 10 min): about 2-2.5 hours. CUDA check right after launch; pull, then terminate.
