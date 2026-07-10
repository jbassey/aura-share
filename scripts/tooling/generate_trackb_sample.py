"""Generate a Track B six-file training artifact package for one mesh sample.

Contract source:
- my docs/copilot/2026-07-06/LANDMARK_SCHEMA_AND_TRAINING_LABEL_CONTRACT_2026-07-06.md
"""

import argparse
import json
import shutil
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import trimesh


CLASS_MAP = {
    "background_misc": 0,
    "suprasternal_notch_region": 1,
    "nipple_left_region": 2,
    "nipple_right_region": 3,
    "mal_left_region": 4,
    "mal_right_region": 5,
    "imf_left_region": 6,
    "imf_right_region": 7,
    "imf_curve_region": 8,
    "upa_left_region": 9,
    "upa_right_region": 10,
    "shoulder_left_region": 11,
    "shoulder_right_region": 12,
}

POINT_RADII_M = {
    "suprasternal_notch": 0.015,
    "nipple_left": 0.018,
    "nipple_right": 0.018,
    "mal_left": 0.020,
    "mal_right": 0.020,
    "imf_left": 0.015,
    "imf_right": 0.015,
    "upa_left": 0.015,
    "upa_right": 0.015,
    "shoulder_left": 0.020,
    "shoulder_right": 0.020,
}

CLASS_PRIORITY = [
    ("suprasternal_notch", "suprasternal_notch_region"),
    ("nipple_left", "nipple_left_region"),
    ("nipple_right", "nipple_right_region"),
    ("imf_left", "imf_left_region"),
    ("imf_right", "imf_right_region"),
    ("mal_left", "mal_left_region"),
    ("mal_right", "mal_right_region"),
    ("upa_left", "upa_left_region"),
    ("upa_right", "upa_right_region"),
    ("shoulder_left", "shoulder_left_region"),
    ("shoulder_right", "shoulder_right_region"),
]


def _canonical_landmarks(raw: Dict[str, List[float]]) -> Dict[str, List[float]]:
    canonical = dict(raw)
    # Runtime detector currently emits uPA_* keys; contract uses upa_*.
    if "uPA_left" in canonical and "upa_left" not in canonical:
        canonical["upa_left"] = canonical["uPA_left"]
    if "uPA_right" in canonical and "upa_right" not in canonical:
        canonical["upa_right"] = canonical["uPA_right"]
    return canonical


def _resample_polyline(points: np.ndarray, n_points: int) -> np.ndarray:
    seg = points[1:] - points[:-1]
    seg_len = np.linalg.norm(seg, axis=1)
    cumulative = np.concatenate(([0.0], np.cumsum(seg_len)))
    total = cumulative[-1]
    if total <= 1e-9:
        return np.repeat(points[:1], n_points, axis=0)

    targets = np.linspace(0.0, total, n_points)
    out = []
    for t in targets:
        i = int(np.searchsorted(cumulative, t, side="right") - 1)
        i = min(max(i, 0), len(points) - 2)
        local_len = cumulative[i + 1] - cumulative[i]
        alpha = 0.0 if local_len <= 1e-9 else (t - cumulative[i]) / local_len
        out.append(points[i] * (1.0 - alpha) + points[i + 1] * alpha)
    return np.array(out)


def _imf_polyline(landmarks: Dict[str, List[float]]) -> np.ndarray:
    base = np.array(
        [
            landmarks["imf_left"],
            landmarks["imf_midpoint"],
            landmarks["imf_right"],
        ],
        dtype=np.float64,
    )
    return _resample_polyline(base, n_points=21)


def _min_distance_to_polyline(vertices: np.ndarray, polyline: np.ndarray) -> np.ndarray:
    # Vertex to sample-point distance proxy for IMF curve region labeling.
    # This keeps generation deterministic and lightweight for initial Track B bootstrapping.
    d = np.linalg.norm(vertices[:, None, :] - polyline[None, :, :], axis=2)
    return np.min(d, axis=1)


def _build_point_labels(vertices: np.ndarray, landmarks: Dict[str, List[float]], imf_curve: np.ndarray) -> np.ndarray:
    labels = np.zeros((len(vertices),), dtype=np.int32)

    for lm_name, class_name in CLASS_PRIORITY:
        if lm_name not in landmarks:
            continue
        center = np.array(landmarks[lm_name], dtype=np.float64)
        radius = POINT_RADII_M[lm_name]
        dist = np.linalg.norm(vertices - center, axis=1)
        mask = (labels == 0) & (dist <= radius)
        labels[mask] = CLASS_MAP[class_name]

    curve_dist = _min_distance_to_polyline(vertices, imf_curve)
    curve_mask = (labels == 0) & (curve_dist <= 0.010)
    labels[curve_mask] = CLASS_MAP["imf_curve_region"]

    return labels


def _registration_confidence(landmark_payload: Dict) -> float:
    quality = landmark_payload.get("landmark_quality", {})
    if not quality:
        return 0.8
    values = [float(v.get("confidence", 0.8)) for v in quality.values()]
    if not values:
        return 0.8
    return round(float(sum(values) / len(values)), 3)


def generate_package(
    mesh_path: Path,
    landmarks_path: Path,
    out_root: Path,
    sample_id: str,
    subject_id: str,
    split: str,
    source_type: str,
) -> Path:
    with open(landmarks_path, "r", encoding="utf-8") as f:
        landmark_payload = json.load(f)

    landmarks = _canonical_landmarks(landmark_payload["landmarks"])
    mesh = trimesh.load(str(mesh_path), process=False, force="mesh")
    vertices = np.asarray(mesh.vertices, dtype=np.float64)
    imf_curve = _imf_polyline(landmarks)
    labels = _build_point_labels(vertices, landmarks, imf_curve)

    sample_dir = out_root / sample_id
    sample_dir.mkdir(parents=True, exist_ok=True)

    mesh_out = sample_dir / "mesh.obj"
    shutil.copy2(mesh_path, mesh_out)

    landmarks_out = sample_dir / "landmarks.json"
    landmarks_payload = {
        "scan_id": landmark_payload.get("scan_id", mesh_path.stem),
        "schema_version": "landmark_contract_v1",
        "coordinates_unit": "metres",
        "source": "pseudo_label",
        "landmarks": landmarks,
        "curves": {
            "imf_polyline": {
                "representation": "ordered_points",
                "points": np.round(imf_curve, 4).tolist(),
            }
        },
        "validation": landmark_payload.get("validation", {"overall": "UNKNOWN", "results": []}),
        "provenance": {
            "detector_version": landmark_payload.get("provenance", {}).get("detector_version", "track_a_v1"),
            "label_schema_version": "landmark_contract_v1",
        },
    }
    with open(landmarks_out, "w", encoding="utf-8") as f:
        json.dump(landmarks_payload, f, indent=2)

    imf_out = sample_dir / "imf_polyline.json"
    with open(imf_out, "w", encoding="utf-8") as f:
        json.dump(
            {
                "schema_version": "landmark_contract_v1",
                "curve_name": "imf_polyline",
                "representation": "ordered_points",
                "points": np.round(imf_curve, 4).tolist(),
                "point_count": int(len(imf_curve)),
            },
            f,
            indent=2,
        )

    labels_out = sample_dir / "point_labels.npy"
    np.save(labels_out, labels)

    targets_out = sample_dir / "regression_targets.json"
    target_keys = [
        "suprasternal_notch",
        "nipple_left",
        "nipple_right",
        "mal_left",
        "mal_right",
        "imf_left",
        "imf_right",
        "imf_midpoint",
        "upa_left",
        "upa_right",
        "shoulder_left",
        "shoulder_right",
    ]
    with open(targets_out, "w", encoding="utf-8") as f:
        json.dump(
            {
                "schema_version": "landmark_contract_v1",
                "targets": {k: landmarks[k] for k in target_keys if k in landmarks},
            },
            f,
            indent=2,
        )

    manifest_out = sample_dir / "sample_manifest.json"
    with open(manifest_out, "w", encoding="utf-8") as f:
        json.dump(
            {
                "sample_id": sample_id,
                "subject_id": subject_id,
                "split": split,
                "source_type": source_type,
                "mesh_path": str(mesh_out.relative_to(out_root)).replace("\\", "/"),
                "registration_confidence": _registration_confidence(landmark_payload),
                "label_schema_version": "landmark_contract_v1",
                "generator_version": "label_pipeline_v1_2026-07-06",
            },
            f,
            indent=2,
        )

    return sample_dir


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Track B sample artifact package.")
    parser.add_argument("--mesh", required=True, help="Path to source mesh OBJ")
    parser.add_argument("--landmarks", required=True, help="Path to runtime landmark JSON")
    parser.add_argument(
        "--out-root",
        default="scripts/outputs/track_b_samples_2026-07-06",
        help="Root output directory for generated sample package",
    )
    parser.add_argument("--sample-id", default="sarah_tester_jun12_1_pose01")
    parser.add_argument("--subject-id", default="sarah_tester_jun12_1")
    parser.add_argument("--split", default="train", choices=["train", "val", "test"])
    parser.add_argument(
        "--source-type",
        default="pseudo_real",
        choices=["synthetic", "pseudo_real", "manual_gold"],
    )
    args = parser.parse_args()

    sample_dir = generate_package(
        mesh_path=Path(args.mesh),
        landmarks_path=Path(args.landmarks),
        out_root=Path(args.out_root),
        sample_id=args.sample_id,
        subject_id=args.subject_id,
        split=args.split,
        source_type=args.source_type,
    )
    print(f"Generated Track B sample package: {sample_dir}")


if __name__ == "__main__":
    main()
