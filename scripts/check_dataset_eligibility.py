"""Reproduce the approved screening and sample from the two source snapshots.

The OpenF1 feeds and numeric PhiUSIIL file support an offline rebuild.
When the original UCI archive is present its conversion is checked as well.
"""
import json
from pathlib import Path
import phiusiil_source

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "proposal"
SEED = 381
N_CYBER = 2000


def load_f1(name):
    return pd.DataFrame(json.loads((RAW / f"openf1_2024_bahrain_{name}.json").read_text()))


def screen_f1():
    laps, stints, pits, drivers, race_control, weather = [
        load_f1(x) for x in ("laps", "stints", "pit", "drivers", "race_control", "weather")
    ]
    assert not laps.duplicated(["driver_number", "lap_number"]).any()
    assert not drivers.duplicated("driver_number").any()
    audit = [{"rule": "Original lap records", "remaining": int(len(laps)), "removed": 0}]
    data = laps.copy()
    data["date_start"] = pd.to_datetime(data["date_start"], utc=True, format="ISO8601")
    data["date_end"] = data["date_start"] + pd.to_timedelta(data["lap_duration"], unit="s")

    def retain(mask, rule):
        nonlocal data
        previous = len(data)
        data = data.loc[mask].copy()
        audit.append({"rule": rule, "removed": int(previous-len(data)), "remaining": int(len(data))})

    retain(data["lap_duration"].notna() & data["lap_duration"].gt(0) & data["date_start"].notna(),
           "Require complete positive lap duration and start timestamp")
    retain(data["lap_number"].gt(1), "Exclude standing-start lap 1")
    pit_keys = set(zip(pits["driver_number"], pits["lap_number"]))
    is_pit_in = pd.Series([(d, n) in pit_keys for d, n in zip(data["driver_number"], data["lap_number"])], index=data.index)
    retain(~data["is_pit_out_lap"].fillna(False).astype(bool) & ~is_pit_in,
           "Exclude documented pit-entry and pit-exit laps")

    # Sector flags are interval records; remove any lap overlapping a yellow
    # interval, conservatively even if its driver had already passed that sector.
    rc = race_control.copy()
    rc["date"] = pd.to_datetime(rc["date"], utc=True, format="ISO8601")
    rc = rc.sort_values("date")
    assert not rc["message"].str.contains("SAFETY CAR|VIRTUAL SAFETY", case=False, na=False).any()
    active = {}
    intervals = []
    for r in rc.to_dict("records"):
        scope = (r["scope"], None if pd.isna(r["sector"]) else int(r["sector"]))
        if r["flag"] in ("YELLOW", "DOUBLE YELLOW", "RED"):
            active.setdefault(scope, r["date"])
        elif r["flag"] in ("CLEAR", "GREEN") and scope in active:
            intervals.append((active.pop(scope), r["date"]))
    assert not active, "Unclosed flag interval needs review"
    affected = pd.Series(False, index=data.index)
    for start, end in intervals:
        affected |= data["date_start"].lt(end) & data["date_end"].gt(start)
    retain(~affected, "Exclude laps overlapping any yellow-flag interval")
    assert weather["rainfall"].eq(0).all(), "Dry-race scope needs review"

    # Select the most recent stint start. No future stint-end feature is used.
    data["tyre_age"] = np.nan
    data["compound"] = None
    for r in data.itertuples():
        eligible = stints.loc[(stints["driver_number"] == r.driver_number) & (stints["lap_start"] <= r.lap_number)]
        if len(eligible):
            stint = eligible.sort_values(["lap_start", "stint_number"]).iloc[-1]
            data.loc[r.Index, "tyre_age"] = stint["tyre_age_at_start"] + r.lap_number - stint["lap_start"]
            data.loc[r.Index, "compound"] = stint["compound"]
    data = data.merge(drivers[["driver_number", "team_name"]], on="driver_number", how="left", validate="many_to_one")
    retain(data[["tyre_age", "compound", "team_name"]].notna().all(axis=1) & data["tyre_age"].ge(0),
           "Require known tyre age, compound and team")
    correlations = {x: float(data[x].corr(data["lap_duration"])) for x in ("lap_number", "tyre_age")}
    assert len(data) >= 300
    assert all(data[x].nunique() >= 6 for x in correlations)
    key = max(correlations, key=lambda x: abs(correlations[x]))
    return data, {
        "session_key": 9472,
        "event": "2024 Bahrain Grand Prix race, 2 March 2024",
        "original_rows": len(laps), "usable_rows": len(data), "audit": audit,
        "output": "lap_duration", "numeric_inputs": ["lap_number", "tyre_age"],
        "categorical_inputs": ["compound", "team_name"],
        "candidate_input_correlations": correlations, "key_input": key,
        "unique_numeric_values": {x:int(data[x].nunique()) for x in correlations},
        "compound_counts": data["compound"].value_counts().to_dict(),
        "drivers": int(data["driver_number"].nunique()),
        "teams": int(data["team_name"].nunique()),
        "flag_intervals": [[str(a), str(b)] for a,b in intervals],
        "rainfall_detected": False,
        "target_min_seconds": float(data["lap_duration"].min()),
        "target_max_seconds": float(data["lap_duration"].max()),
        "scope_limit": "Random row splits assess interpolation among this race's eligible laps. Repeated drivers/laps are dependent; this is not validation for future races or a causal tyre-effect estimate.",
    }


def screen_cyber():
    # In both packages the same numeric source enters the original cleaning rules.
    data = pd.read_csv(phiusiil_source.prepare())
    original_rows = len(data)
    original_counts = data["label"].value_counts().to_dict()
    data["source_row"] = np.arange(len(data)) + 1
    # Duplicate URLs and domains must not appear on both sides of a random split.
    conflicts = data.groupby("url_group")["label"].nunique()
    ambiguous = set(conflicts[conflicts > 1].index)
    audit = [{"rule":"Original observations", "removed":0, "remaining":len(data)}]

    def retain(mask, rule):
        nonlocal data
        previous = len(data)
        data = data.loc[mask].copy()
        audit.append({"rule":rule, "removed":int(previous-len(data)), "remaining":len(data)})

    retain(~data["url_group"].isin(ambiguous), "Exclude URLs with conflicting labels")
    retain(~data.duplicated("url_group", keep="first"), "Retain first record per exact URL")
    retain(data["has_domain"].eq(1), "Require recorded domain")
    retain(~data.duplicated("domain_group", keep="first"), "Retain first record per normalized recorded domain")
    # Restrict predictors to hostname structure. URL path length and HTTPS have
    # strong collection artifacts here (all legitimate sample URLs use HTTPS).
    cols = ["host_length", "NoOfSubDomain", "host_digit_count", "host_hyphen_count"]
    retain(data[cols + ["label"]].notna().all(axis=1) & data["label"].isin([0,1]) & data[cols].ge(0).all(axis=1),
           "Require valid labels and four complete predictors")
    data["phishing"] = 1-data["label"]
    counts = data["phishing"].value_counts().sort_index()
    n_phish = round(N_CYBER * counts[1] / counts.sum())
    rng = np.random.default_rng(SEED)
    selected = []
    for label, n in ((0,N_CYBER-n_phish),(1,n_phish)):
        indexes = data.index[data["phishing"].eq(label)].to_numpy()
        selected.extend(rng.choice(indexes, size=n, replace=False).tolist())
    sample = data.loc[sorted(selected)].copy()
    sample_counts = sample["phishing"].value_counts().sort_index().to_dict()
    assert len(sample) == N_CYBER and min(sample_counts.values())/len(sample) >= .2
    assert not sample.duplicated("domain_group").any()
    return sample, {
        "original_rows": original_rows, "original_label_counts": original_counts,
        "eligible_domain_rows": len(data), "audit":audit,
        "source_label_definition": "Original label=1 legitimate, label=0 phishing",
        "project_label_definition": "phishing=1-original label, so phishing=1 and legitimate=0",
        "numeric_inputs":cols, "categorical_inputs":[],
        "sampling_seed":SEED, "sample_rows":len(sample),
        "sample_class_counts":sample_counts,
        "minority_share":min(sample_counts.values())/len(sample),
        "feature_screening": {
            "unique_values":{x:int(sample[x].nunique()) for x in cols},
            "positive_digit_count_by_class":pd.crosstab(sample["phishing"],sample["host_digit_count"].gt(0)).to_dict(),
            "positive_hyphen_count_by_class":pd.crosstab(sample["phishing"],sample["host_hyphen_count"].gt(0)).to_dict(),
            "excluded_inputs":"HTTPS, URL path/length and derived reputation or similarity scores are excluded because of collection artifacts or unclear leakage provenance. No live URL is fetched.",
        },
        "sample_source_rows": sample["source_row"].astype(int).tolist(),
        "scope_limit":"One row per recorded domain reduces repeated-host leakage; related subdomains can still share a parent domain. Results describe this curated historical dataset, not current live-web prevalence.",
    }


def draw_signal(data, summary):
    from reportlab.graphics.shapes import Drawing, String, Circle, Line
    from reportlab.graphics import renderPDF
    from reportlab.lib import colors
    drawing = Drawing(600, 380)
    xname = summary["key_input"]
    x = data[xname].to_numpy()
    y = data["lap_duration"].to_numpy()
    xmin,xmax = float(x.min()),float(x.max())
    ymin,ymax = float(np.floor(y.min())),float(np.ceil(y.max()))
    left,bottom,width,height = 65,55,510,255
    drawing.add(String(30,350,"Step 1 eligibility check: F1 regression signal",fontName="Helvetica-Bold",fontSize=15))
    drawing.add(String(30,328,f"{len(data):,} eligible laps | Pearson r = {summary['candidate_input_correlations'][xname]:.3f}",fontSize=11))
    for value in np.linspace(ymin,ymax,6):
        yy=bottom+height*(value-ymin)/(ymax-ymin)
        drawing.add(Line(left,yy,left+width,yy,strokeColor=colors.HexColor('#e2e8f0')))
        drawing.add(String(left-7,yy-3,f"{value:.1f}",fontSize=9,textAnchor='end'))
    for xx,yy in zip(x,y):
        drawing.add(Circle(left+width*(xx-xmin)/(xmax-xmin),bottom+height*(yy-ymin)/(ymax-ymin),1.4,strokeColor=None,fillColor=colors.HexColor('#3b82a0')))
    for value in np.linspace(xmin,xmax,6):
        xx=left+width*(value-xmin)/(xmax-xmin)
        drawing.add(String(xx,bottom-15,f"{value:.0f}",fontSize=9,textAnchor='middle'))
    drawing.add(String(left+width/2,15,xname,fontSize=11,textAnchor='middle'))
    drawing.add(String(left,313,'Lap duration (seconds)',fontSize=10))
    renderPDF.drawToFile(drawing,str(OUT/'f1-signal-check.pdf'))


def main():
    OUT.mkdir(exist_ok=True)
    f1_data, f1 = screen_f1()
    _, cyber = screen_cyber()
    result = {"status":"Pre-approval dataset eligibility screening only", "f1":f1, "cybersecurity":cyber}
    (OUT/'eligibility.json').write_text(json.dumps(result,indent=2)+"\n")
    draw_signal(f1_data,f1)
    compact = {**result, "cybersecurity":{k:v for k,v in cyber.items() if k!='sample_source_rows'}}
    print(json.dumps(compact,indent=2))


if __name__ == '__main__':
    main()
