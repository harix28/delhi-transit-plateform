import pandas as pd
import pytest
from fastapi.testclient import TestClient

from src.api import main
from src.config import load_config


@pytest.fixture
def client(tmp_path, monkeypatch):
    cfg = load_config()
    cfg.update(synthetic=True, dataset="Test fixture")
    cfg["paths"]["processed"] = str(tmp_path)
    stops = pd.DataFrame([
        {"stop_id": "A", "stop_name": "Alpha", "stop_norm": "alpha", "stop_lat": 28.6, "stop_lon": 77.2},
        {"stop_id": "B", "stop_name": "Bravo", "stop_norm": "bravo", "stop_lat": 28.63, "stop_lon": 77.2},
        {"stop_id": "C", "stop_name": "Charlie", "stop_norm": "charlie", "stop_lat": 28.66, "stop_lon": 77.2},
    ])
    stops.to_parquet(tmp_path / "stops.parquet", index=False)
    route_frames = []
    for route in ("R1", "R2"):
        route_frames.append(stops.assign(route_id=route, route_short=route, direction_id=0,
                                         seq=[0, 1, 2], dist_m=[0., 3300., 6600.]))
    pd.concat(route_frames).to_parquet(tmp_path / "route_stops.parquet", index=False)
    pd.DataFrame([{"route_id": r, "day_type": "weekday", "hour": 8, "speed_kmh": speed}
                  for r, speed in [("R1", 30.), ("R2", 15.)]]).to_parquet(tmp_path / "segment_speed.parquet", index=False)
    pd.DataFrame([{"day_type": "weekday", "hour": 8, "speed_kmh": 20.}]).to_parquet(tmp_path / "city_speed.parquet", index=False)
    rows = []
    for route, level in [("R1", "crowded"), ("R2", "seats")]:
        for seg in [0, 1]:
            rows.append(dict(route_id=route, route_short=route, direction_id=0, seg=seg,
                             day_type="weekday", half_hour=16, load_est=80. if route == "R1" else 10.,
                             load_low=8., load_high=90., ratio=1., level=level, confidence="high", n_trips=30))
    pd.DataFrame(rows).to_parquet(tmp_path / "crowding.parquet", index=False)
    monkeypatch.setattr(main, "cfg", cfg)
    monkeypatch.setattr(main, "planner", None)
    with TestClient(main.app) as c:
        yield c


def query(client, **kwargs):
    params = {"from": "Alpha", "to": "Charlie", "depart": "2026-11-20T08:00"}
    params.update(kwargs)
    return client.get("/journeys", params=params)


def test_fastest_and_comfortable_change_ranking(client):
    fast = query(client).json()
    comfort = query(client, mode="comfortable").json()
    assert fast["options"][0]["route"] == "R1"
    assert comfort["options"][0]["route"] == "R2"
    assert len(fast["options"][0]["geometry"]) == 3
    assert fast["options"][0]["crowding_coverage"] == 1
    assert fast["options"][0]["segments"] == [
        {"from": "Alpha", "to": "Bravo", "level": "crowded"},
        {"from": "Bravo", "to": "Charlie", "level": "crowded"},
    ]
    assert fast["synthetic"] is True
    assert fast["depart"].endswith("+05:30")


def test_discarded_candidates_do_not_load_road_shapes(client, monkeypatch):
    calls = []
    def geometry(route, direction, lat_b, lon_b, lat_a, lon_a, fallback):
        calls.append(route)
        return [[lat_b,lon_b],[28.625,77.21],[lat_a,lon_a]]
    monkeypatch.setattr(main.planner,"get_road_geometry",geometry)
    option = query(client,max_options=1).json()["options"][0]
    assert calls == ["R1"]
    assert option["geometry"][1] == [28.625,77.21]
    assert len(option["segments"]) == 2


def test_explicit_timezone_is_converted_to_india(client):
    data = query(client, depart="2026-11-20T02:30:00Z").json()
    assert data["depart"] == "2026-11-20T08:00:00+05:30"
    assert data["options"][0]["crowding"] == "crowded"


@pytest.mark.parametrize("value", ["   ", "???", "999,200", "nan,77", "Infinity,77", "28,abc", "not a stop"])
def test_invalid_locations_are_rejected(client, value):
    assert query(client, **{"from": value}).status_code == 400


def test_no_direct_route_and_missing_crowding(client):
    assert query(client, **{"from": "Charlie", "to": "Alpha"}).json()["options"] == []
    options = query(client, depart="2026-11-20T02:00").json()["options"]
    assert all(o["crowding"] == "unknown" and o["confidence"] == "low" for o in options)


def test_partial_crowding_does_not_claim_full_confidence(client):
    p = main.planner
    p.crowd = p.crowd[p.crowd["seg"] == 0]
    options = query(client).json()["options"]
    assert all(o["crowding"] == "unknown" and o["confidence"] == "low" for o in options)


def test_api_validation_and_frontend(client):
    assert query(client, mode="invalid").status_code == 422
    assert client.get("/crowding/route/R1?half_hour=48").status_code == 422
    assert client.get("/crowding/top?min_confidence=invalid").status_code == 422
    assert len(client.get("/crowding/top?min_confidence=low").json()["items"]) == 4
    assert len(client.get("/network").json()["routes"]) == 2
    assert client.get("/stops?q=Alpha").json()["stops"][0]["stop_name"] == "Alpha"
    assert "Delhi Transit" in client.get("/").text
    assert client.get("/assets/app.js").status_code == 200


def test_missing_data_keeps_setup_screen_available(tmp_path, monkeypatch):
    cfg = load_config()
    cfg["paths"]["processed"] = str(tmp_path / "missing")
    monkeypatch.setattr(main, "cfg", cfg)
    monkeypatch.setattr(main, "planner", None)
    with TestClient(main.app) as client:
        assert client.get("/").status_code == 200
        assert client.get("/health").json()["ready"] is False
        assert query(client).status_code == 503


def test_selected_dataset_is_respected(client):
    health = client.get("/health").json()
    assert health["synthetic"] is True
    assert health["dataset"] == "Test fixture"
    assert len(main.planner.stops) == 3


def test_no_scheduled_service_is_not_replaced_by_estimates(client):
    class NoService:
        def next_trip(self, *args, **kwargs):
            return None
    main.planner.schedule = NoService()
    assert query(client).json()["options"] == []
    assert client.get("/transit/stops/A/departures").json()["departures"] == []


def test_journeys_use_arrival_order_but_departure_boards_use_departure_order(client):
    calls = []
    class Timetable:
        def next_trip(self, route, board, alight, depart, walk, direction=None, prefer_arrival=False):
            calls.append((direction, prefer_arrival))
            return {"wait": 5, "ride": 10, "trip_id": "selected-trip",
                    "departure": "2026-11-20T08:05:00+05:30",
                    "arrival": "2026-11-20T08:15:00+05:30"}
    main.planner.schedule = Timetable()
    option = query(client, max_transfers=0).json()["options"][0]
    assert option["trip_id"] == "selected-trip"
    assert option["scheduled_arrival"] == "2026-11-20T08:15:00+05:30"
    assert option["arrival"] == option["scheduled_arrival"]
    assert all(direction == 0 and arrival_first for direction, arrival_first in calls)
    calls.clear()
    assert client.get("/transit/stops/A/departures").status_code == 200
    assert calls and all(direction == 0 and not arrival_first for direction, arrival_first in calls)


def test_departures_without_timetable_and_unknown_stop(client):
    result = client.get("/transit/stops/A/departures").json()
    assert result["available"] is False
    assert result["departures"] == []
    assert client.get("/transit/stops/not-a-stop/departures").status_code == 404


def test_out_of_coverage_origin_has_no_journey(client):
    assert query(client, **{"from": "0,0"}).json()["options"] == []


def test_journey_constraints_are_validated_and_limit_access_walking(client):
    assert query(client, max_walk_m=801).status_code == 422
    assert query(client, max_walk_m=-1).status_code == 422
    assert query(client, max_transfers=2).status_code == 422
    # Origin is about 111 m north of Alpha, outside the requested 100 m.
    assert query(client, **{"from": "28.601,77.2", "max_walk_m": 100}).json()["options"] == []
    data = query(client, **{"from": "28.601,77.2", "max_walk_m": 200, "max_transfers": 0}).json()
    assert data["options"]
    assert data["constraints"] == {"max_walk_m": 200, "max_transfers": 0}
    assert all(option["transfers"] == 0 for option in data["options"])


def test_liveness_survives_missing_data_and_readiness_detects_missing_crowding(client):
    assert client.get("/readyz").status_code == 200
    main.planner.crowd = None
    assert client.get("/readyz").status_code == 503
    assert client.get("/livez").status_code == 200


def test_live_feed_conditional_requests(client, monkeypatch):
    from src import live
    sample = {"source": "Test", "available": True, "synthetic": False,
              "fetched_at": 100, "feed_timestamp": 90, "vehicles": []}
    monkeypatch.setattr(live, "get_vehicles", lambda: sample)
    first = client.get("/vehicles")
    assert first.status_code == 200
    assert first.headers["cache-control"] == "no-store"
    second = client.get("/vehicles", headers={"If-None-Match": first.headers["etag"]})
    assert second.status_code == 304
    assert second.content == b""
    sample["fetched_at"] += 10
    assert client.get("/vehicles", headers={"If-None-Match": first.headers["etag"]}).status_code == 200


def test_unchanged_provider_report_is_not_resent_but_freshness_changes_are(client, monkeypatch):
    from src import live
    sample = {"source": "Test", "available": True, "synthetic": False,
              "revision": "unchanged-provider-payload", "fetched_at": 100,
              "feed_timestamp": 90, "vehicles": [{"id":"bus", "stale":False}]}
    monkeypatch.setattr(live, "get_vehicles", lambda: sample)
    first = client.get("/vehicles")
    sample["fetched_at"] += 1
    assert client.get("/vehicles", headers={"If-None-Match": first.headers["etag"]}).status_code == 304
    sample["vehicles"][0]["stale"] = True
    assert client.get("/vehicles", headers={"If-None-Match": first.headers["etag"]}).status_code == 200


def test_crowding_uses_selected_route_time_and_reports_coverage(client):
    result = client.get("/crowding/route/R1", params={"depart":"2026-11-20T02:30:00Z"}).json()
    assert result["half_hour"] == 16
    assert result["day_type"] == "weekday"
    assert result["route_id"] == "R1"
    assert result["coverage"] == 1
    assert result["confidence"] == "high"
    assert result["segments"][0]["from"] == "Alpha"
    assert result["segments"][0]["to"] == "Bravo"
    empty = client.get("/crowding/route/R1", params={"depart":"2026-11-20T02:00:00+05:30"}).json()
    assert empty["coverage"] == 0
    assert empty["crowding"] == "unknown"
    assert all(s["level"] == "unknown" for s in empty["segments"])


def test_provider_routes_never_mix_live_data_into_a_synthetic_dataset(client):
    assert client.get("/transit/stops/A/etas").json()["reason"] == "synthetic_dataset"
    assert client.get("/transit/stops/unknown/etas").status_code == 404
    assert client.get("/transit/vehicles/BUS1/etas").json()["reason"] == "synthetic_dataset"
    assert client.get("/transit/vehicles/bad%20id/etas").status_code == 400
    assert client.get("/transportstack/journeys",params={"from":"Alpha","to":"Charlie"}).json()["reason"] == "synthetic_dataset"


def test_real_dataset_can_request_etas_without_changing_timetable_responses(client, monkeypatch):
    from src import provider
    main.cfg["synthetic"] = False
    monkeypatch.setattr(provider,"get_etas",lambda identifier,**kwargs: {
        "available":True,"source":"Transport Stack ETA","predictions":[{"vehicle_id":"BUS1","minutes":3}]})
    assert client.get("/transit/stops/A/etas").json()["predictions"][0]["minutes"] == 3
    assert client.get("/transit/stops/A/departures").json()["source"] == "Timetable unavailable"


def test_crowding_top_keeps_late_high_values_and_filters_across_batches(client):
    from pathlib import Path
    path = Path(main.cfg["paths"]["processed"]) / "crowding.parquet"
    rows = pd.read_parquet(path).iloc[[0]].copy()
    frame = pd.concat([rows] * 16400, ignore_index=True)
    frame["ratio"] = .1
    frame.loc[16390,"ratio"] = 7
    frame.loc[16391,["ratio","confidence"]] = [9,"low"]
    frame.loc[16392,["ratio","day_type"]] = [11,"weekend"]
    frame.to_parquet(path,index=False)
    result = client.get("/crowding/top",params={"limit":1,"min_confidence":"high"})
    assert result.status_code == 200
    assert result.json()["items"][0]["ratio"] == 7


def test_health_reports_missing_host_configuration_without_exposing_secrets(client, monkeypatch):
    for name in ["TRANSPORTSTACK_API_KEY","TRANSPORTSTACK_ETA_API_KEY","TRANSPORTSTACK_JOURNEY_API_KEY",
                 "SUPABASE_URL","SUPABASE_PUBLISHABLE_KEY"]:
        monkeypatch.delenv(name,raising=False)
    assert not any(client.get("/health").json()["services"].values())
    monkeypatch.setenv("TRANSPORTSTACK_ETA_API_KEY","private-eta-test-value")
    monkeypatch.setenv("RENDER_GIT_COMMIT","release-test-sha")
    response = client.get("/health")
    assert response.json()["services"]["eta_configured"] is True
    assert response.json()["revision"] == "release-test-sha"
    assert "private-eta-test-value" not in response.text


def test_render_origin_is_used_for_account_writes_behind_https_proxy(client, monkeypatch):
    monkeypatch.delenv("APP_ORIGIN",raising=False)
    monkeypatch.setenv("RENDER_EXTERNAL_URL","https://transit-test.onrender.com")
    # Logout needs no account provider; it still enforces the same-origin check.
    assert client.post("/auth/logout",headers={"origin":"https://transit-test.onrender.com"}).status_code == 200
    assert client.post("/auth/logout",headers={"origin":"https://other.example"}).status_code == 403
    monkeypatch.setenv("APP_ORIGIN","https://custom.example/")
    assert client.post("/auth/logout",headers={"origin":"https://transit-test.onrender.com"}).status_code == 403
    assert client.post("/auth/logout",headers={"origin":"https://custom.example"}).status_code == 200
