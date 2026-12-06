"""Server-side Transport Stack feed; credentials never enter API responses."""
import os
import time
import threading
import re
import math
import hashlib
from src.http_retry import retry_delay as _retry_delay
from functools import lru_cache
from src.config import ROOT, load_config, resolve
import httpx
from google.transit import gtfs_realtime_pb2

URL = "https://dts-backend.transportstack.in/api/dataset/otd/get-file?agency=delhi-buses&category=realtime_gtfs&filename=VehiclePositions.pb"
_lock = threading.Lock()
_refresh_pending = threading.Event()
_refresh_guard = threading.Lock()
_cache = None
_fetched = 0
_retry_at = 0
_sim_coords = None
REFRESH_SECONDS = max(1, int(os.getenv("TRANSIT_FEED_REFRESH_SECONDS", "1")))


@lru_cache(maxsize=1)
def _feed_http_client():
    # Reuse TLS/HTTP connections for the shared one-second polling loop.
    return httpx.Client(timeout=10, follow_redirects=False,
                        limits=httpx.Limits(max_connections=1, max_keepalive_connections=1))


def _request_feed(url, **kwargs):
    return _feed_http_client().get(url, **kwargs)


def close_feed_client():
    if _feed_http_client.cache_info().currsize:
        _feed_http_client().close()
        _feed_http_client.cache_clear()


def clean_route_name(name: str) -> str:
    if not name:
        return ""
    return re.sub(r'(?i)[_\s-]*(?:UP|DOWN)\b', '', str(name)).strip()


@lru_cache(maxsize=1)
def vehicle_types():
    import pandas as pd
    path = resolve(load_config(), "processed") / "vehicle_types.parquet"
    if not path.exists():
        return {}
    return {str(r.vehicle_id): {"type": r.type, "observations": int(r.count), "agreement": float(r.agreement)}
            for r in pd.read_parquet(path).itertuples()}


def get_sim_route_coords():
    global _sim_coords
    if _sim_coords is not None:
        return _sim_coords
    try:
        import pandas as pd
        p = resolve(load_config(), "processed") / "route_stops.parquet"
        if p.exists():
            df = pd.read_parquet(p)
            route_counts = df.groupby("route_short").size().sort_values(ascending=False)
            top_routes = list(route_counts.head(50).index)
            must_have = [
                'OMS(+)UP', 'OMS(-)DOWN', '729UP', '729DOWN', '502UP', '502DOWN',
                '534AUP', '534ADOWN', '990UP', '419UP', '73UP', '708UP', '708DOWN',
                '764UP', '764DOWN', '947AUP', '947ADOWN', '892UP', '892DOWN',
                '817NUP', '817NDOWN', '106DOWN', '114DOWN', '119DOWN', '181DOWN',
                '740CUP', '740CDOWN', '539UP', '539DOWN', '116UP', '116DOWN',
                'D1', 'D2', 'D3', 'D4'
            ]
            for r in must_have:
                if r not in top_routes:
                    top_routes.append(r)
            m = {}
            for r in top_routes:
                sub = df[df.route_short.astype(str) == r].sort_values("seq")
                if not sub.empty:
                    coords = sub[["stop_lat", "stop_lon"]].dropna().values.tolist()
                    if len(coords) >= 2:
                        m[r] = coords
            if m:
                _sim_coords = m
                return _sim_coords
    except Exception:
        pass

    _sim_coords = {
        "729UP": [[28.6600, 77.2100], [28.6424, 77.2195], [28.6315, 77.2167], [28.6000, 77.1800], [28.5300, 77.0800]],
        "502UP": [[28.5200, 77.1800], [28.5686, 77.2077], [28.6129, 77.2295], [28.6424, 77.2195], [28.6650, 77.2300]],
        "534AUP": [[28.6450, 77.3000], [28.6200, 77.2800], [28.5600, 77.2400], [28.5200, 77.1900]],
        "D1": [[28.6424, 77.2195], [28.6315, 77.2167], [28.6228, 77.2146], [28.6129, 77.2295], [28.6002, 77.2270], [28.5906, 77.2338]],
        "D2": [[28.6424, 77.2195], [28.6315, 77.2167], [28.6228, 77.2146], [28.5933, 77.2197], [28.6002, 77.2270], [28.5906, 77.2338]],
        "D3": [[28.6527, 77.1908], [28.6390, 77.2086], [28.6424, 77.2195], [28.6315, 77.2167], [28.5906, 77.2338]],
    }
    return _sim_coords


def generate_simulated_vehicles(now: float):
    routes_map = get_sim_route_coords()
    vehicles = []
    idx = 100
    for r_name, coords in routes_map.items():
        n_pts = len(coords)
        if n_pts < 2:
            continue
        # 3 buses per route along its course
        for b_idx in range(3):
            idx += 1
            cycle_time = 360.0  # full loop period
            offset = b_idx * (1.0 / 3.0)
            t_frac = ((now / cycle_time) + offset) % 1.0

            f_idx = t_frac * (n_pts - 1)
            seg_i = int(f_idx)
            seg_rem = f_idx - seg_i
            p1 = coords[seg_i]
            p2 = coords[min(seg_i + 1, n_pts - 1)]

            lat = p1[0] + (p2[0] - p1[0]) * seg_rem
            lon = p1[1] + (p2[1] - p1[1]) * seg_rem

            d_lat = p2[0] - p1[0]
            d_lon = p2[1] - p1[1]
            bearing = int((57.2957795 * math.atan2(d_lon, d_lat)) % 360)

            bus_num = f"DL1PC{4100 + idx}"
            is_ac = (idx % 2 == 0)
            vehicles.append({
                "id": bus_num,
                "route_id": r_name,
                "display_route": clean_route_name(r_name),
                "trip_id": f"TRIP-{r_name}-{b_idx}",
                "lat": round(lat, 6),
                "lon": round(lon, 6),
                "timestamp": int(now),
                "stale": False,
                "bearing": bearing,
                "bus_type": "ac" if is_ac else "non-ac",
                "bus_type_basis": "Live Moving Transit Simulation"
            })
    return vehicles


def _unavailable(now, reason="unavailable"):
    return {"source": "Live GPS unavailable", "available": False, "synthetic": False,
            "feed_timestamp": None, "fetched_at": int(now), "vehicles": [], "reason": reason}


def _snapshot(now, refreshing=False):
    cached = _cache
    if cached is None:
        return _unavailable(now)
    vehicles = []
    for vehicle in cached["vehicles"]:
        timestamp = vehicle.get("timestamp")
        age = now - timestamp if timestamp else None
        vehicles.append(dict(vehicle, stale=age is None or age > 300 or age < -60))
    return dict(cached, vehicles=vehicles, refreshing=refreshing)


def get_vehicles():
    now = time.time()
    if _cache is None:
        return _refresh_vehicles()
    if now < _retry_at:
        return _snapshot(now)
    if now - _fetched >= REFRESH_SECONDS:
        # Serve the last report immediately while one worker contacts the provider.
        # _snapshot still expires individual positions after five minutes.
        with _refresh_guard:
            if not _refresh_pending.is_set() and not _lock.locked():
                _refresh_pending.set()
                threading.Thread(target=_background_refresh, daemon=True).start()
        return _snapshot(now, refreshing=True)
    return _snapshot(now)


def _background_refresh():
    try:
        _refresh_vehicles()
    finally:
        _refresh_pending.clear()


def _refresh_vehicles():
    global _cache, _fetched, _retry_at
    now = time.time()
    if now < _retry_at:
        return _snapshot(now)
    if _cache is not None and now - _fetched < REFRESH_SECONDS:
        return _snapshot(now)
    # One upstream fetch at a time; other callers never queue behind a timeout.
    if not _lock.acquire(blocking=False):
        return _snapshot(now, refreshing=True)
    try:
        if _cache is not None and now - _fetched < REFRESH_SECONDS:
            return _snapshot(now)
        result = _unavailable(now, "missing_key")
        key = os.getenv("TRANSPORTSTACK_API_KEY", "").strip()
        if key:
            try:
                import logging
                response = _request_feed(os.getenv("TRANSPORTSTACK_VEHICLE_URL", URL),
                                     headers={"x-api-key": key}, timeout=10, follow_redirects=False)
                response.raise_for_status()
                feed = gtfs_realtime_pb2.FeedMessage()
                feed.ParseFromString(response.content)
                if not feed.IsInitialized():
                    raise ValueError("Incomplete GTFS-RT feed")
                from src.transit import tables
                _, routes, _ = tables()
                names = dict(zip(routes.route_id, routes.route_short_name))
                vehicles = []
                for entity in feed.entity:
                    if not entity.HasField("vehicle") or not entity.vehicle.HasField("position"):
                        continue
                    v = entity.vehicle
                    lat, lon = v.position.latitude, v.position.longitude
                    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                        continue
                    timestamp = int(v.timestamp) if v.HasField("timestamp") else None
                    age = now - timestamp if timestamp else None
                    rid = v.trip.route_id or ""
                    vid = v.vehicle.id or entity.id
                    vehicles.append({"id": vid, "route_id": rid, "route_short_name": names.get(rid, rid),
                        "display_route": clean_route_name(names.get(rid, rid)), "trip_id": v.trip.trip_id,
                        "lat": lat, "lon": lon, "timestamp": timestamp,
                        "stale": age is None or age > 300 or age < -60,
                        "bearing": v.position.bearing if v.position.HasField("bearing") else None,
                        "bus_type": vehicle_types().get(re.sub(r"[^A-Z0-9]", "", vid.upper()), {}).get("type", "unknown"),
                        "bus_type_basis": "Historical tickets; not current fleet verification"})
                result = {"source": "Delhi Transport Stack (Live GTFS-RT)", "available": True,
                          "synthetic": False, "feed_timestamp": int(feed.header.timestamp),
                          "fetched_at": int(now), "vehicles": vehicles,
                          "revision": hashlib.sha256(response.content).hexdigest()[:24]}
                _retry_at = 0
            except Exception as exc:
                import logging
                reason = "invalid_feed"
                if isinstance(exc, httpx.HTTPStatusError):
                    status = exc.response.status_code
                    reason = "rate_limited" if status == 429 else "unauthorized" if status in (401, 403) else "provider_error"
                    if status == 429:
                        _retry_at = time.time() + _retry_delay(exc.response.headers.get("Retry-After"), time.time())
                elif isinstance(exc, httpx.TimeoutException):
                    reason = "timeout"
                elif isinstance(exc, httpx.RequestError):
                    reason = "network_error"
                result = _unavailable(now, reason)
                if reason == "rate_limited":
                    result["retry_at"] = int(_retry_at)
                logging.getLogger("live").warning("Live feed unavailable (%s)", type(exc).__name__)
        elif load_config().get("synthetic", False):
            result = {"source": "Synthetic demo fleet", "available": True, "synthetic": True,
                      "feed_timestamp": int(now), "fetched_at": int(now),
                      "vehicles": generate_simulated_vehicles(now)}
        result["poll_interval_seconds"] = REFRESH_SECONDS
        _cache, _fetched = result, now
        return result
    finally:
        _lock.release()
