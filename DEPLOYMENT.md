# Deployment and publication

## Streamlit Community Cloud — offline evaluator demo

1. Publish the **clean repository** in `fortune_chests_submission/` to a new GitHub repository. Its root must contain `streamlit_app.py`, `requirements.txt`, `pyproject.toml`, `.streamlit/config.toml`, `fortune_chests/`, `evidence/` and `example_results/`. The source project’s private `work/` directory must never be uploaded.
2. At [share.streamlit.io](https://share.streamlit.io/), create an app, select your repository and branch, and set the entry point to **`streamlit_app.py`**.
3. In **Advanced settings**, select **Python 3.14**, matching the clean-install verification. Leave **Secrets empty**. Deploy.
4. Select the synthetic 200-record source, keep **Offline policy · no model calls**, and submit “Analyze 200 Fortune Chests demo spins and report evidence limitations.” Check the new trace: offline mode, zero API requests. Then select the 20,000-record source to review saved checkpoints and the MP4.

`requirements.txt` pins direct runtime dependencies and installs the local project. `requirements-dev.txt` adds Playwright for local test execution; Community Cloud does not need it. `.streamlit/config.toml` does not force a loopback bind or override Cloud's port. Local commands explicitly bind to `127.0.0.1`.

These steps follow the official [dependency](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/app-dependencies), [deployment/Python selection](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy), and [file organization](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/file-organization) documentation, checked 22 December 2026. **No hosted deployment or public URL has been verified yet.**

## Hosting limitations

- The public review deployment should have **no paid API key and no live source configuration**. Saved real-model evidence remains available. Offline mode is explicitly labelled, never presented as real LLM execution.
- The current app is a take-home demonstration, not a multi-tenant authenticated service. Host work storage and provider registrations are shared. Do not upload confidential provider data to the public demo or expose a billable key to anonymous visitors. Use a private, access-controlled host for those workflows.
- Local SQLite jobs and uploads are **ephemeral on Community Cloud**. Restarts/redeployments can discard them. Download new reports before restarting. The committed sanitized evidence and video are the reproducible baseline; sustained live collection belongs in an authorized durable environment.
- Recomputing 20,000-round bootstrap analysis consumes CPU. For a short evaluator walkthrough, use the 200-round offline agent and the saved 20,000-round reports. Replay/render duration does not measure live game throughput.
- The checked host has Python 3.14 and compatible wheels. Cloud startup, resource limits and remote deployment remain to be smoke-tested after publication. No browser installation or system package file is required for the offline dashboard.

## Local clean setup and final checks

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pip check
FC_BROWSER_TESTS=1 .venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m streamlit run streamlit_app.py --server.address 127.0.0.1
```

For all four observation browser tests, install Google Chrome from its official source and keep its sandbox enabled. If browser prerequisites are absent, omit `FC_BROWSER_TESTS=1`; tests report those skips rather than bypassing safeguards. The dashboard and offline controller need neither a game session nor an API key.

## GitHub publication

A clean Git repository is prepared in the sibling `fortune_chests_submission/` directory. It has no remote and has not been pushed. No identity or license is invented; choose an appropriate license with the assignment owner before granting redistribution rights.

If you extracted the ZIP instead of using the local Git-ready copy, first run `git init -b main` and `git add .` in its root. The ZIP deliberately excludes Git metadata.

From that directory, review and publish using your chosen repository:

```bash
git status --short
git diff --cached --stat
git commit -m "Prepare WIET Fortune Chests agent submission"
git remote add origin https://github.com/YOUR_ACCOUNT/YOUR_REPOSITORY.git
git push -u origin main
```

The publication inventory and credential scan are in `example_results/submission/repository-audit.json`. `.gitignore` excludes environment files, work data, virtual environments, caches, lock/WAL files, secrets and archives. It deliberately preserves the MP4, sanitized traces, replay inputs, experiment results and reproducibility evidence. No file in the clean submission exceeds GitHub's 100 MiB regular-file limit. Screenshots and video links in README are relative to the repository root.

Real LLM configuration stays environment-driven. Private file loading and optional host registration are documented in `DEMO_GUIDE.md` and `AGENT_ARCHITECTURE.md`. Do not copy `work/openai.env`, a signed launch URL, browser profile or live authorization file into Git or Cloud secrets for the keyless public demo.
