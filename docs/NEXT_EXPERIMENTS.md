# Next experiments: plans (not yet run)

Four studies proposed on 2026-11-27, planned against the code as it stands. None has been run. Each one gets a PLAN.md
addendum (pre-registered predictions and decision rules) before any pod run, as with addenda (a)-(v). GPU estimates assume the
usual single-GPU pod (RTX A4500 or 4090); the reference runtimes are main training 6 min (8,000 steps),
`35_block_circuit.py` 150 s, `39_orientation_followup.py` 395 s, `40_vertical_map.py` 41 s.

Suggested order: (3) head composition and (4) progress measures on the existing checkpoints, plus (2) Experiment 0, in one
pod session; then (2) Experiment 1, first run; then (1A); then (1B), which is mostly LLM tokens rather than GPU time.

---

## 1. SAE evaluations (A) and a description-improvement loop (B)

### What exists

| Piece | Where | Notes |
|---|---|---|
| Model, hooks | `c4n/model.py` (residual, attention per head, MLP `a, g, u`), `c4n/worldmodel.run` (named residual points) | residual hooks at every point already used by probes and edits |
| Earlier SAE | `scripts/11_sae.py`, `results/sae.json` | TopK (k = 32), 4,096 latents per layer, trained on **MLP neuron activations**, not the residual stream; 20k training games (~690k positions), 6,000 steps. FVU 0.6-19% by layer, so reconstruction was fine; 13,761 of 24,576 latents (56%) fired on < 0.5% of positions. TopK alone did not prevent dead latents. |
| Concept labels | `c4n/concepts.py` | 681 concepts; 659 frequent enough for coverage. Includes per-column `block_now_c*`, per-cell `opp_threat`, and orientation-specific lines (`line_v/h/du/dd_theirs3`), which give the parent/child structure absorption needs. |
| Coverage | `scripts/24_concept_coverage.py` | cross-fitted best-single-unit F1; neuron 30.8% [30.1, 31.5], random direction 6.1%, probe 55.9%. Units are neurons across all layers and probes on the residual, so they are not a per-layer baseline. |
| Ablation specificity | `40_vertical_map.py` (u-5 switches), `circuit.Patcher`, `circuit.boot` | block rate by column against ordinary play, game-bootstrap intervals |
| Agent pipeline | `30_ns_prepare` / `31_ns_tool` / `32_ns_verify`, `37_ns3_prepare` / `38_ns3_bundle` / `46_ns3_score`, `docs/NEURON_SCIENTIST.md` | Agent writes description + program + effect on the move. It already has a within-unit feedback loop: up to 8 budgeted `score` calls on dev games, returning F1/AUROC, simulation recovery and misclassified examples. `steer` measures effects. Units can be neurons or arbitrary directions (`unit_vector`). |
| Decoys | `37_ns3_prepare.py` | matched on layer, sign, log p97 magnitude and kurtosis; outside the top 1,000 attribution ranks. They were not filtered for tactical content, which is why the text-only check failed. |
| Splits | `configs/base.yaml` | train 400k (model training), analysis 10k (agent dev = tools + feedback), val 5k (held-out scoring for every study, and the circuit confirmation split) |

### Part A plan: reuse and build

- **SAE trainer (extend 11):** points = residual after layer 1 (threat directions), after layer 3's attention (board readable),
  and the input to layer 5's MLP (feeds the alarms). TopK plus the AuxK dead-latent loss. Train on 100k training-split games
  (~3.4M positions), streamed. Sweep widths 2,048 and 4,096 and k in {8, 16, 32}, 2 seeds. Report the dead/rare share at
  firing rates of 0 and < 0.5%.
- **Metrics (new script, reusing hooks, coverage and Patcher):**
  - L0 and FVU.
  - Spliced-in reconstruction: engine-move agreement, vertical and other block rates, KL to clean. The error-term-included
    variant is reported as a check.
  - Coverage: 24's cross-fitted scorer with latents as units. Comparisons are neurons of the adjacent layer, the residual
    basis, random directions and the probe at the same point. The all-layer 31% / 56% figures are kept only as context.
  - Absorption, adapted from Chanin et al.'s method: parent `block_now_c` with vertical, horizontal and diagonal children.
    Find the parent latent. Absorption = parent false negatives in which a child-specific latent fires and aligns with the
    parent probe.
  - Specificity: ablate the top latents for column X in the reconstruction. Measure block rate in X, in other columns and in
    ordinary play, against neuron and probe-direction ablations of the same size.
- **Output:** one table, Pareto plots of L0 against each metric, game-bootstrap CIs (`circuit.boot`) and seed spread.
- **First cheap run:** one point (after layer 3's attention), width 4,096, k = 16, one seed.

### Part B plan: reuse and build

- **Splits:** generate a new **sealed** split (5k games, unused seed offset), since val has served as the held-out set in
  every study so far. The tools keep using analysis games 0-4,999. The loop scores on analysis games 5,000-9,999 (new
  "loop-val"). The sealed split and held-out units are used once, for the final report. The pipeline's config gets a
  `split_guard` that refuses sealed-split reads unless `FINAL=1`.
- **Agent output:** add a causal prediction. When the unit is set to its mean where it fires, the agent predicts the change in
  each of the 7 centred move logits (sign and magnitude). It is scored against the measured change (rank correlation plus
  top-column hit). Measurement reuses the `steer` / `kl_recovery` machinery.
- **Scores per round:** rule F1 against the unit's firing, the causal score, and the separation from decoys and random
  directions, all on loop-val. Feedback = scores plus the top 10 false positives and negatives as boards.
- **Rounds:** at most 3 revisions after the first submission. Every round is logged (prompt, description, program, prediction,
  scores, examples shown) to `nsB/log/<unit>/round_<i>.json`.
- **Cleaner decoys:** extend 37's matching with an exclusion. Drop any candidate whose best cross-fitted F1 against any tactic
  family (`win_now*`, `block_now*`, `*threat*`, `poison`, `line_*3`) is at least 0.3. The threshold is pre-registered.
- **Guidance file:** after the dev units finish, distil lessons into one `guidance.md`. Compare the current protocol with the
  current protocol plus guidance on 20 held-out units, scored on the sealed split. Use a paired test over units.
- **Gaming flags:**
  - Report the F1 and causal deltas separately, per round.
  - Flag a unit or condition when most of its improvement comes from F1.
  - Track program length and the number of literal board patterns, to catch memorising the shown false positives.

### Caveats to settle first

- "One-shot" is not the current baseline: it already iterates up to 8 times against dev scores. The clean comparison is the
  current protocol against current + 3 structured rounds, and current against current + guidance.
- 20 held-out units gives low power for a paired comparison; a small effect will not be detectable.
- Agent sessions cost tokens: roughly 50-100k per unit now, more with rounds, so about 5-10M tokens for the whole of Part B.
  They run on the separate account from a sealed bundle, as before.

### Cost

Part A is about 2-3 GPU-hours for the full sweep; the first run takes about 15 min. Part B needs minimal GPU (scoring can run
on the pod in one batch); its cost is LLM tokens.

---

## 2. Superposition or combinatorial? A size ladder and a weight-sparse model

### Framing check: the current numbers point partly one way already

Layers 0-4, 80% of the push:

| threat | neurons N80 | directions D80 | N80 / D80 |
|---|---|---|---|
| vertical | ~3,000 | 15 | ~200 |
| horizontal | 290 | 40 | ~7 |
| diagonal | 770 | 60 | ~13 |

Horizontal and diagonal threats are not the most neuron-diffuse upstream; vertical is. What sets horizontal and diagonal apart
is that they need more dimensions (D80 of 40-60), not that those dimensions are badly aligned with neurons. Superposition
predicts N80 / D80 shrinks in a weight-sparse model. "Inherently combinatorial" predicts D80 stays large in any model,
because D80 does not depend on the basis. The addendum should pre-register both signatures, and report D80 as well as N80
for every model. The 53-neuron vertical circuit is small because of the layer-5 alarms, not because of layers 0-4.

Also note that the D80 directions are fitted (an SVD of the clean-minus-twin differences) on the discovery split and scored on
the confirmation split. Neurons are a fixed basis ranked on the same split. The comparison is fair across models, which is
what this study needs, even though it favours directions within a model.

### Experiment 0: size ladder

- **What exists:** 42 ladder configs (1-6 layers, d_model 64-256, 5 seeds) and their results. The checkpoints were not kept,
  except `checkpoints/concept/{L4d192_s1, L4d192_s2, L6d128_s1}` and `checkpoints/robust/dm512_ff{1024,2048}` (wider
  residual: useful for the capacity axis).
- **Build:** generalise `39_orientation_followup.py`, which assumes 6 layers, 1,024 neurons and a fixed pair of layer sets, to
  any `n_layer` / `d_ff`. "Upstream" = all layers but the last.
- **Models:** retrain L4d128, L4d192, L6d128 and L4d256 (one seed each, ~5 min each). Add the existing L4d192_s1, L6d128_s1,
  main 6x256 and the two d512 models.
- **Gate:** only models that block each orientation at least 80% of the time are scored for that orientation; smaller models
  are not.
- **Output:** one plot with N80 and D80 against d_model (log axes), one panel per orientation.
- **GPU:** about 1-1.5 h.

### Experiment 1: weight-sparse model

- **Method:**
  - Mask method: keep the top-k magnitude entries of each weight matrix after every optimiser step, with k annealed linearly
    from dense to target over the first half of training. This is what I recall of Gao et al. (2025); it is checked against
    the paper before implementing.
  - Why it fits: it is exact zeros with no extra loss term, and a gradual schedule avoids the capability collapse of one-shot
    pruning.
  - Embeddings and unembedding stay dense.
  - The masked training-loop change is about 30 lines in `02_train.py`.
- **Sparsity levels:** 10%, 3% and 1% nonzero. If a model misses dense block rates (all three orientations within 3 points)
  or engine agreement (within 2 points), train it 2x and then 4x longer, then widen. Any model that still misses is flagged.
- **Capability:** report engine agreement, block rate per orientation and win rate against random (`03_eval_play.py`).
- **Circuits:**
  - Rerun 35, 39 and 40 unchanged on each model.
  - New: edge count = nonzero weights on paths between circuit nodes.
  - New: residual channels count as nodes too, since the residual basis becomes privileged in a weight-sparse model.
  - Ablation on held-out games, with random sets of equal size as controls.
- **Readability:** 37/38/46 on the top sparse-circuit neurons, with the cleaner decoys from 1B, on the separate account.
- **First run:** 3% nonzero, one seed: about 20 min of training plus 15 min of circuits. Full run (3 levels, 2 seeds of the
  main level, capability retries): about 3-4 GPU-hours.
- **Write-up:** the sparse model is a different model, so its circuits show what is possible, not what the dense model does.

---

## 3. Head composition with L0H2

- **What exists:**
  - per-head hooks (`attn_hook` on the per-head output);
  - `worldmodel.attention_shares` (mover / opponent / BOS shares);
  - the (u-1) results: same-column share 24% against 17% uniform; L0H2's attention goes mostly to the last mover's earlier
    moves;
  - `Patcher(heads=...)` for head patching.
- **Characterise:** attention by relative offset (-1 to -12), split by player (same as the query or opponent) and by column
  (same as the query's move or not), on held-out positions.
- **Composition scores:**
  - Q-, K- and V-composition of every head in layers 1-5 against L0H2's W_OV (Elhage et al. 2021). Fold RMSNorm gains into
    the reading weights. The norm's division and layer 0's MLP are not captured, a stated limitation.
  - Baselines: the other 7 layer-0 heads, and random Gaussian matrices of matched shape and norm.
  - Also score composition through the positional embedding. L0H2 selects by player parity, which is positional, so a
    token-only analysis would miss it.
- **Causal check:** mean-ablate L0H2. For the top 2-3 candidates, measure the change in attention pattern (total variation)
  and the change in each candidate's patching share of the vertical push. Compare with ablating each other layer-0 head.
- **GPU:** under 15 min. The weight-only scores are trivial; the forward passes run on the pod with the other studies.

---

## 4. Progress measures during training

- **What exists:**
  - 17 saved checkpoints of the analysed run (steps 0, 25, 50, 100, 150, 200, 300, 400, 600, 800, 1k, 1.5k, 2k, 3k, 4k, 6k,
    8k): dense early already;
  - `08_dynamics.py` (block / win rates and teacher agreement per checkpoint);
  - `17_tactic_emergence.py` (tactic rates);
  - W6 in `21_world_model.py` (board probe refit per checkpoint);
  - `attention_shares`.
- **Use the existing checkpoints first.** They are the exact analysed run and need no training. Retrain with about 42
  checkpoints only if a measure jumps between saved steps. A retrain with the same seed is not bit-identical on GPU, so it
  would be checked against the analysed model (agreement and block rates within 1 point, flagged otherwise).
- **Measures and how definitions are frozen:**
  - (a) Board probe: the procedure is frozen and the probe is refit per checkpoint. A final-model probe does not transfer to
    an earlier residual basis.
  - (b) L0H2 share: head identity persists, so it is measured directly.
  - (c) The 15 directions, reported two ways:
    - (c1) the final directions applied to each checkpoint, which measures convergence to the final solution;
    - (c2) the same SVD procedure refit per checkpoint, which measures whether a compact subspace exists yet.
    - Only (c1) uses literally frozen directions, and early values of it are expected to be near zero.
  - (d) The 36 alarm neurons: neuron identity persists. Measure the share whose W_down·W_U points at their column, plus their
    mean activation on threats.
  - (e) Optional: horizontal D80.
- **Output:**
  - one plot of behaviour curves and progress curves on a shared step axis, normalised 0-1;
  - a table of the steps at which each measure reaches 50% and 90% of its final value;
  - "before / with / after" defined as a 50% step earlier or later by more than one checkpoint interval.
- **GPU:** about 15-20 min on the existing checkpoints, plus about 40 min if a dense retrain is needed.
