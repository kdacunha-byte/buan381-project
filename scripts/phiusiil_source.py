"""Project the pinned PhiUSIIL source into integers before cleaning or sampling.

No address is visited. An original archive is optional for an offline rebuild.
"""
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import zipfile

RAW = Path(__file__).resolve().parents[1] / "data" / "raw"
ARCHIVE = RAW / "phiusiil_original.zip"
ORIGINAL = RAW / "PhiUSIIL_Phishing_URL_Dataset.csv"
PUBLIC = RAW / "phiusiil_public.csv"
METADATA = RAW / "phiusiil_public.json"
FIELDS = ("url_group", "domain_group", "has_domain", "host_length",
          "host_digit_count", "host_hyphen_count", "NoOfSubDomain", "label")
ROWS = 235795


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def project(original):
    """Encode duplicate membership in first-seen order, with no lookup table on disk."""
    urls, domains = {}, {}
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(FIELDS)
    with io.TextIOWrapper(io.BytesIO(original), encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            url = row["URL"]
            host = row["Domain"].strip().lower().rstrip(".")
            writer.writerow((
                urls.setdefault(url, len(urls) + 1),
                domains.setdefault(host, len(domains) + 1),
                int(bool(host)), len(host), len(re.findall("[0-9]", host)),
                host.count("-"), int(row["NoOfSubDomain"]), int(row["label"]),
            ))
    return out.getvalue().encode("ascii")


def validate(blob):
    """Reject unexpected fields, free text, missing records or a changed snapshot."""
    header, *records = blob.splitlines()
    if header != ",".join(FIELDS).encode("ascii") or len(records) != ROWS:
        raise ValueError("Unexpected PhiUSIIL schema or row count.")
    rule = re.compile(rb"[1-9][0-9]*,[1-9][0-9]*,[01],[0-9]+,[0-9]+,[0-9]+,[0-9]+,[01]")
    if not all(rule.fullmatch(row) for row in records):
        raise ValueError("Only the approved integer fields can be shared.")
    metadata = json.loads(METADATA.read_text())
    if metadata["rows"] != ROWS or digest(blob) != metadata["sha256"]:
        raise ValueError("The numeric PhiUSIIL copy differs from the checked snapshot.")
    return metadata


def prepare():
    """Recreate the numeric projection from the original if available, else verify it."""
    if ARCHIVE.exists():
        manifest = json.loads((RAW / "download_manifest.json").read_text())
        if digest(ARCHIVE.read_bytes()) != manifest[ARCHIVE.name]["sha256"]:
            raise ValueError("Unexpected UCI archive. Check the original source digest.")
        with zipfile.ZipFile(ARCHIVE) as archive:
            original = archive.read(ORIGINAL.name)
        blob = project(original)
        metadata = validate(blob)
        if digest(original) != metadata["original_csv_sha256"]:
            raise ValueError("The UCI CSV has changed.")
        if ORIGINAL.exists() and digest(ORIGINAL.read_bytes()) != metadata["original_csv_sha256"]:
            raise ValueError("The local CSV differs from the original UCI archive.")
        if not PUBLIC.exists() or PUBLIC.read_bytes() != blob:
            PUBLIC.write_bytes(blob)
        print("Verified the numeric source against the original UCI download.")
    else:
        validate(PUBLIC.read_bytes())
        print("Using the verified, numeric-only PhiUSIIL source offline.")
    return PUBLIC


if __name__ == "__main__":
    prepare()
