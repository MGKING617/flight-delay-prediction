"""Synthetic cases check serialization and validation, not model quality."""

from __future__ import annotations

import math
from typing import Any

import pytest

from lecture_helper.flight_probability_experiment import score_export, site_artifact


def test_exported_logistic_sigmoid_matches_manual_calculation() -> None:
    predictor = {
        "kind": "logistic",
        "intercept": -1.0,
        "features": [
            {"name": "origin_temperature_c", "coefficient": 0.1, "mean": 0.0, "scale": 1.0}
        ],
    }
    calibration = {"method": "sigmoid", "coefficient": 0.5, "intercept": -0.2}
    actual = score_export(predictor, calibration, {"origin_temperature_c": 5.0})
    assert actual == pytest.approx(1 / (1 + math.exp(0.45)))


def test_site_export_requires_supported_and_better_probabilities() -> None:
    model: dict[str, Any] = {
        "schema_version": 2,
        "predictor": {"kind": "logistic", "intercept": -1.0, "features": []},
        "calibration": {"method": "sigmoid"},
        "metrics": {"brier_score": 0.16, "log_loss": 0.50},
        "comparison": {"baseline_test": {"brier_score": 0.17, "log_loss": 0.51}},
    }
    result = site_artifact(model)
    assert result["schema_version"] == 1
    assert result["intercept"] == -1.0
    model["metrics"]["brier_score"] = 0.18
    with pytest.raises(ValueError, match="did not improve"):
        site_artifact(model)
    model["predictor"]["kind"] = "random_forest"
    with pytest.raises(ValueError, match="not supported"):
        site_artifact(model)


def test_tree_export_traversal_uses_model_specific_boundary() -> None:
    trees = [[[0, 2.0, 1, 2], [0.25], [0.75]]]
    forest = {"kind": "random_forest", "feature_names": ["wind"], "trees": trees}
    boost = {"kind": "xgboost", "feature_names": ["wind"], "trees": trees, "base_margin": 0.0}
    assert score_export(forest, {"method": "none"}, {"wind": 2.0}) == pytest.approx(0.25)
    assert score_export(boost, {"method": "none"}, {"wind": 2.0}) == pytest.approx(
        1 / (1 + math.exp(-0.75))
    )


def test_site_export_accepts_improved_supported_xgboost() -> None:
    model: dict[str, Any] = {
        "schema_version": 2,
        "predictor": {
            "kind": "xgboost",
            "feature_names": ["wind"],
            "base_margin": 0,
            "trees": [[[0, 2.0, 1, 2], [0.25], [0.75]]],
        },
        "calibration": {"method": "none"},
        "metrics": {"brier_score": 0.16, "log_loss": 0.50},
        "comparison": {"baseline_test": {"brier_score": 0.17, "log_loss": 0.51}},
    }
    assert site_artifact(model)["predictor"]["kind"] == "xgboost"
