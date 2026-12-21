# WIET Corp — Fortune Chests demonstration guide

The deliverables are a local Streamlit experiment studio and a 90-second, 1920×1080 H.264 MP4. The video is **synthetic experiment replay throughout**, not footage of actual spins. The existing 20,000-record dataset remains separate from the actual one-round demo pilot, the older incomplete three-round capture and any provider export.

## Run the dashboard

From the project directory:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[observation,orchestration,presentation]'
.venv/bin/python -m streamlit run streamlit_app.py --server.address 127.0.0.1 --server.port 8501 --server.headless true --browser.gatherUsageStats false
```

Open <http://127.0.0.1:8501>. Use the project-root entry point, `streamlit_app.py`: running a script directly inside `fortune_chests/` can shadow Python's standard-library `statistics` module. Restart the server after editing imported presentation modules. The local command above binds only to loopback; do not expose a key-bearing local process publicly without a separate authentication/deployment review.

On the development workstation, the exact Python executable is:

```text
/home/artur/Documents/Codex/2026-12-19/stage-1-research-and-technical-feasibility-2/work/adapter-venv/bin/python
```

Replace `.venv/bin/python` above with that executable to use the already installed environment.

## A concise reviewer walkthrough

1. Select **20,000 records · synthetic scale study**. The amber provenance badge and explanatory line identify the invented toy data. The toy expected RTP is 95%; 98.08% is the separately evidenced demo comparison reference.
2. Collapse **Ask the experiment agent** for an uncluttered overview. Inspect completed records, source completeness, wager/payout totals, normalized returns, cumulative P/L, convergence, payout distribution, sample volatility and conditional intervals. Plotly supports zoom, pan and PNG download.
3. Move **Replay position** to zero, or click **Replay**, then **Pause**. The count is a reveal position in existing data, not a new collection counter or a measured spin rate. Before any records are revealed, RTP and returns are unavailable, not zero.
4. Open **Checkpoints** for 200, 500, 1,000, 2,000 and 20,000 records. Saved checkpoint intervals are conditional on the recorded independent-draw toy model and are not simultaneous/anytime-valid intervals.
5. Open **Agent trace** to inspect the saved real execution, tool arguments/outcomes, rejected calls, recovery, tokens and estimated cost. Saved runs are explicitly identified independently of the current sidebar data source.
6. Select **3 rounds · observed incomplete capture**. The badge changes to **OBSERVED DEMO**. Coverage is 60%, two records remain missing, and default full-sample statistics are blocked. Enabling **Analyze available subset** is explicit and does not restore missing data or population intervals.
7. In **Evidence & downloads**, download a source-labelled report and CSV. Provider intake accepts normalized JSON with a configuration, declared session bounds, provenance reference and final-settlement attestation. It never relabels generated fixtures as actual observations.
8. Open **90-second demonstration**, play the MP4 or download it. It is intentionally silent motion graphics, with readable titles, source labels and actual recorded statistical values.

## Real LLM requests

The existing private `work/openai.env` is loaded server-side if present. Alternatively set `FC_ENV_FILE` to an explicit private path, or set `OPENAI_API_KEY` and `OPENAI_MODEL` in the server process environment. Do not enter credentials into the browser or experiment request. No credentials are included in this ZIP.

Select **Real LLM · OpenAI**, choose one registered source, and submit a request such as:

> Analyze 20,000 Fortune Chests demo spins from the selected registered dataset, evaluate returns per $100 wagered, compare statistical checkpoints, and generate an evidence-grounded report.

The sidebar's IID checkbox governs newly requested agent analysis, not already saved report intervals. For real game data it requires a justified sampling design. The Run action makes billable API requests; saved-data replay and video playback do not. Without a key the real Run action is disabled, with no offline fallback. **Offline policy · no model calls** is an explicit alternative.

The dashboard starts a background wrapper around the existing `ExperimentAgent` with an 18-decision limit, one registered source, persistent SQLite graph checkpoints and deterministic tools. Tools use aggregate evidence; no per-spin model calls or individual-spin prompts are added. A session cannot submit a second job while its current job is running. Local run directories remain under excluded `work/dashboard/jobs/`; completed sanitized demonstration artifacts are separately retained under `example_results/presentation/`.

The browser-launched real verification run was `studio_82621ee8baf5`, using `gpt-6.2-sol`: 11 real API requests, 34,126 input tokens, 195 output tokens, 28,155 input cache-write tokens, zero cache reads, and estimated token cost **$0.0842795**. Active execution was **115.680981 seconds**, including bootstrap/checkpoint computation; the animation lasts 90 seconds independently. One premature analysis call was rejected, followed by diagnosis and a successful retry. No offline model substitution or new game spins occurred.

The real agent uses the existing analysis seed/defaults; the saved scale-study intervals use their recorded seed 20261221. Monte Carlo interval endpoints can differ slightly between these two deterministic configurations. Both use the same 20,000 synthetic outcomes; the initial movie and replay views display the saved scale-study statistics. Source identity, configuration and monetary totals are checked before execution metrics can be attached to a video.

Rates were rechecked against [official model pricing](https://developers.openai.com/api/docs/models/gpt-6.2-sol) on 22 December 2026. Estimates include separate cache-write charges and are not invoices. The pricing evidence and provider-reported per-request usage are retained.

## Re-render the MP4

From the project directory, choose a new output filename; the renderer refuses to overwrite an existing video:

```bash
.venv/bin/python -m fortune_chests.presentation.video \
  --output work/fortune-chests-replay-new.mp4 \
  --agent-performance example_results/presentation/studio_82621ee8baf5-performance.json \
  --agent-trace example_results/presentation/studio_82621ee8baf5-trace.jsonl
```

Defaults are 90 seconds, 30 fps and 1920×1080, with H.264/yuv420p and fast-start metadata. Pillow renders frames and the packaged FFmpeg binary encodes them; no separate system FFmpeg installation is required. JPEG review frames and a JSON provenance/encoding manifest are written beside the MP4. Rendering time depends on CPU capacity and is not a measure of experiment collection time. Agent performance evidence is optional; absent metrics are labelled unavailable instead of invented.

For a subsequent authorized dataset, register its existing replay manifest and its actual origin:

```bash
.venv/bin/python -m fortune_chests.presentation.video \
  --manifest work/provider/replay.json \
  --origin provider \
  --reference 'Actual provider provenance / authorization reference' \
  --output work/provider-replay.mp4
```

Use `--origin observed` for actual demo captures or `--origin synthetic` for generated fixtures. An origin inconsistent with the ledger's evidence kind is rejected. Optional `--report` and `--checkpoint-dir` refer to reports for that same configuration. Existing-source data is never silently combined. Partial/unknown coverage remains explicit, and unsupported intervals remain withheld. Use only matching agent report/performance/trace files; evidence from another dataset is rejected.

## Authorized live observation

The dashboard does not initiate spins, autoplay or bonus selections. To watch a live ledger, add a host-owned entry to an explicit `FC_SOURCE_REGISTRY` JSON list with `key`, `label`, `origin: "observed"`, `ledger`, and `experiment_id`. **Watch registered ledger** refreshes that ledger; it does not make game requests.

To allow an agent-triggered observation poll, additionally register `live_config` and `operator_state`, and explicitly start the host with `FC_ENABLE_LIVE=1`. The UI's observation checkbox remains off by default. Real LLM mode, current scoped virtual-money authorization, exact History page identity, rate pacing and human settlement attestations are still enforced by the existing runtime/adapter. A host enable flag is not provider authorization. Use current authorization metadata; the old pilot authorization is not a standing credential. See `OBSERVATION.md` for setup. No live polling was enabled during this presentation stage.

## Verification

```bash
FC_BROWSER_TESTS=1 .venv/bin/python -m unittest discover -s tests -v
```

Full final results, source hashes, screenshot evidence and video playback/decoding checks are recorded in `example_results/presentation/verification.json` and `tests.txt`. The files containing all 113 earlier tests are preserved byte-for-byte. New tests cover source provenance, incomplete/zero replay, saved-report consistency, provider intake, redaction, host authorization, real/offline separation, background orchestration, checkpoint timing, frame rendering and actual H.264 encode/decode.

Remaining experimental limitations are unchanged: the actual pilot has one losing paid round; winning/bonus finality and sustained live throughput are not established. No 20,000-round real-game claim, future-outcome prediction, provider dataset claim or reconstructed missing outcome is made.
