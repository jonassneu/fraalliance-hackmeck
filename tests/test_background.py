"""The service without a window (ops/background.py, used by the Windows setup program), without starting one."""
import json
import socket
from datetime import datetime, timezone

import pytest

from fra import portable
from ops import background, serve


@pytest.fixture
def home(tmp_path, monkeypatch):
    data = tmp_path / "data"
    for name, path in dict(DATA=data, SITE=tmp_path / "site", ISSUED=data / "archive" / "issued",
                           RUNLOG=data / "archive" / "runs.jsonl", LOCK=data / "service.lock",
                           STATE=data / "service.json", LOG=data / "service.log").items():
        monkeypatch.setattr(background, name, path)
    (data / "archive" / "issued").mkdir(parents=True)
    return tmp_path


def test_port_choice():
    taken = {8080, 8081}
    free = lambda p: p not in taken
    assert background.pick_port(None, free) == 8082
    assert background.pick_port(8085, free) == 8085            # the port of the last start: the address stays
    assert background.pick_port(8081, free) == 8082            # another program has it now
    assert background.pick_port(22, free) == 8082              # never a port outside the range
    assert background.pick_port("8085", free) == 8082          # a damaged state file
    assert background.pick_port(None, lambda p: False) is None


def test_a_port_someone_listens_on_is_not_free():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        assert background.answers(s.getsockname()[1]) and not background.port_free(s.getsockname()[1])
        closed = s.getsockname()[1]
    assert not background.answers(closed)


def test_running_follows_the_lock(home):
    assert not background.running()
    with open(background.LOCK, "a+b") as f:
        portable.lock_nowait(f)
        assert background.running()
        portable.unlock(f)
    assert not background.running()


def test_page_of_a_new_installation(home):
    background.write_waiting_page(background.last_failure())
    text = (home / "site" / "index.html").read_text(encoding="utf-8")
    assert background.WAITING_MARK in text and 'http-equiv="refresh"' in text and "is being made" in text
    assert not background.has_forecast()

    run = dict(run_utc="2026-11-30T09:02:11+00:00", steps=dict(issue=dict(ok=False, error="ConnectionError: <proxy> said no")))
    background.RUNLOG.write_text(json.dumps(dict(steps=dict(issue=dict(ok=True)))) + "\n" + json.dumps(run) + "\n")
    failure = background.last_failure()
    assert failure == dict(at="2026-11-30T09:02:11+00:00", error="ConnectionError: <proxy> said no")
    background.write_waiting_page(failure)
    text = (home / "site" / "index.html").read_text(encoding="utf-8")
    assert "did not work yet" in text and "ConnectionError: &lt;proxy&gt; said no" in text and "service.log" in text

    background.RUNLOG.write_text(json.dumps(dict(steps=dict(issue=dict(ok=True)))) + "\n")
    assert background.last_failure() is None
    (background.ISSUED / "forecast_20261130T09.csv").write_text("x")
    assert background.has_forecast()


def test_state_file(home):
    assert background.state() == {}
    background.STATE.parent.mkdir(exist_ok=True)
    background.STATE.write_text("{not json")
    assert background.state() == {}
    background.STATE.write_text('{"pid": 4711, "port": 8081}')
    assert background.state()["port"] == 8081


def test_first_run_after_a_start():
    t = lambda h, m: datetime(2026, 11, 6, h, m, tzinfo=timezone.utc)
    have = {t(15, 0)}
    issued = lambda hour: hour in have
    assert not serve.run_at_start(t(16, 10), 30, issued)       # up to date: the forecast of 16:00 comes at 16:30
    assert serve.run_at_start(t(16, 31), 30, issued)           # its minute has passed
    assert serve.run_at_start(t(17, 5), 30, issued)            # the machine was off: 16:00 is missing too
    have.add(t(16, 0))
    assert not serve.run_at_start(t(16, 45), 30, issued)       # this hour is there
    assert serve.run_at_start(t(9, 2), 30, lambda hour: False)   # a new installation
