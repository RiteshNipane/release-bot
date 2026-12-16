# Phase 4 verification

This is an update to a working Phase 3 installation. Merge the contents of the ZIP's `release-bot` folder into the existing root. Replace the changed source/workflow files; keep your `.env`, `.venv`, `config.yaml`, and `data/` directory. `docs/history.json` starts empty for Phase 4; if you've already recorded Phase 4 history, retain your existing file instead.

## Local checks (PowerShell)

```powershell
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python -m bot run --dry-run
.\.venv\Scripts\python -m http.server 8000 --directory docs
```

Open `http://localhost:8000` in a browser. An empty archive is expected before a successful Phase 4 delivery. Stop the server with Ctrl+C.

Test one new public test upload, or replay one recent ID from `data/posted.json` with a backup and **test destinations only**. A replay sends real messages. Restore your usual age limit afterward. Auto mode logs successful sends; manual mode logs them only after approval. A bootstrap, rejected draft, failed delivery or dry-run does not create history. Do not erase history to simulate a release; do not reset posted state on a production bot. If replaying IDs, preserve any new posted IDs when restoring state.

## Digest

Enable YouTube Data API v3 in Google Cloud, create an API key restricted to that API and set `YOUTUBE_API_KEY` in `.env`. It is not needed for core releases. If there is at least one successful announcement in the last seven days, run:

```powershell
.\.venv\Scripts\python -m bot digest --dry-run
.\.venv\Scripts\python -m bot digest
```

The digest ranks releases by current lifetime views and then likes, not seven-day view growth. Missing counts are N/A. Large lists are shortened to fit one message per platform. The scheduled workflow checks daily at 09:17 UTC (14:47 IST), sends only on `digest.day`, and respects `digest.enabled`. Manual dispatch can send again; it is not a once-only operation.

## GitHub setup

1. Use a public repository for the hiring submission. Inspect `git status --short` and staged changes before pushing; never commit `.env`, virtual environments, credentials, old ZIPs, backups or nested project copies. Rotate any credentials previously exposed. The public repository includes `data/pending.json` and `docs/history.json` under the original design: never use private/unannounced releases or sensitive material in this demo. A private repo is preferable for actual confidential drafts.
2. In repository Settings > Secrets and variables > Actions, create repository secrets named `AI_BASE_URL`, `AI_API_KEY`, `AI_MODEL`, `DISCORD_WEBHOOK_URL`, `DISCORD_ADMIN_WEBHOOK_URL`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `YOUTUBE_API_KEY` (the last is digest-only). Copy values from your local `.env` without sharing them. Configure only the platforms you want to use; the admin webhook must be separate.
3. In Settings > Pages, set Source to GitHub Actions. No separate Pages workflow is needed. The release and approval workflows explicitly deploy the static `docs/` folder after committing state. Ensure the `github-pages` environment allows the default branch to deploy without manual reviewers, and the default branch permits the bot's state commits. The workflows request write permissions; repository/org policy must permit them.
4. Commit and push the update and your current intended state to the default branch. If the remote has already run, pull/reconcile its state first. Do not run local live posting while the remote bot is active. In Actions > Tests, check CI. Then Actions > Release Bot > Run workflow: choose the default branch and dry-run first. After verifying the destination configuration, run again with dry-run unchecked to deploy the archive (even if no new videos). The Pages URL is in the deployment step/Settings > Pages.
5. Check the next scheduled run (minutes 7, 27, 47 UTC each hour; cron may be delayed). Verify a real new announcement appears in Discord/Telegram, `data/posted.json`, and `docs/history.json`, then refresh Pages. Run Approve release with a pending ID or `all` for remote manual approval. Run Weekly release digest with dry-run checked to verify statistics without sending messages.

## Limits and verification

The supplied tests mock all HTTP calls. GitHub-hosted Actions, Pages deployment, live YouTube statistics and credentials must be verified in your repository. A shared concurrency group serializes remote jobs; it does not serialize local processes. GitHub may replace a pending scheduled job. State is committed after posting, including after partial delivery failures; a crash, runner cancellation, or failed push between posting and durable state can still create duplicate risk. If a state push fails, reconcile state with real messages before rerunning. History begins with Phase 4 and does not reconstruct earlier posts. A failed history write after successful delivery does not trigger a repost; the admin alert identifies the missing log entry. Phase 5 will complete the final README and thinking note.
