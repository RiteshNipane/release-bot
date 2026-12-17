# Deployment and verification

Release Bot runs as a Python CLI locally and as scheduled jobs on GitHub Actions. The release archive is a static site in `docs/`. No dedicated backend server is needed.

## 1. Local setup

Follow the [README quick start](README.md#quick-start) to clone the repository, create a Python 3.11+ virtual environment, install dependencies and configure `.env` and `config.yaml`. Use public test videos and test delivery destinations. Keep existing state and history when updating an installation.

From the repository root, with the virtual environment active:

```bash
python -m pytest -q
python -m bot bootstrap
python -m bot run --dry-run
```

Run `bootstrap` only when initializing an independent installation or adding channels whose current feed entries should be skipped. It writes state but sends no messages. If a feed fails during bootstrap, correct the channel or connection problem before proceeding. Do not use bootstrap to reset state on an active deployment.

A new public upload should be detected once it appears in RSS. Preview it first, then run `python -m bot run --mode auto` and check the enabled delivery destinations. Run again to confirm that this video is skipped. History contains actual successful deliveries, not previews, rejected drafts or bootstrap entries.

To inspect the archive locally:

```bash
python -m http.server 8000 --directory docs
```

Open `http://localhost:8000`. The archive may be empty until the first successful delivery. Press Ctrl+C to stop the server.

## 2. GitHub repository and credentials

1. Push the project to a GitHub repository you control. Before committing, run `git rev-parse --show-toplevel`, `git status --short` and `git --no-pager diff --cached` to confirm the intended repository and review staged changes. Never publish `.env`, credentials, virtual environments, local archives, backups or unrelated files. Rotate any previously exposed credentials.
2. In **Settings → Secrets and variables → Actions**, add repository secrets matching the [README secrets table](README.md#secrets). Use the primary `AI_BASE_URL`, `AI_API_KEY` and `AI_MODEL`; optionally set all three `AI_BACKUP_BASE_URL`, `AI_BACKUP_API_KEY` and `AI_BACKUP_MODEL` for provider failover. Add `DISCORD_WEBHOOK_URL`, `DISCORD_ADMIN_WEBHOOK_URL`, `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` as appropriate for your enabled destinations, and `YOUTUBE_API_KEY` for the digest. Manual mode needs a separate admin Discord webhook. Telegram needs permission to post to the target chat.
3. In **Settings → Actions → General**, ensure the repository permits the workflows and their required token permissions. Release and approval jobs request `contents: write`, `pages: write` and `id-token: write`. The default branch must permit the bot's state commits. Do not grant broader permissions than needed.
4. In **Settings → Pages**, select **GitHub Actions** as the source. The existing release and approval workflows deploy `docs/`; no separate Pages workflow or custom domain is necessary. Ensure the `github-pages` environment allows the default branch to deploy unattended, without manual reviewers.

A public repository is suitable for a demo with public test material only. The pending queue and release history are committed JSON, so even a draft sent to a private admin channel is visible in a public repository. Use private storage and appropriate access controls for confidential releases.

## 3. First hosted run

1. Open **Actions → Tests** and confirm the latest CI run passes on Python 3.11 and 3.12.
2. Select **Release Bot → Run workflow**, choose the default branch, and check the dry-run option. Inspect the logs. Dry-run does not send messages, save state or deploy the archive, but may use AI quota.
3. Confirm the destination settings, then run again with dry-run unchecked. Successful state saving allows the workflow to deploy the archive even if no new videos were found.
4. In **Settings → Pages**, open the deployed URL. Verify that it reflects `docs/history.json`. For new releases, confirm the delivered messages, state commit and archive entry agree.

The release schedule is at minutes 7, 27 and 47 UTC each hour (every 20 minutes). Scheduled executions may be delayed. Verify an actual scheduled execution in the Actions run history, rather than counting a manual dispatch as proof of scheduling.

## 4. Manual approval

Change `mode: manual` in `config.yaml` on the default branch. Publish a new public test video and run **Release Bot** with dry-run unchecked. Check that the admin channel receives a draft ID, `data/pending.json` records the draft, and no public announcement has been sent for that video.

Open **Actions → Approve release → Run workflow** and enter that ID. Use `all` only if every queued draft is intended for publication. After approval, verify delivery, the queue update, `data/posted.json`, `docs/history.json` and the archive. The stored payload is used without generating new AI text.

For local rejection, disable hosted posting and wait for any active release/approval jobs to finish. Synchronize the default branch, run `python -m bot pending` and `python -m bot reject ID` (substitute the actual ID), then commit the changed pending/posted state. Rejected videos remain processed and are not queued again. There is no separate hosted rejection workflow. Restore the desired mode and re-enable hosted posting after synchronizing state.

## 5. Weekly statistics digest

Enable YouTube Data API v3 in Google Cloud and create an API key restricted to that API. Set `YOUTUBE_API_KEY` in `.env` and GitHub repository secrets. It is not required for ordinary release detection.

With `digest.enabled: true` and at least one successful release recorded in the previous seven days:

```bash
python -m bot digest --dry-run
```

Verify that views and likes are retrieved for real videos. With no recent history, the command exits without calling the API, so an empty digest is not evidence that the key works. To send the digest deliberately, run `python -m bot digest` or dispatch **Weekly release digest** with dry-run unchecked. Prefer the hosted workflow when the bot is already deployed. Manual dispatch can send repeat digests.

The scheduled job checks daily at 09:17 UTC (14:47 IST) and sends only on the UTC weekday configured in `digest.day`. Counts are current lifetime views and likes for releases announced in the last seven days, not seven-day growth. The ranking uses views, then likes; missing counts are shown as N/A, and long lists are shortened to fit the delivery platforms.

## 6. Optional Vercel mirror

Import the repository into Vercel with framework preset **Other**, root directory `docs`, no build command and output directory `.`. No API credentials are needed there. GitHub Actions remains responsible for running Python and persisting release state; Vercel serves only the static dashboard. Check that automatic bot commits trigger redeployments and refresh the archive. If they do not, use GitHub Pages as the authoritative archive or configure Vercel deployment separately.

## 7. State safety and recovery

- `data/posted.json` tracks processed video IDs; `data/pending.json` holds drafts; `data/shorts.json` caches classification; `docs/history.json` records successful deliveries. Preserve these files between runs and updates.
- Release and approval jobs share a concurrency group with the digest. This serializes hosted jobs, not local runs; GitHub may replace a pending job. Do not run live local posting concurrently with hosted posting. Pull and reconcile remote changes before editing state.
- The save-state action commits changed state files only, fetches and rebases onto the latest default branch before pushing, and allows one initial push plus three retries. Rebase failures stop further pushes and attempt to abort the rebase. It never force-pushes. If saving fails, inspect actual delivered messages and reconcile state before rerunning.
- A successful send to at least one enabled platform marks the release processed. Partial failures generate alerts and are not automatically replayed. A runner crash, cancellation, ambiguous delivery response or failed state push can still cause duplicates; the bot does not guarantee exactly-once delivery.
- History starts with recorded successful deliveries and does not backfill earlier posts. A failed history write after delivery is alerted and does not intentionally trigger a repost.

## 8. Live verification checklist

Automated tests use mocked HTTP calls. Confirm these separately in your deployed repository:

- [ ] Green CI on both supported Python versions.
- [ ] A real scheduled Release Bot run and correct persistent state.
- [ ] A manual draft created and approved through GitHub Actions.
- [ ] Digest dry-run retrieves real views and likes using a working key.
- [ ] New announcements appear in the enabled destinations and deployed archive.
- [ ] Optional backup AI provider succeeds when the primary fails, using test credentials/destinations.

See the [README limitations](README.md#limitations) for remaining trade-offs.
