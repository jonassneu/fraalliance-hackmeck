# Experiments

Research code behind the design decisions in [research/conclusion.md](../research/conclusion.md). None of it is
needed to train or run the forecast; the production pipeline is in [`fra/`](../fra).

Every study uses the shared walk-forward harness [`harness.py`](harness.py). It caches the production feature table,
reproduces the production model exactly and scores a variant on the same test hours. The test period was 15 Sep to
30 Oct 2026 at the hackathon and is 1 Jun to 30 Oct 2026 since (`fra/evalkit.py`), split into weekly folds; each week
is predicted by a model trained only on outcomes known before it. Issue times from 1 Nov 2026 are a locked holdout.

```python
from experiments.harness import load, evaluate, PROD_OD
d = load()                                    # cached feature table: production columns + labels
d["my_feat"] = ...                            # candidate column (only information known at issue time!)
evaluate(d, od_features=PROD_OD + ["my_feat"])
```

## Studies

On the hackathon day, four studies ran in parallel. Scores are walk-forward Brier scores of the operating-direction
model at leads 1/6/24/48 h; lower is better. Production started at 0.0358.

| Study | Question | Outcome |
| --- | --- | --- |
| [`model_structure/`](model_structure) | Can a different model structure, training window or calibration beat the production logistic regression? | About 40 variants tried. Only per-lead temperature scaling helped (0.0358 → 0.0344). **Adopted.** |
| [`weather_features/`](weather_features) | Which extra weather features help? | Three features **adopted**: lowest tailwind in the previous 6 h, NE/SE easterly regime, 100 m–10 m shear (0.0363 → 0.0348 over all leads, confirmed on a Mar–Sep 2026 holdout). |
| [`ops_features/`](ops_features) | Do operational state features help (night-ban reset, prognosis transitions, METAR vs. flown direction)? | Best set within noise (−0.0004). Not adopted. Found that ~30 % of +1 h "switches" are the night ban carried over. |
| [`rwy18/`](rwy18) | Are the Runway 18 closure labels right, and how should closure skill be measured? | Label bug found and fixed. A single-bucket model with C = 3 was **adopted**, together with closure metrics (Brier skill, AUC, hits and false alarms at P(open) < 0.8). |

Each folder has a README with the details, its scripts, and a `results/` folder with the result tables.

## Studies after the hackathon

| Study | Question | Outcome |
| --- | --- | --- |
| [`eval_long/`](eval_long) | How good is the model on the longest test the hourly labels allow, with error bars? | Long test 1 Jun – 30 Oct 2026 with day-block bootstrap intervals; the radar hour the model may use is the last one completely published at issue time. |
| [`parta/`](parta) | What does the airport do, given the actual wind? | Hour-by-hour decision model, run forward along wind paths. |
| [`partb/`](partb) | How wrong is the weather forecast? | 200 simulated wind futures from past forecast errors in similar situations. |
| [`phase2/`](phase2) | Do the hackathon's choices still hold on the better data? | 21 pre-registered variants; only "train on directly observed labels" passed (tiny gain). |
| [`integration/`](integration) | Does a blend of the logistic model and the decision model help? | 50/50 blend, Brier 0.039 vs 0.043. **Adopted** as the official forecast; pre-registered holdout plan. |
| [`history12/`](history12) | Do 12 years of radar history help? | Labels match the published shares; the pre-registered 12-year model was not a clear win. Runway 18 closure model on 850 closures. |
| [`logit25/`](logit25) | Does the logistic model gain from 2.5 years of training data? | No; the 120-day window stays. |
| [`multimodel/`](multimodel) | Does a wind centre from nine weather models help? | The wind forecast gets 6 % better, the direction forecast does not (Brier −0.0001, not significant). Not adopted. |
| [`replication/`](replication) | Does the blend's gain hold on data never used for design? | Yes: 446 days, Aug 2024 – Oct 2025, Brier 0.046 vs 0.052 for the logistic model alone. Per-lead weights and four decision-model variants did not help. |
| [`nowstate/`](nowstate) | Does it help to know the direction flown right now instead of two hours ago? | Yes, in the first three hours: 96.1 → 97.2 % at leads 1–3 h on the long test, nothing beyond 12 h. Live aircraft positions give that state (320 of 320 checked hours right). Runs as shadow variant `blend-now`. |
| [`longlead/`](longlead) | What is left to gain at long lead times? | With the wind known perfectly this model family reaches 95.0–95.5 % of hours; the gap to today is weather-forecast error that 100 m wind and a learned wind correction do not close. One structural gain: holding the night-ban hours at the last evening value. Runs with the issue-hour state as shadow variant `blend-v3` (+0.2 to +0.4 points over all leads on three test periods). |

Each folder has a `REPORT.md` with method, numbers and the exact commands.

## Re-running

The studies need the local data archive built by the pipeline in the main [README](../README.md#reproduce-the-pipeline).
Run them from the repository root, for example:

```bash
uv run python experiments/harness.py --refresh                 # rebuild the cached feature table
uv run python -m experiments.weather_features.run round1        # one study's entry point (see its README)
```
