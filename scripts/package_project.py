"""Build the public ZIP by default. Use --private-course for the local raw-data ZIP."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile
import phiusiil_source as uci

ROOT = Path(__file__).resolve().parents[1]
TOP = ["index.html", "README.md", "codebook.md", "methods.md", "prompt-log.md",
       ".gitignore", "content/student-prose.json", "proposal/eligibility.json",
       "output/pdf/dataset-proposal-f1-cybersecurity.pdf",
       "src/app.js", "src/engine.js", "src/style.css"]
SCRIPTS = ["prepare_data.py", "download_proposal_sources.py", "check_dataset_eligibility.py", "phiusiil_source.py",
           "replication.py", "replication.R", "compute_reference.cjs", "build_page.py",
           "test_page.cjs", "verify_results.py", "package_project.py"]
EVIDENCE = ["acceptance-report.json", "browser-checks.json", "default-results.json",
            "category-frequencies.csv", "histogram-counts.csv",
            "partitions.csv", "browser-partitions.csv", "seed-stress.json",
            "student-prose-review.json", "page-values.csv", "browser-values.csv",
            "python-values.csv", "r-values.csv", "python-comparison.csv", "r-comparison.csv"]


def package_files(private=False):
    # Explicitly list the data sources. A local download or an unrelated file
    # in data/raw must not silently become a public asset.
    contents = TOP + ["scripts/" + s for s in SCRIPTS] + ["verification/" + s for s in EVIDENCE]
    contents += ["data/cleaned/" + f for f in ["f1.csv", "cyber.csv", "embedded.json", "cleaning-audit.json"]]
    raw = ["download_manifest.json", uci.PUBLIC.name, uci.METADATA.name]
    for feed in ("sessions", "laps", "stints", "drivers", "pit", "weather", "race_control"):
        raw.extend(f"openf1_2024_bahrain_{feed}.{ext}" for ext in ("json", "csv"))
    if private:
        raw += [uci.ARCHIVE.name, uci.ORIGINAL.name]
    contents += ["data/raw/" + p for p in raw]
    return sorted(contents)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-course", action="store_true",
                        help="Include the untouched UCI ZIP and CSV for private course submission only.")
    private = parser.parse_args().private_course
    dest = ROOT / "output" / ("buan381-project.zip" if private else "buan381-project-public.zip")
    report = json.loads((ROOT / "verification/acceptance-report.json").read_text())
    if not report["local_checks_pass"] or report["activity_sha256"] != hashlib.sha256((ROOT / "index.html").read_bytes()).hexdigest():
        raise ValueError("Run the browser and replication checks for this activity before packaging.")
    metadata = uci.validate(uci.PUBLIC.read_bytes())
    if metadata["sha256"] != report["phiusiil_source_check"]["numeric_sha256"]:
        raise ValueError("Check the current numeric source before packaging.")
    if private:
        archive_info = json.loads((uci.RAW / "download_manifest.json").read_text())[uci.ARCHIVE.name]
        if (uci.digest(uci.ARCHIVE.read_bytes()) != archive_info["sha256"] or
                uci.digest(uci.ORIGINAL.read_bytes()) != metadata["original_csv_sha256"]):
            raise ValueError("The local UCI sources differ from the recorded originals.")
    contents = package_files(private)
    for name in contents:
        if not (ROOT / name).is_file() or (ROOT / name).resolve() != ROOT / name:
            raise FileNotFoundError(name)
    dest.parent.mkdir(exist_ok=True)
    temp = dest.with_suffix(".zip.part")
    with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
        for name in contents:
            bundle.write(ROOT / name, "buan381-project/" + name)
    with zipfile.ZipFile(temp) as bundle:
        assert bundle.testzip() is None
        assert len(set(bundle.namelist())) == len(contents)
        if not private:
            if any(n.lower().endswith(".zip") or Path(n).name == uci.ORIGINAL.name for n in bundle.namelist()):
                raise ValueError("An original UCI file or nested archive is present in the public ZIP.")
            uci.validate(bundle.read("buan381-project/data/raw/" + uci.PUBLIC.name))
        for name in contents:
            assert bundle.read("buan381-project/" + name) == (ROOT / name).read_bytes()
    temp.replace(dest)
    print(f"Verified {len(contents)} files in {dest.name} ({dest.stat().st_size:,} bytes).")
    if private:
        print("Private course bundle contains original URL strings. Keep it off GitHub.")


if __name__ == "__main__":
    main()
