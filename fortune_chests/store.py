"""SQLite ledger: immutable rounds, immutable captures, and ingestion audit."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import time

from .history import parse_html, parse_json
from .models import DataError, benchmark, integer, nonempty, validate_session_map


CHECKPOINTS = (200, 500, 1000, 2000, 20000)


def utcnow():
    return datetime.now(timezone.utc).isoformat()


SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS experiments (
 id TEXT PRIMARY KEY, game TEXT NOT NULL, currency TEXT NOT NULL,
 configuration_id TEXT NOT NULL, benchmark_percent TEXT NOT NULL,
 evidence_kind TEXT NOT NULL CHECK(evidence_kind IN ('observed','synthetic')),
 target_spins INTEGER NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (
 experiment_id TEXT NOT NULL REFERENCES experiments(id), session_id TEXT NOT NULL,
 ordinal INTEGER NOT NULL, first_round INTEGER NOT NULL, expected_last_round INTEGER,
 bounds_evidence TEXT NOT NULL, PRIMARY KEY(experiment_id,session_id));
CREATE TABLE IF NOT EXISTS sources (
 id INTEGER PRIMARY KEY, experiment_id TEXT NOT NULL REFERENCES experiments(id),
 sha256 TEXT NOT NULL, format TEXT NOT NULL, context_json TEXT NOT NULL,
 locator TEXT NOT NULL, ingested_at TEXT NOT NULL, content TEXT NOT NULL,
 UNIQUE(experiment_id,sha256,format,context_json));
CREATE TABLE IF NOT EXISTS rounds (
 id INTEGER PRIMARY KEY, experiment_id TEXT NOT NULL, game TEXT NOT NULL,
 session_id TEXT NOT NULL, round_number INTEGER NOT NULL CHECK(round_number>0),
 currency TEXT NOT NULL, wager_minor INTEGER NOT NULL CHECK(wager_minor>0),
 payout_minor INTEGER NOT NULL CHECK(payout_minor>=0), time_display_raw TEXT NOT NULL,
 FOREIGN KEY(experiment_id,session_id) REFERENCES sessions(experiment_id,session_id),
 UNIQUE(experiment_id,session_id,round_number));
CREATE TABLE IF NOT EXISTS provenance (
 round_id INTEGER NOT NULL REFERENCES rounds(id), source_id INTEGER NOT NULL REFERENCES sources(id),
 source_row INTEGER NOT NULL, PRIMARY KEY(round_id,source_id,source_row));
CREATE TABLE IF NOT EXISTS issues (
 id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL REFERENCES sources(id),
 source_row INTEGER, message TEXT NOT NULL, resolved_note TEXT);
CREATE TABLE IF NOT EXISTS ingestion_events (
 id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL REFERENCES sources(id),
 at TEXT NOT NULL, elapsed_seconds REAL NOT NULL, inserted INTEGER NOT NULL,
 duplicates INTEGER NOT NULL, errors INTEGER NOT NULL, skipped INTEGER NOT NULL);
"""


class Store:
    def __init__(self, path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def close(self):
        self.db.close()

    def experiment(self, experiment_id):
        row = self.db.execute("SELECT * FROM experiments WHERE id=?", (experiment_id,)).fetchone()
        if row is None:
            raise DataError(f"unknown experiment: {experiment_id}")
        return dict(row)

    def create_experiment(self, experiment_id, *, configuration_id, benchmark_percent="98.08",
                          evidence_kind="observed", game="Fortune Chests", currency="EUR",
                          target_spins=20000):
        nonempty(experiment_id, "experiment id")
        nonempty(configuration_id, "configuration_id")
        nonempty(game, "game")
        if currency != "EUR":
            raise DataError("only EUR is verified")
        if evidence_kind not in ("observed", "synthetic"):
            raise DataError("evidence_kind must be observed or synthetic")
        integer(target_spins, "target_spins", 1)
        with self.db:
            self.db.execute("INSERT INTO experiments VALUES (?,?,?,?,?,?,?,?)",
                            (experiment_id, game, currency, configuration_id,
                             benchmark(benchmark_percent), evidence_kind, target_spins, utcnow()))

    def declare_session(self, experiment_id, session_id, *, first_round, expected_last_round=None,
                        bounds_evidence):
        self.experiment(experiment_id)
        nonempty(session_id, "session_id")
        if "…" in session_id or "..." in session_id:
            raise DataError("register a full session identity or explicit sanitized alias")
        integer(first_round, "first_round", 1)
        nonempty(bounds_evidence, "bounds_evidence")
        if expected_last_round is not None:
            integer(expected_last_round, "expected_last_round", first_round)
        old = self.db.execute("SELECT * FROM sessions WHERE experiment_id=? AND session_id=?",
                              (experiment_id, session_id)).fetchone()
        with self.db:
            if old:
                if first_round != old["first_round"]:
                    raise DataError("session first_round is immutable")
                previous = old["expected_last_round"]
                if previous is not None and (expected_last_round is None or expected_last_round < previous):
                    raise DataError("cannot shrink an established expected range")
                high = self.db.execute("SELECT MAX(round_number) FROM rounds WHERE experiment_id=? AND session_id=?",
                                       (experiment_id, session_id)).fetchone()[0]
                if high and expected_last_round is not None and high > expected_last_round:
                    raise DataError("expected end precedes existing records")
                self.db.execute("UPDATE sessions SET expected_last_round=?,bounds_evidence=? WHERE experiment_id=? AND session_id=?",
                                (expected_last_round, bounds_evidence, experiment_id, session_id))
            else:
                ordinal = self.db.execute("SELECT COUNT(*) FROM sessions WHERE experiment_id=?", (experiment_id,)).fetchone()[0]
                self.db.execute("INSERT INTO sessions VALUES (?,?,?,?,?,?)",
                                (experiment_id, session_id, ordinal, first_round, expected_last_round, bounds_evidence))

    def ingest_file(self, experiment_id, path, *, format, evidence_kind, session_map=None,
                    decimal_separator=","):
        path = Path(path)
        if path.stat().st_size > 10_000_000:
            raise DataError("capture exceeds 10 MB limit")
        return self.ingest_text(experiment_id, path.read_text(encoding="utf-8"),
                                locator=str(path), format=format, evidence_kind=evidence_kind,
                                session_map=session_map, decimal_separator=decimal_separator)

    def ingest_text(self, experiment_id, text, *, locator, format, evidence_kind,
                    session_map=None, decimal_separator=","):
        started = time.perf_counter()
        exp = self.experiment(experiment_id)
        if evidence_kind != exp["evidence_kind"]:
            raise DataError("observed and synthetic evidence cannot share an experiment")
        if format not in ("html", "json"):
            raise DataError("format must be html or json")
        session_map = validate_session_map(session_map)
        if not isinstance(text, str) or len(text.encode("utf-8")) > 10_000_000:
            raise DataError("capture must be UTF-8 text no larger than 10 MB")
        context = json.dumps({"session_map": session_map or {}, "decimal_separator": decimal_separator}, sort_keys=True)
        sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
        result = {"inserted": 0, "duplicates": 0, "errors": 0, "skipped": 0}
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO sources (experiment_id,sha256,format,context_json,locator,ingested_at,content) VALUES (?,?,?,?,?,?,?)",
                            (experiment_id, sha, format, context, locator, utcnow(), text))
            source_id = self.db.execute("SELECT id FROM sources WHERE experiment_id=? AND sha256=? AND format=? AND context_json=?",
                                        (experiment_id, sha, format, context)).fetchone()[0]
            result["source_id"] = source_id

            def issue(row, message):
                self.db.execute("INSERT INTO issues(source_id,source_row,message) VALUES (?,?,?)", (source_id, row, message))
                result["errors"] += 1

            try:
                parsed = (parse_html(text, game=exp["game"], session_map=session_map, decimal_separator=decimal_separator)
                          if format == "html" else parse_json(text, game=exp["game"], session_map=session_map,
                                                              configuration_id=exp["configuration_id"]))
            except (DataError, ValueError) as exc:
                issue(None, str(exc))
                parsed = None
            if parsed:
                result["skipped"] = parsed.skipped_rows
                for problem in parsed.issues:
                    issue(problem["row"], problem["message"])
                for spin, row in parsed.records:
                    session = self.db.execute("SELECT * FROM sessions WHERE experiment_id=? AND session_id=?",
                                              (experiment_id, spin.session_id)).fetchone()
                    if (not session or spin.round_number < session["first_round"] or
                        (session["expected_last_round"] is not None and spin.round_number > session["expected_last_round"])):
                        issue(row, f"undeclared session or round outside declared bounds: {spin.session_id}/{spin.round_number}")
                        continue
                    old = self.db.execute("SELECT * FROM rounds WHERE experiment_id=? AND session_id=? AND round_number=?",
                                          (experiment_id, spin.session_id, spin.round_number)).fetchone()
                    if old:
                        if any(old[key] != value for key, value in spin.to_dict().items()):
                            issue(row, f"conflicting duplicate: {spin.session_id}/{spin.round_number}; original preserved")
                            continue
                        round_id = old["id"]
                        result["duplicates"] += 1
                    else:
                        cursor = self.db.execute("INSERT INTO rounds (experiment_id,game,session_id,round_number,currency,wager_minor,payout_minor,time_display_raw) VALUES (?,?,?,?,?,?,?,?)",
                                                 (experiment_id, spin.game, spin.session_id, spin.round_number, spin.currency,
                                                  spin.wager_minor, spin.payout_minor, spin.time_display_raw))
                        round_id = cursor.lastrowid
                        result["inserted"] += 1
                    self.db.execute("INSERT OR IGNORE INTO provenance VALUES (?,?,?)", (round_id, source_id, row))
            self.db.execute("INSERT INTO ingestion_events(source_id,at,elapsed_seconds,inserted,duplicates,errors,skipped) VALUES (?,?,?,?,?,?,?)",
                            (source_id, utcnow(), time.perf_counter() - started, result["inserted"], result["duplicates"], result["errors"], result["skipped"]))
        return result

    def records(self, experiment_id):
        self.experiment(experiment_id)
        return [dict(r) for r in self.db.execute("""SELECT r.* FROM rounds r JOIN sessions s
          ON r.experiment_id=s.experiment_id AND r.session_id=s.session_id
          WHERE r.experiment_id=? ORDER BY s.ordinal,r.round_number""", (experiment_id,))]

    def provenance(self, round_id):
        return [dict(r) for r in self.db.execute("""SELECT s.id source_id,s.sha256,s.locator,s.ingested_at,p.source_row,s.format
          FROM provenance p JOIN sources s ON s.id=p.source_id WHERE p.round_id=? ORDER BY s.id,p.source_row""", (round_id,))]

    def progress(self, experiment_id):
        exp = self.experiment(experiment_id)
        sessions = self.db.execute("SELECT * FROM sessions WHERE experiment_id=? ORDER BY ordinal", (experiment_id,)).fetchall()
        coverage, total, expected, missing, prefix = [], 0, 0, 0, 0
        prefix_open = True
        known = bool(sessions) and all(s["expected_last_round"] is not None for s in sessions)
        for session in sessions:
            numbers = [r[0] for r in self.db.execute("SELECT round_number FROM rounds WHERE experiment_id=? AND session_id=? ORDER BY round_number",
                                                    (experiment_id, session["session_id"]))]
            end = session["expected_last_round"]
            inspected_end = end if end is not None else (numbers[-1] if numbers else session["first_round"] - 1)
            cursor, gaps = session["first_round"], []
            for number in numbers:
                if number > cursor:
                    gaps.append({"first": cursor, "last": number - 1, "count": number - cursor})
                cursor = number + 1
            if cursor <= inspected_end:
                gaps.append({"first": cursor, "last": inspected_end, "count": inspected_end - cursor + 1})
            count_expected = max(0, inspected_end - session["first_round"] + 1)
            count_missing = sum(g["count"] for g in gaps)
            if prefix_open:
                prefix += (gaps[0]["first"] - session["first_round"]) if gaps else len(numbers)
                if gaps or end is None:
                    prefix_open = False
            coverage.append({"session_id": session["session_id"], "first_round": session["first_round"],
                             "expected_last_round": end, "observed_rounds": len(numbers),
                             "missing_ranges": gaps, "bounds_evidence": session["bounds_evidence"]})
            total += len(numbers)
            expected += count_expected
            missing += count_missing
        errors = self.db.execute("SELECT COUNT(*) FROM issues i JOIN sources s ON s.id=i.source_id WHERE s.experiment_id=? AND i.resolved_note IS NULL", (experiment_id,)).fetchone()[0]
        all_errors = self.db.execute("SELECT COUNT(*) FROM issues i JOIN sources s ON s.id=i.source_id WHERE s.experiment_id=?", (experiment_id,)).fetchone()[0]
        elapsed = self.db.execute("SELECT COALESCE(SUM(e.elapsed_seconds),0) FROM ingestion_events e JOIN sources s ON s.id=e.source_id WHERE s.experiment_id=?", (experiment_id,)).fetchone()[0]
        complete = known and expected > 0 and missing == 0 and errors == 0
        return {"experiment_id": experiment_id, "evidence_kind": exp["evidence_kind"],
                "configuration_id": exp["configuration_id"], "completed_rounds": total,
                "completed_rounds_definition": "unique validated History-visible records; bonus finality not certified",
                "expected_rounds": expected if known else None, "missing_records": missing,
                "coverage_bounds_known": known, "data_completeness": total / expected if known and expected else None,
                "coverage_complete": complete, "unresolved_extraction_errors": errors, "historical_extraction_errors": all_errors,
                "elapsed_wall_seconds": max(0, (datetime.now(timezone.utc) - datetime.fromisoformat(exp["created_at"])).total_seconds()),
                "elapsed_ingestion_seconds": elapsed, "elapsed_gameplay_seconds": None,
                "verified_prefix_rounds": prefix, "target_spins": exp["target_spins"],
                "target_complete": complete and prefix >= exp["target_spins"], "sessions": coverage,
                "checkpoints": [{"spins": c, "reached": bool(known and errors == 0 and prefix >= c)} for c in CHECKPOINTS]}

    def validate(self, experiment_id):
        progress = self.progress(experiment_id)
        issues = [dict(r) for r in self.db.execute("SELECT i.* FROM issues i JOIN sources s ON s.id=i.source_id WHERE s.experiment_id=? ORDER BY i.id", (experiment_id,))]
        integrity = self.db.execute("PRAGMA integrity_check").fetchone()[0]
        foreign_keys = [tuple(r) for r in self.db.execute("PRAGMA foreign_key_check")]
        return {"valid_complete_sample": progress["coverage_complete"] and integrity == "ok" and not foreign_keys,
                "sqlite_integrity": integrity, "foreign_key_errors": foreign_keys, "progress": progress, "issues": issues}

    def resolve_issue(self, experiment_id, issue_id, note):
        nonempty(note, "resolution note")
        with self.db:
            cursor = self.db.execute("UPDATE issues SET resolved_note=? WHERE id=? AND source_id IN (SELECT id FROM sources WHERE experiment_id=?) AND resolved_note IS NULL",
                                     (utcnow() + " " + note, issue_id, experiment_id))
            if cursor.rowcount != 1:
                raise DataError("unknown or already resolved issue")
