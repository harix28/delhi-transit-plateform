import pandas as pd
import pytest
from fastapi import HTTPException
from src import transit, live


@pytest.fixture
def route_tables(monkeypatch):
    routes = pd.DataFrame([
        dict(route_id="73", route_short_name="116ADOWN2"),
        dict(route_id="2205", route_short_name="73DOWN"),
        dict(route_id="2206", route_short_name="73UP"),
        dict(route_id="other", route_short_name="730UP"),
    ])
    rs = pd.concat([pd.DataFrame(dict(route_id=[r.route_id]*2, route_short=[r.route_short_name]*2,
        direction_id=[0,0], seq=[0,1], stop_id=["a","b"], stop_lat=[28.6,28.63], stop_lon=[77.2,77.2]))
        for r in routes.itertuples()], ignore_index=True)
    monkeypatch.setattr(transit, "tables", lambda cfg=None: (pd.DataFrame(), routes, rs))


def test_route_ids_and_public_codes_are_unambiguous(route_tables):
    assert set(transit.route_stop_table("73").route_short) == {"116ADOWN2"}
    assert set(transit.route_stop_table("code:73").route_short) == {"73UP"}
    assert set(transit.route_stop_table("73DOWN").route_short) == {"73DOWN"}
    assert set(transit.route_stop_table("code:73", 1).route_short) == {"73DOWN"}
    with pytest.raises(HTTPException):
        transit.route_stop_table("code:7")


def test_missing_feed_key_never_simulates_real_data(monkeypatch):
    monkeypatch.setattr(live, "_cache", None)
    monkeypatch.setenv("TRANSPORTSTACK_API_KEY", "")
    monkeypatch.setattr(live, "load_config", lambda: {"synthetic": False})
    result = live.get_vehicles()
    assert result["vehicles"] == []
    assert result["synthetic"] is False
    assert result["available"] is False
    assert result["reason"] == "missing_key"


@pytest.mark.parametrize("status,reason", [(401, "unauthorized"), (403, "unauthorized"), (503, "provider_error")])
def test_feed_http_errors_report_safe_reasons(monkeypatch, status, reason):
    monkeypatch.setattr(live, "_cache", None)
    monkeypatch.setenv("TRANSPORTSTACK_API_KEY", "secret-test-key")
    monkeypatch.setattr(live, "_request_feed", lambda *args, **kwargs: live.httpx.Response(
        status, request=live.httpx.Request("GET", "https://example.com/feed")))
    result = live.get_vehicles()
    assert result["reason"] == reason
    assert result["vehicles"] == []
    assert "secret-test-key" not in str(result)


def test_live_feed_preserves_route_code_and_rejects_old_positions(monkeypatch, route_tables):
    from google.transit import gtfs_realtime_pb2
    monkeypatch.setattr(live, "_cache", None)
    monkeypatch.setenv("TRANSPORTSTACK_API_KEY", "test-key")
    monkeypatch.setattr(live.time, "time", lambda: 1000)
    monkeypatch.setattr(live, "vehicle_types", lambda: {})
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.header.gtfs_realtime_version = "2.0"
    feed.header.timestamp = 1000
    for number, timestamp in enumerate([990, 600]):
        entity = feed.entity.add()
        entity.id = str(number)
        entity.vehicle.vehicle.id = f"BUS{number}"
        entity.vehicle.trip.route_id = "2206"
        entity.vehicle.position.latitude = 28.63
        entity.vehicle.position.longitude = 77.21
        entity.vehicle.timestamp = timestamp
    monkeypatch.setattr(live, "_request_feed", lambda *args, **kwargs: live.httpx.Response(
        200, content=feed.SerializeToString(), request=live.httpx.Request("GET", "https://example.com/feed")))
    result = live.get_vehicles()
    assert result["available"] is True
    fresh, old = result["vehicles"]
    assert fresh["route_id"] == "2206"
    assert fresh["route_short_name"] == "73UP"
    assert fresh["display_route"] == "73"
    assert fresh["stale"] is False
    assert old["stale"] is True


def test_demo_fleet_is_explicitly_synthetic(monkeypatch):
    monkeypatch.setattr(live, "_cache", None)
    monkeypatch.setenv("TRANSPORTSTACK_API_KEY", "")
    monkeypatch.setattr(live, "load_config", lambda: {"synthetic": True})
    monkeypatch.setattr(live, "generate_simulated_vehicles", lambda now: [{"id": "demo"}])
    result = live.get_vehicles()
    assert result["synthetic"] is True
    assert result["vehicles"] == [{"id": "demo"}]


def test_shared_feed_can_refresh_each_second_without_duplicate_upstream_calls(monkeypatch, route_tables):
    from google.transit import gtfs_realtime_pb2
    clock = [1000.0]
    calls = []
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.header.gtfs_realtime_version = "2.0"
    feed.header.timestamp = 1000
    def fetch(*args, **kwargs):
        calls.append(clock[0])
        return live.httpx.Response(200, content=feed.SerializeToString(),
            request=live.httpx.Request("GET", "https://example.com/feed"))
    monkeypatch.setattr(live.time, "time", lambda: clock[0])
    monkeypatch.setattr(live, "_cache", None)
    monkeypatch.setattr(live, "_retry_at", 0)
    monkeypatch.setattr(live, "REFRESH_SECONDS", 1)
    monkeypatch.setenv("TRANSPORTSTACK_API_KEY", "test-key")
    monkeypatch.setattr(live, "_request_feed", fetch)
    assert live._refresh_vehicles()["available"]
    for point in [1000.1, 1000.5, 1000.99]:
        clock[0] = point
        live._refresh_vehicles()
    assert calls == [1000.0]
    clock[0] = 1001.0
    live._refresh_vehicles()
    live._refresh_vehicles()
    assert calls == [1000.0, 1001.0]


def test_provider_rate_limit_honours_retry_after_even_with_one_second_polling(monkeypatch):
    clock, calls = [1000.0], []
    def limited(*args, **kwargs):
        calls.append(clock[0])
        return live.httpx.Response(429, headers={"Retry-After": "3"},
            request=live.httpx.Request("GET", "https://example.com/feed"))
    monkeypatch.setattr(live.time, "time", lambda: clock[0])
    monkeypatch.setattr(live, "_cache", None)
    monkeypatch.setattr(live, "_retry_at", 0)
    monkeypatch.setattr(live, "REFRESH_SECONDS", 1)
    monkeypatch.setenv("TRANSPORTSTACK_API_KEY", "test-key")
    monkeypatch.setattr(live, "_request_feed", limited)
    result = live._refresh_vehicles()
    assert result["reason"] == "rate_limited"
    assert result["retry_at"] == 1003
    for point in [1001, 1002.99]:
        clock[0] = point
        live.get_vehicles()
        live._refresh_vehicles()
    assert calls == [1000.0]
    clock[0] = 1003
    live._refresh_vehicles()
    assert calls == [1000.0, 1003]


def test_retry_after_date_and_invalid_value():
    assert live._retry_delay("Thu, 01 Jan 1970 00:16:45 GMT", 1000) == 5
    assert live._retry_delay(None, 1000) == 5


def test_feed_reuses_one_http_connection_pool_and_closes_it(monkeypatch):
    class Client:
        closed = False
        def __init__(self, **kwargs): self.calls = 0
        def get(self, *args, **kwargs): self.calls += 1; return self.calls
        def close(self): self.closed = True
    live.close_feed_client()
    monkeypatch.setattr(live.httpx, "Client", Client)
    try:
        assert live._request_feed("https://example.com/feed") == 1
        assert live._request_feed("https://example.com/feed") == 2
        client = live._feed_http_client()
        assert live._feed_http_client.cache_info().currsize == 1
        live.close_feed_client()
        assert client.closed
        assert live._feed_http_client.cache_info().currsize == 0
    finally:
        live.close_feed_client()


def test_feed_failure_returns_unavailable_and_uses_cache(monkeypatch):
    monkeypatch.setattr(live, "_cache", None)
    monkeypatch.setenv("TRANSPORTSTACK_API_KEY", "example")
    calls = []
    def fail(*args, **kwargs):
        calls.append(1)
        raise RuntimeError("upstream failed")
    monkeypatch.setattr(live, "_request_feed", fail)
    assert live.get_vehicles()["available"] is False
    assert live.get_vehicles()["vehicles"] == []
    assert len(calls) == 1


def test_concurrent_refresh_keeps_last_positions_and_rechecks_age(monkeypatch):
    monkeypatch.setattr(live.time, "time", lambda: 1000)
    monkeypatch.setattr(live, "_fetched", 900)
    monkeypatch.setattr(live, "_cache", {"available": True, "synthetic": False,
        "vehicles": [{"id": "bus", "timestamp": 950, "stale": False},
                     {"id": "old", "timestamp": 600, "stale": False}]})
    live._lock.acquire()
    try:
        result = live.get_vehicles()
    finally:
        live._lock.release()
    assert result["refreshing"] is True
    assert result["available"] is True
    assert result["vehicles"][0]["stale"] is False
    assert result["vehicles"][1]["stale"] is True


def test_expired_feed_cache_refreshes_in_background_without_blocking_readers(monkeypatch):
    import threading
    started, release = threading.Event(), threading.Event()
    workers = []
    real_thread = threading.Thread
    def make_thread(**kwargs):
        worker = real_thread(**kwargs)
        workers.append(worker)
        return worker
    def slow_refresh():
        started.set()
        assert release.wait(2)
    monkeypatch.setattr(live.time, "time", lambda: 1000)
    monkeypatch.setattr(live, "_fetched", 900)
    monkeypatch.setattr(live, "_refresh_pending", threading.Event())
    monkeypatch.setattr(live, "_cache", {"available": True, "vehicles": [
        {"id":"fresh", "timestamp":990}, {"id":"old", "timestamp":600}]})
    monkeypatch.setattr(live, "_refresh_vehicles", slow_refresh)
    monkeypatch.setattr(live.threading, "Thread", make_thread)
    try:
        result = live.get_vehicles()
        assert started.wait(1)
        assert result["available"] is True
        assert result["refreshing"] is True
        assert result["vehicles"][0]["stale"] is False
        assert result["vehicles"][1]["stale"] is True
        assert live.get_vehicles()["vehicles"] == result["vehicles"]
        assert len(workers) == 1
    finally:
        release.set()
        for worker in workers:
            worker.join(2)
    assert not live._refresh_pending.is_set()


def test_projected_shape_reads_keep_the_correct_route_and_stop_order(tmp_path):
    from src.routing.journeys import JourneyPlanner
    pd.DataFrame([
        {"route_id":"R1","direction_id":0,"shape_id":"s1","unused":"metadata"},
        {"route_id":"R2","direction_id":0,"shape_id":"s2","unused":"metadata"}
    ]).to_csv(tmp_path/"trips.txt",index=False)
    pd.DataFrame([
        {"shape_id":"s1","shape_pt_sequence":2,"shape_pt_lat":28.63,"shape_pt_lon":77.2},
        {"shape_id":"s1","shape_pt_sequence":1,"shape_pt_lat":28.6,"shape_pt_lon":77.2},
        {"shape_id":"s2","shape_pt_sequence":1,"shape_pt_lat":20.,"shape_pt_lon":70.}
    ]).to_parquet(tmp_path/"shapes.parquet",index=False)
    geometry = transit._geometry(str(tmp_path),"R1",0,((0.,0.),(1.,1.)))
    assert geometry["geometry_basis"] == "GTFS road shape"
    assert geometry["paths"] == [[[28.6,77.2],[28.63,77.2]]]
    planner=JourneyPlanner.__new__(JourneyPlanner)
    planner.gtfs_raw=tmp_path;planner.route_shapes={("R1","0"):"s1"}
    points=planner.get_road_geometry("R1",0,28.6,77.2,28.63,77.2,[[0.,0.],[1.,1.]])
    assert [28.6,77.2] in points and [28.63,77.2] in points
    assert [20.,70.] not in points and [0.,0.] not in points
