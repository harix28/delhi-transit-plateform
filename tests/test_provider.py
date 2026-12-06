from datetime import datetime
import json

import httpx
import pytest

from src import provider

NOW = 1796188000


@pytest.fixture
def upstream(monkeypatch):
    monkeypatch.setenv("TRANSPORTSTACK_ETA_API_KEY", "test-eta-key")
    monkeypatch.setenv("TRANSPORTSTACK_JOURNEY_API_KEY", "test-journey-key")
    clock = [NOW]
    monkeypatch.setattr(provider.time, "time", lambda: clock[0])
    provider._cache.clear()
    calls = []
    def respond(payload, status=200):
        def get(url, **kwargs):
            calls.append((url, kwargs))
            return httpx.Response(status, json=payload)
        monkeypatch.setattr(provider.httpx, "get", get)
    yield respond, calls, clock
    provider._cache.clear()


def stop_payload():
    return {"message": "success", "stop": {"updated_at": NOW}, "buses": [
        {"route_id": 2118, "route_long_name": "611ADOWN", "terminal_stop": "Terminal",
         "etas": [{"vehicle_id": "BUS1", "eta": 5, "timestamp": NOW - 20, "ac": "ac"},
                  {"vehicle_id": "BUS2", "eta": 2, "timestamp": NOW - 10}]}]}


def test_live_response_is_normalized_cached_and_counts_down(upstream):
    respond, calls, clock = upstream
    respond(stop_payload())
    first = provider.get_etas("2449")
    assert [row["vehicle_id"] for row in first["predictions"]] == ["BUS2", "BUS1"]
    assert first["predictions"][0]["minutes"] == 2
    assert first["predictions"][1]["bus_type"] == "ac"
    assert first["predictions"][0]["arrival_time"].endswith("+05:30")
    assert calls[0][1]["headers"] == {"x-api-key": "test-eta-key"}
    assert calls[0][1]["follow_redirects"] is False
    clock[0] += 0.5
    provider.get_etas("2449")
    assert len(calls) == 1
    clock[0] += 5.5
    second = provider.get_etas("2449")
    assert second["predictions"][0]["minutes"] == 1.9
    assert len(calls) == 2


def test_stale_positions_and_negative_or_invalid_etas_are_excluded(upstream):
    respond, _, _ = upstream
    payload = stop_payload()
    payload["buses"][0]["etas"] = [
        {"vehicle_id": "STALE", "eta": 1, "timestamp": NOW-301},
        {"vehicle_id": "NEGATIVE", "eta": -1},
        {"vehicle_id": "NAN", "eta": "NaN"},
        {"vehicle_id": "BOOL", "eta": True},
        {"vehicle_id": "FUTUREGPS", "eta": 1, "timestamp": NOW+61}]
    respond(payload)
    assert provider.get_etas("2449")["predictions"] == []
    provider._cache.clear()
    payload["stop"]["updated_at"] = NOW-121
    respond(payload)
    assert provider.get_etas("2449")["reason"] == "stale"


@pytest.mark.parametrize("status,reason", [(401,"access_denied"),(403,"access_denied"),
    (429,"rate_limited"),(503,"upstream_unavailable"),(302,"upstream_unavailable")])
def test_upstream_errors_are_safe_and_never_expose_the_key(upstream, status, reason):
    respond, _, _ = upstream
    respond({"error": "test-eta-key"}, status)
    result = provider.get_etas("2449")
    assert result["available"] is False and result["reason"] == reason
    assert "test-eta-key" not in json.dumps(result)


def test_vehicle_predictions_use_the_vehicle_endpoint(upstream):
    respond, calls, _ = upstream
    respond({"message":"success", "data":[{"vehicle_id":"BUS1", "eta":3,
        "vehicle_timestamp":NOW, "upcoming_stop_id":2449, "upcoming_stop_name":"Terminal",
        "route_id":2118, "route_long_name":"611ADOWN"}]})
    result = provider.get_etas("BUS1", vehicle=True)
    assert calls[0][0].endswith("/eta-calculator/bus/etas")
    assert result["predictions"][0]["stop_id"] == "2449"


def test_one_second_eta_refresh_respects_provider_retry_after(upstream, monkeypatch):
    _, calls, clock = upstream
    def limited(url, **kwargs):
        calls.append(url)
        return httpx.Response(429, headers={"Retry-After": "3"})
    monkeypatch.setattr(provider.httpx, "get", limited)
    assert provider.get_etas("2449")["reason"] == "rate_limited"
    for offset in (1, 2, 2.99):
        clock[0] = NOW + offset
        provider.get_etas("2449")
    assert len(calls) == 1
    clock[0] = NOW + 3
    provider.get_etas("2449")
    assert len(calls) == 2


def test_simultaneous_eta_callers_share_one_upstream_request(upstream, monkeypatch):
    import threading
    _, calls, _ = upstream
    entered, release = threading.Event(), threading.Event()
    def slow(url, **kwargs):
        calls.append(url)
        entered.set()
        assert release.wait(3)
        return httpx.Response(200, json=stop_payload())
    monkeypatch.setattr(provider.httpx, "get", slow)
    worker = threading.Thread(target=lambda: provider.get_etas("2449"))
    worker.start()
    try:
        assert entered.wait(3)
        assert provider.get_etas("2449")["reason"] == "busy"
        assert len(calls) == 1
    finally:
        release.set()
        worker.join(3)
    assert provider.get_etas("2449")["available"]
    assert len(calls) == 1


def test_documented_absolute_timestamp_format_is_supported_without_claiming_freshness(upstream):
    respond, _, _ = upstream
    arrival = datetime.fromtimestamp(NOW+180, provider.IST).replace(tzinfo=None).isoformat()
    respond({"stop_id":"2449", "etas":[{"bus_number":"BUS1", "arrival_time":arrival}]})
    row = provider.get_etas("2449")["predictions"][0]
    assert row["minutes"] == 3 and row["freshness"] == "unknown"


def test_missing_configuration_does_not_call_provider(upstream, monkeypatch):
    _, calls, _ = upstream
    monkeypatch.delenv("TRANSPORTSTACK_ETA_API_KEY")
    assert provider.get_etas("2449")["reason"] == "not_configured"
    assert calls == []


def test_journey_service_uses_its_own_key_and_handles_unavailable(upstream):
    respond, calls, _ = upstream
    respond({"message":"Failure.","description":"Server busy"},503)
    today = datetime.now(provider.IST)
    result = provider.get_journey((28.5,77.2),(28.6,77.3),today)
    assert not result["available"] and result["journeys"] == []
    assert calls[0][1]["headers"]["x-api-key"] == "test-journey-key"
    assert calls[0][1]["params"]["src_type"] == "place"


def test_journey_service_does_not_silently_drop_a_future_date(upstream):
    from datetime import timedelta
    _, calls, _ = upstream
    result = provider.get_journey((28.5,77.2),(28.6,77.3),datetime.now(provider.IST)+timedelta(days=1))
    assert result["reason"] == "unsupported_date" and calls == []


def test_successful_journey_response_keeps_provider_itineraries(upstream):
    respond, _, _ = upstream
    respond({"message":"Success", "data":[{"trip_time":30,"response_type":"static","reach_by":"12:30:00",
        "directions":{"routes":[{"type":"bus","routes":["R1"],"trip_time":20,
        "stops":[{"id":1,"name":"A","lat":28.5,"lon":77.2},{"id":2,"name":"B","lat":28.6,"lon":77.3}]}]}}]})
    result = provider.get_journey((28.5,77.2),(28.6,77.3),datetime.now(provider.IST))
    assert result["available"] and result["journeys"][0]["legs"][0]["routes"] == ["R1"]
    assert result["journeys"][0]["time_basis"] == "Provider timetable estimate"


def test_invalid_json_and_timeouts_do_not_break_the_local_app(upstream, monkeypatch):
    def invalid(*args, **kwargs):
        return httpx.Response(200, text="not json")
    monkeypatch.setattr(provider.httpx,"get",invalid)
    assert provider.get_etas("2449")["reason"] == "upstream_unavailable"
    provider._cache.clear()
    def timeout(*args, **kwargs):
        raise httpx.ReadTimeout("test-eta-key")
    monkeypatch.setattr(provider.httpx,"get",timeout)
    assert "test-eta-key" not in json.dumps(provider.get_etas("2449"))
