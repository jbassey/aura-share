"""Tests for FitMatch measurement loader (CSV + JSON support)."""

from __future__ import annotations

import json

from services.fitmatch_measurement_loader import load_fitmatch_measurements


def test_load_csv_maps_linear_fields_to_metres(tmp_path):
    csv_path = tmp_path / "sample.csv"
    csv_path.write_text(
        "Field,Value,Unit\n"
        "Chest,37.56,inches\n"
        "Waist (Narrowest),27.73,inches\n"
        "Body Roundness Index (BRI),2.29,\n",
        encoding="utf-8",
    )

    data = load_fitmatch_measurements(csv_path)

    assert data["torso.chest_circumference"] == 0.954024
    assert data["torso.narrowest_waist_circumference"] == 0.704342
    assert data["physique_metrics.bri"] == 2.29


def test_load_csv_skips_na_and_derives_height(tmp_path):
    csv_path = tmp_path / "sample.csv"
    csv_path.write_text(
        "Field,Value,Unit\n"
        "Estimated Age at PHV,N/A,years\n"
        "Body Height (ft),5,ft\n"
        "Body Height (in),7,in\n",
        encoding="utf-8",
    )

    data = load_fitmatch_measurements(csv_path)

    assert "physique_metrics.phv" not in data
    assert data["user_inputs.height_ft"] == 5.0
    assert data["user_inputs.height_in"] == 7.0
    assert data["height.body_height"] == 1.7018


def test_load_json_keeps_existing_contract(tmp_path):
    payload_path = tmp_path / "fitmatch.json"
    payload = {
        "measurements": {
            "torso.chest_circumference": 0.92,
            "torso.underbust_circumference": 0.78,
        }
    }
    payload_path.write_text(json.dumps(payload), encoding="utf-8")

    data = load_fitmatch_measurements(payload_path)

    assert data["torso.chest_circumference"] == 0.92
    assert data["torso.underbust_circumference"] == 0.78
