# Subreddit Media Scraper

A Python CLI tool that scrapes **images and videos from subreddit posts** (submissions only). Comment sections are never fetched or processed.

## Features

- Paginates through an entire subreddit (or up to a post limit)
- Detects:
  - Direct image links (`i.redd.it`, imgur, etc.)
  - Reddit gallery posts
  - Reddit-hosted videos (`v.redd.it`)
  - External video links (streamable, redgifs, etc.)
- Downloads media into organized folders
- Saves a `metadata.json` manifest with post titles, URLs, and download status
- Respects Reddit rate limits with configurable delays

## Setup

```bash
pip install -r requirements.txt
```

### Optional: Reddit API credentials

Reddit sometimes blocks unauthenticated requests from certain networks. If you get 403 errors, create a [Reddit app](https://www.reddit.com/prefs/apps) (choose "script") and set:

```bash
export REDDIT_CLIENT_ID="your_client_id"
export REDDIT_CLIENT_SECRET="your_client_secret"
```

Or pass them via CLI flags: `--client-id` and `--client-secret`.

## Usage

Scrape all posts from a subreddit and download media:

```bash
python subreddit_scraper.py pics
```

Common options:

```bash
# Save to a custom directory
python subreddit_scraper.py earthporn -o ./my_downloads

# Only scan the 500 newest posts
python subreddit_scraper.py wallpapers --limit 500

# Collect URLs without downloading files
python subreddit_scraper.py art --metadata-only

# Sort by top posts instead of new
python subreddit_scraper.py videos --sort top

# Slower requests to avoid rate limiting
python subreddit_scraper.py gifs --delay 2.0
```

## Output structure

```
downloads/
  pics/
    images/
      abc123_sunset_over_mountains_01.jpg
    videos/
      def456_cool_clip_01.mp4
    metadata.json
```

## Notes

- Uses Reddit's public JSON API — no API key required.
- Only **submissions** (posts) are scanned; **comments are ignored entirely**.
- Reddit may rate-limit aggressive scraping. Increase `--delay` if you see 429 errors.
- Some external hosts (e.g. YouTube embeds) are linked in posts but not always directly downloadable; those are skipped unless the post URL points to a direct media file.
