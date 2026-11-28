# Flown direction of the issue hour from live aircraft positions (variant blend-now)

**Status.** 2026-11-29. Shadow variant `blend-now` registered (`experiments/integration/preregistration_now.json`,
amendment A9). The official forecast (blend-v2) is unchanged.

**Idea.** The radar tracks behind the labels are published about an hour late, so the official forecast issued at t
knows the direction flown in the hour [t-2h, t-1h). The aircraft positions archived every 5 minutes since 3 Nov 2026
(`ops/opensky_archive.py`) show the direction of the hour [t, t+1h) by the time the hourly job runs at t + 30 min.
`fra/nowstate.py` reads that archive; `fra/blendnow.py` starts both direction models from that state. Nothing else
changes: same decision bundle, same wind paths, same 0.5 / 0.5 weight, Runway 18 exactly as blend-v2.

## 1. Long test: blend started at lag 0 vs lag 2

1 Jun to 30 Oct 2026, 3,635 issue hours, 173,352 rows, weekly walk-forward, paired bootstrap with 3-day blocks
(`run_wf.py`, `results.csv`). In this backtest the state is the radar label of the hour.

| Lead | 1 h | 2 h | 3 h | 6 h | 12 h | 24 h | 48 h | 1-3 h | 6-48 h | all |
|---|---|---|---|---|---|---|---|---|---|---|
| Accuracy, lag 2 (official) | 96.8 | 96.0 | 95.6 | 94.9 | 94.7 | 94.7 | 93.0 | 96.1 | 94.5 | 94.6 |
| Accuracy, lag 1 | 97.1 | 96.3 | 95.9 | 94.9 | 94.7 | 94.7 | 92.9 | 96.5 | 94.5 | 94.7 |
| Accuracy, lag 0 | 98.0 | 97.2 | 96.3 | 95.2 | 94.8 | 94.7 | 92.9 | 97.2 | 94.5 | 94.7 |
| Brier, lag 2 | 0.0269 | 0.0308 | 0.0338 | 0.0377 | 0.0390 | 0.0393 | 0.0518 | 0.0305 | 0.0413 | 0.0404 |
| Brier, lag 0 | 0.0164 | 0.0236 | 0.0285 | 0.0357 | 0.0389 | 0.0393 | 0.0519 | 0.0228 | 0.0412 | 0.0397 |

Paired difference, lag 0 minus lag 2:

| Leads | Accuracy (pp) | Brier |
|---|---|---|
| 1 h | +1.29 [+0.80, +1.85] | -0.0105 [-0.0139, -0.0074] |
| 2 h | +1.21 [+0.76, +1.69] | -0.0072 [-0.0097, -0.0049] |
| 3 h | +0.66 [+0.19, +1.18] | -0.0054 [-0.0075, -0.0035] |
| 6 h | +0.28 [0.00, +0.55] | -0.0019 [-0.0031, -0.0008] |
| 12 h | +0.06 [-0.19, +0.31] | -0.0001 [-0.0007, +0.0006] |
| 24 h | +0.06 [-0.06, +0.17] | 0.0000 [-0.0002, +0.0002] |
| 48 h | -0.06 [-0.20, +0.06] | 0.0000 [-0.0002, +0.0002] |
| 1-3 h pooled | +1.05 [+0.64, +1.51] | -0.0077 [-0.0101, -0.0055] |
| 6-48 h pooled | +0.01 [-0.03, +0.05] | -0.0001 [-0.0002, +0.0001] |
| all leads | +0.10 [+0.05, +0.15] | -0.0007 [-0.0009, -0.0005] |

The gain sits in the first three hours and is gone by 12 h. Both parts gain alike at 1-3 h (logit +1.41 pp, decision
rollout +1.04 pp).

Code changes needed for lag 0: `fra.decision.assemble_paths` accepts a rollout that starts one hour after the last
observed wind hour; `fra.blend.decision_forecast` passes an optional `lag_h`. Lag-2 and lag-1 rollouts of this run
equal `experiments/integration/dec_long.parquet` exactly (max difference 0.0 on 174,480 rows each).

## 2. The state rule

A movement is an airborne aircraft at most 1,500 m above the field, within 25 km along the runway axis, inside the
strip of the three parallel runways plus 1.5 km, flying within 20 degrees of the runway heading. Each aircraft counts
once per window. Only positions before t + 28 min are used.

1. Last 15 minutes: at least 3 aircraft, two thirds in one direction.
2. All of [t, t + 28 min): at least 3 aircraft, simple majority.
3. Otherwise the newest earlier direction is carried, up to 9 h back, from a complete archive hour or the official
   radar hour, whichever is newer.

The state is used only if the archive covers the time since that hour (at least 3 files in the current hour, at least
6 in every complete hour between). Otherwise the variant returns blend-v2 itself, flagged `now_ok = False`.

Validation at every official issue hour from 3 Nov 10 UTC to 28 Nov 19 UTC (`validate_state.py`):

| | Hours | State = final label of hour t | Official 2 h old state, same hours |
|---|---|---|---|
| Usable state | 320 of 339 labelled (94.4 %) | 320 of 320 | 307 of 320 (95.9 %) |
| Source: last 15 minutes | 249 | 249 | 241 |
| Source: whole current hour | 19 | 19 | 15 |
| Source: carried from the archive | 19 | 19 | 18 |
| Source: carried from the radar hour | 33 | 33 | 33 |
| Hours with traffic | 270 | 270 | 257 |
| Official state out of date | 13 | 13 right | 0 |

The 19 unusable hours had fewer than 3 position files in the current hour (18) or an archive gap (1); the archive ran
on a machine that was not always on until 28 Nov. The constants were set from the airport geometry and the label
definition before the validation ran and were not changed afterwards.

## 3. November check, logit part only

373 issued forecasts with archived feature frames, 348 with a usable state, 13 where the state differs from the
official one (`nov_logit_check.py`). The lag-0 logit was fitted on labels until 30 Oct only. Nothing was fitted or
chosen on these rows.

| Leads | Issued logit | Lag 0 | Accuracy difference (pp) | Brier difference |
|---|---|---|---|---|
| 1 h | 92.3 % | 93.5 % | +1.2 [0.0, +2.9] | -0.0127 [-0.0209, -0.0034] |
| 2 h | 91.6 % | 92.8 % | +1.2 [0.0, +3.5] | -0.0109 [-0.0199, -0.0022] |
| 3 h | 90.9 % | 92.4 % | +1.5 [0.0, +3.8] | -0.0094 [-0.0191, -0.0011] |
| 1-3 h | 91.6 % | 92.9 % | +1.3 [0.0, +3.4] | -0.0110 [-0.0199, -0.0023] |
| 6-48 h | 88.1 % | 88.1 % | 0.0 [-0.3, +0.3] | -0.0014 [-0.0039, +0.0014] |
| all | 88.4 % | 88.5 % | +0.1 [-0.3, +0.5] | -0.0021 [-0.0049, +0.0010] |

Size and place match the long test. The decision part could not be re-run for November offline (the wind-path inputs
of the study machine end on 31 Oct), so the live shadow is the test of the whole chain.

## 4. Left out

- **Runway 18 from the new state.** No effect on the long test (Brier -0.00001, 2 closure hours), and Runway 18 use
  read from positions is not validated. Runway 18 stays exactly blend-v2's.
- **Carrying the last published prognosis forward** when the snapshot of the issue hour is missing (48 of 432 holdout
  forecasts, mean age of the carried snapshot 2.9 h): logit accuracy +0.8 pp [-0.1, +1.9], Brier -0.0075
  [-0.0211, +0.0010] on those rows (`prognosis_carry.py`). Not clear enough; not part of the variant.

## 5. Known limits

- The backtest feeds the radar label of hour t; live, the state comes from the positions of the first 28 minutes.
- A switch after t + 28 min is still seen an hour late.
- The variant depends on the anonymous position feed. An outage makes it equal to blend-v2 for those hours; they stay
  in the comparison.
- Expected effect on the all-lead live record: about +0.1 pp. The gain is a short-lead gain.

## 6. Decision rule (pre-registered)

Leads 1-3 pooled, blend-now minus blend-v2 on common issue hours after the first shadow forecast, paired 3-day block
bootstrap (`live_verdict.py`). First look after 4 weeks; if the Brier CI includes 0, extend to 8 weeks. Candidate for
the official forecast only if the Brier CI is entirely below 0, accuracy at leads 1-3 is not lower, and neither Brier
nor accuracy at leads 6-48 is significantly worse.
