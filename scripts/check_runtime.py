"""Exit nonzero when the selected local application is not ready for serving."""
import json
import argparse
from datetime import datetime
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from src.api import main as api


def peak_memory_mib():
    if sys.platform == "linux":
        import resource
        return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--functional", action="store_true")
    parser.add_argument("--memory-limit-mib", type=float)
    args = parser.parse_args()
    with TestClient(api.app) as client:
        ready = client.get("/readyz")
        checks = {"readiness": ready.json(), "frontend": client.get("/").status_code == 200,
                  "rider_script": client.get("/assets/rider.js").status_code == 200}
        memory_stages = {"startup": peak_memory_mib()}
        if args.functional and ready.status_code == 200:
            depart = datetime.now(api.IST).replace(hour=8, minute=0, second=0, microsecond=0).isoformat()
            journeys = client.get("/journeys", params={"from":"Kashmere Gate", "to":"AIIMS",
                "depart":depart,"max_options":1,"max_transfers":0})
            memory_stages["journey"] = peak_memory_mib()
            crowding = client.get("/crowding/top", params={"limit":5})
            memory_stages["crowding"] = peak_memory_mib()
            stops = client.get("/stops", params={"limit":1})
            checks["functional"] = {
                "stop_search": stops.status_code == 200 and bool(stops.json().get("stops")),
                "journey_search": journeys.status_code == 200 and bool(journeys.json().get("options")),
                "crowding_diagnostics": crowding.status_code == 200 and bool(crowding.json().get("items"))}
            checks["services"] = client.get("/health").json().get("services", {})
        if sys.platform == "linux":
            checks["peak_memory_mib"] = peak_memory_mib()
            checks["memory_stages_mib"] = memory_stages
        passed = ready.status_code == 200 and checks["frontend"] and checks["rider_script"]
        passed = passed and all(checks.get("functional", {}).values())
        if args.memory_limit_mib is not None:
            if "peak_memory_mib" not in checks:
                parser.error("Memory-limit checks require Linux process memory reporting")
            passed = passed and checks["peak_memory_mib"] <= args.memory_limit_mib
        print(json.dumps(checks, indent=2))
        return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
