"""Exit nonzero when the selected local application is not ready for serving."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from src.api.main import app


def main():
    with TestClient(app) as client:
        ready = client.get("/readyz")
        checks = {"readiness": ready.json(), "frontend": client.get("/").status_code == 200,
                  "rider_script": client.get("/assets/rider.js").status_code == 200}
        print(json.dumps(checks, indent=2))
        return 0 if ready.status_code == 200 and checks["frontend"] and checks["rider_script"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
