"""Audit browser/JavaScript/R/Python output, input hashes and remaining deliverables."""
from pathlib import Path
import csv
import hashlib
import json
import math
import re
import statistics
import phiusiil_source as uci
from collections import Counter
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
VERIFY = ROOT / "verification"


def read_values(name):
    with (VERIFY / name).open(newline="") as handle:
        return {row["key"]: float(row["value"]) for row in csv.DictReader(handle)}


def compare(a, b):
    keys = a.keys() | b.keys()
    bad = [k for k in sorted(keys) if k not in a or k not in b or
           not math.isfinite(a[k]) or not math.isfinite(b[k]) or
           (a[k] != b[k] and format(a[k], ".3g") != format(b[k], ".3g"))]
    differences = [abs(a[k] - b[k]) for k in a.keys() & b.keys()]
    return {"pass": not bad, "count": len(keys), "maximum_absolute_difference": max(differences), "failures": bad}


def verify_distributions(outputs, embedded):
    """Audit exact counts in all four exports and write two human-readable tables."""
    required = {}
    frequencies = []
    bins = []
    for task, rows in embedded.items():
        names = ("team_name", "compound") if task == "f1" else ("phishing",)
        for field in names:
            for level, count in sorted(Counter(row[field] for row in rows).items()):
                stem = f"{task}.frequency.{field}.{str(level).replace(' ', '_')}"
                share = count / len(rows)
                required[stem + ".count"] = count
                required[stem + ".share"] = share
                label = ("legitimate" if level == 0 else "phishing") if field == "phishing" else level
                frequencies.append([task, field, level, label, count, share])
        columns = (("lap_number", "tyre_age", "lap_duration") if task == "f1" else
                   ("host_length", "subdomains", "host_digit_count", "host_hyphen_count"))
        for field in columns:
            values = [r[field] for r in rows]
            low, high = min(values), max(values)
            n = min(14, max(3, len(set(values))))
            edges = [low + i * ((high - low) / n) for i in range(n)] + [high]
            total = 0
            for i, (a, b) in enumerate(zip(edges, edges[1:])):
                last = i == n - 1
                subset = [row for row in rows if a <= row[field] and (row[field] < b or last)]
                total += len(subset)
                key = f"{task}.histogram.{field}.{i}."
                required.update({key+"lower": a, key+"upper": b, key+"count": len(subset)})
                counts = ["", ""]
                if task == "cyber":
                    counts = [sum(row["phishing"] == k for row in subset) for k in (0, 1)]
                    required[key+"legitimate"], required[key+"phishing"] = counts
                bins.append([task, field, i, a, b, int(last), len(subset), *counts])
            assert total == len(rows)
    for source, data in outputs.items():
        fields = {k for k in data if k.split(".")[1] in ("frequency", "histogram")}
        if fields != required.keys():
            raise ValueError(f"{source} has an incomplete distribution report")
        for key, expected in required.items():
            same = (data[key] == expected if isinstance(expected, int)
                    else math.isclose(data[key], expected, rel_tol=1e-12, abs_tol=1e-12))
            if not same:
                raise ValueError(f"{source} differs for {key}: {data[key]} versus {expected}")
    for name, headers, rows in [
        ("category-frequencies.csv", ["task","variable","value","label","count","share"], frequencies),
        ("histogram-counts.csv", ["task","variable","bin","lower","upper","include_upper","count","legitimate","phishing"], bins),
    ]:
        with (VERIFY / name).open("w", newline="") as file:
            writer = csv.writer(file, lineterminator="\n")
            writer.writerow(headers)
            writer.writerows(rows)
    return {"category_levels":len(frequencies), "pooled_bins":len(bins),
            "class_specific_counts":2*sum(row[0]=="cyber" for row in bins),
            "values_checked_per_export":len(required), "exact_count_agreement":True}


def main():
    outputs = {label: read_values(name) for label, name in
               [("JavaScript", "page-values.csv"), ("browser", "browser-values.csv"),
                ("R", "r-values.csv"), ("Python", "python-values.csv")]}
    comparisons = {a + " versus " + b: compare(outputs[a], outputs[b]) for a, b in
                   [("browser", "JavaScript"), ("browser", "R"), ("browser", "Python"), ("R", "Python")]}
    zeros = {}
    for label, values in outputs.items():
        differences = []
        for key, value in values.items():
            pieces = key.split(".")
            if len(pieces) == 7 and pieces[1] == "tuning" and pieces[3] in ("ridge", "lasso") and pieces[4] == "0" and pieces[5] == "beta":
                base = ".".join([pieces[0], "benchmark", pieces[2], "beta", pieces[6]])
                differences.append(value - values[base])
        zeros[label] = {"pass": len(differences) == 84 and all(d == 0 for d in differences), "coefficients_checked": len(differences)}
    # Every rebuild verifies the same full numeric projection. When an original
    # is present locally, check its digest as well. No network access is needed.
    projection = uci.validate(uci.PUBLIC.read_bytes())
    hashes = {uci.PUBLIC.name: True}
    for name, entry in json.loads((ROOT / "data/raw/download_manifest.json").read_text()).items():
        if name == uci.ARCHIVE.name and not uci.ARCHIVE.exists():
            continue
        digest = hashlib.sha256((ROOT / "data/raw" / name).read_bytes()).hexdigest()
        hashes[name] = digest == entry["sha256"]
    if uci.ORIGINAL.exists():
        hashes[uci.ORIGINAL.name] = uci.digest(uci.ORIGINAL.read_bytes()) == projection["original_csv_sha256"]
    browser = json.loads((VERIFY / "browser-checks.json").read_text())
    prose = json.loads((ROOT / "content/student-prose.json").read_text())
    remaining = [f"Part {i} explanation" for i in range(1, 9) if not prose.get("parts", {}).get(str(i), "").strip()]
    for key, label in (("f1", "F1 recommendation"), ("cyber", "phishing recommendation"), ("comparison", "comparison of the two tasks")):
        if not prose["closing"].get(key, "").strip():
            remaining.append(f"Part 9 {label}")
    prose_complete = not remaining
    # Count new flags in the score interval affected by the Part 9 threshold change.
    results = json.loads((VERIFY / "default-results.json").read_text())
    race = results["benchmarks"]["f1"]
    benchmark = results["benchmarks"]["cyber"]
    knn = next(result for result in benchmark["results"] if result["spec"]["id"] == "knn")
    embedded = json.loads((ROOT / "data/cleaned/embedded.json").read_text())
    distributions = verify_distributions(outputs, embedded)
    laps, urls = embedded["f1"], embedded["cyber"]
    if len(benchmark["part"]["test"]) != len(knn["testPred"]):
        raise ValueError("The KNN holdout scores must match the holdout rows.")
    new_flags = [urls[index]["phishing"] for index, score in zip(benchmark["part"]["test"], knn["testPred"])
                 if 0.4 <= score < 0.5]
    # Check the prose against the default report and holdout predictions.
    v = outputs["browser"]
    claims = {
        "F1 baseline CV RMSE 0.478165": round(v["f1.benchmark.linear.cv.rmse"], 6) == .478165,
        "F1 baseline holdout RMSE 0.498252": round(v["f1.benchmark.linear.test.rmse"], 6) == .498252,
        "Part 9 F1 holdout RMSE rounds to 0.4983 seconds": f'{v["f1.benchmark.linear.test.rmse"]:.4f} seconds' in prose["closing"]["f1"],
        "F1 lasso tuned lambda 0.001": v["f1.tuned.linear.lasso.value"] == .001,
        "F1 lasso CV RMSE 0.478153": round(v["f1.tuned.linear.lasso.cv.rmse"], 6) == .478153,
        "F1 lasso holdout RMSE 0.498941": round(v["f1.tuned.linear.lasso.test.rmse"], 6) == .498941,
        "Cyber baseline CV accuracy 77.50%": round(v["cyber.benchmark.knn.cv.accuracy"] * 100, 2) == 77.50,
        "Cyber baseline holdout accuracy 78.17%": round(v["cyber.benchmark.knn.test.accuracy"] * 100, 2) == 78.17,
        "Cyber baseline holdout AUC 0.7992": round(v["cyber.benchmark.knn.test.auc"], 4) == .7992,
        "Cyber tuned k 25": v["cyber.tuned.knn.complexity.value"] == 25,
        "KNN five fewer false positives": v["cyber.benchmark.knn.test.fp"] - v["cyber.tuned.knn.complexity.test.fp"] == 5,
        "KNN two more missed phishing URLs": v["cyber.tuned.knn.complexity.test.fn"] - v["cyber.benchmark.knn.test.fn"] == 2,
        "Part 9 KNN at 40% catches 34 more phishing URLs": knn["spec"]["k"] == 15 and new_flags.count(1) == 34 and "34 additional phishing URLs" in prose["closing"]["cyber"],
        "Part 9 KNN at 40% flags 70 more legitimate URLs": new_flags.count(0) == 70 and "70 more false positives" in prose["closing"]["cyber"],
        "Cyber tuned CV accuracy 78.07%": round(v["cyber.tuned.knn.complexity.cv.accuracy"] * 100, 2) == 78.07,
        "Cyber tuned holdout accuracy 78.67%": round(v["cyber.tuned.knn.complexity.test.accuracy"] * 100, 2) == 78.67,
        "Cyber tuned holdout AUC 0.793896": round(v["cyber.tuned.knn.complexity.test.auc"], 6) == .793896,
        "Cyber tuned sensitivity 54.13%": round(v["cyber.tuned.knn.complexity.test.sensitivity"] * 100, 2) == 54.13,
    }
    # Recompute the figures quoted in the eight explanations and the closing.
    audit = json.loads((ROOT / "data/cleaned/cleaning-audit.json").read_text())
    sample_ids = json.loads((ROOT / "proposal/eligibility.json").read_text())["cybersecurity"]["sample_source_rows"]
    labels = [urls[i]["phishing"] for i in benchmark["part"]["test"]]
    phish = [r for r in urls if r["phishing"]]
    neither = sum(r["host_digit_count"] == r["host_hyphen_count"] == 0 for r in phish)
    def percent(x):
        return f"{x:.2%}"
    def diagnosis(cut):
        cells = {(a,b):0 for a in (0,1) for b in (0,1)}
        for truth, score in zip(labels, knn["testPred"]):
            cells[(truth,int(score >= cut))] += 1
        tn, fp, fn, tp = cells.values()
        return [tn,fp,fn,tp], [percent(tp/(tp+fn)), percent(tn/(tn+fp)),percent((tp+tn)/len(labels))]
    counts50, stats50 = diagnosis(.5)
    counts40, stats40 = diagnosis(.4)
    fpart = race["part"]
    med = lambda lap: statistics.median(r["lap_duration"] for r in laps if r["lap_number"] == lap)
    medians = {team:statistics.median(r["lap_duration"] for r in laps if r["team_name"] == team)
               for team in {r["team_name"] for r in laps}}
    ridge = results["tunings"]["f1"]["poly4"]["ridge"]["path"]
    def numbers(line):
        return re.findall(r"(?<![A-Za-z])\d+(?:[.,]\d+)*%?", line)
    parts, closing = prose["parts"], prose["closing"]
    orig, tuned = "cyber.benchmark.knn", "cyber.tuned.knn.complexity"
    old_cv, new_cv = [percent(v[key+".cv.accuracy"]) for key in (orig,tuned)]
    old_test, new_test = [percent(v[key+".test.accuracy"]) for key in (orig,tuned)]
    old_auc, new_auc = [f'{v[key+".test.auc"]:.4f}' for key in (orig,tuned)]
    claims.update({
        "Data cards and approved sample are consistent": (
            (len(laps),len(urls)) == (1006,2000) and len(laps[0]) == len(urls[0]) == 7 and
            audit["f1"]["original_rows"] == 1129 and audit["cyber"]["original_rows"] == 235795 and
            audit["cyber"]["sampling_seed"] == 381 and [r["source_row"] for r in urls] == sample_ids),
        "Default seeds, folds and split counts": (
            results["settings"] == dict(seed=10, share=.7, folds=5, knots=3, k=15) and
            [len(t["part"][k]) for t in (race,benchmark) for k in ("train","test")] == [704,302,1400,600] and
            numbers(parts["3"]) == ["70%","30%"] and numbers(prose["f1_fold_explanation"]) == [str(len(fpart["train"]))]),
        "Part 1 key input and Red Bull median": audit["f1"]["key_input"] == "lap_number" and
            min(medians,key=medians.get) == "Red Bull Racing",
        "Part 1 lap windows": numbers(prose["observations"]["1"]) == ["11","16","32","37"] and
            med(11)>med(16) and med(32)>med(37) and med(43)<med(57),
        "Part 2 spline parameters and KNN example": len(race["results"][4]["model"]["beta"]) == 5 and
            numbers(prose["knn_explanation"]) == ["5"] and
            any(r["value"] == 5 for r in results["tunings"]["f1"]["knn"]["complexity"]["path"]),
        "Part 3 F1 winner and rounded CV RMSE": len(race["results"]) == 7 and race["best"] == "linear" and
            race["bestPoly"] == "poly4" and numbers(prose["f1_benchmark_explanation"]) == [f'{v["f1.benchmark.linear.cv.rmse"]:.4f}'],
        "Part 4 degree 4 ridge endpoints": numbers(parts["4"]) ==
            ["4",str(ridge[0]["value"]),str(ridge[-1]["value"])] + [str(ridge[i]["value"]) for i in [0,-1]] +
            [f'{ridge[i]["cv"]["rmse"]:.4f}' for i in [0,-1]],
        "Part 4 lasso holdout quotes": numbers(prose["f1_tuning_explanation"]) ==
            [f'{v["f1.benchmark.linear.test.rmse"]:.6f}', f'{v["f1.tuned.linear.lasso.test.rmse"]:.6f}'],
        "Part 5 phishing count and feature overlap": len(phish)==775 and len(urls)-len(phish)==1225 and
            numbers(parts["5"]) == [str(neither),str(len(phish)),f'{neither/len(phish):.1%}'],
        "Part 6 class coding": numbers(parts["6"]) == ["0","1","0","1"] and {r["phishing"] for r in urls} == {0,1},
        "Part 7 benchmark and AUC winners": benchmark["best"] == "knn" and len(benchmark["results"]) == 4 and
            max(benchmark["results"],key=lambda r:r["cv"]["auc"])["spec"]["id"]=="knn" and
            numbers(parts["7"]) == [old_cv,f'{v[orig+".cv.auc"]:.4f}',"50%","50%","40%"],
        "Part 7 logit and probit tie in accuracy": v["cyber.benchmark.logit.cv.accuracy"]==v["cyber.benchmark.probit.cv.accuracy"] and
            numbers(prose["interpretation_notes"]["7"]) == [percent(v["cyber.benchmark.logit.cv.accuracy"])] +
            [f'{v["cyber.benchmark."+key+".cv.auc"]:.4f}' for key in ("logit","probit")],
        "Part 7 holdout counts and rates at both thresholds": counts50==[336,22,109,133] and counts40==[266,92,75,167] and
            numbers(prose["cyber_threshold_results"]) == [str(len(labels)),"50%","40%",stats50[0],stats40[0],stats50[1],stats40[1],
            str(new_flags.count(1)),str(new_flags.count(0)),stats50[2],stats40[2]],
        "Part 8 benchmark and tuned accuracy and AUC": numbers(parts["8"]) ==
            ["15","25","15","25",old_test,new_test,old_auc,new_auc,"50%","15"] and
            numbers(prose["interpretation_notes"]["8"])==["25",new_cv,old_cv,"15","15"],
        "Part 9 recommendation settings and costs": numbers(closing["cyber"])==
            ["15","40%","25","50%","15","25","15",str(new_flags.count(1)),"50%","40%",str(new_flags.count(0))] and
            numbers(closing["f1"])==[f'{v["f1.benchmark.linear.test.rmse"]:.4f}',"2024"] and "2024" in audit["f1"]["event"],
    })
    file_matches = browser.get("activitySha256") == hashlib.sha256((ROOT/"index.html").read_bytes()).hexdigest()
    exported_partition_matches = (VERIFY/"browser-partitions.csv").read_bytes() == (VERIFY/"partitions.csv").read_bytes()
    browser_ok = file_matches and exported_partition_matches and bool(browser["checks"]) and all(c["pass"] for c in browser["checks"])
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "Local activity at defaults. Publication and instructor approval are separate checks.",
        "activity_sha256": browser.get("activitySha256"), "tested_file_matches": file_matches,
        "browser_partition_matches_replication_input": exported_partition_matches,
        "comparisons": comparisons, "lambda_zero_identity": zeros,
        "raw_source_hashes_unchanged": hashes, "browser_checks_pass": browser_ok,
        "phiusiil_source_check": {"numeric_rows":projection["rows"], "numeric_sha256":projection["sha256"],
                                  "original_archive_available_at_verification":uci.ARCHIVE.exists(),
                                  "original_csv_available_at_verification":uci.ORIGINAL.exists()},
        "checked_default_numeric_claims": claims,
        "distribution_checks": distributions,
        "threshold_counts_TN_FP_FN_TP": {"50%":counts50,"40%":counts40},
        "acceptance_tests": [],
    }
    tests = [
        ("Offline file with no console errors", file_matches and browser["offline"] and not browser["browserErrors"] and not browser["networkRequests"]),
        ("Same seed and reload reproduce partition and benchmark", browser_ok),
        ("Browser coefficients and errors match both scripts", exported_partition_matches and
            all(c["pass"] and c["count"]==2365+distributions["values_checked_per_export"] for c in comparisons.values())),
        ("Lambda zero reproduces unregularized coefficients", all(c["pass"] for c in zeros.values())),
        ("Independent R and Python agree", comparisons["R versus Python"]["pass"]),
        ("Quoted numerical claims match the activity", prose_complete and all(claims.values()) and file_matches)
    ]
    report["acceptance_tests"]=[{"test":i,"name":name,"status":"PASS" if ok else "FAIL"}
        for i,(name,ok) in enumerate(tests,1)]
    report["local_checks_pass"]=all(ok for _,ok in tests) and all(hashes.values())
    (VERIFY / "acceptance-report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"tests":report["acceptance_tests"],"comparisons":comparisons,
        "browser_checks":len(browser["checks"]),"verified_claims":sum(claims.values()),"source_hashes_ok":all(hashes.values()),
        "failed_claims":[name for name,ok in claims.items() if not ok],"missing_prose":remaining},indent=2))
    if not report["local_checks_pass"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
