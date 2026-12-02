"""Read-only runtime readiness checks, independent of optional GPS/account providers."""
from contextlib import closing
import sqlite3


def runtime_checks(planner, cfg):
    checks = {"planner_loaded": planner is not None, "stops_loaded": False,
              "route_stops_loaded": False, "crowding_loaded": False,
              "timetable_queryable": False}
    if planner is not None:
        checks["stops_loaded"] = not planner.stops.empty
        checks["route_stops_loaded"] = not planner.rs.empty
        checks["crowding_loaded"] = planner.crowd is not None and not planner.crowd.empty
        if planner.schedule is not None:
            try:
                # mode=ro prevents health probes from creating missing databases.
                from pathlib import Path
                uri = Path(planner.schedule.path).resolve().as_uri() + "?mode=ro"
                with closing(sqlite3.connect(uri, uri=True, timeout=1)) as con:
                    required_columns = {
                        "times": {"trip_id", "stop_id", "stop_sequence", "arrival_time", "departure_time"},
                        "trips": {"trip_id", "route_id", "service_id"}}
                    checks["timetable_queryable"] = all(
                        con.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone() is not None
                        and columns.issubset({row[1] for row in con.execute(f"PRAGMA table_info({table})")})
                        for table, columns in required_columns.items())
                    columns = {row[1] for row in con.execute("PRAGMA table_info(calendar)")}
                    checks["timetable_queryable"] &= {"service_id", "start_date", "end_date", "monday",
                        "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}.issubset(columns)
            except (sqlite3.Error, OSError, AttributeError):
                checks["timetable_queryable"] = False
    required = ["planner_loaded", "stops_loaded", "route_stops_loaded", "crowding_loaded"]
    if not cfg.get("synthetic", False):
        required.append("timetable_queryable")
    return {"ready": all(checks[name] for name in required), "checks": checks,
            "required_checks": required, "synthetic": bool(cfg.get("synthetic", False)),
            "dataset": cfg.get("dataset", "local")}
