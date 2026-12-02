import sqlite3
from types import SimpleNamespace

import pandas as pd

from src.readiness import runtime_checks


def planner():
    return SimpleNamespace(stops=pd.DataFrame({"stop_id": ["a"]}),
                           rs=pd.DataFrame({"route_id": ["r"]}),
                           crowd=pd.DataFrame({"level": ["seats"]}), schedule=None)


def test_synthetic_readiness_does_not_require_timetable_but_real_readiness_does():
    p = planner()
    assert runtime_checks(p, {"synthetic": True})["ready"]
    assert not runtime_checks(p, {"synthetic": False})["ready"]
    p.crowd = None
    assert not runtime_checks(p, {"synthetic": True})["ready"]
    assert not runtime_checks(None, {})["ready"]


def test_missing_or_corrupt_timetable_is_not_ready_and_probe_never_creates_it(tmp_path):
    p = planner()
    db = tmp_path / "missing.sqlite"
    p.schedule = SimpleNamespace(path=db)
    assert not runtime_checks(p, {})["ready"]
    assert not db.exists()
    db.write_text("not a database")
    assert not runtime_checks(p, {})["ready"]
    db.unlink()
    with sqlite3.connect(db) as con:
        con.executescript("CREATE TABLE times(trip_id,stop_id,stop_sequence,arrival_time,departure_time); INSERT INTO times VALUES ('t','a',0,0,0);"
                         "CREATE TABLE trips(trip_id,route_id,service_id); INSERT INTO trips VALUES ('t','r','s');"
                         "CREATE TABLE calendar(service_id,start_date,end_date,monday,tuesday,wednesday,thursday,friday,saturday,sunday);")
    assert runtime_checks(p, {})["ready"]
