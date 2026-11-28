"""Live comparison of the shadow variant blend-now with the official forecast (the pre-registered look).

    uv run python experiments/nowstate/live_verdict.py [--from 2026-11-29T00:00] [--variant blend-now]

fra.scoring compares every challenger with the champion at leads 1 / 6 / 24 / 48 h. This variant is about the first
hours, so the registered comparison (experiments/integration/preregistration_now.json) pools leads 1-3 and, as the
no-harm check, leads 6-48. Same rules as the live scoring: only issue hours both issued, truth = flown direction
(fra.scoring.load_labels), paired day-block bootstrap with 3-day blocks. Also reported: how often the variant ran on
the state of the issue hour (now_ok), and how often that state equals the final label of the issue hour.

Prints the table and writes live_verdict.json. Reads files only.
"""

import json
import os
import sys
from pathlib import Path

for _k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_k, "1")

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from fra import evalkit  # noqa: E402
from fra import scoring as S  # noqa: E402

OUT = Path(__file__).resolve().parent
GROUPS = (("1", (1,)), ("2", (2,)), ("3", (3,)), ("1-3", (1, 2, 3)), ("4-5", (4, 5)), ("6-48", tuple(range(6, 49))),
          ("1-48", tuple(range(1, 49))))


def main(argv):
    name = argv[argv.index("--variant") + 1] if "--variant" in argv else "blend-now"
    t_from = pd.Timestamp(argv[argv.index("--from") + 1], tz="UTC") if "--from" in argv else None
    off = S.load_issued()
    var = S.official_variants()
    champ = next(v["name"] for v in S.registry() if v.get("role") == "champion")
    off = off[off["file"].map(var) == champ]
    sh = S.load_issued(S.SHADOW / name)
    if sh.empty:
        raise SystemExit(f"no shadow forecasts of {name} yet")
    if t_from is None:
        t_from = sh["issue_utc"].min()
    key = ["issue_utc", "lead_h"]
    extra = [c for c in ("now_ok", "od_now", "od_now_radar", "state_source") if c in sh.columns]
    m = off[off["issue_utc"] >= t_from][key + ["valid_utc", "p_od25"]].merge(
        sh[key + ["p_od25"] + extra].rename(columns={"p_od25": "p_now"}), on=key, how="inner")
    lab = S.load_labels()
    m["y"] = lab["od"].reindex(m["valid_utc"]).to_numpy()
    d = m[m["y"].notna()].reset_index(drop=True)
    y = (d["y"] == 25).astype(float).to_numpy()
    preds = {name: d["p_now"], champ: d["p_od25"]}
    res = dict(variant=name, champion=champ, first_issue=str(m["issue_utc"].min()), last_issue=str(m["issue_utc"].max()),
               common_issues=int(m["issue_utc"].nunique()), scored_rows=int(len(d)), block_days=S.BLOCK_DAYS, groups={})
    for label, leads in GROUPS:
        t = evalkit.bootstrap(y, preds, d["valid_utc"], d["lead_h"], leads, [(name, champ)], block_days=S.BLOCK_DAYS,
                              per_lead=False, pooled_id=-1)
        res["groups"][label] = {f"{r.metric}|{r.method}": dict(n=int(r.n), n_blocks=int(r.n_days), est=round(r.est, 4),
                                                              lo=round(r.lo, 4), hi=round(r.hi, 4),
                                                              p=None if pd.isna(r.p_boot) else round(r.p_boot, 3))
                                for r in t.itertuples()}
    iss = m.drop_duplicates("issue_utc")
    if "now_ok" in iss:
        ok = iss["now_ok"].astype(str).str.lower().eq("true")
        lt = lab["od"].reindex(iss["issue_utc"]).to_numpy()
        has = ok.to_numpy() & ~pd.isna(lt)
        res["state"] = dict(issues=int(len(iss)), on_issue_hour_state=int(ok.sum()),
                            share=round(float(ok.mean()), 4),
                            sources=iss.loc[ok, "state_source"].value_counts().to_dict() if "state_source" in iss else {},
                            state_equals_label_of_issue_hour=round(float((iss["od_now"].to_numpy()[has] == lt[has]).mean()), 4)
                            if has.any() else None,
                            radar_state_equals_label_of_issue_hour=round(
                                float((iss["od_now_radar"].to_numpy()[has] == lt[has]).mean()), 4)
                            if has.any() and "od_now_radar" in iss else None, n_checked=int(has.sum()))
    (OUT / "live_verdict.json").write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps({k: v for k, v in res.items() if k != "groups"}, indent=1, default=str))
    for label, g in res["groups"].items():
        a, b = g.get(f"acc|{name} - {champ}"), g.get(f"brier|{name} - {champ}")
        if a:
            print(f"leads {label:>5}: n {a['n']:6d}  acc {g[f'acc|{name}']['est']:.4f} vs {g[f'acc|{champ}']['est']:.4f}  "
                  f"diff {a['est']:+.4f} [{a['lo']:+.4f}, {a['hi']:+.4f}]  Brier diff {b['est']:+.4f} "
                  f"[{b['lo']:+.4f}, {b['hi']:+.4f}]")


if __name__ == "__main__":
    main(sys.argv[1:])
