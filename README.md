# utheon-scraper

Scrapes education/study creator profiles from Instagram and YouTube (and optionally TikTok) to build influencer outreach lists with emails, follower counts, engagement rates, and recent activity.

---

## Setup

### 1. Create a virtual environment

```bash
cd utheon-scraper
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install dependencies

```bash
pip install -e .
```

### 3. (Optional) Add TikTok support

TikTok scraping uses a Playwright-based unofficial API and requires extra setup:

```bash
pip install TikTokApi playwright
playwright install chromium
```

Then uncomment `- tiktok` in `config.yaml`.

### 4. Get a YouTube Data API v3 key

1. Go to [console.cloud.google.com](https://console.cloud.google.com)
2. Create a project (or select an existing one)
3. Enable **YouTube Data API v3**
4. Go to Credentials → Create Credentials → API Key
5. Paste the key into `config.yaml` under `api_keys.youtube_data_api_v3`

The free tier gives you 10,000 units/day. A typical run with 10 keywords costs ~700 units.

### 5. Configure

Edit `config.yaml`:

```yaml
keywords:
  - "study with me"
  - "SAT prep"
  - "AP exam study"
  # ... add more

platforms:
  - instagram
  - youtube
  # - tiktok  # Uncomment if you completed TikTok setup

api_keys:
  youtube_data_api_v3: "YOUR_KEY_HERE"
```

---

## Usage

```bash
# Run with config file defaults
utheon-scraper --config config.yaml

# Override keywords inline
utheon-scraper --keywords "study with me" --keywords "SAT prep"

# Scrape only YouTube
utheon-scraper --platforms youtube

# Relax filters: include creators without emails, lower follower floor
utheon-scraper --no-require-email --min-followers 1000

# Preview what will run without making requests
utheon-scraper --dry-run

# Verbose logging (see all profile fetches and email extraction detail)
utheon-scraper --log-level DEBUG
```

### All flags

| Flag | Default | Description |
|---|---|---|
| `--config PATH` | `config.yaml` | Path to config file |
| `--keywords TEXT` | (from config) | Override keywords; repeatable |
| `--platforms CHOICE` | (from config) | `tiktok`, `instagram`, `youtube`; repeatable |
| `--min-followers INT` | 5000 | Minimum follower count |
| `--max-followers INT` | 200000 | Maximum follower count |
| `--require-email / --no-require-email` | require | Filter to creators with emails |
| `--max-age-days INT` | 30 | Exclude creators who haven't posted recently |
| `--output PATH` | `output.csv` | Output CSV file path |
| `--log-level LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` |
| `--dry-run` | false | Validate config and show plan, no requests |

---

## Output

### CSV columns

| Column | Description |
|---|---|
| `display_name` | Creator's display name |
| `username` | Handle (no @) or channel name |
| `platform` | `tiktok`, `instagram`, or `youtube` |
| `follower_count` | Raw number |
| `email` | Extracted from bio or link-in-bio page |
| `bio` | Full bio text (newlines replaced with `\|`) |
| `profile_url` | Direct link to profile |
| `last_post_date` | Most recent post date (`YYYY-MM-DD`) |
| `engagement_rate` | `(avg_likes + avg_comments) / followers` |
| `source_keyword` | Which keyword(s) surfaced this creator |

### Console summary

```
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  utheon-scraper results summary
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Platforms scraped:           Instagram, Youtube
  Keywords searched:           10
  Total profiles found (raw):  214
  After deduplication:         189
  Profiles with email:         73
  Passed all filters:          41
  Output file:                 output.csv
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
```

---

## Email extraction

Emails are extracted in two stages:

1. **Bio text** — regex scan of the profile bio
2. **Link-in-bio pages** — if the bio contains a Linktree, Beacons, Koji, or similar URL, the tool follows it and scans for emails

Supported link-in-bio domains (configurable in `config.yaml`):
`linktr.ee`, `beacons.ai`, `koji.to`, `allmylinks.com`, `bio.site`, `tap.bio`, `linkin.bio`, `stan.store`, `campsite.bio`

---

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Success |
| 1 | Config/fatal error |
| 2 | Partial success (some platforms skipped) |

---

## Troubleshooting

**Instagram returns no results**
Instagram's hashtag explore page changes structure frequently. Try `--log-level DEBUG` to see what HTML is being returned. You may need to update the regex patterns in `platforms/instagram.py`.

**YouTube quota exceeded**
You've used your 10,000 daily units. The tool logs this and continues with other platforms. Wait until the quota resets (midnight Pacific) or create a second API key in a new project.

**TikTok scraper fails**
TikTok aggressively blocks automated access. Try increasing `tiktok_delay_seconds` in config. If it continues to fail, disable TikTok and focus on Instagram + YouTube — they typically yield the most results.

**`playwright install chromium` fails**
Make sure you have the virtual environment activated and `playwright` is installed: `pip install playwright && playwright install chromium`.
