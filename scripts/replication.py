#!/usr/bin/env python3
"""Independent NumPy replication of the dashboard's numerical protocol.

Run with Python 3 and NumPy from any directory.  This script reads only
the cleaned CSVs, the shared split/fold manifest, and the page's exported scalar
results.  It never imports or executes the JavaScript numerical engine.

The fitting methods are NumPy SVD least squares, direct ridge linear algebra,
coordinate proximal minimization for squared-loss LASSO, and Newton/proximal
Newton minimization of binary log likelihood.  Probit uses math.erfc and the
observed likelihood Hessian, independently of the page's Fisher-scoring code.

Penalty convention: mean squared error or mean negative log likelihood plus
lambda * sum(abs(beta)) for LASSO or lambda * sum(beta**2) for ridge.  The
intercept is unpenalized.  Lambda zero always invokes the unpenalized estimator.
All transformations are learned from each fitting subset, and tuning uses only
the arithmetic mean of the training-fold validation metrics.
"""

from __future__ import annotations

import argparse
import csv
import math
import os
from dataclasses import dataclass
from pathlib import Path
import sys
import time

# These systems have few columns; single-threaded BLAS avoids thread overhead.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")

import numpy as np


CONFIG = {
    "f1": {"target": "lap_duration", "numeric": ("lap_number", "tyre_age")},
    "cyber": {
        "target": "phishing",
        "numeric": ("host_length", "subdomains", "host_digit_count", "host_hyphen_count"),
    },
}
LAMBDA_GRID = (0.0, 0.0001, 0.001, 0.01, 0.1, 1.0, 10.0)
K_GRID = (3, 5, 9, 15, 25, 41)
KNOT_GRID = (1, 2, 3, 4, 5)
SQRT_TWO = math.sqrt(2.0)
LOG_TWO_PI = math.log(2.0 * math.pi)


@dataclass
class Data:
    task: str
    columns: dict[str, np.ndarray]
    ids: np.ndarray
    levels: tuple[str, ...]

    @property
    def target(self) -> np.ndarray:
        return self.columns[CONFIG[self.task]["target"]]


@dataclass
class Preparation:
    kind: str
    degree: int | None
    center: float
    scale: float
    knots: np.ndarray
    means: np.ndarray
    scales: np.ndarray


@dataclass
class Model:
    spec: dict
    prep: Preparation
    fit_indices: np.ndarray
    design: np.ndarray
    y: np.ndarray
    beta: np.ndarray | None


def read_data(path: Path, task: str) -> Data:
    with path.open(newline="") as handle:
        rows = sorted(csv.DictReader(handle), key=lambda row: int(row["row_id"]))
    numeric = (*CONFIG[task]["numeric"], CONFIG[task]["target"])
    columns = {name: np.array([float(row[name]) for row in rows]) for name in numeric}
    if task == "f1":
        for name in ("compound", "team_name"):
            columns[name] = np.array([row[name] for row in rows])
        levels = tuple(sorted(set(columns["team_name"])))
    else:
        levels = ()
    return Data(task, columns, np.array([int(row["row_id"]) for row in rows]), levels)


def load_partition(path: Path, data: Data) -> dict:
    with path.open(newline="") as handle:
        rows = [row for row in csv.DictReader(handle) if row["task"] == data.task]
    assignments = {int(row["row_id"]): row for row in rows}
    if len(assignments) != len(data.ids) or set(assignments) != set(data.ids):
        raise ValueError(f"{data.task}: partition manifest must contain every row exactly once")
    train = []
    test = []
    folds = np.full(len(data.ids), -1, dtype=int)
    for index, row_id in enumerate(data.ids):
        row = assignments[int(row_id)]
        if row["partition"] == "training":
            train.append(index)
            folds[index] = int(row["fold"])
        elif row["partition"] == "holdout":
            test.append(index)
            if int(row["fold"]) != -1:
                raise ValueError("Holdout rows must have fold -1")
        else:
            raise ValueError(f"Unknown partition {row['partition']!r}")
    observed_folds = sorted(set(folds[train]))
    if observed_folds != list(range(len(observed_folds))):
        raise ValueError("Training folds must be consecutive and zero-based")
    return {
        "train": np.array(train, dtype=int),
        "test": np.array(test, dtype=int),
        "fold": folds,
        "k": len(observed_folds),
    }


def features(data: Data, indices: np.ndarray, prep: Preparation) -> np.ndarray:
    if prep.degree is not None:
        lap = (data.columns["lap_number"][indices] - prep.center) / prep.scale
        return np.column_stack([lap ** power for power in range(1, prep.degree + 1)])
    if prep.kind == "spline":
        lap = (data.columns["lap_number"][indices] - prep.center) / prep.scale
        upper, reference = prep.knots[-1], prep.knots[-2]

        def truncated_difference(knot: float) -> np.ndarray:
            return (np.maximum(lap - knot, 0) ** 3 - np.maximum(lap - upper, 0) ** 3) / (upper - knot)

        reference_values = truncated_difference(reference)
        return np.column_stack(
            [lap] + [truncated_difference(knot) - reference_values for knot in prep.knots[:-2]]
        )
    columns = [data.columns[name][indices] for name in CONFIG[data.task]["numeric"]]
    if data.task == "f1":
        columns.append((data.columns["compound"][indices] == "SOFT").astype(float))
        columns.extend((data.columns["team_name"][indices] == level).astype(float) for level in data.levels[1:])
    return np.column_stack(columns)


def make_preparation(data: Data, indices: np.ndarray, spec: dict) -> Preparation:
    center, scale = 0.0, 1.0
    knots = np.array([], dtype=float)
    if "degree" in spec or spec["id"] == "spline":
        lap = data.columns["lap_number"][indices]
        center = float(np.mean(lap))
        scale = float(np.std(lap, ddof=0)) or 1.0
        if spec["id"] == "spline":
            z = (lap - center) / scale
            count = spec["knots"]
            probabilities = np.arange(count + 2, dtype=float) / (count + 1)
            knots = np.quantile(z, probabilities, method="linear")
    prep = Preparation(spec["id"], spec.get("degree"), center, scale, knots, np.array([]), np.array([]))
    raw = features(data, indices, prep)
    prep.means = np.mean(raw, axis=0)
    prep.scales = np.std(raw, axis=0, ddof=0)
    prep.scales[prep.scales == 0] = 1.0
    return prep


def design(data: Data, indices: np.ndarray, prep: Preparation) -> np.ndarray:
    raw = features(data, indices, prep)
    return np.column_stack((np.ones(len(indices)), (raw - prep.means) / prep.scales))


def soft_threshold(value: float, threshold: float) -> float:
    return math.copysign(max(abs(value) - threshold, 0.0), value)


def proximal_quadratic(hessian: np.ndarray, linear: np.ndarray, strength: float,
                       initial: np.ndarray | None = None) -> np.ndarray:
    """Minimize .5*b'Hb - linear'b + strength*||b[1:]||_1.

    Maintain the gradient incrementally after each coordinate's proximal update.
    This routine is independent of the page's scalar normal-equation solver.
    """
    beta = np.zeros(len(linear)) if initial is None else initial.copy()
    gradient = hessian @ beta - linear
    diagonal = np.diag(hessian)
    for _ in range(100000):
        largest = 0.0
        for column in range(len(beta)):
            unpenalized = beta[column] - gradient[column] / diagonal[column]
            updated = unpenalized if column == 0 else soft_threshold(unpenalized, strength / diagonal[column])
            change = updated - beta[column]
            if change:
                gradient += change * hessian[:, column]
                beta[column] = updated
                largest = max(largest, abs(change))
        if largest < 2e-12:
            # Verify the subgradient optimality conditions as a separate check.
            exact_gradient = hessian @ beta - linear
            violations = [abs(exact_gradient[0])]
            for column in range(1, len(beta)):
                if beta[column] == 0:
                    violations.append(max(abs(exact_gradient[column]) - strength, 0.0))
                else:
                    violations.append(abs(exact_gradient[column] + math.copysign(strength, beta[column])))
            if max(violations) < 1e-9:
                return beta
            gradient = exact_gradient
    raise RuntimeError("Proximal coordinate minimization failed its convergence check")


def normal_cdf(values: np.ndarray) -> np.ndarray:
    return np.fromiter((0.5 * math.erfc(-float(value) / SQRT_TWO) for value in values), dtype=float, count=len(values))


def normal_logcdf(values: np.ndarray) -> np.ndarray:
    probabilities = normal_cdf(values)
    answer = np.log(np.maximum(probabilities, np.finfo(float).tiny))
    # The asymptotic expression prevents underflow for extremely negative eta.
    extreme = values < -35
    if np.any(extreme):
        magnitude = -values[extreme]
        term = np.ones(len(magnitude))
        series = term.copy()
        for order in range(1, 9):
            term *= -(2 * order - 1) / magnitude**2
            series += term
        answer[extreme] = -0.5 * magnitude**2 - np.log(magnitude) - 0.5 * LOG_TWO_PI + np.log(series)
    return answer


def sigmoid(values: np.ndarray) -> np.ndarray:
    return np.exp(-np.logaddexp(0.0, -values))


def fit_binary(matrix: np.ndarray, target: np.ndarray, family: str, penalty: str, strength: float) -> np.ndarray:
    """Minimize exact log likelihood using observed-Hessian Newton steps."""
    n, columns = matrix.shape
    beta = np.zeros(columns)
    if family == "logit":
        prevalence = float(np.mean(target))
        beta[0] = math.log(prevalence / (1.0 - prevalence))
    signs = 2 * target - 1

    def objective(coefficients: np.ndarray) -> float:
        eta = matrix @ coefficients
        if family == "logit":
            loss = float(np.mean(np.logaddexp(0.0, eta) - target * eta))
        else:
            loss = float(-np.mean(normal_logcdf(signs * eta)))
        if penalty == "lasso":
            return loss + strength * float(np.sum(np.abs(coefficients[1:])))
        return loss + strength * float(coefficients[1:] @ coefficients[1:])

    cost = objective(beta)
    for _ in range(200):
        eta = matrix @ beta
        if family == "logit":
            probability = sigmoid(eta)
            first = probability - target
            second = probability * (1.0 - probability)
        else:
            signed_eta = signs * eta
            ratio = np.exp(-0.5 * signed_eta**2 - 0.5 * LOG_TWO_PI - normal_logcdf(signed_eta))
            first = -signs * ratio
            second = ratio * (signed_eta + ratio)
        gradient = matrix.T @ first / n
        hessian = matrix.T @ (matrix * second[:, None]) / n
        if penalty == "lasso" and strength > 0:
            candidate = proximal_quadratic(hessian, hessian @ beta - gradient, strength, beta)
        else:
            if penalty == "ridge" and strength > 0:
                gradient[1:] += 2 * strength * beta[1:]
                hessian[np.arange(1, columns), np.arange(1, columns)] += 2 * strength
            candidate = beta - np.linalg.solve(hessian, gradient)
        direction = candidate - beta
        step = 1.0
        for _ in range(45):
            updated = beta + step * direction
            updated_cost = objective(updated)
            if updated_cost <= cost + 2e-14:
                break
            step *= 0.5
        delta = float(np.max(np.abs(updated - beta)))
        beta, cost = updated, updated_cost
        if delta < 2e-10:
            return beta
    raise RuntimeError(f"Independent {family}/{penalty}/{strength} fit did not converge")


class Replication:
    def __init__(self, data: Data, partition: dict):
        self.data = data
        self.partition = partition
        self.design_cache: dict = {}
        self.model_cache: dict = {}
        self.neighbor_cache: dict = {}

    def fit(self, indices: np.ndarray, spec: dict) -> Model:
        # Row IDs are sorted in the reader and retained in every fitting subset.
        assert np.all(np.diff(self.data.ids[indices]) > 0)
        identity = tuple(int(index) for index in indices)
        basis = (spec["id"], spec.get("degree"), spec.get("knots"))
        design_key = (basis, identity)
        if design_key not in self.design_cache:
            prep = make_preparation(self.data, indices, spec)
            self.design_cache[design_key] = (prep, design(self.data, indices, prep))
        prep, matrix = self.design_cache[design_key]
        target = self.data.target[indices]
        strength = float(spec.get("lambda", 0))
        penalty = spec.get("penalty", "none") if strength else "none"
        cache_key = (design_key, penalty, strength)
        if cache_key in self.model_cache:
            cached = self.model_cache[cache_key]
            return Model(spec, prep, indices, matrix, target, cached.beta)
        if spec["id"] == "knn":
            beta = None
        elif spec["id"] in ("logit", "probit"):
            beta = fit_binary(matrix, target, spec["id"], penalty, strength)
        elif penalty == "none":
            beta = np.linalg.lstsq(matrix, target, rcond=None)[0]
        elif penalty == "ridge":
            gram = matrix.T @ matrix / len(target)
            gram[np.arange(1, matrix.shape[1]), np.arange(1, matrix.shape[1])] += strength
            beta = np.linalg.solve(gram, matrix.T @ target / len(target))
        else:
            hessian = 2.0 * (matrix.T @ matrix) / len(target)
            linear = 2.0 * (matrix.T @ target) / len(target)
            beta = proximal_quadratic(hessian, linear, strength)
        model = Model(spec, prep, indices, matrix, target, beta)
        self.model_cache[cache_key] = model
        return model

    def predict(self, model: Model, indices: np.ndarray) -> np.ndarray:
        if model.spec["id"] == "knn":
            cache_key = (tuple(model.fit_indices), tuple(indices))
            if cache_key not in self.neighbor_cache:
                query = design(self.data, indices, model.prep)
                distances = np.zeros((len(indices), len(model.fit_indices)))
                # Sum squared differences directly, avoiding cancellation in a
                # dot-product distance formula. Include self for in-sample kNN.
                for column in range(1, query.shape[1]):
                    distances += (query[:, column, None] - model.design[None, :, column]) ** 2
                # Protocol tie rule: 1e-10 buckets, then ascending numeric row_id.
                # floor(x+.5) is intentional: NumPy round uses different ties.
                buckets = np.floor(distances * 1e10 + 0.5).astype(np.int64)
                neighbors = np.argsort(buckets, axis=1, kind="stable")[:, :max(K_GRID)]
                self.neighbor_cache[cache_key] = model.y[neighbors]
            return np.mean(self.neighbor_cache[cache_key][:, :model.spec["k"]], axis=1)
        linear_predictor = design(self.data, indices, model.prep) @ model.beta
        if model.spec["id"] == "logit":
            return sigmoid(linear_predictor)
        if model.spec["id"] == "probit":
            return normal_cdf(linear_predictor)
        return linear_predictor

    def evaluate(self, spec: dict) -> dict:
        train, test = self.partition["train"], self.partition["test"]
        model = self.fit(train, spec)
        result = {"spec": spec, "model": model}
        for split, indices in (("train", train), ("test", test)):
            result[split] = metrics(self.data, indices, self.predict(model, indices))
        fold_metrics = []
        for fold in range(self.partition["k"]):
            validation = train[self.partition["fold"][train] == fold]
            fitting = train[self.partition["fold"][train] != fold]
            fold_model = self.fit(fitting, spec)
            fold_metrics.append(metrics(self.data, validation, self.predict(fold_model, validation)))
        metric_names = ("rmse",) if self.data.task == "f1" else ("accuracy", "auc")
        result["cv"] = {name: float(np.mean([fold[name] for fold in fold_metrics])) for name in metric_names}
        return result


def auc(target: np.ndarray, scores: np.ndarray) -> float:
    """Mann-Whitney AUC with average ranks for exactly tied scores."""
    order = np.argsort(scores, kind="stable")
    sorted_scores, sorted_targets = scores[order], target[order]
    group_starts = np.r_[0, np.flatnonzero(np.diff(sorted_scores) != 0) + 1]
    group_ends = np.r_[group_starts[1:], len(scores)]
    rank_total = 0.0
    for start, end in zip(group_starts, group_ends):
        rank_total += float(np.sum(sorted_targets[start:end])) * (start + 1 + end) / 2.0
    positive = float(np.sum(target))
    negative = len(target) - positive
    return (rank_total - positive * (positive + 1) / 2) / (positive * negative) if positive and negative else math.nan


def metrics(data: Data, indices: np.ndarray, prediction: np.ndarray,
            threshold: float = 0.5) -> dict[str, float]:
    target = data.target[indices]
    if data.task == "f1":
        return {"rmse": float(np.sqrt(np.mean((target - prediction) ** 2)))}
    positive = target == 1
    classified = prediction >= threshold
    true_positive = int(np.sum(positive & classified))
    true_negative = int(np.sum(~positive & ~classified))
    false_positive = int(np.sum(~positive & classified))
    false_negative = int(np.sum(positive & ~classified))
    return {
        "accuracy": (true_positive + true_negative) / len(target),
        "auc": auc(target, prediction),
        "tn": true_negative,
        "fp": false_positive,
        "fn": false_negative,
        "tp": true_positive,
        "sensitivity": true_positive / (true_positive + false_negative),
        "specificity": true_negative / (true_negative + false_positive),
        "outside": int(np.sum((prediction < 0) | (prediction > 1))),
    }


def benchmark_specs(task: str) -> list[dict]:
    if task == "f1":
        return [{"id": f"poly{degree}", "degree": degree} for degree in range(1, 5)] + [
            {"id": "spline", "knots": 3}, {"id": "linear"}, {"id": "knn", "k": 15},
        ]
    return [{"id": "lpm"}, {"id": "logit"}, {"id": "probit"}, {"id": "knn", "k": 15}]


def choose_best(path: list[dict], task: str) -> dict:
    best = path[0]
    for candidate in path[1:]:
        better = candidate["cv"]["rmse"] < best["cv"]["rmse"] - 1e-10 if task == "f1" else candidate["cv"]["accuracy"] > best["cv"]["accuracy"] + 1e-10
        if better:
            best = candidate
    return best


def add_result(report: dict[str, float], prefix: str, result: dict) -> None:
    for split in ("train", "cv", "test"):
        for metric, value in result[split].items():
            if np.isfinite(value):
                report[f"{prefix}.{split}.{metric}"] = float(value)
    model = result["model"]
    if model.beta is not None:
        for index, value in enumerate(model.beta):
            report[f"{prefix}.beta.{index}"] = float(value)
    for index, value in enumerate(model.prep.knots):
        report[f"{prefix}.knot.{index}"] = float(value * model.prep.scale + model.prep.center)


def distribution_tables(data: Data, report: dict[str, float]) -> None:
    """Recreate the Parts 1 and 5 displays from the full cleaned CSV."""
    task = data.task
    categories = ("compound", "team_name") if task == "f1" else ("phishing",)
    for name in categories:
        levels, counts = np.unique(data.columns[name], return_counts=True)
        print(f"\n{task} / {name}    category | count | share")
        for level, n in zip(levels, counts):
            label = str(int(level)) if name == "phishing" else str(level)
            share = int(n) / len(data.ids)
            key = f"{task}.frequency.{name}.{label.replace(' ', '_')}"
            report[key + ".count"] = int(n)
            report[key + ".share"] = share
            print(f"  {label:20} | {int(n):5d} | {share:8.2%}")

    numeric = CONFIG[task]["numeric"]
    if task == "f1":
        numeric = (*numeric, CONFIG[task]["target"])
    for name in numeric:
        x = data.columns[name]
        low, high = float(x.min()), float(x.max())
        n_bins = min(14, max(3, len(np.unique(x))))
        width = (high - low or 1.0) / n_bins
        # Intervals include their left endpoint. The last also includes the maximum.
        bins = np.minimum(np.floor((x - low) / width).astype(int), n_bins - 1)
        totals = np.bincount(bins, minlength=n_bins)
        by_class = {}
        if task == "cyber":
            # Both classes use the full sample's cut points, including empty bins.
            for code, label in enumerate(("legitimate", "phishing")):
                by_class[label] = np.bincount(bins[data.target == code], minlength=n_bins)
            assert np.array_equal(by_class["legitimate"] + by_class["phishing"], totals)
        assert totals.sum() == len(x)
        print(f"\n{task} / {name}    interval | count" + (" | legitimate | phishing" if by_class else ""))
        for i, n in enumerate(totals):
            lower = low + i * width
            upper = high if i == n_bins - 1 else low + (i + 1) * width
            key = f"{task}.histogram.{name}.{i}"
            report[key + ".lower"] = lower
            report[key + ".upper"] = upper
            report[key + ".count"] = int(n)
            end = "]" if i == n_bins - 1 else ")"
            line = f"  [{lower:.6f}, {upper:.6f}{end} | {int(n):5d}"
            for label, counts in by_class.items():
                report[key + "." + label] = int(counts[i])
                line += f" | {int(counts[i]):6d}"
            print(line)


def replicate_task(data: Data, partition: dict, report: dict[str, float]) -> None:
    task = data.task
    distribution_tables(data, report)
    if task == "cyber":
        # Part 5 uses the full phishing class before the training/holdout split.
        phish = data.target == 1
        neither = (data.columns["host_digit_count"] == 0) & (data.columns["host_hyphen_count"] == 0)
        count = np.count_nonzero(phish & neither)
        print(f"Phishing hostnames with neither digits nor hyphens: {count} of {phish.sum()} ({count / phish.sum():.1%})")
    numerical_columns = (*CONFIG[task]["numeric"], CONFIG[task]["target"])
    for name in numerical_columns:
        values = data.columns[name]
        description = {
            "mean": np.mean(values), "median": np.median(values),
            "sd": np.std(values, ddof=1), "min": np.min(values), "max": np.max(values),
        }
        for metric, value in description.items():
            report[f"{task}.describe.{name}.{metric}"] = float(value)
    correlations = np.corrcoef(np.vstack([data.columns[name] for name in numerical_columns]))
    for first_index, first in enumerate(numerical_columns):
        for second_index, second in enumerate(numerical_columns):
            report[f"{task}.correlation.{first}.{second}"] = float(correlations[first_index, second_index])
    report[f"{task}.rows.train"] = float(len(partition["train"]))
    report[f"{task}.rows.test"] = float(len(partition["test"]))
    replication = Replication(data, partition)
    benchmarks = []
    for spec in benchmark_specs(task):
        result = replication.evaluate(spec)
        benchmarks.append(result)
        add_result(report, f"{task}.benchmark.{spec['id']}", result)
        print(f"{task} benchmark {spec['id']}: CV {result['cv']}", flush=True)
    for baseline in benchmarks:
        spec = baseline["spec"]
        identity = spec["id"]
        if task == "cyber" and identity == "knn":
            # Part 7 changes the decision threshold on the same holdout scores.
            # Selection and all benchmark and tuning entries keep the 50% rule.
            holdout = partition["test"]
            scores = replication.predict(baseline["model"], holdout)
            for cutoff in (0.5, 0.4):
                m = metrics(data, holdout, scores, threshold=cutoff)
                print(f"KNN holdout at {cutoff:.0%}: TP {m['tp']}, FP {m['fp']}, "
                      f"FN {m['fn']}, TN {m['tn']}, sensitivity {m['sensitivity']:.2%}, "
                      f"specificity {m['specificity']:.2%}, accuracy {m['accuracy']:.2%}")
        if identity in ("knn", "spline"):
            setting = "k" if identity == "knn" else "knots"
            grid = K_GRID if identity == "knn" else KNOT_GRID
            groups = {"complexity": [(value, {**spec, setting: value}) for value in grid]}
        else:
            groups = {penalty: [(value, {**spec, "penalty": penalty, "lambda": value}) for value in LAMBDA_GRID] for penalty in ("ridge", "lasso")}
        for name, candidates in groups.items():
            path = []
            for index, (value, candidate) in enumerate(candidates):
                result = replication.evaluate(candidate)
                result["value"] = value
                path.append(result)
                add_result(report, f"{task}.tuning.{identity}.{name}.{index}", result)
            best = choose_best(path, task)
            report[f"{task}.tuned.{identity}.{name}.value"] = float(best["value"])
            add_result(report, f"{task}.tuned.{identity}.{name}", best)
            print(f"{task} tuning {identity}/{name}: selected {best['value']}; CV {best['cv']}", flush=True)


def write_values(path: Path, values: dict[str, float]) -> None:
    with path.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(("key", "value"))
        writer.writerows((key, format(value, ".17g")) for key, value in values.items())


def compare_values(reference_path: Path, values: dict[str, float], output_path: Path,
                   absolute_tolerance: float, relative_tolerance: float) -> int:
    with reference_path.open(newline="") as handle:
        reference = {row["key"]: float(row["value"]) for row in csv.DictReader(handle)}
    differences = []
    for key in sorted(reference.keys() | values.keys()):
        expected, actual = reference.get(key), values.get(key)
        if expected is None or actual is None:
            absolute = relative = math.inf
            status = "MISSING_PYTHON" if actual is None else "MISSING_PAGE"
        else:
            absolute = abs(actual - expected)
            relative = absolute / abs(expected) if expected else (0.0 if absolute == 0 else math.inf)
            same_three_digits = actual == expected or format(actual, ".3g") == format(expected, ".3g")
            status = "FAIL" if (absolute > absolute_tolerance and relative > relative_tolerance) or not same_three_digits else "PASS"
        differences.append({"key": key, "page_value": expected, "python_value": actual,
                            "absolute_difference": absolute, "relative_difference": relative,
                            "status": status})
    with output_path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(differences[0]))
        writer.writeheader()
        writer.writerows(differences)
    failed = [row for row in differences if row["status"] != "PASS"]
    print("\nDifference table (flagged rows, then largest remaining absolute differences):")
    print(f"{'status':<15} {'key':<54} {'page':>16} {'python':>16} {'abs diff':>12} {'rel diff':>12}")
    largest = sorted((row for row in differences if row["status"] == "PASS"), key=lambda row: row["absolute_difference"], reverse=True)[:10]
    for row in failed + largest:
        expected = "missing" if row["page_value"] is None else f"{row['page_value']:.10g}"
        actual = "missing" if row["python_value"] is None else f"{row['python_value']:.10g}"
        print(f"{row['status']:<15} {row['key']:<54} {expected:>16} {actual:>16} {row['absolute_difference']:>12.4g} {row['relative_difference']:>12.4g}")
    print(f"\nCompared {len(differences):,} keys: {len(differences) - len(failed):,} pass; {len(failed):,} fail.")
    print(f"Tolerance: absolute <= {absolute_tolerance:g} OR relative <= {relative_tolerance:g}.")
    print(f"Full comparison: {output_path}")
    return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--absolute-tolerance", type=float, default=1e-6)
    parser.add_argument("--relative-tolerance", type=float, default=0.0005)
    args = parser.parse_args()
    started = time.perf_counter()
    verification = args.root / "verification"
    partition_path = verification / "partitions.csv"
    reference_path = verification / "page-values.csv"
    for required in (partition_path, reference_path):
        if not required.exists():
            parser.error(f"Required shared artifact does not exist: {required}")
    report: dict[str, float] = {}
    for task in ("f1", "cyber"):
        data = read_data(args.root / "data" / "cleaned" / f"{task}.csv", task)
        replicate_task(data, load_partition(partition_path, data), report)
    result_path = verification / "python-values.csv"
    write_values(result_path, report)
    status = compare_values(reference_path, report, verification / "python-comparison.csv", args.absolute_tolerance, args.relative_tolerance)
    print(f"Independent replication completed in {time.perf_counter() - started:.2f}s.")
    return status


if __name__ == "__main__":
    sys.exit(main())
