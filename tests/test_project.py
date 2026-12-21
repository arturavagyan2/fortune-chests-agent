"""Synthetic inputs are test-only. The evidence directory contains actual captures."""
import csv
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from fortune_chests.agent import AgentTools
from fortune_chests.history import parse_html, parse_json
from fortune_chests.live import Authorization, AuthorizedLiveSource, Capture
from fortune_chests.models import DataError, IncompleteDataError, Spin, money_minor
from fortune_chests.replay import replay_manifest
from fortune_chests.reporting import export_records, report
from fortune_chests.statistics import analyze
from fortune_chests.store import CHECKPOINTS, Store


ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"


def synthetic_rows(numbers, *, session="TEST_SESSION", wager=100, payouts=None):
    """Artificial test data; never asserted to be Fortune Chests observations."""
    payouts = payouts or [0] * len(numbers)
    return [{"configuration_id": "test_fixture", "game": "Fortune Chests", "session_alias": session,
             "round_number": number, "currency": "EUR", "wager_minor": wager,
             "payout_minor": payout, "time_display_raw": f"synthetic round {number}"}
            for number, payout in zip(numbers, payouts)]


class MoneyTests(unittest.TestCase):
    def test_verified_comma_amounts(self):
        for raw, expected in [("0,05\xa0€", 5), ("0,2 €", 20), ("1.234,56 EUR", 123456),
                              ("€ 1\u202f234,56", 123456), ("0,00 €", 0), ("12 €", 1200)]:
            self.assertEqual(money_minor(raw), expected)

    def test_explicit_dot_locale(self):
        self.assertEqual(money_minor("€1,234.56", decimal_separator="."), 123456)

    def test_reject_ambiguous_or_invalid_amounts(self):
        for raw in ["1,234", "1.23,45", "-1,00", "NaN", "1,005", "$1,00", "€1,00EUR", "1.234 567,89"]:
            with self.subTest(raw=raw), self.assertRaises(DataError):
                money_minor(raw)

    def test_bool_and_out_of_range_integer_rejected(self):
        for value in [True, 1.5, 2**64]:
            with self.assertRaises(DataError):
                Spin("Fortune Chests", "S", value, "EUR", 5, 0, "raw")


class ParserTests(unittest.TestCase):
    def test_actual_merged_capture(self):
        parsed = parse_html((EVIDENCE / "history-rounds-4-5.html").read_text())
        self.assertEqual(parsed.issues, [])
        self.assertEqual([r.round_number for r, _ in parsed.records], [5, 4])
        self.assertEqual([r.session_id for r, _ in parsed.records], ["SESSION_A"] * 2)
        self.assertEqual([r.wager_minor for r, _ in parsed.records], [5, 5])

    def test_abbreviated_session_needs_mapping(self):
        text = (EVIDENCE / "history-rounds-4-5.html").read_text().replace("SESSION_A", "ABC…")
        self.assertEqual(len(parse_html(text).issues), 2)
        self.assertEqual(len(parse_html(text, session_map={"ABC…": "FULL_ID"}).records), 2)

    def test_reject_truncated_table_and_invalid_span(self):
        text = (EVIDENCE / "history-rounds-4-5.html").read_text()
        for bad in [text[:-8], text.replace('rowspan="2"', 'rowspan="0"'), text.replace('rowspan="2"', 'rowspan="8"')]:
            with self.assertRaises(DataError):
                parse_html(bad)

    def test_malformed_row_is_reported_without_inventing_cells(self):
        text = (EVIDENCE / "history-rounds-4-5.html").read_text().replace("<td>4</td>", "")
        parsed = parse_html(text)
        self.assertEqual(len(parsed.records), 1)
        self.assertEqual(len(parsed.issues), 1)

    def test_unrelated_table_does_not_match(self):
        with self.assertRaises(DataError):
            parse_html("<table><tr><td>hello</td></tr></table>")

    def test_invalid_session_map_is_rejected(self):
        for mapping in [[], {"short": 123}, {"short": ""}]:
            with self.assertRaises(DataError):
                parse_html((EVIDENCE / "history-rounds-4-5.html").read_text(), session_map=mapping)

    def test_json_configuration_and_integer_validation(self):
        rows = synthetic_rows([1, 2])
        rows[0]["configuration_id"] = "different"
        rows[1]["wager_minor"] = 5.0
        parsed = parse_json(json.dumps(rows), configuration_id="test_fixture")
        self.assertEqual(len(parsed.records), 0)
        self.assertEqual(len(parsed.issues), 2)


class StoreCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "ledger.sqlite"
        self.store = Store(self.path)
        self.store.create_experiment("test", configuration_id="test_fixture", evidence_kind="synthetic")

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def declare(self, end, session="TEST_SESSION", first=1):
        self.store.declare_session("test", session, first_round=first, expected_last_round=end,
                                   bounds_evidence="SYNTHETIC test bounds")

    def ingest(self, rows, locator="SYNTHETIC test fixture"):
        return self.store.ingest_text("test", json.dumps(rows), locator=locator, format="json", evidence_kind="synthetic")


class LedgerTests(StoreCase):
    def test_repeated_snapshot_and_source_provenance(self):
        self.declare(2)
        rows = synthetic_rows([1, 2])
        self.assertEqual(self.ingest(rows)["inserted"], 2)
        self.assertEqual(self.ingest(rows)["duplicates"], 2)
        self.assertEqual(len(self.store.records("test")), 2)
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM sources").fetchone()[0], 1)
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM ingestion_events").fetchone()[0], 2)
        self.assertTrue(self.store.provenance(self.store.records("test")[0]["id"])[0]["sha256"])

    def test_missing_rounds_and_incremental_repair(self):
        self.declare(5)
        self.ingest(synthetic_rows([1, 4, 5]))
        progress = self.store.progress("test")
        self.assertEqual(progress["missing_records"], 2)
        self.assertEqual(progress["data_completeness"], .6)
        self.assertEqual(progress["verified_prefix_rounds"], 1)
        self.assertEqual(progress["sessions"][0]["missing_ranges"], [{"first": 2, "last": 3, "count": 2}])
        self.ingest(synthetic_rows([2, 3]))
        self.assertTrue(self.store.progress("test")["coverage_complete"])

    def test_session_change_requires_declaration(self):
        self.declare(1)
        self.ingest(synthetic_rows([1]))
        rejected = self.ingest(synthetic_rows([1], session="SESSION_B"))
        self.assertEqual(rejected["errors"], 1)
        self.declare(1, session="SESSION_B")
        self.assertEqual(self.ingest(synthetic_rows([1], session="SESSION_B"))["inserted"], 1)
        self.assertEqual(len(self.store.records("test")), 2)
        self.assertEqual(self.store.progress("test")["unresolved_extraction_errors"], 1)

    def test_conflicting_duplicates_cannot_overwrite(self):
        self.declare(1)
        self.ingest(synthetic_rows([1], payouts=[100]))
        result = self.ingest(synthetic_rows([1], payouts=[999]))
        self.assertEqual(result["errors"], 1)
        self.assertEqual(self.store.records("test")[0]["payout_minor"], 100)
        self.assertFalse(self.store.validate("test")["valid_complete_sample"])

    def test_unknown_bounds_are_not_complete(self):
        self.declare(None)
        self.ingest(synthetic_rows([1]))
        p = self.store.progress("test")
        self.assertFalse(p["coverage_bounds_known"])
        self.assertIsNone(p["data_completeness"])
        self.assertFalse(p["coverage_complete"])

    def test_expected_start_is_explicit_and_trailing_gaps_count(self):
        self.declare(12, first=10)
        self.ingest(synthetic_rows([10]))
        self.assertEqual(self.store.progress("test")["missing_records"], 2)

    def test_observed_synthetic_cannot_mix(self):
        with self.assertRaises(DataError):
            self.store.ingest_text("test", "[]", locator="not observed", format="json", evidence_kind="observed")

    def test_sqlite_reopen_retains_ledger(self):
        self.declare(1)
        self.ingest(synthetic_rows([1]))
        self.store.close()
        self.store = Store(self.path)
        self.assertEqual(len(self.store.records("test")), 1)
        self.assertEqual(self.store.db.execute("PRAGMA foreign_keys").fetchone()[0], 1)

    def test_corrupt_capture_is_preserved_and_error_tracked(self):
        result = self.store.ingest_text("test", "broken", locator="SYNTHETIC malformed", format="json", evidence_kind="synthetic")
        self.assertEqual(result["errors"], 1)
        self.assertEqual(self.store.db.execute("SELECT content FROM sources").fetchone()[0], "broken")

    def test_issue_resolution_requires_explicit_note(self):
        self.declare(1)
        self.ingest(synthetic_rows([1]))
        self.ingest(synthetic_rows([2]))
        issue_id = self.store.validate("test")["issues"][0]["id"]
        with self.assertRaises(DataError):
            self.store.resolve_issue("test", issue_id, "")
        self.store.resolve_issue("test", issue_id, "Synthetic boundary test reviewed; round 2 is outside this declared scope.")
        self.assertTrue(self.store.validate("test")["valid_complete_sample"])
        self.assertEqual(self.store.progress("test")["historical_extraction_errors"], 1)

    def test_boundaries_cannot_be_shrunk(self):
        self.declare(10)
        with self.assertRaises(DataError):
            self.declare(5)

    def test_checkpoints_require_contiguous_prefix(self):
        self.declare(20000)
        self.ingest(synthetic_rows(list(range(2, 202))))
        self.assertFalse(self.store.progress("test")["checkpoints"][0]["reached"])
        self.ingest(synthetic_rows([1]))
        self.assertTrue(self.store.progress("test")["checkpoints"][0]["reached"])
        self.assertFalse(self.store.progress("test")["target_complete"])

    def test_all_requested_checkpoints(self):
        self.declare(20000)
        previous = 0
        for checkpoint in CHECKPOINTS:
            self.ingest(synthetic_rows(list(range(previous + 1, checkpoint + 1))))
            p = self.store.progress("test")
            self.assertEqual(p["completed_rounds"], checkpoint)
            self.assertTrue(next(c for c in p["checkpoints"] if c["spins"] == checkpoint)["reached"])
            previous = checkpoint
        self.assertTrue(self.store.progress("test")["target_complete"])


class StatisticsTests(StoreCase):
    def test_hand_calculated_complete_synthetic_sample(self):
        self.declare(3)
        self.ingest(synthetic_rows([1, 2, 3], payouts=[0, 100, 300]))
        stats = analyze(self.store, "test")
        self.assertEqual(stats["total_wagered_minor"], 300)
        self.assertEqual(stats["total_payout_minor"], 400)
        self.assertEqual(stats["net_profit_minor"], 100)
        self.assertAlmostEqual(float(stats["empirical_rtp_percent"]), 400/3)
        self.assertAlmostEqual(float(stats["net_return_per_100_wagered"]), 100/3)
        self.assertAlmostEqual(float(stats["hit_rate"]), 2/3)
        self.assertAlmostEqual(float(stats["profitable_spin_rate"]), 1/3)
        self.assertAlmostEqual(stats["sample_stddev_payout_multiple"], (7/3)**.5)
        self.assertEqual(stats["maximum_drawdown_minor"], 100)
        self.assertEqual([r["observed_cumulative_profit_minor"] for r in stats["cumulative_path"]], [-100, -100, 100])
        self.assertEqual(sum(stats["payout_multiple_distribution"].values()), 3)
        self.assertIn("SYNTHETIC", " ".join(stats["warnings"]))

    def test_variable_wagers_use_ratio_of_sums(self):
        self.declare(2)
        rows = synthetic_rows([1, 2], payouts=[0, 400])
        rows[1]["wager_minor"] = 200
        self.ingest(rows)
        self.assertAlmostEqual(float(analyze(self.store, "test")["empirical_rtp_percent"]), 400/3)

    def test_incomplete_refused_by_default_and_ci_suppressed(self):
        self.declare(3)
        self.ingest(synthetic_rows([1, 3]))
        with self.assertRaises(IncompleteDataError):
            analyze(self.store, "test")
        self.assertEqual(report(self.store, "test")["status"], "blocked_incomplete_data")
        stats = analyze(self.store, "test", allow_incomplete=True, assume_iid=True)
        self.assertEqual(stats["scope"], "observed_subset_only")
        self.assertIsNone(stats["maximum_drawdown_minor"])
        self.assertIsNone(stats["confidence_intervals"]["rtp_percent"])
        self.assertTrue(stats["cumulative_path"][1]["gap_before"])

    def test_deterministic_bootstrap_and_rate_intervals(self):
        self.declare(40)
        self.ingest(synthetic_rows(list(range(1, 41)), payouts=[0, 100, 50, 250]*10))
        a = analyze(self.store, "test", assume_iid=True, resamples=200, seed=17)
        b = analyze(self.store, "test", assume_iid=True, resamples=200, seed=17)
        self.assertEqual(a["confidence_intervals"], b["confidence_intervals"])
        low, high = a["confidence_intervals"]["rtp_percent"]
        self.assertLess(low, 100)
        self.assertGreater(high, 100)
        self.assertLess(a["confidence_intervals"]["hit_rate"][0], .75)
        self.assertIsNone(analyze(self.store, "test")["confidence_intervals"]["rtp_percent"])

    def test_zero_only_returns_do_not_produce_false_certainty(self):
        self.declare(40)
        self.ingest(synthetic_rows(list(range(1, 41))))
        ci = analyze(self.store, "test", assume_iid=True)["confidence_intervals"]
        self.assertIsNone(ci["rtp_percent"])
        self.assertIn("rare", ci["suppression_reason"])

    def test_empty_sample_has_no_ratios_or_stddev(self):
        result = analyze(self.store, "test", allow_incomplete=True)
        for key in ("empirical_rtp_percent", "hit_rate", "sample_stddev_payout_multiple", "maximum_drawdown_minor"):
            self.assertIsNone(result[key])

    def test_invalid_boolean_options_not_silently_truthy(self):
        with self.assertRaises(DataError):
            analyze(self.store, "test", allow_incomplete="false")

    def test_distribution_boundaries_and_benchmark_path(self):
        self.declare(7)
        self.ingest(synthetic_rows(list(range(1, 8)), payouts=[0, 50, 100, 200, 500, 2000, 10000]))
        stats = analyze(self.store, "test")
        self.assertTrue(all(count == 1 for count in stats["payout_multiple_distribution"].values()))
        self.assertEqual(stats["cumulative_path"][-1]["cumulative_rtp_percent"], stats["empirical_rtp_percent"])
        self.assertEqual(stats["cumulative_path"][-1]["benchmark_gap_percentage_points"], stats["benchmark_gap_percentage_points"])


class IntegrationTests(StoreCase):
    def test_actual_offline_replay_and_repeat(self):
        result = replay_manifest(self.store, EVIDENCE / "replay.json")
        self.assertEqual([r["inserted"] for r in result["ingestions"]], [2, 1])
        p = result["progress"]
        self.assertEqual((p["completed_rounds"], p["missing_records"]), (3, 2))
        self.assertEqual(replay_manifest(self.store, EVIDENCE / "replay.json")["ingestions"][0]["duplicates"], 2)
        self.assertEqual(report(self.store, "stage1_observed")["status"], "blocked_incomplete_data")

    def test_json_csv_exports_include_validation_and_provenance(self):
        self.declare(2)
        self.ingest(synthetic_rows([1]))
        for format in ("json", "csv"):
            path = Path(self.tmp.name) / ("export." + format)
            export_records(self.store, "test", path, format=format)
            if format == "json":
                result = json.loads(path.read_text())
                self.assertFalse(result["metadata"]["validation"]["valid_complete_sample"])
                self.assertTrue(result["metadata"]["provenance"][0]["sources"])
            else:
                rows = list(csv.DictReader(io.StringIO(path.read_text())))
                self.assertEqual(rows[0]["evidence_kind"], "synthetic")
                self.assertTrue(path.with_suffix(".csv.metadata.json").exists())

    def test_agent_tools_refuse_unknown_or_coerced_arguments(self):
        tools = AgentTools(self.store)
        self.assertEqual(tools.invoke("inspect_progress", {"experiment_id": "test"})["completed_rounds"], 0)
        for name, args in [("start_spins", {}), ("calculate_statistics", {"experiment_id": "test", "allow_incomplete": "false"}),
                           ("inspect_progress", {"experiment_id": "test", "extra": True})]:
            with self.assertRaises(DataError):
                tools.invoke(name, args)

    def test_cli_replay_report_export(self):
        def run(*args):
            return subprocess.run([sys.executable, "-m", "fortune_chests", "--db", str(Path(self.tmp.name)/"cli.sqlite"), *args],
                                  cwd=ROOT, text=True, capture_output=True)
        replay = run("replay", "evidence/replay.json")
        self.assertEqual(replay.returncode, 0, replay.stderr + replay.stdout)
        self.assertEqual(run("stats", "stage1_observed").returncode, 2)
        output = Path(self.tmp.name)/"report.json"
        self.assertEqual(run("report", "stage1_observed", "--output", str(output)).returncode, 0)
        self.assertEqual(json.loads(output.read_text())["status"], "blocked_incomplete_data")
        self.assertEqual(run("export", "stage1_observed", "--format", "csv", "--output", str(Path(self.tmp.name)/"out.csv")).returncode, 0)

    def test_live_boundary_requires_current_scoped_authorization(self):
        class FakeAuthorizedSource(AuthorizedLiveSource):
            def _capture_settled_history(self):
                return Capture("SYNTHETIC test capture", "test-time", "TEST_SESSION", "test_fixture", "test", "test")
        with self.assertRaises(PermissionError):
            FakeAuthorizedSource(Authorization("test", "explicit synthetic test authorization", datetime.now(timezone.utc)-timedelta(seconds=1)))
        auth = Authorization("SYNTHETIC test environment", "unit-test-only", datetime.now(timezone.utc)+timedelta(seconds=10))
        self.assertIn("SYNTHETIC", FakeAuthorizedSource(auth).capture().html)


if __name__ == "__main__":
    unittest.main()
