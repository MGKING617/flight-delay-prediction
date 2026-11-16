"""Prepare the reviewed international model and route catalog for the Site.

The US region is excluded because its recent calibration error is material.
These generated files live in ignored directories; the experiment stays intact.
"""

from __future__ import annotations

import json
from pathlib import Path

EXPERIMENT = Path("var/flight_delay/international_origin_weather_2026_recent_15min_v1")
EXPANDED = Path("var/flight_delay/international_expanded_2026_v1")
SITE = Path("site/worker")
RELEASE_REGIONS = {"JP", "CN", "EU"}
EXTRA_REGIONS = {"AS", "JP", "CN"}


def main() -> None:
    result = json.loads((EXPERIMENT / "experiment.json").read_text())
    expanded = json.loads((EXPANDED / "experiment.json").read_text())
    catalog = json.loads((SITE / "catalog.json").read_text())
    airports = {item["code"] for item in catalog["airports"]}
    weather_airports = set(catalog["weather_airports"])
    visible_airports = airports | {item["code"] for item in catalog["international_airports"]}
    regions = result["destination_region"]
    routes = [
        {key: route[key] for key in ("origin", "destination", "airline")}
        for route in result["supported_routes"]
        if regions.get(route["destination"]) in RELEASE_REGIONS
        and route["origin"] in airports
        and route["destination"] in visible_airports
        and route["destination"] in weather_airports
    ]
    existing = {(r["origin"], r["destination"], r["airline"]) for r in routes}
    for route in expanded["supported_routes"]:
        key = (route["origin"], route["destination"], route["airline"])
        if (
            expanded["destination_region"].get(route["destination"]) in EXTRA_REGIONS
            and route["origin"] in airports
            and route["destination"] in visible_airports
            and route["destination"] in weather_airports
            and key not in existing
        ):
            routes.append(
                {"origin": key[0], "destination": key[1], "airline": key[2], "model": "INTL2"}
            )
    if not routes:
        raise ValueError("No validated international routes to export")
    carriers = {item["code"]: item for item in catalog["carriers"]}
    names = result["ingestion"]["carrier_names"] | expanded["ingestion"]["carrier_names"]
    added = []
    for code in sorted({route["airline"] for route in routes}):
        korean = names.get(code)
        if not korean:
            raise ValueError(f"Missing airline name: {code}")
        added.append({
            "code": code,
            "name": carriers.get(code, {}).get("name", korean),
            "name_ko": korean,
            "markets": ["INTL"],
        })
    (SITE / "international.json").write_text(
        json.dumps({"routes": routes, "carriers": added}, ensure_ascii=False, separators=(",", ":"))
    )
    keep = {
        "schema_version", "market", "model_id", "version", "trained_at", "training_period",
        "split_strategy", "delay_threshold_minutes", "label_definition", "positive_class",
        "decision_threshold", "weather_data_kind", "weather_sides", "predictor", "calibration",
        "regional_calibration", "destination_region", "metrics", "comparison",
    }
    exported = {key: result[key] for key in keep}
    (EXPERIMENT / "site_model.json").write_text(
        json.dumps(exported, ensure_ascii=False, separators=(",", ":"))
    )
    expanded_exported = {key: expanded[key] for key in keep}
    (EXPANDED / "site_model.json").write_text(
        json.dumps(expanded_exported, ensure_ascii=False, separators=(",", ":"))
    )
    print(f"Exported {len(routes)} airline-route combinations, {len(added)} airlines")


if __name__ == "__main__":
    main()
