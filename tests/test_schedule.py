import sqlite3
from datetime import datetime
from src.routing.schedule import Schedule
import pytest

def test_calendar_and_midnight_service(tmp_path):
 p=tmp_path/'schedule.sqlite'
 with sqlite3.connect(p) as c:
  c.executescript("CREATE TABLE calendar(service_id,start_date,end_date,monday,tuesday,wednesday,thursday,friday,saturday,sunday); CREATE TABLE trips(trip_id,route_id,service_id); CREATE TABLE times(trip_id,stop_id,stop_sequence,departure_time,arrival_time); CREATE TABLE calendar_dates(service_id,date,exception_type);")
  c.execute("INSERT INTO calendar VALUES ('s','20260101','20261231','0','0','0','0','1','0','0')")
  c.execute("INSERT INTO trips VALUES ('t','r','s')")
  c.executemany("INSERT INTO times VALUES (?,?,?,?,?)",[('t','a',0,90000,90000),('t','b',1,91200,91200)])
 s=Schedule(p)
 result=s.next_trip('r','a','b',datetime(2026,11,21,0,50),0)
 assert result['wait']==10 and result['ride']==20
 assert s.next_trip('r','b','a',datetime(2026,11,21,0,50),0) is None
 with sqlite3.connect(p) as c:c.execute("INSERT INTO calendar_dates VALUES ('s','20261120','2')")
 assert s.next_trip('r','a','b',datetime(2026,11,21,0,50),0) is None


@pytest.fixture
def timetable(tmp_path):
    path = tmp_path / "schedule.sqlite"
    with sqlite3.connect(path) as con:
        con.executescript("""
            CREATE TABLE calendar(service_id,start_date,end_date,monday,tuesday,wednesday,thursday,friday,saturday,sunday);
            INSERT INTO calendar VALUES ('s','20260101','20261231','1','1','1','1','1','1','1');
            CREATE TABLE trips(trip_id,route_id,service_id,direction_id);
            CREATE TABLE times(trip_id,stop_id,stop_sequence,departure_time,arrival_time);
            CREATE TABLE calendar_dates(service_id,date,exception_type);
        """)
    def add(trip, leave, arrive, direction=0):
        with sqlite3.connect(path) as con:
            con.execute("INSERT INTO trips VALUES (?,?,?,?)", (trip, "r", "s", direction))
            con.executemany("INSERT INTO times VALUES (?,?,?,?,?)", [
                (trip, "a", 0, leave, leave), (trip, "b", 1, arrive, arrive)])
    return path, add


def test_journey_can_take_later_express_but_departure_board_still_shows_next_bus(timetable):
    path, add = timetable
    add("local", 8*3600, 9*3600)
    add("express", 8*3600+600, 8*3600+1800)
    schedule = Schedule(path)
    depart = datetime(2026, 12, 2, 7, 55)
    assert schedule.next_trip("r", "a", "b", depart, 0)["trip_id"] == "local"
    best = schedule.next_trip("r", "a", "b", depart, 0, direction=0, prefer_arrival=True)
    assert best["trip_id"] == "express"
    assert best["wait"] == 15 and best["ride"] == 20
    assert schedule.next_trip("r", "a", "b", depart, 16, prefer_arrival=True) is None


def test_direction_filter_accepts_integer_and_text_directions(timetable):
    path, add = timetable
    add("other-direction", 8*3600, 8*3600+300, direction="1")
    add("correct-direction", 8*3600+600, 8*3600+1800, direction=0)
    schedule = Schedule(path)
    depart = datetime(2026, 12, 2, 7, 55)
    assert schedule.next_trip("r", "a", "b", depart, 0, direction=0)["trip_id"] == "correct-direction"
    assert schedule.next_trip("r", "a", "b", depart, 0, direction=1)["trip_id"] == "other-direction"


def test_arrival_order_compares_service_days_across_midnight(timetable):
    path, add = timetable
    add("yesterday-local", 24*3600+300, 25*3600)
    add("today-express", 600, 1800)
    result = Schedule(path).next_trip("r", "a", "b", datetime(2026, 12, 2, 0), 0,
                                      direction=0, prefer_arrival=True)
    assert result["trip_id"] == "today-express"
    assert result["arrival"] == "2026-12-02T00:30:00"


def test_numeric_service_exceptions_are_honored(timetable):
    path, add = timetable
    add("trip", 8*3600, 9*3600)
    with sqlite3.connect(path) as con:
        con.execute("INSERT INTO calendar_dates VALUES ('s','20261202',2)")
    assert Schedule(path).next_trip("r", "a", "b", datetime(2026, 12, 2, 8), 0) is None


def test_schedule_missing_file_is_never_created(tmp_path):
    path = tmp_path / "missing.sqlite"
    with pytest.raises(sqlite3.OperationalError):
        Schedule(path)
    assert not path.exists()


def test_search_session_does_not_reuse_calendar_data_in_the_next_request(timetable):
    path, add = timetable
    add("trip", 8*3600, 9*3600)
    schedule = Schedule(path)
    depart = datetime(2026, 12, 2, 8)
    with schedule.search_session():
        with schedule.search_session():
            assert schedule.next_trip("r", "a", "b", depart, 0)
        assert schedule.next_trip("r", "a", "b", depart, 0)
    with sqlite3.connect(path) as con:
        con.execute("INSERT INTO calendar_dates VALUES ('s','20261202',2)")
    with schedule.search_session():
        assert schedule.next_trip("r", "a", "b", depart, 0) is None


def test_search_sessions_are_isolated_between_threads_and_close_on_error(timetable):
    from concurrent.futures import ThreadPoolExecutor
    path, add = timetable
    add("trip", 8*3600, 9*3600)
    with sqlite3.connect(path) as con:
        con.execute("INSERT INTO calendar_dates VALUES ('s','20261203',2)")
    schedule = Schedule(path)
    def query(day):
        with schedule.search_session():
            return schedule.next_trip("r", "a", "b", datetime(2026, 12, day, 8), 0) is not None
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(query, [2, 3, 2, 3])) == [True, False, True, False]
    with pytest.raises(RuntimeError):
        with schedule.search_session():
            raise RuntimeError("interrupted search")
    assert schedule._search.get() is None
    assert query(2)
