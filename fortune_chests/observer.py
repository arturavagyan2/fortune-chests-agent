"""Observation-only Playwright boundary, durable processing and operational metrics.

No spin, autoplay, bonus-selection or game-control actions exist in this module.
History finality is not inferred from stable HTML: an operator attestation is
required until a trustworthy provider settlement signal has been verified.
"""
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import fcntl
import hashlib
import json
from pathlib import Path
import statistics
import threading
import time
from urllib.parse import urlsplit
import uuid

from .history import parse_html
from .live import Authorization
from .models import DataError, integer, nonempty, validate_session_map
from .store import utcnow


class ObservationPaused(DataError):
    pass


def origin(url):
    parsed = urlsplit(url)
    if parsed.username or parsed.password or parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ObservationPaused("unsupported_page_origin")
    return f"{parsed.scheme}://{parsed.netloc}"


@dataclass(frozen=True)
class OperatorState:
    session_id: str
    configuration_id: str
    phase: str  # ready, in_progress, bonus, unknown
    latest_paid_round: int
    settled_through_round: int
    evidence: str
    round_durations: dict = field(default_factory=dict)

    def validate(self):
        nonempty(self.session_id, "session_id")
        nonempty(self.configuration_id, "configuration_id")
        nonempty(self.evidence, "settlement evidence")
        integer(self.latest_paid_round, "latest_paid_round")
        integer(self.settled_through_round, "settled_through_round")
        if self.phase not in ("ready", "in_progress", "bonus", "unknown"):
            raise DataError("unknown operator phase")
        if self.settled_through_round > self.latest_paid_round:
            raise DataError("settled round exceeds latest paid round")
        if self.phase == "ready" and self.latest_paid_round != self.settled_through_round:
            raise DataError("ready requires all paid rounds to be explicitly settled")
        if not isinstance(self.round_durations, dict):
            raise DataError("round_durations must be a mapping")
        for number, seconds in self.round_durations.items():
            if not str(number).isdigit() or not 1 <= int(number) <= self.settled_through_round:
                raise DataError("duration must refer to an explicitly settled paid round")
            if type(seconds) not in (float, int) or not 0 < seconds < 86400:
                raise DataError("invalid operator-bracketed duration")
        return self


def read_operator_state(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    allowed = set(OperatorState.__dataclass_fields__)
    return OperatorState(**{k: v for k, v in data.items() if k in allowed}).validate()


@dataclass(frozen=True)
class Snapshot:
    html: str
    state: OperatorState
    captured_at_utc: str
    extraction_seconds: float


class PlaywrightHistorySource:
    """Read one table from an existing Page. Does not navigate to a game.

    Explicit reload is optional because automatic History refresh is unverified.
    A refresh reloads the History page only, never the game frame.
    """
    def __init__(self, page, *, authorization: Authorization, allowed_origin,
                 allowed_path="/historye/index.html", refresh=False,
                 timeout_ms=15000, stability_seconds=.1, mode="live"):
        authorization.require()
        if mode not in ("live", "local_fixture"):
            raise DataError("invalid observation mode")
        if origin(allowed_origin) != allowed_origin:
            raise DataError("allowed_origin must be an exact origin without a path")
        if origin(authorization.environment) != allowed_origin:
            raise DataError("authorization environment must match the History origin")
        if mode == "local_fixture" and urlsplit(allowed_origin).hostname not in ("127.0.0.1", "localhost", "::1"):
            raise DataError("local fixtures must use loopback")
        if mode == "live" and urlsplit(allowed_origin).scheme != "https":
            raise DataError("live observation requires HTTPS")
        self.page, self.authorization = page, authorization
        self.allowed_origin, self.allowed_path = allowed_origin, allowed_path
        self.refresh, self.timeout_ms, self.stability_seconds, self.mode = refresh, timeout_ms, stability_seconds, mode
        self.blocked_status = None
        page.on("response", self._response)

    def _response(self, response):
        try:
            if origin(response.url) == self.allowed_origin and response.status in (401, 403, 429):
                self.blocked_status = response.status
        except DataError:
            pass

    def _guard(self):
        self.authorization.require()
        if self.blocked_status:
            raise ObservationPaused(f"provider_http_{self.blocked_status}; no automatic retry")
        if origin(self.page.url) != self.allowed_origin or urlsplit(self.page.url).path != self.allowed_path:
            raise ObservationPaused("history_page_origin_or_path_changed")

    def capture(self, state):
        state.validate()
        self._guard()
        started = time.perf_counter()
        if self.refresh:
            self.page.reload(wait_until="domcontentloaded", timeout=self.timeout_ms)
            self._guard()
        table = self.page.locator("table#table")
        if table.count() > 1:
            raise ObservationPaused("multiple_history_tables")
        table.wait_for(state="visible", timeout=self.timeout_ms)
        first = table.evaluate("element => element.outerHTML")
        self.page.wait_for_timeout(self.stability_seconds * 1000)
        second = table.evaluate("element => element.outerHTML")
        self._guard()
        if first != second:
            raise ObservationPaused("history_changed_during_capture")
        return Snapshot(second, state, utcnow(), time.perf_counter() - started)


OPS_SCHEMA = """
CREATE TABLE IF NOT EXISTS observer_runs (
 id TEXT PRIMARY KEY, experiment_id TEXT NOT NULL REFERENCES experiments(id),
 stream TEXT NOT NULL, mode TEXT NOT NULL, started_at TEXT NOT NULL,
 ended_at TEXT, active_seconds REAL NOT NULL DEFAULT 0, status TEXT NOT NULL,
 baseline_records INTEGER NOT NULL, min_interval_seconds REAL NOT NULL);
CREATE TABLE IF NOT EXISTS observer_captures (
 id INTEGER PRIMARY KEY, run_id TEXT NOT NULL REFERENCES observer_runs(id),
 source_id INTEGER NOT NULL REFERENCES sources(id), state_json TEXT NOT NULL,
 captured_at TEXT NOT NULL, extraction_seconds REAL NOT NULL,
 processing_seconds REAL, status TEXT NOT NULL, outcome_json TEXT);
CREATE TABLE IF NOT EXISTS observer_events (
 id INTEGER PRIMARY KEY, run_id TEXT NOT NULL REFERENCES observer_runs(id),
 at TEXT NOT NULL, event TEXT NOT NULL, details_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS observer_deferrals (
 run_id TEXT NOT NULL, session_id TEXT NOT NULL, issue_id INTEGER NOT NULL REFERENCES issues(id),
 through_round INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS observer_timings (
 experiment_id TEXT NOT NULL, session_id TEXT NOT NULL, round_number INTEGER NOT NULL,
 seconds REAL NOT NULL, mode TEXT NOT NULL, basis TEXT NOT NULL,
 PRIMARY KEY(experiment_id,session_id,round_number));
CREATE TABLE IF NOT EXISTS observer_pacing (
 experiment_id TEXT NOT NULL, stream TEXT NOT NULL, last_attempt_at TEXT NOT NULL,
 PRIMARY KEY(experiment_id,stream));
"""


class ObserverRunner:
    def __init__(self, store, experiment_id, *, stream="history", mode="live",
                 session_map=None, min_interval_seconds=10, log_path=None):
        if mode not in ("live", "local_fixture"):
            raise DataError("invalid mode")
        if not isinstance(min_interval_seconds, (int, float)) or not 0 <= min_interval_seconds <= 86400:
            raise DataError("invalid polling interval")
        if mode == "live" and min_interval_seconds < 5:
            raise DataError("live interval must be at least five seconds and respect the approved rate")
        self.store, self.experiment_id, self.stream, self.mode = store, experiment_id, stream, mode
        self.exp = store.experiment(experiment_id)
        if mode == "live" and self.exp["evidence_kind"] != "observed":
            raise DataError("live runs require an observed experiment")
        self.mapping = validate_session_map(session_map)
        self.interval = min_interval_seconds
        self.log_path = Path(log_path) if log_path else None
        self.stop_event = threading.Event()
        self.db = store.db
        self.db.executescript(OPS_SCHEMA)
        # Resuming uses committed captures, not a volatile browser cursor.
        self.run_id = uuid.uuid4().hex
        with self.db:
            self.db.execute("INSERT INTO observer_runs(id,experiment_id,stream,mode,started_at,status,baseline_records,min_interval_seconds) VALUES (?,?,?,?,?,'running',?,?)",
                            (self.run_id, experiment_id, stream, mode, utcnow(), len(store.records(experiment_id)), self.interval))
        self.event("run_started", {"mode": mode, "min_interval_seconds": self.interval})

    def event(self, event, details):
        # Log only controlled diagnostics and pseudonymous counters, never page
        # URLs, signed tokens, HTML or raw exception messages.
        payload = {"run_id": self.run_id, "at": utcnow(), "event": event, **details}
        with self.db:
            self.db.execute("INSERT INTO observer_events(run_id,at,event,details_json) VALUES (?,?,?,?)",
                            (self.run_id, payload["at"], event, json.dumps(details, sort_keys=True)))
        if self.log_path:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a", encoding="utf-8") as out:
                out.write(json.dumps(payload, sort_keys=True) + "\n")

    def _raw_source(self, html, state, locator, format="html"):
        context = json.dumps({"observer_raw": True, "session_map": self.mapping}, sort_keys=True)
        sha = hashlib.sha256(html.encode()).hexdigest()
        self.db.execute("INSERT OR IGNORE INTO sources(experiment_id,sha256,format,context_json,locator,ingested_at,content) VALUES (?,?,?,?,?,?,?)",
                        (self.experiment_id, sha, format, context, locator, utcnow(), html))
        return self.db.execute("SELECT id FROM sources WHERE experiment_id=? AND sha256=? AND format=? AND context_json=?",
                               (self.experiment_id, sha, format, context)).fetchone()[0]

    def _issue(self, source_id, message):
        cursor = self.db.execute("INSERT INTO issues(source_id,message) VALUES (?,?)", (source_id, message))
        return cursor.lastrowid

    def _state_check(self, state):
        state.validate()
        if state.configuration_id != self.exp["configuration_id"]:
            raise ObservationPaused("configuration_changed; register a separate experiment")
        session = self.db.execute("SELECT * FROM sessions WHERE experiment_id=? AND session_id=?", (self.experiment_id, state.session_id)).fetchone()
        if session is None:
            raise ObservationPaused("session_changed; explicit declaration required")
        if state.latest_paid_round and state.latest_paid_round < session["first_round"]:
            raise ObservationPaused("round_counter_precedes_declared_start")
        return session

    def accept(self, snapshot):
        state = snapshot.state
        self._state_check(state)
        with self.db:
            sid = self._raw_source(snapshot.html, state, "observer_raw_capture")
            cursor = self.db.execute("INSERT INTO observer_captures(run_id,source_id,state_json,captured_at,extraction_seconds,status) VALUES (?,?,?,?,?,'processing')",
                                     (self.run_id, sid, json.dumps(asdict(state)), snapshot.captured_at_utc, snapshot.extraction_seconds))
            capture_id = cursor.lastrowid
        return self._process(capture_id)

    def _advance_bounds(self, state):
        session = self._state_check(state)
        if state.latest_paid_round > (session["expected_last_round"] or 0):
            self.store.declare_session(self.experiment_id, state.session_id, first_round=session["first_round"],
                expected_last_round=state.latest_paid_round, bounds_evidence="Operator counter attestation; see observer evidence")

    def _state_event(self, state, status, reason):
        """Persist actual operator metadata, never a fabricated HTML result."""
        payload = json.dumps({"operator_state": asdict(state), "reason": reason}, sort_keys=True)
        outcome = {"inserted": 0, "duplicates": 0, "errors": int(status == "error"), "deferred": 0}
        with self.db:
            source_id = self._raw_source(payload, state, "observer_operator_metadata", format="json")
            issue_id = self._issue(source_id, "observer " + status + ": " + reason)
            if status == "deferred":
                self.db.execute("INSERT INTO observer_deferrals VALUES (?,?,?,?)", (self.run_id, state.session_id, issue_id, state.latest_paid_round))
            self.db.execute("INSERT INTO observer_captures(run_id,source_id,state_json,captured_at,extraction_seconds,processing_seconds,status,outcome_json) VALUES (?,?,?,?,0,0,?,?)",
                (self.run_id, source_id, json.dumps(asdict(state)), utcnow(), status, json.dumps(outcome)))
        self.event("operator_" + status, {"phase": state.phase, "latest_paid_round": state.latest_paid_round})

    def _invalid_state_event(self):
        # An unreadable operator file must also invalidate a previously complete
        # sample. Preserve controlled failure metadata without inventing a state.
        with self.db:
            source_id = self._raw_source('{"observer_failure":"operator_state_unavailable_or_invalid"}', None,
                                         "observer_failure_metadata", format="json")
            self._issue(source_id, "operator_state_unavailable_or_invalid; explicit review required")
            self.db.execute("INSERT INTO observer_captures(run_id,source_id,state_json,captured_at,extraction_seconds,processing_seconds,status,outcome_json) VALUES (?,?,?, ?,0,0,'error',?)",
                (self.run_id, source_id, '{}', utcnow(), json.dumps({"inserted":0,"duplicates":0,"errors":1,"deferred":0})))

    def _process(self, capture_id):
        started = time.perf_counter()
        capture = self.db.execute("SELECT c.*,s.content FROM observer_captures c JOIN sources s ON s.id=c.source_id WHERE c.id=?", (capture_id,)).fetchone()
        state = OperatorState(**json.loads(capture["state_json"])).validate()
        session = self._state_check(state)
        if state.latest_paid_round > (session["expected_last_round"] or 0):
            self.store.declare_session(self.experiment_id, state.session_id, first_round=session["first_round"],
                                      expected_last_round=state.latest_paid_round,
                                      bounds_evidence="Operator counter attestation; see observer capture and its evidence field")
        outcome = {"inserted": 0, "duplicates": 0, "errors": 0, "deferred": 0}
        try:
            parsed = parse_html(capture["content"], game=self.exp["game"], session_map=self.mapping)
            if parsed.issues or not parsed.records:
                raise ObservationPaused("incomplete_or_unexpected_history_records")
            # The verified History UI can include rows for other games. The
            # parser excludes those by exact game name while preserving the raw
            # table. Never filter unexpected sessions of the selected game.
            outcome["ignored_other_game_rows"] = parsed.skipped_rows
            if any(s.session_id != state.session_id or s.round_number > state.latest_paid_round for s, _ in parsed.records):
                raise ObservationPaused("history_session_or_counter_mismatch")
            if state.phase != "ready":
                with self.db:
                    issue = self._issue(capture["source_id"], f"observer deferred: phase={state.phase}, awaiting explicit settlement")
                    self.db.execute("INSERT INTO observer_deferrals VALUES (?,?,?,?)", (self.run_id, state.session_id, issue, state.latest_paid_round))
                outcome["deferred"] = len(parsed.records)
                status = "deferred"
            else:
                # Reuse the original parser/ledger. Normalized JSON is an exact
                # projection of parsed rows, not a reconstructed game outcome.
                rows = [{**spin.to_dict(), "configuration_id": self.exp["configuration_id"]} for spin, _ in parsed.records]
                ingested = self.store.ingest_text(self.experiment_id, json.dumps(rows),
                    locator=f"normalized_from_observer_capture:{capture_id};raw_source:{capture['source_id']}",
                    format="json", evidence_kind=self.exp["evidence_kind"])
                outcome.update({k: ingested[k] for k in ("inserted", "duplicates", "errors")})
                status = "error" if outcome["errors"] else "committed"
                if not outcome["errors"]:
                    with self.db:
                        # Only automatically resolve known phase deferrals. Other
                        # parse/conflict/session issues require explicit review.
                        self.db.execute("""UPDATE issues SET resolved_note=? WHERE resolved_note IS NULL AND id IN (
                          SELECT d.issue_id FROM observer_deferrals d JOIN observer_runs r ON r.id=d.run_id
                          WHERE r.experiment_id=? AND d.session_id=? AND d.through_round<=?)""",
                          ("Explicit operator settlement confirmed in capture " + str(capture_id), self.experiment_id, state.session_id, state.settled_through_round))
                        for number, seconds in state.round_durations.items():
                            exists = self.db.execute("SELECT 1 FROM rounds WHERE experiment_id=? AND session_id=? AND round_number=?", (self.experiment_id, state.session_id, int(number))).fetchone()
                            if exists:
                                self.db.execute("INSERT OR IGNORE INTO observer_timings VALUES (?,?,?,?,?,?)", (self.experiment_id, state.session_id, int(number), seconds, self.mode, "operator_bracketed; includes human confirmation latency"))
        except DataError as exc:
            with self.db:
                self._issue(capture["source_id"], "observer capture rejected: " + str(exc))
            outcome["errors"], status = 1, "error"
        with self.db:
            self.db.execute("UPDATE observer_captures SET processing_seconds=?,status=?,outcome_json=? WHERE id=?", (time.perf_counter()-started, status, json.dumps(outcome), capture_id))
        self.event("capture_" + status, {"capture_id": capture_id, **outcome})
        return {"capture_id": capture_id, "status": status, **outcome}

    def recover(self):
        pending = self.db.execute("""SELECT c.id FROM observer_captures c JOIN observer_runs r ON r.id=c.run_id
           WHERE r.experiment_id=? AND r.stream=? AND c.status='processing' ORDER BY c.id""", (self.experiment_id, self.stream)).fetchall()
        return [self._process(row[0]) for row in pending]

    def request_stop(self, *_):
        self.stop_event.set()

    def run(self, source, state_provider, *, max_polls=10):
        path = self.db.execute("PRAGMA database_list").fetchone()[2]
        if not path:
            raise DataError("observation runs require a persistent SQLite file")
        with open(path + ".observer.lock", "a") as lease:
            try:
                fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                with self.db:
                    self.db.execute("UPDATE observer_runs SET status='paused',ended_at=? WHERE id=?", (utcnow(), self.run_id))
                self.event("paused", {"reason": "another_observer_holds_database_lock"})
                return self.metrics()
            try:
                with self.db:
                    self.db.execute("UPDATE observer_runs SET status='abandoned',ended_at=? WHERE experiment_id=? AND stream=? AND status='running' AND id<>?", (utcnow(), self.experiment_id, self.stream, self.run_id))
                return self._run(source, state_provider, max_polls=max_polls)
            finally:
                fcntl.flock(lease, fcntl.LOCK_UN)

    def _run(self, source, state_provider, *, max_polls=10):
        integer(max_polls, "max_polls", 1)
        if self.mode == "live" and getattr(source, "mode", None) != "live":
            raise DataError("live metrics require a live source")
        started = time.perf_counter()
        status, polls, state = "stopped", 0, None
        try:
            recovered = self.recover()
            if any(row["errors"] for row in recovered):
                raise ObservationPaused("recovered_capture_rejected; review before resuming")
            while polls < max_polls and not self.stop_event.is_set():
                pacing = self.db.execute("SELECT last_attempt_at FROM observer_pacing WHERE experiment_id=? AND stream=?", (self.experiment_id, self.stream)).fetchone()
                if pacing:
                    age = (datetime.now(timezone.utc)-datetime.fromisoformat(pacing[0])).total_seconds()
                    if self.stop_event.wait(max(0, self.interval-age)):
                        break
                state = None
                try:
                    state = state_provider().validate()
                except Exception:
                    self._invalid_state_event()
                    raise
                try:
                    self._state_check(state)
                except DataError as exc:
                    self._state_event(state, "error", str(exc))
                    raise
                self._advance_bounds(state)
                with self.db:
                    self.db.execute("INSERT OR REPLACE INTO observer_pacing VALUES (?,?,?)", (self.experiment_id, self.stream, utcnow()))
                polls += 1
                if state.phase != "ready":
                    self._state_event(state, "deferred", "phase=" + state.phase + "; explicit settlement pending")
                    continue
                try:
                    snapshot = source.capture(state)
                except Exception as exc:
                    self._state_event(state, "error", "capture_failed:" + type(exc).__name__)
                    raise
                if state_provider() != state:
                    self._state_event(state, "error", "operator_state_changed_during_capture")
                    raise ObservationPaused("operator_state_changed_during_capture")
                outcome = self.accept(snapshot)
                if outcome["errors"]:
                    raise ObservationPaused("capture_rejected; inspect issues before resuming")
                progress = self.store.progress(self.experiment_id)
                self.event("progress", {"completed_rounds": progress["completed_rounds"], "missing_records": progress["missing_records"], "checkpoints": progress["checkpoints"]})
                if progress["missing_records"]:
                    raise ObservationPaused("missing_rounds; stop manual spins and inspect coverage")
        except KeyboardInterrupt:
            self.request_stop()
        except Exception as exc:
            status = "paused"
            self.event("paused", {"error_type": type(exc).__name__, "reason": str(exc) if isinstance(exc, DataError) else "browser_or_io_error; inspect local diagnostics"})
        finally:
            if self.stop_event.is_set():
                status = "interrupted"
            with self.db:
                self.db.execute("UPDATE observer_runs SET ended_at=?,active_seconds=?,status=? WHERE id=?", (utcnow(), time.perf_counter()-started, status, self.run_id))
            self.event("run_" + status, {"polls": polls})
        return self.metrics()

    def metrics(self):
        run = dict(self.db.execute("SELECT * FROM observer_runs WHERE id=?", (self.run_id,)).fetchone())
        captures = [dict(r) for r in self.db.execute("SELECT * FROM observer_captures WHERE run_id=? ORDER BY id", (self.run_id,))]
        latencies = [r["extraction_seconds"] for r in captures if r["extraction_seconds"] > 0]
        outcomes = [json.loads(r["outcome_json"]) for r in captures if r["outcome_json"]]
        unique = max(0, len(self.store.records(self.experiment_id)) - run["baseline_records"])
        elapsed = run["active_seconds"]
        timings = [r[0] for r in self.db.execute("SELECT seconds FROM observer_timings WHERE experiment_id=? AND mode=?", (self.experiment_id, self.mode))]
        progress = self.store.progress(self.experiment_id)
        remaining = max(0, self.exp["target_spins"] - progress["completed_rounds"])
        rate = unique / elapsed if elapsed > 0 else None
        eta_ok = (self.mode == "live" and run["status"] == "stopped" and unique >= 3 and
                  progress["coverage_complete"] and len(timings) >= 3 and rate and not any(r["status"] != "committed" for r in captures))
        return {"run_id": self.run_id, "mode": self.mode, "status": run["status"],
                "capture_count": len(captures), "unique_records_added": unique,
                "duplicate_records": sum(r["duplicates"] for r in outcomes),
                "capture_errors": sum(r["errors"] for r in outcomes),
                "ignored_other_game_rows": sum(r.get("ignored_other_game_rows", 0) for r in outcomes),
                "deferred_records": sum(r["deferred"] for r in outcomes),
                "deferred_observations": sum(r["status"] == "deferred" for r in captures),
                "active_observation_seconds": elapsed, "records_per_second_observed": rate,
                "extraction_latency_seconds_mean": statistics.mean(latencies) if latencies else None,
                "extraction_latency_seconds_max": max(latencies) if latencies else None,
                "processing_seconds_mean": statistics.mean([r["processing_seconds"] for r in captures if r["processing_seconds"] is not None]) if any(r["processing_seconds"] is not None for r in captures) else None,
                "average_settled_round_duration_seconds": statistics.mean(timings) if self.mode == "live" and timings else None,
                "duration_basis": "operator-bracketed intervals, not measured game-engine animation time",
                "timed_rounds": len(timings) if self.mode == "live" else 0,
                "estimated_remaining_seconds": remaining / rate if eta_ok else None,
                "eta_basis": "conditional extrapolation of this live manual workflow; not autonomous throughput" if eta_ok else "withheld: fixture mode, incomplete coverage, inadequate live samples, deferral or paused run",
                "progress": progress}
