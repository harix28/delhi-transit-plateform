"""Score independent passenger observations against a frozen historical model."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pandas as pd
from src.config import load_config, resolve
from src.models.validation import validate_observations


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("observations", type=Path)
    parser.add_argument("--config")
    parser.add_argument("--cutoff", help="Timezone-aware split: earlier counts fit uplift, later counts evaluate it")
    parser.add_argument("--output", type=Path, default=Path("outputs/independent_validation.json"))
    args = parser.parse_args()
    cfg = load_config(args.config)
    model = resolve(cfg, "processed") / "crowding.parquet"
    try:
        report = validate_observations(
            pd.read_csv(args.observations, dtype={"route_id": str, "observation_id": str}),
            pd.read_parquet(model), cfg, args.cutoff)
    except (ValueError, FileNotFoundError) as exc:
        parser.error(str(exc))
    for name, path in (("observations_sha256", args.observations), ("model_sha256", model)):
        with path.open("rb") as stream:
            report[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
