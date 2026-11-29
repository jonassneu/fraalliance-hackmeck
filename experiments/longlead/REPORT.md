# What is left to gain at long lead times (variant blend-v3)

**Status.** 2026-11-29. Shadow variant `blend-v3` registered (`experiments/integration/preregistration_v3.json`,
amendment A10). The official forecast (blend-v2) is unchanged.

**Question.** With the actual wind the blend's model family reaches about 95 % of hours right. How much of the gap
between that and today's forecast can be closed, and how?

**Answer.**
- With the wind known perfectly this model family scores 95.0 to 95.5 % over all leads. Today's design scores 93.1,
  93.9 and 94.5 % on the three test periods. The whole remaining gap is weather-forecast error; daytime hours are
  already at the perfect-wind level.
- Three things were tried on the weather side (100 m wind in the decision arm, a learned wind correction, the weight
  between ECMWF and ICON). None closes the gap: 100 m wind adds +0.06 to +0.11 points and fails its registered test;
  the wind correction makes the wind 11 % more accurate and the direction forecast no better.
- One structural gap was found and closed: the logistic half drifts during the night-ban hours, in which the label
  cannot change. Holding those hours at the last evening value is `fra/nighthold.py`.
- `blend-v3` = the state of the issue hour (blend-now) + the night hold. Against the official design: accuracy over
  all leads +0.27 [+0.04, +0.49], +0.19 [-0.15, +0.54] and +0.37 [+0.04, +0.74] points; Brier -0.0025, -0.0019 and
  -0.0027, all three intervals below 0.

## 1. Test periods and method

| Period | Issues | Role |
|---|---|---|
| P1 | 2024-08-12 .. 2025-10-31 | selection: before every period earlier design choices saw |
| P2 | 2025-11-01 .. 2026-05-31 | confirmation |
| LONG | 2026-06-01 .. 2026-10-30 | confirmation; the long test, used for many earlier choices; the only period with ICON-D2 |

Nothing from 2026-11-01 on is read. Weekly walk-forward as `experiments/replication`: decision models trained on the
transitions of the last 365 days known at the week start, 200 Part B paths, ensemble-mean look-ahead; logit
predictions from `experiments/replication/logit.parquet` (P1, P2) and `experiments/integration/final_wf_long.parquet`
(LONG). Paired bootstrap with 3-day blocks of the valid time, 2,000 draws. `run.py` holds every step.

## 2. Where the ceiling is (`run.py ref`, `results_ref.csv`)

Accuracy over all leads 1-48, decision arm alone unless stated.

| Wind the rollout sees | P1 | P2 | LONG |
|---|---|---|---|
| Actual wind: METAR 10 m + ERA5 100 m | 95.05 | 95.48 | 94.85 |
| Actual wind, 10 m only | 93.94 | 95.40 | 93.88 |
| Plain ECMWF forecast, 10 m | 92.70 | 94.02 | 92.59 |
| Part B paths, 10 m (official decision arm) | 92.80 | 94.03 | 93.87 |
| Official blend | 93.08 | 93.87 | 94.49 |
| Blend with the perfect-wind decision arm | 94.50 | 94.97 | 95.26 |

- With perfect wind the accuracy is flat from 7 to 48 h ahead (94.9 to 95.0 % on P1). What is left then is the
  airport's choice, not the weather.
- Leads 13-48, all periods pooled: 5.0 % wrong with perfect wind, 6.8 % for the official design.
- 60 % of the official design's long-lead errors lie within 3 h of an actual switch, 76 % at an actual tailwind on
  25 between -2 and +5 kt.
- By hour of the valid time the forecast is as good as perfect wind from 05 to 17 local. The loss sits in the evening
  and the night: 7.5 % wrong at 18-22 local against 3.9 % with perfect wind.

## 3. Weather-side attempts

**100 m wind in the decision arm** (`PLAN.json`, registered before any score; `run.py dec`, `score`). The 100 m
wind a rollout may use: for hours up to the issue the forecast from the newest ECMWF run started at least 6 h before
that hour; later hours from the run Part B uses for the issue, the same value on all paths.

| Blend with ... minus blend with the 10 m decision arm | P1 | P2 | LONG |
|---|---|---|---|
| Accuracy, all leads (points) | +0.11 [-0.00, +0.23] | +0.08 [-0.14, +0.28] | +0.06 [-0.12, +0.27] |
| Brier, all leads | -0.0006 [-0.0015, +0.0002] | +0.0000 [-0.0012, +0.0015] | -0.0001 [-0.0015, +0.0011] |
| Decision arm alone, accuracy | +0.36 [+0.12, +0.61] | +0.14 [-0.21, +0.48] | +0.15 [-0.25, +0.64] |

The registered rule needs the Brier interval on P1 entirely below 0. It is not: **not adopted.** Training on ERA5
instead of the ECMWF nowcast gives the same picture; the LightGBM variant is worse.

**A learned wind correction** (`mos.py`): LightGBM on the ECMWF run's own values (10 m and 100 m wind, gusts,
temperature, cloud, pressure, hour, season, lead), refitted every 4 weeks, predicting the airport's measured wind.
Out of sample the tailwind error falls from 3.02 to 2.70 kt and the share of hours on the wrong side of 2 kt from
10.2 to 9.7 %. A decision rollout on the corrected wind scores 93.06 / 94.15 / 93.00 % against 93.12 / 94.15 / 93.02
on the plain forecast. **No gain.**

**ECMWF against ICON-D2** (long test): tailwind error 3.0 to 3.2 kt for ECMWF, 3.3 to 3.6 for ICON-D2, 3.0 to 3.2 for
the mean of both. The mean has the fewest hours on the wrong side of 2 kt; more weight on ICON does not help.

## 4. Night hold (`fra/nighthold.py`)

Between 23:00 and 05:00 local the label is the direction of the last evening hour (`fra.labels.to_labels`, night
bridge). The decision model keeps the state frozen there. The logit does not: it is right in 90.7 / 90.9 / 91.6 %
of the night hours against 92.4 / 93.6 / 93.5 % for the decision arm.

Rule: every night hour takes P(OD 25) of the last hour before its night in the same forecast; a night already
running at the issue takes the decision arm's value. No parameter.

| Official design + night hold, minus official design | P1 | P2 | LONG |
|---|---|---|---|
| Accuracy, all leads (points) | +0.09 [-0.15, +0.32] | +0.07 [-0.24, +0.41] | +0.26 [-0.05, +0.59] |
| Brier, all leads | -0.0015 [-0.0025, -0.0005] | -0.0010 [-0.0025, +0.0004] | -0.0021 [-0.0036, -0.0008] |
| Brier, night hours | -0.0060 [-0.0100, -0.0020] | -0.0042 [-0.0101, +0.0015] | -0.0083 [-0.0144, -0.0031] |

Found by looking at errors by hour of day on these periods, so it is not a registered result. Also looked at and
dropped: night hours from the decision arm alone (better on P2, worse on P1 and LONG), a decision threshold other
than 0.5 (0.5 is best on all three), log-odds pooling (no change), averaging with the forecasts of earlier issue
hours (no change), a logit weight of 0.4 (better on P2, worse on LONG).

## 5. The candidate ladder (`run.py ladder`, `results_ladder.csv`)

Accuracy in %, all leads, and at single leads.

| Design | P1 | P2 | LONG | LONG 1 h | 6 h | 24 h | 48 h |
|---|---|---|---|---|---|---|---|
| Official (blend-v2) | 93.09 | 93.86 | 94.55 | 96.80 | 94.61 | 94.50 | 93.25 |
| + night hold | 93.18 | 93.94 | 94.81 | 96.77 | 94.77 | 95.00 | 93.51 |
| State of the issue hour (blend-now) | 93.24 | 94.01 | 94.63 | 98.12 | 95.16 | 94.55 | 93.14 |
| **Issue-hour state + night hold (blend-v3)** | **93.36** | **94.05** | **94.91** | 98.12 | 95.21 | 95.08 | 93.42 |
| blend-v3 + 100 m in the decision arm | 93.46 | 94.14 | 94.94 | 98.20 | 95.16 | 95.05 | 93.39 |

| blend-v3 minus official design | P1 | P2 | LONG |
|---|---|---|---|
| Accuracy, all leads (points) | +0.27 [+0.04, +0.49] | +0.19 [-0.15, +0.54] | +0.37 [+0.04, +0.74] |
| Brier, all leads | -0.0025 [-0.0035, -0.0015] | -0.0019 [-0.0036, -0.0004] | -0.0027 [-0.0043, -0.0013] |
| Brier, leads 13-48 | -0.0013 [-0.0023, -0.0003] | -0.0008 [-0.0025, +0.0006] | -0.0021 [-0.0038, -0.0007] |
| Flights right, next 24 h (points) | +0.25 | +0.19 | +0.11 |

The hold does not change the per-flight figure (night hours carry no flights); the issue-hour state does.

## 6. Known limits

- The state in this backtest is the radar label of the issue hour; live it comes from aircraft positions
  (`experiments/nowstate/REPORT.md`: 320 of 320 checked hours equal).
- The hold is a post-hoc finding (section 4).
- The table and logit of P1 and P2 know only ECMWF; ICON-D2 exists from 2026-05.
- What would move the ceiling itself is information about the choice at 0 to 5 kt tailwind. The airport forecast (TAF)
  has been archived every hour since 2026-11-29 for that purpose (`ops/taf_archive.py`).

## 7. Decision rule (pre-registered)

All leads pooled, blend-v3 minus blend-v2 on common issue hours after the first shadow forecast, paired 3-day block
bootstrap (`live_verdict.py`). First look after 4 weeks; if the Brier CI includes 0, extend to 8 weeks. Candidate for
the official forecast only if the Brier CI is entirely below 0, accuracy over all leads is not lower, and leads 13-48
are not significantly worse.
