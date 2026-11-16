"""Bounded, chronological comparison and probability calibration on local data.

2025 KR and 2023 US were examined previously and are NOT pristine final holdouts.
The latest historical forecast leads are proxies with unverified publication times.
This script never downloads data or falls back to a different model.
"""

from __future__ import annotations

import importlib
import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from lecture_helper.flight_training import FlightExample, _logistic_features
from lecture_helper.weather_experiment import examples


def evaluate(y: Any, p: Any, threshold: float = 0.5) -> dict[str, Any]:
    metrics = importlib.import_module("sklearn.metrics")
    probabilities = np.clip(np.asarray(p, dtype=float), 1e-7, 1 - 1e-7)
    predicted = probabilities >= threshold
    tn, fp, fn, tp = metrics.confusion_matrix(y, predicted, labels=[0, 1]).ravel()
    bins = []
    for index in range(10):
        mask = (probabilities >= index / 10) & (
            probabilities < (index + 1) / 10 if index < 9 else probabilities <= 1
        )
        if np.any(mask):
            bins.append(
                {
                    "lower": index / 10,
                    "upper": (index + 1) / 10,
                    "count": int(mask.sum()),
                    "predicted": float(probabilities[mask].mean()),
                    "observed": float(np.asarray(y)[mask].mean()),
                }
            )
    return {
        "decision_threshold": threshold,
        "accuracy": float(metrics.accuracy_score(y, predicted)),
        "precision": float(metrics.precision_score(y, predicted, zero_division=0)),
        "recall": float(metrics.recall_score(y, predicted, zero_division=0)),
        "f1": float(metrics.f1_score(y, predicted, zero_division=0)),
        "roc_auc": float(metrics.roc_auc_score(y, probabilities)),
        "brier_score": float(metrics.brier_score_loss(y, probabilities)),
        "log_loss": float(metrics.log_loss(y, probabilities)),
        "true_negative": int(tn),
        "false_positive": int(fp),
        "false_negative": int(fn),
        "true_positive": int(tp),
        "calibration_bins": bins,
    }


def logit(probabilities: Any) -> Any:
    clipped = np.clip(np.asarray(probabilities, dtype=float), 1e-7, 1 - 1e-7)
    return np.log(clipped / (1 - clipped))


def fit_calibration(method: str, probabilities: Any, labels: Any) -> Any:
    if method == "none":
        return None
    if method == "sigmoid":
        model = importlib.import_module("sklearn.linear_model").LogisticRegression(
            C=1000000, solver="lbfgs", max_iter=500
        )
        model.fit(logit(probabilities).reshape(-1, 1), labels)
        return model
    if method == "isotonic":
        model = importlib.import_module("sklearn.isotonic").IsotonicRegression(
            out_of_bounds="clip", y_min=1e-7, y_max=1 - 1e-7
        )
        model.fit(probabilities, labels)
        return model
    raise ValueError("unknown calibration")


def calibrate(method: str, model: Any, probabilities: Any) -> Any:
    if method == "none":
        return np.asarray(probabilities)
    if method == "sigmoid":
        return model.predict_proba(logit(probabilities).reshape(-1, 1))[:, 1]
    return model.predict(probabilities)


def export_calibration(method: str, model: Any) -> dict[str, Any]:
    if method == "none":
        return {"method": method}
    if method == "sigmoid":
        return {
            "method": method,
            "coefficient": float(model.coef_[0][0]),
            "intercept": float(model.intercept_[0]),
        }
    return {"method": method, "x": model.X_thresholds_.tolist(), "y": model.y_thresholds_.tolist()}


def export_predictor(name: str, vectorizer: Any, model: Any) -> dict[str, Any]:
    feature_names = vectorizer.get_feature_names_out().tolist()
    if name.startswith("logistic"):
        # _logistic_features expects the existing pipeline's field names.
        pipeline = importlib.import_module("sklearn.pipeline").Pipeline(
            [("vectorizer", vectorizer), ("classifier", model)]
        )
        intercept, features = _logistic_features(pipeline)
        return {"kind": "logistic", "intercept": intercept, "features": features}
    if name == "random_forest":
        trees = []
        for estimator in model.estimators_:
            tree = estimator.tree_
            nodes = []
            for i in range(tree.node_count):
                if tree.children_left[i] == -1:
                    values = tree.value[i][0]
                    nodes.append([float(values[1] / values.sum())])
                else:
                    nodes.append(
                        [
                            int(tree.feature[i]),
                            float(tree.threshold[i]),
                            int(tree.children_left[i]),
                            int(tree.children_right[i]),
                        ]
                    )
            trees.append(nodes)
        return {"kind": name, "feature_names": feature_names, "trees": trees}
    if name.startswith("xgboost"):
        document = json.loads(bytes(model.get_booster().save_raw(raw_format="json")))
        learner = document["learner"]
        base = float(learner["learner_model_param"]["base_score"].strip("[]"))
        trees = []
        for tree in learner["gradient_booster"]["model"]["trees"]:
            nodes = []
            for i, left in enumerate(tree["left_children"]):
                if left == -1:
                    nodes.append([float(tree["split_conditions"][i])])
                else:
                    nodes.append(
                        [
                            int(tree["split_indices"][i]),
                            float(tree["split_conditions"][i]),
                            int(left),
                            int(tree["right_children"][i]),
                        ]
                    )
            trees.append(nodes)
        return {
            "kind": "xgboost",
            "feature_names": feature_names,
            "trees": trees,
            "base_margin": math.log(base / (1 - base)),
        }
    raise ValueError("unknown model")


def score_export(
    predictor: dict[str, Any], calibration: dict[str, Any], features: dict[str, float]
) -> float:
    if predictor["kind"] == "logistic":
        z = predictor["intercept"] + sum(
            item["coefficient"] * ((features.get(item["name"], 0) - item["mean"]) / item["scale"])
            for item in predictor["features"]
        )
        probability = 1 / (1 + math.exp(-max(-35, min(35, z))))
    else:
        names = predictor["feature_names"]
        scores = []
        for tree in predictor["trees"]:
            i = 0
            while len(tree[i]) > 1:
                feature, threshold, left, right = tree[i]
                # XGBoost uses <; sklearn trees use <=.
                value = float(np.float32(features.get(names[feature], 0)))
                go_left = (
                    value < float(np.float32(threshold))
                    if predictor["kind"] == "xgboost"
                    else value <= threshold
                )
                i = left if go_left else right
            scores.append(tree[i][0])
        if predictor["kind"] == "random_forest":
            probability = float(np.mean(scores))
        else:
            z = predictor["base_margin"] + sum(scores)
            probability = 1 / (1 + math.exp(-max(-35, min(35, z))))
    if calibration["method"] == "sigmoid":
        z = calibration["coefficient"] * float(logit([probability])[0]) + calibration["intercept"]
        return 1 / (1 + math.exp(-max(-35, min(35, z))))
    if calibration["method"] == "isotonic":
        return float(np.interp(probability, calibration["x"], calibration["y"]))
    return probability


def site_artifact(result: dict[str, Any]) -> dict[str, Any]:
    """Export only an objectively improved supported model; never substitute a base model."""
    predictor = result["predictor"]
    if predictor["kind"] not in {"logistic", "xgboost"} or result["calibration"]["method"] not in {
        "none",
        "sigmoid",
    }:
        raise ValueError("chosen predictor or calibration is not supported by the site")
    candidate, baseline = result["metrics"], result["comparison"]["baseline_test"]
    if not (
        candidate["brier_score"] < baseline["brier_score"]
        and candidate["log_loss"] < baseline["log_loss"]
    ):
        raise ValueError("candidate did not improve both Brier score and log loss")
    if predictor["kind"] == "logistic":
        return {
            **result,
            "schema_version": 1,
            "intercept": predictor["intercept"],
            "features": predictor["features"],
        }
    return result


def run(market: str) -> None:
    dataset, ingestion = examples(market)
    if market == "KR":
        boundaries = [
            datetime(2024, 9, 1),
            datetime(2024, 11, 1),
            datetime(2024, 12, 1),
            datetime(2025, 1, 1),
        ]
    else:
        boundaries = [
            datetime(2022, 1, 1),
            datetime(2022, 7, 1),
            datetime(2022, 10, 1),
            datetime(2023, 1, 1),
        ]
    splits: list[list[FlightExample]] = [[] for _ in range(5)]
    train, select, cal1, cal2, test = splits
    for row in dataset:
        i = sum(row.scheduled_at >= b for b in boundaries)
        (train, select, cal1, cal2, test)[i].append(row)
    if min(map(len, (train, select, cal1, cal2, test))) < 100:
        raise ValueError("insufficient chronological split")
    print(
        f"{market}: chronological splits {list(map(len, (train, select, cal1, cal2, test)))}",
        flush=True,
    )
    labels = lambda rows: np.array([x.label for x in rows])  # noqa: E731
    y_cal1, y_cal2, y_test = (labels(rows) for rows in (cal1, cal2, test))
    linear = importlib.import_module("sklearn.linear_model")
    ensemble = importlib.import_module("sklearn.ensemble")
    xgb = importlib.import_module("xgboost")
    candidates = {
        "logistic": lambda: linear.LogisticRegression(
            max_iter=1500, solver="lbfgs", random_state=42
        ),
        "logistic_regularized": lambda: linear.LogisticRegression(
            C=0.2, max_iter=1500, solver="lbfgs", random_state=42
        ),
        "random_forest": lambda: ensemble.RandomForestClassifier(
            n_estimators=32,
            max_depth=6,
            min_samples_leaf=80,
            max_features="sqrt",
            random_state=42,
            n_jobs=2,
        ),
        "xgboost": lambda: xgb.XGBClassifier(
            n_estimators=60,
            max_depth=4,
            learning_rate=0.08,
            subsample=0.9,
            colsample_bytree=0.9,
            min_child_weight=25,
            n_jobs=2,
            random_state=42,
            objective="binary:logistic",
            eval_metric="logloss",
        ),
        "xgboost_shallow": lambda: xgb.XGBClassifier(
            n_estimators=60,
            max_depth=3,
            learning_rate=0.08,
            subsample=0.9,
            colsample_bytree=0.9,
            min_child_weight=25,
            n_jobs=2,
            random_state=42,
            objective="binary:logistic",
            eval_metric="logloss",
        ),
    }
    if market == "KR":
        fold_edges = [
            datetime(2024, 7, 1),
            datetime(2024, 8, 1),
            datetime(2024, 9, 1),
            boundaries[1],
        ]
    else:
        fold_edges = [
            datetime(2021, 7, 1),
            datetime(2021, 10, 1),
            datetime(2022, 1, 1),
            boundaries[1],
        ]
    model_pool = train + select
    selection: dict[str, Any] = {name: {"folds": []} for name in candidates}
    for fold, (start, end) in enumerate(zip(fold_edges, fold_edges[1:], strict=False), 1):
        fold_train = [row for row in model_pool if row.scheduled_at < start]
        fold_validation = [row for row in model_pool if start <= row.scheduled_at < end]
        if min(len(fold_train), len(fold_validation)) < 100:
            raise ValueError("insufficient temporal cross-validation rows")
        # Vectorizer fits only on the fold's past, never validation or test.
        fold_vectorizer = importlib.import_module("sklearn.feature_extraction").DictVectorizer(
            sparse=False, dtype=np.float32
        )
        fold_x_train = fold_vectorizer.fit_transform([row.features for row in fold_train])
        fold_x_val = fold_vectorizer.transform([row.features for row in fold_validation])
        fold_y_train, fold_y_val = labels(fold_train), labels(fold_validation)
        for name, factory in candidates.items():
            model = factory()
            model.fit(fold_x_train, fold_y_train)
            fold_metrics = evaluate(fold_y_val, model.predict_proba(fold_x_val)[:, 1])
            selection[name]["folds"].append(
                {
                    "start": start.date().isoformat(),
                    "end_exclusive": end.date().isoformat(),
                    "train_rows": len(fold_train),
                    "validation_rows": len(fold_validation),
                    "brier_score": fold_metrics["brier_score"],
                    "log_loss": fold_metrics["log_loss"],
                    "roc_auc": fold_metrics["roc_auc"],
                }
            )
            print(
                f"{market}: fold {fold} {name} Brier={fold_metrics['brier_score']:.6f}", flush=True
            )
    for results in selection.values():
        folds = results["folds"]
        results["mean_brier"] = sum(f["brier_score"] * f["validation_rows"] for f in folds) / sum(
            f["validation_rows"] for f in folds
        )
    chosen = min(selection, key=lambda name: selection[name]["mean_brier"])
    vectorizer = importlib.import_module("sklearn.feature_extraction").DictVectorizer(
        sparse=False, dtype=np.float32
    )
    x_train = vectorizer.fit_transform([row.features for row in train])
    x_cal1 = vectorizer.transform([row.features for row in cal1])
    x_cal2 = vectorizer.transform([row.features for row in cal2])
    provisional = candidates[chosen]()
    provisional.fit(x_train, labels(train))
    p1, p2 = provisional.predict_proba(x_cal1)[:, 1], provisional.predict_proba(x_cal2)[:, 1]
    # Earlier calibration-validation days choose the calibration method; later days
    # choose the display/classification threshold. Neither uses test outcomes.
    method_mask = np.asarray([row.scheduled_at.day <= 15 for row in cal2], dtype=np.bool_)
    threshold_mask = np.logical_not(method_mask)
    if min(method_mask.sum(), threshold_mask.sum()) < 100:
        raise ValueError("insufficient calibration/threshold selection rows")
    calibration_comparison = {}
    for method in ("none", "sigmoid", "isotonic"):
        calibration = fit_calibration(method, p1, y_cal1)
        calibration_comparison[method] = evaluate(
            y_cal2[method_mask], calibrate(method, calibration, p2[method_mask])
        )
    chosen_cal = min(calibration_comparison, key=lambda m: calibration_comparison[m]["brier_score"])
    provisional_cal = fit_calibration(chosen_cal, p1, y_cal1)
    threshold_probabilities = calibrate(chosen_cal, provisional_cal, p2[threshold_mask])
    metrics_module = importlib.import_module("sklearn.metrics")
    thresholds = [step / 100 for step in range(5, 81)]
    chosen_threshold = max(
        thresholds,
        key=lambda threshold: metrics_module.f1_score(
            y_cal2[threshold_mask], threshold_probabilities >= threshold, zero_division=0
        ),
    )
    print(
        f"{market}: selected {chosen} + {chosen_cal}; F1 threshold {chosen_threshold}", flush=True
    )
    # Refit feature vocabulary and model only on train+model-selection data, never calibration/test.
    refit_rows = train + select
    vectorizer = importlib.import_module("sklearn.feature_extraction").DictVectorizer(
        sparse=False, dtype=np.float32
    )
    x_refit = vectorizer.fit_transform([x.features for x in refit_rows])
    final = candidates[chosen]()
    final.fit(x_refit, labels(refit_rows))
    x_cal = vectorizer.transform([x.features for x in cal1 + cal2])
    x_test = vectorizer.transform([x.features for x in test])
    raw_test = final.predict_proba(x_test)[:, 1]
    calibration_model = fit_calibration(
        chosen_cal, final.predict_proba(x_cal)[:, 1], labels(cal1 + cal2)
    )
    probabilities = calibrate(chosen_cal, calibration_model, raw_test)
    predictor = export_predictor(chosen, vectorizer, final)
    exported_cal = export_calibration(chosen_cal, calibration_model)
    # Export parity against sklearn on real rows is a deployment gate, not a quality metric.
    for i in range(0, len(test), max(1, len(test) // 128)):
        exported = score_export(predictor, exported_cal, test[i].features)
        if abs(exported - float(probabilities[i])) > 2e-5:
            raise ValueError(f"model export parity failed at {i}: {exported} vs {probabilities[i]}")
    old = json.loads(
        Path(
            f"var/flight_delay/{market.lower()}_forecast_experiment_v1/flight_delay_model.json"
        ).read_text()
    )
    old_predictor = {"kind": "logistic", "intercept": old["intercept"], "features": old["features"]}
    baseline = np.asarray(
        [score_export(old_predictor, {"method": "none"}, row.features) for row in test]
    )
    result = {
        "schema_version": 2,
        "market": market,
        "model_id": f"{market.lower()}-{chosen}-weather-{chosen_cal}",
        "version": "temporal-model-comparison-v1",
        "trained_at": datetime.now(UTC).isoformat(),
        "training_period": {
            "start": train[0].scheduled_at.date().isoformat(),
            "end": max(x.scheduled_at for x in refit_rows).date().isoformat(),
        },
        "split_strategy": "chronological_holdout",
        "delay_threshold_minutes": 15,
        "positive_class": 1,
        "decision_threshold": chosen_threshold,
        "weather_data_kind": "forecast_fixed_lead_assumed_availability",
        "weather_provenance": old["weather_provenance"],
        "predictor": predictor,
        "calibration": exported_cal,
        "metrics": evaluate(y_test, probabilities, chosen_threshold),
        "comparison": {
            "final_train_rows": len(refit_rows),
            "calibration_rows": len(cal1) + len(cal2),
            "final_test_rows": len(test),
            "selection_validation": selection,
            "calibration_validation": calibration_comparison,
            "baseline_test": evaluate(y_test, baseline),
            "new_raw_test": evaluate(y_test, raw_test),
            "new_test_at_0_5": evaluate(y_test, probabilities),
            "threshold_selection": {
                "metric": "F1",
                "threshold": chosen_threshold,
                "source": "later half of calibration validation",
            },
        },
        "selection": {
            "model": chosen,
            "calibration": chosen_cal,
            "test_previously_inspected": True,
            "selection_metric": "expanding_temporal_cv_weighted_brier",
        },
        "ingestion": ingestion,
    }
    output = Path(f"var/flight_delay/{market.lower()}_probability_comparison_tuned_v1")
    output.mkdir(parents=True, exist_ok=True)
    (output / "flight_delay_model.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    if predictor["kind"] in {"logistic", "xgboost"} and exported_cal["method"] in {
        "none",
        "sigmoid",
    }:
        try:
            compatible = site_artifact(result)
        except ValueError as exc:
            print(f"{market}: site export withheld: {exc}", flush=True)
        else:
            (output / "site_model.json").write_text(
                json.dumps(compatible, indent=2), encoding="utf-8"
            )
    summary = {
        "market": market,
        "selected": result["selection"],
        "test": result["metrics"],
        "old_test": result["comparison"]["baseline_test"],
    }
    print(json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    import sys

    if len(sys.argv) != 2 or sys.argv[1] not in {"KR", "US"}:
        raise SystemExit("usage: python -m lecture_helper.flight_probability_experiment KR|US")
    run(sys.argv[1])
