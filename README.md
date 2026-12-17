# Release Bot

**From a YouTube upload to a ready-to-share announcement — automatically.**

Release Bot is a Python automation tool for film and music studios. It monitors YouTube channels, writes brand-aware announcements using AI, and delivers them to Discord and Telegram. An optional approval step gives the studio editorial control before anything is published.

[![Tests](https://github.com/RiteshNipane/release-bot/actions/workflows/ci.yml/badge.svg)](https://github.com/RiteshNipane/release-bot/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)

[Live dashboard (Vercel)](https://release-bot-docs.vercel.app/) · [Release archive (GitHub Pages)](https://riteshnipane.github.io/release-bot/) · [GitHub Actions](https://github.com/RiteshNipane/release-bot/actions) · [Deployment guide](DEPLOY.md)

The screenshots below show actual demo announcements from the deployed bot.

## What it does

- **Watch:** Monitor multiple YouTube channels through RSS, without a YouTube API key.
- **Write:** Generate announcements and hashtags in hype, cinematic or minimal brand voices. Detect Shorts and use tailored prompts. If the primary AI provider fails, try an optional independent backup before falling back to plain announcements.
- **Deliver:** Send Discord embeds and Telegram messages. Preview exact payloads with dry-run, or require manual approval before sending.
- **Remember:** Track processed video IDs, store pending drafts and maintain a public release archive.
- **Measure:** Send a weekly digest ranked by views and likes using the YouTube Data API.
- **Create:** Generate five title ideas, a description and hashtags for a song or film concept.

## Quick start

Requires Python 3.11+ and credentials for the services you want to use.

```bash
git clone https://github.com/RiteshNipane/release-bot.git
cd release-bot
python -m venv .venv
```

Activate the virtual environment and create your local environment file:

**Windows (PowerShell)**

```powershell
.\.venv\Scripts\Activate.ps1
Copy-Item .env.example .env
```

**macOS / Linux**

```bash
source .venv/bin/activate
cp .env.example .env
```

Only copy the example if `.env` does not already exist. If PowerShell blocks activation, use `.\.venv\Scripts\python.exe` instead of `python` in the commands below.

```bash
python -m pip install -r requirements.txt
```

1. Fill in `.env` with the AI and delivery credentials listed below. Never commit it. The core watcher does not need a YouTube API key.
2. Edit `config.yaml`: use your channel's `UC...` ID (not its `@handle`), choose a tone, and enable only your configured test destinations. Keep `mode: auto` for the first test.
3. For a new, independent installation, initialize the watched channels and preview:

```bash
python -m bot bootstrap
python -m bot run --dry-run
```

Bootstrap marks current feed entries as processed without sending announcements. It does not clear existing history or posted IDs. A preview may show zero eligible uploads immediately after bootstrap. Publish a new public test video, allow it to appear in the RSS feed, and repeat the dry-run to see its proposed payloads. A dry-run sends nothing and changes no state, but may use AI quota.

Once the preview is correct, run `python -m bot run --mode auto` to deliver it to your test destinations. Running again should skip that video. To try the AI layer independently of new uploads:

```bash
python -m bot generate "monsoon love song" --tone cinematic
```

Do not run live local posting against the same channels and destinations while the GitHub-hosted bot is active. For an existing deployment, synchronize and retain its state rather than reinitializing it. See [DEPLOY.md](DEPLOY.md).

## Commands

| Command | Purpose |
| --- | --- |
| `python -m bot run --dry-run` | Preview new announcements without sending or saving |
| `python -m bot run --mode auto` | Publish new eligible releases |
| `python -m bot run --mode manual` | Send drafts to the admin channel |
| `python -m bot bootstrap` | Mark current feed entries as processed |
| `python -m bot pending` | List pending drafts |
| `python -m bot approve ID` | Publish one stored draft |
| `python -m bot approve --all` | Publish all pending drafts |
| `python -m bot reject ID` | Discard a draft |
| `python -m bot generate "monsoon love song" --tone cinematic` | Generate YouTube metadata ideas |
| `python -m bot digest --dry-run` | Preview the weekly statistics digest |
| `python -m bot digest` | Send the digest to enabled destinations |

## Configuration

```yaml
channels:
  - name: "Example Studio"
    channel_id: "UCxxxxxxxxxxxxxxxxxxxxxx"  # replace with your channel ID
    tone: cinematic
mode: auto
max_age_hours: 72
platforms:
  discord: true
  telegram: true
shorts:
  enabled: true
ai:
  max_retries: 1
  fallback_to_plain: true
digest:
  enabled: true
  day: monday
```

| Setting | Purpose |
| --- | --- |
| `channels` | Channels to monitor; each has a name, ID and tone |
| `mode` | `auto` or `manual`; overridable on the CLI |
| `max_age_hours` | Ignore uploads older than this limit |
| `platforms` | Enable Discord and/or Telegram |
| `shorts.enabled` | Detect Shorts and apply distinct styling |
| `ai.max_retries` | Malformed-output retries (0–2), within each provider’s shared retry budget |
| `ai.fallback_to_plain` | Use a plain announcement if AI fails |
| `digest` | Enable scheduled digest and choose its UTC weekday |

## Secrets

Set these in `.env` locally and as repository secrets under **Settings → Secrets and variables → Actions** for GitHub-hosted execution.

| Variable | Purpose |
| --- | --- |
| `AI_BASE_URL` | OpenAI-compatible API base URL, e.g. `https://api.openai.com/v1` |
| `AI_API_KEY` | AI provider credential |
| `AI_MODEL` | Provider model identifier |
| `AI_BACKUP_BASE_URL` | Optional second OpenAI-compatible API base URL |
| `AI_BACKUP_API_KEY` | Backup provider credential |
| `AI_BACKUP_MODEL` | Backup model identifier |
| `DISCORD_WEBHOOK_URL` | Public announcement destination |
| `DISCORD_ADMIN_WEBHOOK_URL` | Separate private webhook for previews and failure alerts |
| `TELEGRAM_BOT_TOKEN` | Telegram bot credential |
| `TELEGRAM_CHAT_ID` | Target chat or channel ID |
| `YOUTUBE_API_KEY` | YouTube Data API v3 key; required only for statistics |

Enable only the platforms you have configured. Manual mode requires a separate admin Discord webhook. For Telegram channels, ensure the bot has permission to post.

### Optional AI provider failover

Configure all three `AI_BACKUP_*` variables in your local `.env` and in GitHub Actions repository secrets to enable an independent backup. Leave all three unset to use only the primary provider. No new Python packages or YAML changes are required.

The primary is always tried first. If it fails (e.g. exhausted HTTP retries, rate limits, invalid credentials, unavailable endpoint or malformed responses after validation retries), the same prompt is sent to the backup. Both announcement generation and the idea generator share this behavior. Each provider has at most one initial request and two retries in total, shared between HTTP and output validation retries. Ordinary HTTP requests have a 15-second timeout; AI requests use 60 seconds. POST delivery retries are restricted to connection timeouts and HTTP 429, and redirects are not followed. If both providers fail, announcements retain the existing plain-text fallback (when enabled) and admin alert; the idea generator reports an error. A recovered backup response is still AI-generated, so `ai_fallback` remains `false`. Provider switching and recovery are visible in logs, without printing credentials. Successful recovery does not send a separate admin alert.

Use a distinct provider with its own quota for real redundancy. Both providers may receive public video metadata or the topic supplied to the idea generator. Do not send sensitive data to an unapproved provider. Each provider has its own rate limits, costs and availability.

## Architecture

```mermaid
flowchart TD
    A[YouTube RSS] --> B[Feed watcher]
    B --> C[Age filter and deduplication]
    C --> D[Shorts detection]
    D --> P[Primary AI provider]
    P -->|Valid response| F{Delivery mode}
    P -->|Failure| Q[Optional backup AI provider]
    Q -->|Valid response| F
    Q -->|Unavailable or failed| E[Plain fallback if enabled]
    E --> F
    F -->|Auto| H[Discord and Telegram]
    F -->|Manual| G[Admin preview and pending queue]
    G -->|Approve| H
    G -->|Reject| R[Discard draft]
    H -->|Successful delivery| I[Posted state and history]
    I --> J[GitHub Pages archive]
    I --> K[Weekly statistics digest]
    L[YouTube Data API] --> K
```

The bot uses a small set of dependencies (`requests`, `PyYAML`, `pytest`), an OpenAI-compatible HTTP client and JSON files instead of a database. The web archive is plain HTML, CSS and JavaScript, with no build step.

## Manual approval

```bash
python -m bot run --mode manual
python -m bot pending
python -m bot approve ID
# Or discard it:
python -m bot reject ID
```

Replace `ID` with the short draft ID printed by `pending`. The draft is sent to the admin webhook and stored before approval; the approved post uses the stored payload rather than regenerating it. Rejected videos remain marked as processed so they are not queued again.

On GitHub, commit `mode: manual`, run **Release Bot** without dry-run, then use **Actions → Approve release → Run workflow** with a pending ID or `all`. There is no remote rejection workflow; use the local `reject` command against synchronized state with hosted posting paused, then commit the updated state. Approving uses the destinations stored in the draft and requires their current credentials.

## Automation and dashboard

| Workflow | Schedule / trigger |
| --- | --- |
| Release Bot | Every 20 minutes (UTC minutes 7, 27, 47), or manual dispatch |
| Approve release | Manual dispatch |
| Weekly release digest | Daily check at 09:17 UTC, sends on the configured weekday; manual dispatch available |
| Tests | Pushes and pull requests |

For deployment, add repository secrets, enable GitHub Pages with **GitHub Actions** as the source, and allow the default branch to receive bot state commits. Start with a remote dry-run before sending real announcements. See [the deployment guide](DEPLOY.md) for full steps.

The release and approval workflows commit state, rebase on the latest default branch, retry a failed push up to three times after the initial attempt, and abort on rebase failure without force-pushing. The static archive is deployed directly to GitHub Pages after a successful save. Vercel is an optional additional host; verify that it redeploys on automated commits.

The release archive displays successful announcements with their tone, upload type and delivery destinations. To preview it locally:

```bash
python -m http.server 8000 --directory docs
```

Open `http://localhost:8000`. New entries appear after successful delivery or approval; bootstrap and previews do not add history.

## Testing and proof

```bash
python -m pytest -q
```

The test suite contains 85 tests covering feed processing, duplicate prevention, bootstrap, dry-run, AI provider failover, plain fallback, approval, delivery, history, digest behavior and retry/redirect safety. Network calls are mocked. The CI badge reports the repository's actual test status; live delivery and deployment should be verified separately.

### Screenshots

Real screenshots from the deployed Release Bot, cropped to show the product and exclude unrelated conversations and browser details.

**Live release archive — Vercel**

![Release Bot dashboard displaying release counts and announcement cards](screenshots/release-dashboard.webp)

**Discord delivery — full videos and Shorts**

<img src="screenshots/discord-delivery.webp" alt="Discord release announcements with different colors for full videos and Shorts, thumbnails and hashtags" width="650">

**Telegram delivery**

<img src="screenshots/telegram-delivery.webp" alt="Formatted AI announcement in Telegram with a YouTube link and thumbnail preview" width="480">

<!-- Add the actual walkthrough recording link here when ready. -->

## Limitations

- A backup provider adds resilience, not guaranteed availability; each failed generation can take longer because both providers have bounded retries.
- RSS is a limited recent-upload feed; Shorts detection is best-effort, and scheduled Actions runs can be delayed.
- A video is marked processed after at least one platform succeeds (or when queued). Partial delivery failures are alerted, not automatically replayed to every platform.
- JSON state and shared workflow concurrency prevent ordinary repeat posting, but a crash, ambiguous delivery response or failed state push after sending can still cause duplicates. Exactly-once delivery is not guaranteed. Do not run live local and remote jobs simultaneously; reconcile state before retrying a failed commit.
- Public repositories expose pending drafts and announcement history. Use only public test material for this demo; confidential releases require private storage and access controls.
- Digest counts are current lifetime views and likes for videos announced in the last seven days, not seven-day growth. History begins when logging is enabled; it does not backfill earlier posts.
