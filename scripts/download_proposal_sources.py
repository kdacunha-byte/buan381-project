"""Download immutable public source snapshots for dataset-proposal screening.

This does not fit models or build the graded activity. Existing downloads are
preserved; their hashes and source URLs are recorded in a manifest.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
SOURCES = {
    "openf1_2024_bahrain_sessions.json": "https://api.openf1.org/v1/sessions?year=2024&country_name=Bahrain&session_name=Race",
    **{
        f"openf1_2024_bahrain_{endpoint}.json": f"https://api.openf1.org/v1/{endpoint}?session_key=9472"
        for endpoint in ("laps", "stints", "pit", "drivers", "race_control", "weather")
    },
    "phiusiil_original.zip": "https://archive.ics.uci.edu/static/public/967/phiusiil%2Bphishing%2Burl%2Bdataset.zip",
}


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    manifest_path = RAW / "download_manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    for name, url in SOURCES.items():
        destination = RAW / name
        if not destination.exists():
            temporary = destination.with_suffix(destination.suffix + ".part")
            subprocess.run([
                "curl", "--fail", "--silent", "--show-error", "--location",
                "--max-time", "60", "--retry", "2", "--output", str(temporary), url,
            ], check=True)
            if name in manifest and hashlib.sha256(temporary.read_bytes()).hexdigest() != manifest[name]["sha256"]:
                raise ValueError(f"{name} has changed upstream. The recorded snapshot was preserved.")
            temporary.rename(destination)
            manifest.setdefault(name, {"url": url, "retrieved_at_utc": datetime.now(timezone.utc).isoformat()})
            time.sleep(0.5)
        blob = destination.read_bytes()
        if name in manifest and manifest[name].get("sha256", hashlib.sha256(blob).hexdigest()) != hashlib.sha256(blob).hexdigest():
            raise ValueError(f"Hash mismatch for {name}")
        if name.endswith(".json"):
            records = json.loads(blob)
            assert isinstance(records, list), f"Unexpected API response for {name}"
            print(f"{name}: {len(records):,} records", flush=True)
        else:
            assert blob[:2] == b"PK", f"Expected a ZIP archive for {name}"
            print(f"{name}: {len(blob):,} bytes", flush=True)
        manifest[name]["sha256"] = hashlib.sha256(blob).hexdigest()
        manifest[name]["bytes"] = len(blob)
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    main()
