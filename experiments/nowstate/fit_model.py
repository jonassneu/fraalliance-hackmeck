"""Fit and freeze the logit of the real-time-state variant -> data/archive/models/blend-now/model.pkl (+ train_meta.json).

    uv run python experiments/nowstate/fit_model.py [--force]

od25:  the production recipe (fra.train.fit: C 0.03, last 120 days, 4 lead buckets, temperature scaling, clean labels)
       on the feature table built with the flown state of label hour t (experiments.harness.load(lag_h=0)); labels
       as in data/labels.parquet (until 2026-10-30), so the locked holdout from 2026-11-01 stays out of sample.
rwy18: the official model object of data/archive/models/blend-v2/model.pkl, unchanged (Runway 18 is not part of this
       variant; fra.blendnow feeds it the radar state as before).
The script first refits the official od25 logit on the production table and stops if it does not reproduce the frozen
official coefficients exactly (the recipe check).
"""

import hashlib
import json
import os
import pickle
import sys
from pathlib import Path

for _k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_k, "1")

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from fra import train as T  # noqa: E402

OFFICIAL = ROOT / "data" / "archive" / "models" / "blend-v2" / "model.pkl"
DST = ROOT / "data" / "archive" / "models" / "blend-now"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main(force=False):
    from experiments import harness as Hn
    out = DST / "model.pkl"
    if out.exists() and not force:
        raise SystemExit(f"{out} exists (frozen); --force to refit")
    with open(OFFICIAL, "rb") as f:
        off = pickle.load(f)
    d2 = Hn.load()
    chk = T.fit(d2, "od25")
    diff = float(np.abs(chk["logit"].coef_ - off["od25"]["logit"].coef_).max())
    if diff != 0.0 or chk.get("temp") != off["od25"].get("temp"):
        raise SystemExit(f"recipe check failed: refit of the official logit differs (max |coef diff| {diff})")
    d0 = Hn.load(lag_h=0)
    assert int(d0["known_lag_h"].iloc[0]) == 0
    m = T.fit(d0, "od25")
    models = {"od25": m, "rwy18": off["rwy18"]}
    DST.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.name}.{os.getpid()}.tmp")
    with open(tmp, "wb") as f:
        pickle.dump(models, f)
    if out.exists():
        os.chmod(out, 0o644)
    os.replace(tmp, out)
    os.chmod(out, 0o444)
    lab = d0[d0["od"].notna()]
    meta = dict(what="logit of the variant blend-now: od25 trained with the flown state of label hour t (lag 0), "
                     "rwy18 = the official model unchanged",
                written_utc=pd.Timestamp.now("UTC").isoformat(timespec="seconds"),
                model_sha256=sha(out), official_model=str(OFFICIAL.relative_to(ROOT)), official_sha256=sha(OFFICIAL),
                recipe_check="refit of the official od25 logit on the production table: identical coefficients "
                             "and temperatures",
                known_lag_h=0, table="experiments.harness.load(lag_h=0) -> data/wf_cache_lag0_eu1_L48.parquet",
                rows=int(len(d0)), first_issue=str(d0["issue"].min()), last_issue=str(d0["issue"].max()),
                labels_until=str(lab["valid"].max()), holdout_start="2026-11-01",
                od_spec={k: v for k, v in m["spec"].items() if k != "features"}, od_features=m["spec"]["features"],
                od_temperature={str(k): round(float(v), 4) for k, v in (m.get("temp") or {}).items()})
    (DST / "train_meta.json").write_text(json.dumps(meta, indent=1))
    print(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main("--force" in sys.argv[1:])
