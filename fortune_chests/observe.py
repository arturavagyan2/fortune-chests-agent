"""CLI entry point for local validation and authorized manual observation."""
import argparse
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import signal
import threading
import time
from urllib.parse import urlsplit

from .live import Authorization
from .models import DataError
from .observer import ObserverRunner, OperatorState, PlaywrightHistorySource, read_operator_state
from .replay import replay_manifest
from .store import Store


def launch_chrome(playwright, *, channel="chrome", headed=True):
    return playwright.chromium.launch(channel=channel, headless=not headed,
        chromium_sandbox=True, ignore_default_args=["--unsafely-disable-devtools-self-xss-warnings", "--enable-unsafe-swiftshader"])


@contextmanager
def fixture_server(html):
    payload = {"html": html, "status": 200}
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(payload["status"])
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(payload["html"].encode())
        def log_message(self, *_):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", payload
    finally:
        server.shutdown()
        server.server_close()
        worker.join()


def local_pilot(db_path, output, *, headed=True, channel="chrome"):
    from playwright.sync_api import sync_playwright
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    root = Path(__file__).resolve().parents[1]
    store = Store(db_path)
    try:
        replay_manifest(store, root / "evidence/replay.json")
        html = (root / "evidence/history-rounds-4-5.html").read_text()
        with fixture_server(html) as (base, _), sync_playwright() as p:
            browser = launch_chrome(p, channel=channel, headed=headed)
            try:
                page = browser.new_page()
                page.goto(base + "/historye/index.html")
                auth = Authorization(base, "local captured-HTML validation only", datetime.now(timezone.utc)+timedelta(hours=1))
                source = PlaywrightHistorySource(page, authorization=auth, allowed_origin=base, mode="local_fixture", refresh=True)
                runner = ObserverRunner(store, "stage1_observed", mode="local_fixture", min_interval_seconds=0,
                                        log_path=Path(output).with_suffix(".jsonl"))
                state = OperatorState("SESSION_A", "demo_loaded_9808_v1_1", "ready", 5, 5,
                                      "Local replay of actual captured window; Stage 1 main-ready/Statistics evidence; not a live settlement measurement")
                result = runner.run(source, lambda: state, max_polls=3)
                result["pilot_kind"] = "LOCAL_CAPTURE_REPLAY_NOT_LIVE_GAME"
                result["findings"] = ["Actual captured HTML reused; no new game results generated.",
                    "Ledger retains rounds 1,4,5; missing rounds 2,3 are not reconstructed.",
                    "Stops after detecting known gaps; game throughput and settled duration are unmeasured."]
                page.screenshot(path=str(Path(output).with_suffix(".png")))
            finally:
                browser.close()
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        Path(output).write_text(json.dumps(result, indent=2))
        return result
    finally:
        store.close()


def operator_mark(path, action, round_number, evidence):
    """Human workflow timer. Does not infer engine timing or initiate input."""
    path = Path(path)
    state = json.loads(path.read_text())
    if action == "start":
        state["phase"] = "in_progress"
        state["latest_paid_round"] = round_number
        state["started_round"] = round_number
        state["started_at_utc"] = datetime.now(timezone.utc).isoformat()
        state["started_monotonic"] = time.monotonic()
    elif action == "bonus":
        state["phase"] = "bonus"
        state["latest_paid_round"] = round_number
    elif action == "settled":
        state["phase"] = "ready"
        state["latest_paid_round"] = state["settled_through_round"] = round_number
        if state.get("started_round") == round_number and "started_monotonic" in state:
            duration = time.monotonic() - state["started_monotonic"]
            wall = (datetime.now(timezone.utc) - datetime.fromisoformat(state["started_at_utc"])).total_seconds()
            # Reject clock reboot/jump rather than inventing elapsed duration.
            if 0 < duration < 86400 and abs(wall-duration) < 2:
                state.setdefault("round_durations", {})[str(round_number)] = duration
    else:
        state["phase"] = "unknown"
    state["evidence"] = evidence
    allowed = {k: v for k, v in state.items() if k in OperatorState.__dataclass_fields__}
    OperatorState(**allowed).validate()
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(state, indent=2))
    temp.replace(path)
    return {"phase": state["phase"], "latest_paid_round": state["latest_paid_round"]}


def live_observe(config_path, operator_path, db_path, output, *, max_polls=10):
    """Attach only to an explicitly chosen isolated, local test-browser CDP port."""
    from playwright.sync_api import sync_playwright
    config = json.loads(Path(config_path).read_text())
    endpoint = urlsplit(config["cdp_endpoint"])
    if endpoint.scheme != "http" or endpoint.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise DataError("only explicitly supplied loopback test-browser CDP endpoints are supported")
    auth = Authorization(config["allowed_origin"], config["approval_reference"],
                         datetime.fromisoformat(config["valid_until"]), config.get("virtual_money_only", False))
    auth.require()
    store = Store(db_path)
    try:
        with sync_playwright() as p:
            browser = p.chromium.connect_over_cdp(config["cdp_endpoint"])
            pages = [page for context in browser.contexts for page in context.pages if page.url == config["history_url"]]
            if len(pages) != 1:
                raise DataError("the explicitly selected History page must already be open exactly once in the test browser")
            source = PlaywrightHistorySource(pages[0], authorization=auth, allowed_origin=config["allowed_origin"],
                refresh=config.get("refresh_history", False))
            runner = ObserverRunner(store, config["experiment_id"], session_map=config.get("session_map"),
                min_interval_seconds=config.get("min_interval_seconds", 10), log_path=config.get("log_path"))
            previous = {s: signal.signal(s, runner.request_stop) for s in (signal.SIGINT, signal.SIGTERM)}
            try:
                result = runner.run(source, lambda: read_operator_state(operator_path), max_polls=max_polls)
            finally:
                for sig, handler in previous.items():
                    signal.signal(sig, handler)
            Path(output).parent.mkdir(parents=True, exist_ok=True)
            Path(output).write_text(json.dumps(result, indent=2))
            # Do not close a browser owned by the operator. Context-manager exit
            # disconnects this Playwright client; manual browser remains open.
            return result
    finally:
        store.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Observation-only History adapter")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("local-pilot")
    p.add_argument("--db", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--headless", action="store_true")
    p.add_argument("--channel", default="chrome")
    p = sub.add_parser("observe-live")
    p.add_argument("--config", required=True)
    p.add_argument("--operator-state", required=True)
    p.add_argument("--db", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--max-polls", type=int, default=10)
    p = sub.add_parser("mark")
    p.add_argument("state_file")
    p.add_argument("action", choices=["start", "settled", "bonus", "unknown"])
    p.add_argument("--round", type=int, required=True)
    p.add_argument("--evidence", required=True)
    args = parser.parse_args(argv)
    if args.command == "local-pilot":
        result = local_pilot(args.db, args.output, headed=not args.headless, channel=args.channel)
    elif args.command == "observe-live":
        result = live_observe(args.config, args.operator_state, args.db, args.output, max_polls=args.max_polls)
    else:
        result = operator_mark(args.state_file, args.action, args.round, args.evidence)
    print(json.dumps(result, indent=2))
    return 2 if result.get("status") == "paused" else 0


if __name__ == "__main__":
    raise SystemExit(main())
