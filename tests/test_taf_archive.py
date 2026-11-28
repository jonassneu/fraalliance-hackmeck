import json

from ops import taf_archive as T

BULLETIN = dict(icaoId="EDDF", issueTime="2026-11-28T23:00:00.000Z", bulletinTime="2026-11-28T23:00:00.000Z",
                validTimeFrom=1795910400, validTimeTo=1796018400,
                rawTAF="TAF EDDF 282300Z 2900/3006 07006KT CAVOK BECMG 2910/2912 14004KT",
                fcsts=[dict(timeFrom=1795910400, timeTo=1795946400, wdir=70, wspd=6)])


def test_record_times_are_utc_iso():
    r = T.record(BULLETIN, "2026-11-28T23:44:00+00:00")
    assert r["issue_utc"] == "2026-11-28T23:00:00+00:00"
    assert r["valid_from_utc"] == "2026-11-29T00:00:00+00:00" and r["valid_to_utc"] == "2026-11-30T06:00:00+00:00"
    assert r["raw"].startswith("TAF EDDF 282300Z") and len(r["groups"]) == 1


def test_store_keeps_each_bulletin_once_and_amendments_separately(tmp_path, monkeypatch):
    monkeypatch.setattr(T, "OUT", tmp_path)
    assert T.store([BULLETIN], "2026-11-28T23:44:00+00:00") == 1
    assert T.store([BULLETIN], "2026-11-29T00:12:00+00:00") == 0          # same bulletin an hour later
    amended = dict(BULLETIN, rawTAF=BULLETIN["rawTAF"].replace("TAF EDDF", "TAF AMD EDDF"))
    assert T.store([amended, dict(BULLETIN, rawTAF="")], "2026-11-29T01:12:00+00:00") == 1
    lines = (tmp_path / "2026-11.jsonl").read_text().splitlines()
    assert len(lines) == 2 and json.loads(lines[1])["raw"].startswith("TAF AMD EDDF")
