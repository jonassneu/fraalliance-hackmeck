"""Live comparison of the shadow variant blend-v3 with the official forecast and with blend-now (the registered look).

    uv run python experiments/longlead/live_verdict.py [--from 2026-11-29T02:00] [--variant blend-v3]

blend-v3 = blend-now (the blend started from the direction flown in the issue hour) with the night hours held at the
last evening hour's probability (fra.nighthold). Registered comparison (experiments/integration/
preregistration_v3.json): Brier and accuracy over ALL leads 1-48 against the official forecast on the issue hours
both issued; against blend-now the same on the night hours alone, which isolates the hold. Truth = flown direction
(fra.scoring.load_labels), paired day-block bootstrap with 3-day blocks, as the live scoring.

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
from fra import nighthold as NH  # noqa: E402
from fra import scoring as S  # noqa: E402

OUT = Path(__file__).resolve().parent
ALL = tuple(range(1, 49))
GROUPS = (("1-48", ALL, None), ("1-12", tuple(range(1, 13)), None), ("13-48", tuple(range(13, 49)), None),
          ("night hours", ALL, "night"), ("day hours", ALL, "day"))


def stream(name, champ):
    """Issued forecasts of a variant: the official stream for the champion, its shadow folder otherwise."""
    if name == champ:
        off = S.load_issued()
        return off[off["file"].map(S.official_variants()) == champ]
    return S.load_issued(S.SHADOW / name)


def compare(a, b, champ, t_from, lab):
    key = ["issue_utc", "lead_h"]
    fa, fb = stream(a, champ), stream(b, champ)
    if fa.empty or fb.empty:
        return None
    m = fa[fa["issue_utc"] >= t_from][key + ["valid_utc", "p_od25"]].rename(columns={"p_od25": "pa"}).merge(
        fb[key + ["p_od25"]].rename(columns={"p_od25": "pb"}), on=key, how="inner")
    m["y"] = lab["od"].reindex(m["valid_utc"]).to_numpy()
    d = m[m["y"].notna()].reset_index(drop=True)
    res = dict(a=a, b=b, first_issue=str(m["issue_utc"].min()), last_issue=str(m["issue_utc"].max()),
               common_issues=int(m["issue_utc"].nunique()), scored_rows=int(len(d)), groups={})
    if d.empty:
        return res
    y = (d["y"] == 25).astype(float).to_numpy()
    night = NH.night_mask(d["valid_utc"])
    for label, leads, part in GROUPS:
        mask = None if part is None else (night if part == "night" else ~night)
        if mask is not None and not mask.any():
            continue
        t = evalkit.bootstrap(y, {a: d["pa"], b: d["pb"]}, d["valid_utc"], d["lead_h"], leads, [(a, b)], mask=mask,
                              block_days=S.BLOCK_DAYS, per_lead=False, pooled_id=-1)
        res["groups"][label] = {f"{r.metric}|{r.method}": dict(n=int(r.n), n_blocks=int(r.n_days), est=round(r.est, 4),
                                                              lo=round(r.lo, 4), hi=round(r.hi, 4),
                                                              p=None if pd.isna(r.p_boot) else round(r.p_boot, 3))
                                for r in t.itertuples()}
    return res


def main(argv):
    name = argv[argv.index("--variant") + 1] if "--variant" in argv else "blend-v3"
    champ = next(v["name"] for v in S.registry() if v.get("role") == "champion")
    sh = S.load_issued(S.SHADOW / name)
    if sh.empty:
        raise SystemExit(f"no shadow forecasts of {name} yet")
    t_from = pd.Timestamp(argv[argv.index("--from") + 1], tz="UTC") if "--from" in argv else sh["issue_utc"].min()
    lab = S.load_labels()
    out = dict(variant=name, champion=champ, block_days=S.BLOCK_DAYS, comparisons=[])
    for other in (champ, "blend-now"):
        r = compare(name, other, champ, t_from, lab)
        if r is None:
            continue
        out["comparisons"].append(r)
        print(f"\n{name} vs {other}: {r['common_issues']} common issue hours, {r['scored_rows']} scored rows")
        for label, g in r["groups"].items():
            a, b = g.get(f"acc|{name} - {other}"), g.get(f"brier|{name} - {other}")
            if a:
                print(f"  {label:>11}: n {a['n']:6d}  acc {g[f'acc|{name}']['est']:.4f} vs {g[f'acc|{other}']['est']:.4f}  "
                      f"diff {a['est']:+.4f} [{a['lo']:+.4f}, {a['hi']:+.4f}]  Brier diff {b['est']:+.4f} "
                      f"[{b['lo']:+.4f}, {b['hi']:+.4f}]")
    if "night_hold" in sh:
        iss = sh[sh["issue_utc"] >= t_from]
        src = iss["night_hold"].fillna("").astype(str)
        out["hold"] = dict(rows=int(len(iss)), from_evening=int((src == NH.EVENING).sum()),
                           from_state=int((src == NH.STATE).sum()), kept=int((src == NH.KEPT).sum()))
        print("\nnight hours held:", out["hold"])
    (OUT / "live_verdict.json").write_text(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main(sys.argv[1:])
