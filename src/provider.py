"""Server-only clients for the approved Transport Stack services."""
from collections import OrderedDict
from datetime import datetime
import math
import json
import os
import threading
import time
from zoneinfo import ZoneInfo

import httpx
from src.http_retry import retry_delay

ORIGIN = "https://dts-backend.transportstack.in"
IST = ZoneInfo("Asia/Kolkata")
_cache = OrderedDict()
_lock = threading.Lock()
_slots = threading.BoundedSemaphore(4)
_inflight = set()


def _request(path, params, key_name, ttl=20):
    key = os.getenv(key_name, "").strip()
    if not key:
        return None, "not_configured", None
    # Credentials never form part of URLs, responses, or logged exceptions.
    import hashlib
    cache_key = (path, tuple(sorted(params.items())), hashlib.sha256(key.encode()).digest())
    now = time.time()
    with _lock:
        cached = _cache.get(cache_key)
        if cached and now - cached[0] < cached[1]:
            _cache.move_to_end(cache_key)
            return cached[2:]
        if cache_key in _inflight:
            return cached[2:] if cached else (None, "busy", None)
        _inflight.add(cache_key)
    if not _slots.acquire(blocking=False):
        with _lock:
            _inflight.discard(cache_key)
        return None, "busy", None
    try:
        fetched = time.time()
        failure_ttl = 5
        try:
            response = httpx.get(ORIGIN + path, params=params, headers={"x-api-key": key},
                                 timeout=8, follow_redirects=False)
            if response.status_code in (401, 403):
                result = (None, "access_denied", fetched)
            elif response.status_code == 429:
                result = (None, "rate_limited", fetched)
                failure_ttl = retry_delay(response.headers.get("Retry-After"), time.time())
            elif response.status_code != 200:
                result = (None, "upstream_unavailable", fetched)
            elif len(response.content) > 2_000_000:
                result = (None, "invalid_response", fetched)
            else:
                payload = json.loads(response.text.replace(key, "[redacted]"))
                if not isinstance(payload, dict):
                    result = (None, "invalid_response", fetched)
                elif str(payload.get("message", "success")).lower().rstrip(".") not in ("success", "ok"):
                    result = (None, "upstream_unavailable", fetched)
                else:
                    result = (payload, None, fetched)
        except (httpx.HTTPError, ValueError):
            result = (None, "upstream_unavailable", fetched)
        with _lock:
            # Successful refresh cadence is measured from request start. Rate
            # limits are measured from receipt, so Retry-After is never shortened.
            _cache[cache_key] = (fetched if result[1] is None else time.time(),
                                 ttl if result[1] is None else failure_ttl, *result)
            _cache.move_to_end(cache_key)
            while len(_cache) > 128:
                _cache.popitem(last=False)
        return result
    finally:
        with _lock:
            _inflight.discard(cache_key)
        _slots.release()


def _timestamp(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        if isinstance(value, (int, float)) or str(value).replace(".", "", 1).isdigit():
            value = float(value)
            return value if math.isfinite(value) else None
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return (stamp.replace(tzinfo=IST) if stamp.tzinfo is None else stamp).timestamp()
    except (ValueError, OverflowError, OSError):
        return None


def _prediction(row, route, fetched, updated, now):
    observed = _timestamp(row.get("timestamp", row.get("vehicle_timestamp")))
    if observed is not None and not -60 <= now - observed <= 300:
        return None
    arrival = _timestamp(row.get("arrival_time"))
    eta = row.get("eta")
    if arrival is None:
        if isinstance(eta, str) and (":" in eta or "T" in eta):
            arrival = _timestamp(eta)
        else:
            try:
                if isinstance(eta, bool):
                    return None
                minutes = float(eta)
                if not math.isfinite(minutes) or not 0 <= minutes <= 120:
                    return None
                arrival = (updated if updated is not None else fetched) + minutes * 60
            except (TypeError, ValueError):
                return None
    if arrival is None or not -60 <= arrival - now <= 7200:
        return None
    vehicle = row.get("vehicle_id", row.get("bus_number"))
    if not vehicle:
        return None
    return {"vehicle_id": str(vehicle), "route_id": str(route.get("route_id", "")),
            "route": str(route.get("route_long_name", route.get("route_desc", ""))),
            "destination": str(route.get("terminal_stop", "")),
            "stop_id": str(row.get("upcoming_stop_id", "")),
            "stop_name": str(row.get("upcoming_stop_name", row.get("next_stop", ""))),
            "arrival_time": datetime.fromtimestamp(arrival, IST).isoformat(),
            "minutes": round(max(0, (arrival - now) / 60), 1),
            "observed_at": observed, "freshness": "fresh" if observed is not None else "unknown",
            "bus_type": "ac" if row.get("ac") == "ac" else "non-ac" if row.get("ac") in ("nac", "non-ac") else "unknown"}


def get_etas(identifier, *, vehicle=False):
    path = "/api/serviceset/eta-calculator/" + ("bus/etas" if vehicle else "stop/etas")
    payload, reason, fetched = _request(path, {"vehicle_id" if vehicle else "stop_id": identifier},
                                        "TRANSPORTSTACK_ETA_API_KEY", ttl=1)
    result = {"available": payload is not None, "reason": reason, "source": "Transport Stack ETA",
              "fetched_at": fetched, "predictions": [], "synthetic": False}
    if payload is None:
        return result
    now = time.time()
    stop = payload.get("stop", {})
    stop = stop if isinstance(stop, dict) else {}
    updated = _timestamp(stop.get("updated_at", stop.get("update_time")))
    if updated is not None and not -60 <= now - updated <= 120:
        return dict(result, available=False, reason="stale")
    result["provider_updated_at"] = updated
    groups = payload.get("buses")
    if isinstance(groups, list):
        pairs = [(row, group) for group in groups if isinstance(group, dict) and isinstance(group.get("etas"), list)
                 for row in group.get("etas", []) if isinstance(row, dict)]
    elif isinstance(payload.get("etas"), list):
        pairs = [(row, {}) for row in payload["etas"] if isinstance(row, dict)]
    elif vehicle and isinstance(payload.get("data"), list):
        pairs = [(row, row) for row in payload["data"] if isinstance(row, dict)]
    elif vehicle and "eta" in payload:
        pairs = [(dict(payload, vehicle_id=identifier), payload)]
    else:
        return dict(result, available=False, reason="invalid_response")
    predictions = [_prediction(row, route, fetched, updated, now) for row, route in pairs[:1000]]
    unique = {}
    for prediction in predictions:
        if prediction is not None:
            identity = (prediction["vehicle_id"], prediction["route_id"], prediction["stop_id"])
            unique.setdefault(identity, prediction)
    result["predictions"] = sorted(unique.values(), key=lambda row: row["minutes"])[:50]
    return result


def get_journey(origin, destination, depart, mode="bus"):
    # The documented API accepts a time of day, without a service-date parameter.
    if depart.astimezone(IST).date() != datetime.now(IST).date():
        return {"available": False, "reason": "unsupported_date", "source": "Transport Stack journey planner"}
    params = {"src": json.dumps(origin), "dst": json.dumps(destination), "src_type": "place",
              "dst_type": "place", "mode": mode, "time": depart.astimezone(IST).strftime("%H:%M:%S")}
    payload, reason, fetched = _request("/api/serviceset/journey-planner/multi_modal", params,
                                        "TRANSPORTSTACK_JOURNEY_API_KEY")
    itineraries = payload.get("data", payload.get("possible_directions")) if payload else None
    journeys = []
    if isinstance(itineraries, list):
        for item in itineraries[:10]:
            if not isinstance(item, dict):
                continue
            try:
                total = float(item["trip_time"])
                routes = item["directions"]["routes"]
                if not math.isfinite(total) or not 0 <= total <= 2880 or not isinstance(routes, list):
                    continue
                legs = []
                for route in routes[:20]:
                    if not isinstance(route, dict):
                        continue
                    stops = []
                    for stop in route.get("stops", [])[:200]:
                        lat, lon = float(stop["lat"]), float(stop["lon"])
                        if not -90 <= lat <= 90 or not -180 <= lon <= 180:
                            continue
                        stops.append({"id": str(stop.get("id", "")), "name": str(stop.get("name", "")),
                                      "lat": lat, "lon": lon})
                    names = route.get("routes", [])
                    if not isinstance(names, list):
                        names = []
                    duration = float(route["trip_time"])
                    if not math.isfinite(duration) or not 0 <= duration <= 2880:
                        continue
                    legs.append({"mode": str(route.get("type", "transit")),
                                 "routes": [str(name) for name in names[:10]],
                                 "minutes": duration, "stops": stops})
                if not legs:
                    continue
                journeys.append({"total_min": total, "legs": legs,
                                 "response_type": str(item.get("response_type", "unspecified")),
                                 "reach_by": str(item.get("reach_by", "")),
                                 "time_basis": "Provider timetable estimate" if item.get("response_type") == "static" else "Provider estimate"})
            except (KeyError, TypeError, ValueError):
                continue
    if payload is not None and (not isinstance(itineraries, list) or (itineraries and not journeys)):
        reason = "invalid_response"
    return {"available": payload is not None and reason is None, "reason": reason,
            "source": "Transport Stack journey planner", "fetched_at": fetched,
            "journeys": journeys,
            "basis": "Provider itineraries; local historical crowding ranking is separate"}
