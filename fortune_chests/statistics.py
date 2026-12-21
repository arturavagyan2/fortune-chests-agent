"""Deterministic arithmetic and explicitly conditional statistical inference."""
from collections import Counter
from decimal import Decimal, localcontext
import math
import random
import statistics as stdlib_stats

from .models import DataError, IncompleteDataError, integer


def ratio(numerator, denominator, scale=1):
    if not denominator:
        return None
    with localcontext() as ctx:
        ctx.prec = 28
        return str(Decimal(numerator) * Decimal(str(scale)) / Decimal(denominator))


def percentile(sorted_values, p):
    index = (len(sorted_values) - 1) * p
    lower = int(index)
    upper = min(lower + 1, len(sorted_values) - 1)
    return sorted_values[lower] + (index - lower) * (sorted_values[upper] - sorted_values[lower])


def wilson(successes, n):
    z = 1.959963984540054
    rate = successes / n
    denom = 1 + z*z/n
    center = (rate + z*z/(2*n)) / denom
    radius = z * math.sqrt(rate*(1-rate)/n + z*z/(4*n*n)) / denom
    return [max(0.0, center-radius), min(1.0, center+radius)]


def confidence_intervals(records, *, complete, assume_iid=False, seed=2026, resamples=2000):
    integer(resamples, "resamples", 100)
    if resamples > 10000:
        raise DataError("resamples must be <= 10000")
    if type(seed) is not int:
        raise DataError("seed must be an integer")
    result = {"level": 0.95, "rtp_percent": None, "hit_rate": None,
              "profitable_spin_rate": None, "seed": seed, "resamples": resamples,
              "method": "paired round bootstrap ratio-of-sums; Wilson rate intervals",
              "assume_iid": assume_iid}
    reason = None
    if not complete:
        reason = "incomplete coverage or unresolved extraction errors; population inference suppressed"
    elif not assume_iid:
        reason = "independent identically distributed paid-round assumption not affirmed"
    elif len(records) < 30:
        reason = "fewer than 30 observed paid rounds; no interval reported"
    else:
        ratios = [r["payout_minor"] / r["wager_minor"] for r in records]
        if len(set(ratios)) == 1:
            reason = "constant observed returns; bootstrap cannot characterize unseen rare payouts"
    result["suppression_reason"] = reason
    result["limitations"] = ["Conditional on the stated IID assumption and fixed collection design.",
                             "Bootstrap cannot recover rare payout tails absent from the sample.",
                             "Repeated checkpoint intervals are not simultaneous or anytime-valid intervals.",
                             "Thirty rounds is a suppression threshold, not proof of adequate power."]
    if reason:
        return result
    rng = random.Random(seed)
    pairs = [(r["wager_minor"], r["payout_minor"]) for r in records]
    # Collapse identical observations without changing empirical sampling weights.
    counts = Counter(pairs)
    categories = list(counts)
    n = len(records)
    boot = []
    # random.choices samples paired (wager,payout) observations, preserving stake weights.
    weights = [counts[p] for p in categories]
    for _ in range(resamples):
        sample = rng.choices(categories, weights=weights, k=n)
        wager = sum(p[0] for p in sample)
        payout = sum(p[1] for p in sample)
        boot.append(100 * payout / wager)
    boot.sort()
    result["rtp_percent"] = [percentile(boot, .025), percentile(boot, .975)]
    result["hit_rate"] = wilson(sum(r["payout_minor"] > 0 for r in records), n)
    result["profitable_spin_rate"] = wilson(sum(r["payout_minor"] > r["wager_minor"] for r in records), n)
    return result


def analyze(store, experiment_id, *, allow_incomplete=False, assume_iid=False, seed=2026, resamples=2000):
    if type(allow_incomplete) is not bool or type(assume_iid) is not bool:
        raise DataError("allow_incomplete and assume_iid must be booleans")
    exp = store.experiment(experiment_id)
    validation = store.validate(experiment_id)
    progress = validation["progress"]
    complete = validation["valid_complete_sample"]
    if not complete and not allow_incomplete:
        raise IncompleteDataError("sample is incomplete or invalid; inspect progress/validate, or explicitly allow an observed-subset report")
    if validation["sqlite_integrity"] != "ok" or validation["foreign_key_errors"]:
        raise DataError("database integrity failure; statistics refused")
    records = store.records(experiment_id)
    n = len(records)
    wager = sum(r["wager_minor"] for r in records)
    payout = sum(r["payout_minor"] for r in records)
    hit = sum(r["payout_minor"] > 0 for r in records)
    profitable = sum(r["payout_minor"] > r["wager_minor"] for r in records)
    returns = [r["payout_minor"] / r["wager_minor"] for r in records]
    profits = [r["payout_minor"] - r["wager_minor"] for r in records]
    bins = Counter({k: 0 for k in ("zero", "0_to_1_exclusive", "exactly_1", "1_to_5_exclusive", "5_to_20", "20_to_100", "100_plus")})
    for r in records:
        p, w = r["payout_minor"], r["wager_minor"]
        label = ("zero" if p == 0 else "0_to_1_exclusive" if p < w else "exactly_1" if p == w else
                 "1_to_5_exclusive" if p < 5*w else "5_to_20" if p < 20*w else
                 "20_to_100" if p < 100*w else "100_plus")
        bins[label] += 1
    cumulative, peak, drawdown, cumulative_wager, cumulative_payout = 0, 0, 0, 0, 0
    path = []
    previous = None
    for r in records:
        cumulative += r["payout_minor"] - r["wager_minor"]
        cumulative_wager += r["wager_minor"]
        cumulative_payout += r["payout_minor"]
        peak = max(peak, cumulative)
        drawdown = max(drawdown, peak - cumulative)
        current_rtp = ratio(cumulative_payout, cumulative_wager, 100)
        path.append({"session_id": r["session_id"], "round_number": r["round_number"],
                     "new_session": previous is None or r["session_id"] != previous["session_id"],
                     "gap_before": bool(previous and r["session_id"] == previous["session_id"] and r["round_number"] != previous["round_number"]+1),
                     "observed_cumulative_profit_minor": cumulative,
                     "cumulative_rtp_percent": current_rtp,
                     "benchmark_gap_percentage_points": str(Decimal(current_rtp) - Decimal(exp["benchmark_percent"]))})
        previous = r
    gross = ratio(payout, wager, 100)
    warnings = []
    if not complete:
        warnings.append("OBSERVED SUBSET ONLY: gaps, unknown bounds or unresolved errors; not the complete experiment.")
    if exp["evidence_kind"] == "synthetic":
        warnings.append("SYNTHETIC FIXTURE: these are not game observations.")
    if not progress["target_complete"]:
        warnings.append("The experiment target has not been completed, even if the declared analysis scope is complete.")
    warnings.extend(["Loaded benchmark is configuration metadata, not a demonstrated sample expectation guarantee.",
                     "History-visible rows are not independently certified as final for bonus or interrupted rounds.",
                     "Trajectory order is declared session order then round number; timestamps are not used to invent cross-session ordering.",
                     "Return per 100 is currency-normalized; EUR credits were not converted to USD."])
    return {"experiment_id": experiment_id, "configuration_id": exp["configuration_id"],
            "evidence_kind": exp["evidence_kind"], "currency": exp["currency"], "minor_units_per_unit": 100,
            "scope": "complete_declared_ranges" if complete else "observed_subset_only",
            "coverage_complete": complete, "target_complete": progress["target_complete"],
            "round_count": n, "total_wagered_minor": wager, "total_payout_minor": payout,
            "net_profit_minor": payout-wager, "empirical_rtp_percent": gross,
            "gross_return_per_100_wagered": gross,
            "net_return_per_100_wagered": str(Decimal(gross) - 100) if gross is not None else None,
            "hit_rate": ratio(hit, n), "profitable_spin_rate": ratio(profitable, n),
            "payout_distribution_minor": [{"payout_minor": p, "count": count} for p, count in sorted(Counter(r["payout_minor"] for r in records).items())],
            "payout_multiple_distribution": dict(bins),
            "sample_stddev_payout_multiple": stdlib_stats.stdev(returns) if n > 1 else None,
            "sample_stddev_net_profit_minor": stdlib_stats.stdev(profits) if n > 1 else None,
            "maximum_drawdown_minor": drawdown if complete and n else None,
            "observed_subsequence_drawdown_minor": drawdown if n else None,
            "benchmark_percent": exp["benchmark_percent"],
            "benchmark_gap_percentage_points": str(Decimal(gross) - Decimal(exp["benchmark_percent"])) if gross is not None else None,
            "convergence_interpretation": "descriptive gap only; approaching or matching the benchmark is not guaranteed",
            "cumulative_path": path,
            "confidence_intervals": confidence_intervals(records, complete=complete, assume_iid=assume_iid, seed=seed, resamples=resamples),
            "progress": progress, "warnings": warnings}
