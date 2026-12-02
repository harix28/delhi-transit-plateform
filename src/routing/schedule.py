"""Read-only timetable lookup within a two-hour boarding window."""
from contextlib import closing, contextmanager
from contextvars import ContextVar
from datetime import timedelta
from pathlib import Path
import sqlite3


class Schedule:
    def __init__(self, path):
        self.path = Path(path)
        self._search = ContextVar("timetable_search", default=None)
        with closing(self._connect()) as con:
            self.has_direction = "direction_id" in {
                row[1] for row in con.execute("PRAGMA table_info(trips)")}

    def _connect(self):
        return sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)

    @contextmanager
    def search_session(self):
        """Share one read-only connection and calendar cache for this request."""
        if self._search.get() is not None:
            yield
            return
        with closing(self._connect()) as con:
            token = self._search.set({"connection": con, "services": {}})
            try:
                yield
            finally:
                self._search.reset(token)

    @contextmanager
    def _connection(self):
        state = self._search.get()
        if state is not None:
            yield state["connection"]
        else:
            with closing(self._connect()) as con:
                yield con

    def _services(self, con, date, has_exceptions):
        state = self._search.get()
        if state is not None and date in state["services"]:
            return state["services"][date]
        stamp = date.strftime("%Y%m%d")
        weekday = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")[date.weekday()]
        services = {row[0] for row in con.execute(
            f'SELECT service_id FROM calendar WHERE start_date<=? AND end_date>=? AND "{weekday}"=?',
            (stamp, stamp, "1"))}
        if has_exceptions:
            for service, kind in con.execute(
                    "SELECT service_id,exception_type FROM calendar_dates WHERE date=?", (stamp,)):
                if str(kind) == "1":
                    services.add(service)
                elif str(kind) == "2":
                    services.discard(service)
        if state is not None:
            state["services"][date] = frozenset(services)
        return services

    def next_trip(self, route, board, alight, depart, walk_min,
                  direction=None, prefer_arrival=False):
        """Find a feasible trip, ordered by departure or destination arrival.

        Older bundles without direction metadata remain usable. Blank trip
        directions are unspecified and may serve either requested direction.
        """
        reached = depart + timedelta(minutes=walk_min)
        candidates = []
        with self._connection() as con:
            state = self._search.get()
            if state is not None and "has_exceptions" in state:
                has_exceptions = state["has_exceptions"]
            else:
                has_exceptions = bool(con.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='calendar_dates'").fetchone())
                if state is not None:
                    state["has_exceptions"] = has_exceptions
            for offset in (-1, 0, 1):
                date = reached.date() + timedelta(days=offset)
                services = self._services(con, date, has_exceptions)
                if not services:
                    continue
                midnight = depart.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(
                    days=(date - depart.date()).days)
                threshold = (reached - midnight).total_seconds()
                placeholders = ",".join("?" for _ in services)
                sql = f"""
                    SELECT a.departure_time, b.arrival_time, t.trip_id
                    FROM times a JOIN trips t ON t.trip_id=a.trip_id
                    JOIN times b ON b.trip_id=a.trip_id
                    WHERE a.stop_id=? AND b.stop_id=?
                      AND b.stop_sequence>a.stop_sequence AND t.route_id=?
                      AND t.service_id IN ({placeholders})
                      AND a.departure_time>=? AND a.departure_time<=?
                      AND b.arrival_time>=a.departure_time
                """
                params = [str(board), str(alight), str(route), *sorted(services), threshold, threshold + 7200]
                if self.has_direction and direction is not None:
                    sql += " AND (CAST(t.direction_id AS TEXT)=? OR t.direction_id IS NULL OR t.direction_id='')"
                    params.append(str(direction))
                sql += (" ORDER BY b.arrival_time,a.departure_time,t.trip_id LIMIT 1" if prefer_arrival
                        else " ORDER BY a.departure_time,b.arrival_time,t.trip_id LIMIT 1")
                row = con.execute(sql, params).fetchone()
                if row is None:
                    continue
                leave = midnight + timedelta(seconds=row[0])
                arrive = midnight + timedelta(seconds=row[1])
                candidates.append({"wait": (leave - reached).total_seconds() / 60,
                                   "ride": (arrive - leave).total_seconds() / 60,
                                   "departure": leave.isoformat(), "arrival": arrive.isoformat(),
                                   "trip_id": row[2]})
        key = (lambda trip: (trip["arrival"], trip["departure"])) if prefer_arrival else (
            lambda trip: (trip["departure"], trip["arrival"]))
        return min(candidates, key=key) if candidates else None
