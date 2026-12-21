"""Replay files only; manifest labels evidence and declares the expected scope."""
import json
from pathlib import Path

from .models import DataError, benchmark


def replay_manifest(store, manifest_path):
    path = Path(manifest_path)
    manifest = json.loads(path.read_text(encoding="utf-8"))
    exp = manifest["experiment"]
    existing = store.db.execute("SELECT id FROM experiments WHERE id=?", (exp["experiment_id"],)).fetchone()
    if existing:
        stored = store.experiment(exp["experiment_id"])
        for key in ("configuration_id", "evidence_kind", "game", "currency", "target_spins"):
            default = {"game": "Fortune Chests", "currency": "EUR", "target_spins": 20000}
            if stored[key] != exp.get(key, default.get(key)):
                raise DataError(f"manifest differs from existing experiment: {key}")
        if stored["benchmark_percent"] != benchmark(exp.get("benchmark_percent", "98.08")):
            raise DataError("manifest benchmark differs from existing experiment")
    else:
        store.create_experiment(**exp)
    for session in manifest["sessions"]:
        store.declare_session(exp["experiment_id"], **session)
    outcomes = []
    for capture in manifest["captures"]:
        capture = dict(capture)
        source_path = path.parent / capture.pop("path")
        outcomes.append(store.ingest_file(exp["experiment_id"], source_path, **capture))
    return {"ingestions": outcomes, "progress": store.progress(exp["experiment_id"])}
