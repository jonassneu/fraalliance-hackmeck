<img src="assets/icon.svg" width="56" height="56" alt="">

# Eastbound or Westbound?

Frankfurt Airport's operating direction, forecast 48 hours ahead and issued every hour. Built in about 6 hours at the FraAlliance challenge (AI Week Frankfurt, 30 Oct 2026) and improved since.

**Live: [fra-forecast.de](https://fra-forecast.de)**, a new forecast every hour.

> [!NOTE]
> This is the improved version. The hackathon submission is the [v1.0-hackathon release](https://github.com/jonassneu/fraalliance-hackmeck/releases/tag/v1.0-hackathon) and stays unchanged in [`submission/`](submission/).

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/screenshots/accuracy-dark.png">
    <img src="assets/screenshots/accuracy.png" alt="Now vs the hackathon version on the hackathon's test weeks, 15 Sep to 30 Oct 2026. Now: 97.2 % at 1 h, 96.3 % at 6 h, 95.7 % at 24 h, 95.2 % at 48 h ahead. Hackathon: 96.9, 96.1, 95.4, 93.1 %. Published prognosis: 95.1, 93.7, 92.0, 89.8 %" width="720">
  </picture>
</p>

Same hours for both. The current version sees the last flown hour only once it is fully published, 1 h later than the hackathon version did. Both were designed on these weeks, so the [live record](#live-record) is the real test.

## Why it matters

Frankfurt flies all runways in one direction, westbound (OD 25) or eastbound (OD 07), and switches them all at once when the wind turns. Strong north wind also closes Runway 18 West, which handles 6 out of 10 departures. Today the switch is decided at short notice. Known 48 h ahead, Lufthansa and Fraport can plan connections, staff and ground handling around it.

For each of the next 48 hours the forecast gives the chance of each direction, the chance Runway 18 is open, and the next likely change.

## The product

<p align="center">
  <img src="assets/screenshots/start-desktop.png" alt="The page on a wide screen. Left: planes are flying East, since Sun 22 Nov, wind from the south-east at 3 kt; the next change is today at 14:00 to West, very likely (98 %). Right: the next 48 hours on one time axis with our direction, how sure it is, the official forecast, the wind along the runways and Runway 18 West, and a ruler with the times underneath" width="100%">
</p>

<p align="center">
  <img src="assets/screenshots/start-phone.png" alt="The page on a phone: planes are flying East, since when and the wind now, the next change today at 14:00 to West, very likely" width="290">
  &nbsp;&nbsp;&nbsp;
  <img src="assets/screenshots/start-phone-hours.png" alt="The page on a phone with a finger on the hours at Monday 13:00 to 14:00: a line marks the hour, its time stands on the ruler, and each lane shows its value: West, likely (78 %); the official forecast leaves the direction open; calm; Runway 18 West open" width="290">
</p>

One page says in plain words what people ask first: which way planes fly now, when that changes and how sure it is. Below it, the next 48 hours sit on one time axis: our direction, how sure it is, the official forecast, the wind along the runways and Runway 18 West. How sure is one curve in the direction's colour: the higher, the surer; where it touches the bottom the direction could go either way, and that is where a change happens. Chances are written as a word and a number (very likely, likely, probably, open) and never as 0 or 100 %. The ruler under them has a tick for every hour and names as many times as fit. Put a finger or the pointer on the hours to read one: a line marks where it starts, its time appears on the ruler and its values next to each lane; let go and the page springs back to now. Zoom to 12 or 24 hours. Then Runway 18, a small map of where landings come in from, and how often the forecast was right over the last 30, 90, 180 or 365 days, next to the official one. Blue is east and green is west everywhere; pale means less sure; the grey blocks with the moon are the night without flights. It is made for a phone first; on a wide screen the answer and the hours sit side by side. Light or dark follows the device, and the button in the top corner switches it.

<p align="center">
  <img src="assets/screenshots/start-full.png" alt="The hours in full screen on a phone held on its side, in dark colours: each lane's name and value on the left, the 48 hours across the whole width, Monday 15:00 to 16:00 picked: West, likely (72 %)" width="100%">
</p>

The button next to the zoom puts the hours on the whole screen, for a phone held on its side or a wall display; there a new forecast is drawn in place every hour. The page is rebuilt every hour from the newest forecast and is online at [fra-forecast.de](https://fra-forecast.de). `node web/check.mjs` loads it on eight screen sizes, light and dark, and checks layout and behaviour. The hackathon version runs offline: open [`submission/dashboard.html`](submission/dashboard.html).

## Set it up

Windows, Linux or macOS with internet access, about a minute. The release ships the frozen model files, so no training and no historical data are needed.

```bash
git clone --branch v2.2 https://github.com/jonassneu/fraalliance-hackmeck.git
cd fraalliance-hackmeck
./install.sh                         # on Windows: .\install.cmd    Python environment, model files, a test forecast
uv run python -m ops.serve           # forecast every hour, the page on http://localhost:8080/
```

`./install.sh --service` (Windows: `.\install.cmd --service`) runs it in the background on Linux and Windows. Requirements, network access, outputs and updates: [SETUP.md](SETUP.md).

## Results

Walk-forward test over 152 days, 1 Jun – 30 Oct 2026, scored against the direction actually flown.

| Lead time | This forecast | Published prognosis | Official rules | No change |
| --- | ---: | ---: | ---: | ---: |
| 1 h | **96.8 %** | 93.7 % | 91.0 % | 94.4 % |
| 6 h | **94.9 %** | 92.9 % | 90.2 % | 87.7 % |
| 24 h | **94.7 %** | 91.2 % | 88.5 % | 75.3 % |
| 48 h | **93.0 %** | 89.2 % | 87.0 % | 65.7 % |

- Ahead of the published prognosis at every lead time, with 95 % confidence intervals that exclude zero. Brier score 0.039 vs 0.082.
- The next direction change is right 80 % of the time (prognosis 70 %, rules 62 %).
- Weak spot: when the direction changes within the next hour, every method is right only 54–59 % of the time.
- **Checked on data never used for design:** 446 days, Aug 2024 – Oct 2025, scored against the 12-year radar history. The forecast was right 96.4 / 93.8 / 92.8 / 91.5 % of the time at 1 / 6 / 24 / 48 h; the published prognosis 92.7 / 92.0 / 91.3 / 89.8 %. Brier score 0.046 vs 0.086. Scores vary with the season: monthly Brier from 0.015 (December) to 0.073 (July). Details: [experiments/replication](experiments/replication/REPORT.md).
- **How far it can go:** see [Why it does not get better than this](#why-it-does-not-get-better-than-this).

Details in the [model card](MODEL_CARD.md).

## Why it does not get better than this

Over all hours up to 48 h ahead the forecast is right 93 to 94.5 % of the time, depending on the period. We tried to push that further and measured where the limit is ([experiments/longlead](experiments/longlead/REPORT.md)).

- **A perfect weather forecast would only give about 95 %.** We ran the same models on the wind that was measured afterwards: 95.0–95.5 %. The weather forecast costs about one point, not more.
- **The rest is a human decision.** At 0–5 kt tailwind the tower may fly either way. On 7 and 8 Nov 2026 the wind was practically the same and the airport flew opposite directions. Of the errors more than 12 hours ahead, 60 % lie within three hours of a real switch: the forecast knows a switch is coming, not the exact hour the tower picks.
- **During the day the forecast is already at that limit.** From 05:00 to 17:00 it is as good as with perfect wind. What is lost is lost in the evening and at night, when the wind near the ground is weak and hard to forecast. The wind forecast is typically off by about 3 kt, right where the decision falls.
- **Better wind data did not help.** A learned correction made the wind forecast 11 % more accurate and the direction forecast no better. Wind at 100 m, seven more weather models, weekly retraining and mixing in the official forecast all stayed within noise.
- **What did help is in test now:** knowing the direction flown right now instead of two hours ago (one point in the first three hours), and holding the forecast still during the night, when nothing flies (0.1 to 0.3 points).
- **What could move the limit** is information about the decision itself. The airport forecast the tower looks at (TAF) has been archived every hour since 29 Nov 2026 for that.

## What changed since the hackathon

| | Hackathon (v1.0) | Now |
| --- | --- | --- |
| Forecast | Logistic regression | Logistic regression averaged with an hour-by-hour decision model run on 200 simulated wind futures |
| Test | 7 autumn weeks | 152 days with confidence intervals, plus a locked live holdout |
| Last flown hour | Used before it is fully published | Used once fully published, as in live use |
| Training labels | Sampled hours before the test weeks | Every hour since Feb 2026; 12 years collected for research |
| Operation | Run by hand | Every hour from a frozen code snapshot, older versions alongside, alerts, a retry at :50 |
| Page | One dashboard | One page anyone can read on a phone: the answer in plain words, the next 48 hours on one time axis, full screen, light and dark |
| Checked live | Not yet | Every hourly forecast scored against the direction flown; the page shows how many of 100 flights were forecast right |
| In test alongside | – | Two candidate versions: one starts from the direction flown right now (live aircraft positions), one also holds the night-ban hours at the last evening value |
| Setup | Full data download and training | `./install.sh`: frozen model files from the release, a test forecast, an optional background service |

## Live record

Since 31 Oct 2026 every forecast is archived before the outcome exists and scored about 3 h after the hour is flown. Forecasts from 1 Nov 2026 form a locked holdout, set out in advance in the [pre-registration](experiments/integration/preregistration.json). Six other versions, the hackathon model among them, run alongside; the two newest (since 29 Nov) start from the direction flown right now, read from live aircraft positions, and one of them also holds the night-ban hours at the last evening value. First verdict on 1 Dec 2026.

The page quotes the live record per flight: of 100 flights in the next 24 h, how many had the direction forecast right, next to the same figure for the official forecast. Each flight counts once per forecast that covered its hour, so hours without traffic carry no weight. In the first four weeks (1–28 Nov 2026, an unusually easterly month with two thirds of the hours flown eastbound) that was 95.5 % against 93.6 % for the official forecast; over all 48 hours ahead 93.4 % against 90.2 %.

The page lets you pick the last 30, 90, 180 or 365 days. Live forecasts exist only from 31 Oct 2026, so the longer windows add the days before from the walk-forward replays of the same model, recomputed with only the weather forecasts of the time ([ops/record_replay.py](ops/record_replay.py); 12 Aug 2024 to 30 Oct 2026, where Jun–Oct 2026 is the period the blend was designed on), and the page says so under the table. On 30 Nov 2026, over 365 days and up to 24 h ahead, that was 95 of 100 flights against 92 for the official forecast.

## How it works

- **Labels.** The flown direction comes from radar tracks: aircraft below 3,000 ft near the field heading about 250° (OD 25) or 070° (OD 07).
- **Inputs.** Tailwind forecasts from ECMWF and DWD ICON, the official rule, the published Umwelthaus prognosis, the last flown direction and the time of day.
- **Models.** A logistic regression on the last 120 days, averaged with an hour-by-hour decision model run along 200 simulated wind futures.
- **Testing.** Only data available at forecast time, walk-forward week by week, confidence intervals from resampling whole days.

About 150 variants were tried; see [experiments/](experiments/) and the [decision log](research/conclusion.md).

## Data

| Data | Source |
| --- | --- |
| Flown direction (labels) | Umwelthaus INAA / FANOMOS radar tracks, [inaa.umwelthaus.org](https://inaa.umwelthaus.org/), 2014 – today |
| Weather forecasts as issued | [Open-Meteo](https://open-meteo.com/) Single Runs: ECMWF IFS, DWD ICON-D2 and ICON-EU |
| Published prognosis | Umwelthaus INAA, as published each hour |
| Observed weather | [Iowa Environmental Mesonet](https://mesonet.agron.iastate.edu/request/download.phtml), METAR EDDF |
| Airport geometry | © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, ODbL |
| Live aircraft | [The OpenSky Network](https://opensky-network.org/): positions archived every 5 minutes for the two real-time candidates |
| Airport forecast (TAF) | [Aviation Weather Center](https://aviationweather.gov/data/api/), archived every hour since 29 Nov 2026; not used by the forecast yet |

All public. Weather data by Open-Meteo.com (CC BY 4.0).

## Run it

To run the forecast, use [Set it up](#set-it-up). Rebuilding everything from the raw data needs Python 3.12 and [uv](https://docs.astral.sh/uv/). `uv sync && uv run pytest` runs the unit tests. The data must be downloaded first; the radar labels are the slow part, about two days for the 12-year history.

<details>
<summary>Full pipeline and live operation</summary>

```bash
uv sync
uv run pytest                                  # unit tests

# 1. Data -> data/
uv run python -m fra.weather                   # METAR + Open-Meteo previous runs
uv run python -m fra.singleruns                # ECMWF IFS runs as issued
uv run python -c "from fra.singleruns import download_upper_runs; download_upper_runs()"   # ECMWF 100 m wind
uv run python -m fra.singleruns_icon           # DWD ICON-D2 runs as issued
uv run python -m fra.singleruns_iconeu         # DWD ICON-EU runs as issued
uv run python -m fra.prognosis                 # published Umwelthaus prognosis, as of each hour
uv run python -m fra.labels 2025-06-01T04:00 2026-10-30T11:00 8 2026-09-15   # radar labels: start, end, workers, hourly from
uv run python -m fra.labels --write            # -> data/labels.parquet
uv run python -m fra.history run               # optional: 12-year radar history (resumable; status: fra.history status)

# 2. Models
uv run python -m fra.train                     # logistic model: walk-forward evaluation -> data/eval.csv; final model -> data/model.pkl
uv run python -m fra.blend --fit               # decision model on all labels known now
uv run python experiments/integration/final_eval.py   # official forecast vs logistic model vs baselines, long test
uv run python -m fra.changetime                # next-change evaluation -> data/changetime_eval.csv

# 3. Forecast and web page
uv run python -m fra.blend [ISSUE_UTC]         # official 48 h forecast (blend), printed, nothing written
uv run python -m fra.predict [ISSUE_UTC]       # logistic model alone: 48 h forecast CSV + PNG
uv run python -m fra.blendnow [ISSUE_UTC]      # candidate: started from the direction flown right now (needs the position archive)
uv run python -m fra.nighthold [ISSUE_UTC]     # candidate blend-v3: the same, night-ban hours held at the last evening value
uv run python -m fra.dashboard                 # site/index.html, the page
node web/check.mjs                             # the page on 8 screen sizes, light and dark (after npm ci in web/)
uv run python -m http.server 8000 --directory site    # open http://localhost:8000/
uv run python -m fra.submit [ISSUE_UTC]        # submission/: forecast, page, model card, evaluation tables
```

Live operation (the hourly job, the variants, the live record, alerts, backups): see [ops/README.md](ops/README.md).

```bash
uv run python -m ops.runtime status            # which code issues the forecast + the last hourly runs
systemctl --user start fra-archive.service     # one hourly run by hand (frozen code, as the timer)
uv run python -m fra.scoring                   # live record -> data/archive/live_record.json
uv run python -m ops.opensky_archive           # one snapshot of the aircraft around the airport (timer: every 5 minutes)
uv run python -m ops.taf_archive               # the airport forecast (TAF), stored when it is new (timer: every hour)
systemctl --user list-timers 'fra-*'           # the hourly timer
```

</details>

<details>
<summary>Repository layout</summary>

| Path | Contents |
| --- | --- |
| [`fra/`](fra) | The pipeline, one module per step (see below) |
| [`install.sh`](install.sh), [`install.cmd`](install.cmd), [`SETUP.md`](SETUP.md) | Installation from a release and the setup guide |
| [`ops/`](ops) | Live operation: installer (`install.py`), service (`serve.py`), release bundle (`release_bundle.py`), frozen runtimes, hourly job, variants, backups ([ops/README.md](ops/README.md), [ops/RUNTIME.md](ops/RUNTIME.md)) |
| [`tests/`](tests) | Unit tests: the official decision rules against the worked examples in the case, the live scoring, the real-time state rule, the night hold, the page, the installer |
| [`experiments/`](experiments) | Walk-forward research harness, the four hackathon studies, and the studies since: long test (`eval_long`), decision model (`parta`), wind futures (`partb`), retests (`phase2`), the blend and holdout plan (`integration`), 12-year history (`history12`), more weather models (`multimodel`), the check on data never used for design (`replication`), the direction flown right now (`nowstate`), what is left at long lead times (`longlead`) |
| [`research/`](research) | Background research from the start of the day and the decision log |
| [`submission/`](submission) | The package handed to the jury on 30 Oct 2026: 48 h forecast, dashboard, model card, evaluation tables |
| [`site/`](site) | The generated web page (`index.html`) |
| [`web/`](web) | Browser check of the page and the tool that takes the README pictures |
| [`docs/`](docs) | The challenge brief ([FraAlliance_Case.pdf](docs/FraAlliance_Case.pdf)) |
| [`assets/`](assets) | Icon and README images |

| Step | Module (`fra/`) | Output |
| --- | --- | --- |
| Labels | `labels.py`, `history.py` | Radar tracks → flown direction and Runway 18 use per hour (`data/labels.parquet`); 12-year backfill |
| Weather | `weather.py`, `singleruns.py`, `singleruns_icon.py`, `singleruns_iconeu.py`, `era5.py` | METAR observations; ECMWF IFS, ICON-D2 and ICON-EU runs as issued; ERA5 for research |
| Published prognosis | `prognosis.py` | The Umwelthaus prognosis as it was published at each hour |
| Rules baseline | `rules.py` | Wind components and the official decision rules (case section 3) |
| Features | `dataset.py` | One row per (issue time, lead time), using only data available at the issue time |
| Models and evaluation | `train.py`, `decision.py`, `fcerror.py`, `blend.py`, `changetime.py`, `evalkit.py` | Logistic model, hour-by-hour decision model, simulated wind futures, the blend, next-change timing, walk-forward evaluation with confidence intervals |
| Forecast | `predict.py`, `blend.py` | 48 h forecast, for now or any past issue time |
| Candidates in test | `nowstate.py`, `blendnow.py`, `nighthold.py` | The direction flown right now from archived aircraft positions; the blend started from it; the night-ban hours held |
| Live operation | `archive.py`, `scoring.py`, `alerts.py` | Hourly archive and forecast, live record, alerts |
| Outputs | `simplepage.py`, `dashboard.py`, `scene3d.py`, `live.py`, `trackrecord.py`, `report.py`, `submit.py` | The page, what it shows, airport geometry for its map, live aircraft, 14-day track record, model card, submission package |

</details>

## Limitations

- The long test was also used for design; the live holdout is the clean test.
- The long test covers one summer and autumn. Winters are covered only by the back-test on the radar history, with ECMWF alone.
- A ceiling: with perfect wind the same models are right in about 95 % of hours. The rest is the choice at marginal tailwind, which wind data do not explain.
- Runway 18 “closed” is a proxy: no southbound departures in a busy hour.

## Next steps

- Holdout verdicts on 1 Dec 2026.
- Verdict on the two real-time variants (live aircraft positions; night hours held) four weeks after their start: end of December 2026. On three back-test periods the second one is 0.2 to 0.4 points better over all lead times.
- The airport forecast (TAF), archived every hour since 29 Nov 2026, as an input where the wind alone does not explain the choice.

[Setup](SETUP.md) · [Model card](MODEL_CARD.md) · [Decision log](research/conclusion.md) · [Experiments](experiments/) · [Live operation](ops/README.md) · [Submission](submission/)
