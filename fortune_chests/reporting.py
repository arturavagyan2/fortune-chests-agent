import csv
import io
import json
from pathlib import Path

from .models import IncompleteDataError
from .statistics import analyze


def report(store, experiment_id, **options):
    """Always return progress; never quietly analyze an incomplete ledger."""
    validation = store.validate(experiment_id)
    try:
        stats = analyze(store, experiment_id, **options)
        status = "complete_declared_scope" if stats["coverage_complete"] else "partial_explicitly_requested"
        reason = None
    except IncompleteDataError as exc:
        stats, status, reason = None, "blocked_incomplete_data", str(exc)
    return {"status": status, "reason": reason, "validation": validation, "statistics": stats}


def export_records(store, experiment_id, destination, *, format):
    """Every export carries coverage metadata, even when records are partial."""
    exp = store.experiment(experiment_id)
    validation = store.validate(experiment_id)
    records = store.records(experiment_id)
    rows = []
    for record in records:
        record = {key: value for key, value in record.items() if key not in ("id", "experiment_id")}
        record.update({"configuration_id": exp["configuration_id"], "evidence_kind": exp["evidence_kind"],
                       "coverage_complete": validation["valid_complete_sample"]})
        rows.append(record)
    metadata = {"experiment": exp, "validation": validation,
                "provenance": [{"session_id": r["session_id"], "round_number": r["round_number"],
                                "sources": store.provenance(r["id"])} for r in records]}
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if format == "json":
        destination.write_text(json.dumps({"metadata": metadata, "records": rows}, indent=2), encoding="utf-8")
    elif format == "csv":
        fields = ["game", "session_id", "round_number", "currency", "wager_minor", "payout_minor",
                  "time_display_raw", "configuration_id", "evidence_kind", "coverage_complete"]
        buffer = io.StringIO(newline="")
        writer = csv.DictWriter(buffer, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            # Prevent spreadsheet formula execution from untrusted capture text.
            writer.writerow({k: "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) else v for k, v in row.items()})
        destination.write_text(buffer.getvalue(), encoding="utf-8")
        destination.with_suffix(destination.suffix + ".metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    else:
        raise ValueError("export format must be csv or json")
    return {"path": str(destination), "records": len(rows), "coverage_complete": metadata["validation"]["valid_complete_sample"]}
