import argparse
import json
from pathlib import Path
import sqlite3

from .agent import TOOL_DEFINITIONS, AgentTools
from .models import DataError
from .replay import replay_manifest
from .reporting import export_records, report
from .statistics import analyze
from .store import Store


def main(argv=None):
    parser = argparse.ArgumentParser(description="Offline Fortune Chests evidence ingestion and analysis")
    parser.add_argument("--db", default="work/experiment.sqlite")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("init")
    p.add_argument("experiment_id")
    p.add_argument("--configuration-id", required=True)
    p.add_argument("--benchmark-percent", default="98.08")
    p.add_argument("--evidence-kind", choices=["observed", "synthetic"], required=True)
    p.add_argument("--target-spins", type=int, default=20000)
    p = sub.add_parser("session")
    p.add_argument("experiment_id")
    p.add_argument("session_id")
    p.add_argument("--first-round", type=int, required=True)
    p.add_argument("--expected-last-round", type=int)
    p.add_argument("--bounds-evidence", required=True)
    p = sub.add_parser("ingest")
    p.add_argument("experiment_id")
    p.add_argument("path")
    p.add_argument("--format", choices=["html", "json"], required=True)
    p.add_argument("--evidence-kind", choices=["observed", "synthetic"], required=True)
    p.add_argument("--session-map", help="JSON file mapping abbreviated display strings to full IDs/aliases")
    p.add_argument("--decimal-separator", choices=[",", "."], default=",")
    p = sub.add_parser("replay")
    p.add_argument("manifest")
    for command in ("progress", "validate", "stats", "report", "export", "resolve-issue"):
        p = sub.add_parser(command)
        p.add_argument("experiment_id")
        if command in ("stats", "report"):
            p.add_argument("--allow-incomplete", action="store_true")
            p.add_argument("--assume-iid", action="store_true")
            p.add_argument("--seed", type=int, default=2026)
            p.add_argument("--resamples", type=int, default=2000)
        if command in ("report", "export"):
            p.add_argument("--output", required=True)
        if command == "export":
            p.add_argument("--format", choices=["csv", "json"], required=True)
        if command == "resolve-issue":
            p.add_argument("issue_id", type=int)
            p.add_argument("--note", required=True)
    sub.add_parser("tools")
    p = sub.add_parser("tool")
    p.add_argument("name")
    p.add_argument("arguments", help="JSON object")
    args = vars(parser.parse_args(argv))
    db_path, command = args.pop("db"), args.pop("command")
    if command == "tools":
        print(json.dumps(TOOL_DEFINITIONS, indent=2))
        return 0
    store = Store(db_path)
    try:
        if command == "init":
            store.create_experiment(**args)
            result = store.experiment(args["experiment_id"])
        elif command == "session":
            store.declare_session(**args)
            result = store.progress(args["experiment_id"])
        elif command == "ingest":
            if args["session_map"]:
                args["session_map"] = json.loads(Path(args["session_map"]).read_text())
            result = store.ingest_file(**args)
        elif command == "replay":
            result = replay_manifest(store, args["manifest"])
        elif command == "progress":
            result = store.progress(**args)
        elif command == "validate":
            result = store.validate(**args)
        elif command == "stats":
            result = analyze(store, **args)
        elif command == "report":
            output = Path(args.pop("output"))
            result = report(store, **args)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(result, indent=2), encoding="utf-8")
        elif command == "export":
            args["destination"] = args.pop("output")
            result = export_records(store, **args)
        elif command == "resolve-issue":
            store.resolve_issue(**args)
            result = store.validate(args["experiment_id"])
        elif command == "tool":
            result = AgentTools(store).invoke(args["name"], json.loads(args["arguments"]))
        print(json.dumps(result, indent=2, allow_nan=False))
        return 0
    except (DataError, sqlite3.IntegrityError, OSError, json.JSONDecodeError, KeyError) as exc:
        print(json.dumps({"error": str(exc), "command": command}))
        return 2
    finally:
        store.close()
