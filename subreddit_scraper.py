#!/usr/bin/env python3
"""
Scrape images and videos from a subreddit's posts (submissions only).

Comments are never fetched or processed — only top-level submissions are
paginated via Reddit's public JSON API.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests

REDDIT_BASE = "https://www.reddit.com"
DEFAULT_USER_AGENT = (
    "subreddit-media-scraper/1.0 "
    "(https://github.com/gallery-dl-script-maker; contact: script-user)"
)
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"}
VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov", ".mkv", ".m4v", ".gifv"}
IMAGE_DOMAINS = {"i.redd.it", "i.imgur.com", "preview.redd.it"}
VIDEO_DOMAINS = {"v.redd.it", "streamable.com", "redgifs.com", "gfycat.com"}


@dataclass
class MediaItem:
    post_id: str
    post_title: str
    post_url: str
    media_type: str  # "image" or "video"
    media_url: str
    filename: str
    downloaded: bool = False
    error: str | None = None


@dataclass
class ScrapeResult:
    subreddit: str
    posts_scanned: int = 0
    posts_with_media: int = 0
    images_found: int = 0
    videos_found: int = 0
    items: list[MediaItem] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


class SubredditScraper:
  def __init__(
      self,
      user_agent: str = DEFAULT_USER_AGENT,
      request_delay: float = 1.0,
      timeout: int = 30,
      client_id: str | None = None,
      client_secret: str | None = None,
  ) -> None:
    self.session = requests.Session()
    self.session.headers.update({
        "User-Agent": user_agent,
        "Accept": "application/json",
    })
    self.request_delay = request_delay
    self.timeout = timeout
    self._praw = None
    if client_id and client_secret:
      self._init_praw(client_id, client_secret, user_agent)

  def _init_praw(self, client_id: str, client_secret: str, user_agent: str) -> None:
    try:
      import praw
    except ImportError as exc:
      raise RuntimeError("PRAW is required for authenticated mode. Run: pip install praw") from exc

    self._praw = praw.Reddit(
        client_id=client_id,
        client_secret=client_secret,
        user_agent=user_agent,
    )
    self._praw.read_only = True

  def fetch_posts(self, subreddit: str, sort: str = "new", limit: int | None = None) -> list[dict[str, Any]]:
    """Paginate through subreddit submissions until exhausted or limit reached."""
    if self._praw is not None:
      return self._fetch_posts_praw(subreddit, sort=sort, limit=limit)
    return self._fetch_posts_json(subreddit, sort=sort, limit=limit)

  def _fetch_posts_praw(
      self,
      subreddit: str,
      sort: str = "new",
      limit: int | None = None,
  ) -> list[dict[str, Any]]:
    assert self._praw is not None
    sub = self._praw.subreddit(subreddit)
    fetch_limit = limit if limit is not None else None
    # Map sort names to PRAW listing methods
    listings = {
        "new": sub.new,
        "hot": sub.hot,
        "top": sub.top,
        "rising": sub.rising,
    }
    listing_fn = listings.get(sort, sub.new)
    posts: list[dict[str, Any]] = []

    for submission in listing_fn(limit=fetch_limit):
      posts.append(self._submission_to_dict(submission))
      if limit is not None and len(posts) >= limit:
        break
      time.sleep(self.request_delay * 0.1)

    return posts

  def _submission_to_dict(self, submission: Any) -> dict[str, Any]:
    """Convert a PRAW Submission into the dict shape used by extract_media."""
    data: dict[str, Any] = {
        "id": submission.id,
        "title": submission.title,
        "url": submission.url,
        "permalink": submission.permalink,
        "domain": submission.domain,
        "is_video": submission.is_video,
        "is_gallery": getattr(submission, "is_gallery", False),
        "post_hint": getattr(submission, "post_hint", None),
    }

    if submission.is_video and submission.media:
      data["media"] = submission.media

    if getattr(submission, "is_gallery", False):
      data["gallery_data"] = {"items": list(submission.gallery_data["items"])}
      data["media_metadata"] = dict(submission.media_metadata)

    if hasattr(submission, "preview") and submission.preview:
      data["preview"] = submission.preview

    return data

  def _fetch_posts_json(
      self,
      subreddit: str,
      sort: str = "new",
      limit: int | None = None,
  ) -> list[dict[str, Any]]:
    posts: list[dict[str, Any]] = []
    after: str | None = None
    page_size = 100

    while True:
      params: dict[str, Any] = {"limit": page_size, "raw_json": 1}
      if after:
        params["after"] = after

      url = f"{REDDIT_BASE}/r/{subreddit}/{sort}.json"
      response = self.session.get(url, params=params, timeout=self.timeout)
      if response.status_code == 429:
        retry_after = int(response.headers.get("Retry-After", "5"))
        time.sleep(retry_after)
        continue
      response.raise_for_status()

      payload = response.json()
      children = payload.get("data", {}).get("children", [])
      if not children:
        break

      for child in children:
        if child.get("kind") != "t3":
          continue
        posts.append(child["data"])
        if limit is not None and len(posts) >= limit:
          return posts

      after = payload.get("data", {}).get("after")
      if not after:
        break

      time.sleep(self.request_delay)

    return posts

  def extract_media(self, post: dict[str, Any]) -> list[tuple[str, str]]:
    """Return (media_type, url) pairs from a single submission."""
    media: list[tuple[str, str]] = []
    seen: set[str] = set()

    def add(media_type: str, url: str) -> None:
      if not url or url in seen:
        return
      seen.add(url)
      media.append((media_type, url))

    # Reddit gallery posts
    if post.get("is_gallery") and post.get("media_metadata"):
      metadata = post["media_metadata"]
      gallery = post.get("gallery_data", {}).get("items", [])
      for item in gallery:
        media_id = item.get("media_id")
        if not media_id or media_id not in metadata:
          continue
        source = metadata[media_id].get("s", {})
        url = source.get("u") or source.get("gif")
        if url:
          url = url.replace("&amp;", "&")
          add("image", url)

    # Reddit-hosted video
    if post.get("is_video"):
      reddit_video = post.get("media", {}).get("reddit_video", {})
      fallback = post.get("secure_media", {}).get("reddit_video", {})
      video = reddit_video or fallback
      url = video.get("fallback_url")
      if url:
        add("video", url.split("?")[0])

    # Direct URL on the submission (skip v.redd.it page links when video already extracted)
    url = post.get("url_overridden_by_dest") or post.get("url", "")
    if url and not (post.get("is_video") and "v.redd.it" in url):
      media_type = self._classify_url(url, post)
      if media_type:
        add(media_type, url)

    # Preview images (skip if we already have direct media)
    if not media and post.get("preview", {}).get("images"):
      preview_url = post["preview"]["images"][0].get("source", {}).get("url", "")
      if preview_url:
        preview_url = preview_url.replace("&amp;", "&")
        add("image", preview_url)

    return media

  def _classify_url(self, url: str, post: dict[str, Any]) -> str | None:
    parsed = urlparse(url)
    domain = parsed.netloc.lower().removeprefix("www.")
    path = parsed.path.lower()
    post_hint = post.get("post_hint", "")

    if post_hint == "image" or any(path.endswith(ext) for ext in IMAGE_EXTENSIONS):
      return "image"
    if domain in IMAGE_DOMAINS:
      return "image"

    if post.get("is_video") or post_hint in {"hosted:video", "rich:video"}:
      return "video"
    if any(path.endswith(ext) for ext in VIDEO_EXTENSIONS):
      return "video"
    if domain in VIDEO_DOMAINS:
      return "video"

    # imgur albums/direct links without extension
    if "imgur.com" in domain and "/a/" not in path and "/gallery/" not in path:
      return "image"

  def _safe_filename(self, title: str, post_id: str, index: int, url: str, media_type: str) -> str:
    slug = re.sub(r"[^\w\s-]", "", title).strip().replace(" ", "_")
    slug = slug[:80] if slug else "untitled"
    parsed = urlparse(url)
    ext = Path(parsed.path).suffix.lower()
    if not ext or len(ext) > 6:
      ext = ".mp4" if media_type == "video" else ".jpg"
    return f"{post_id}_{slug}_{index:02d}{ext}"

  def scrape(
      self,
      subreddit: str,
      sort: str = "new",
      limit: int | None = None,
  ) -> ScrapeResult:
    result = ScrapeResult(subreddit=subreddit)
    posts = self.fetch_posts(subreddit, sort=sort, limit=limit)

    for post in posts:
      result.posts_scanned += 1
      media_items = self.extract_media(post)
      if not media_items:
        continue

      result.posts_with_media += 1
      title = post.get("title", "")
      post_id = post.get("id", "unknown")
      permalink = f"{REDDIT_BASE}{post.get('permalink', '')}"

      for index, (media_type, media_url) in enumerate(media_items, start=1):
        if media_type == "image":
          result.images_found += 1
        else:
          result.videos_found += 1

        filename = self._safe_filename(title, post_id, index, media_url, media_type)
        result.items.append(
            MediaItem(
                post_id=post_id,
                post_title=title,
                post_url=permalink,
                media_type=media_type,
                media_url=media_url,
                filename=filename,
            )
        )

    return result

  def download_media(self, items: list[MediaItem], output_dir: Path) -> None:
    images_dir = output_dir / "images"
    videos_dir = output_dir / "videos"
    images_dir.mkdir(parents=True, exist_ok=True)
    videos_dir.mkdir(parents=True, exist_ok=True)

    for item in items:
      target_dir = images_dir if item.media_type == "image" else videos_dir
      target_path = target_dir / item.filename

      if target_path.exists():
        item.downloaded = True
        continue

      try:
        response = self.session.get(item.media_url, stream=True, timeout=self.timeout)
        response.raise_for_status()
        with open(target_path, "wb") as handle:
          for chunk in response.iter_content(chunk_size=8192):
            if chunk:
              handle.write(chunk)
        item.downloaded = True
        time.sleep(0.25)
      except requests.RequestException as exc:
        item.error = str(exc)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
  parser = argparse.ArgumentParser(
      description="Scrape images and videos from subreddit posts (comments ignored).",
  )
  parser.add_argument("subreddit", help="Subreddit name without r/ prefix")
  parser.add_argument(
      "-o",
      "--output",
      type=Path,
      default=Path("downloads"),
      help="Output directory (default: downloads)",
  )
  parser.add_argument(
      "--sort",
      choices=["new", "hot", "top", "rising"],
      default="new",
      help="Submission sort order (default: new)",
  )
  parser.add_argument(
      "--limit",
      type=int,
      default=None,
      help="Maximum number of posts to scan (default: all available)",
  )
  parser.add_argument(
      "--metadata-only",
      action="store_true",
      help="Collect media URLs without downloading files",
  )
  parser.add_argument(
      "--delay",
      type=float,
      default=1.0,
      help="Seconds between Reddit API page requests (default: 1.0)",
  )
  parser.add_argument(
      "--user-agent",
      default=DEFAULT_USER_AGENT,
      help="Custom User-Agent string for Reddit requests",
  )
  parser.add_argument(
      "--client-id",
      default=os.environ.get("REDDIT_CLIENT_ID"),
      help="Reddit API client ID (or set REDDIT_CLIENT_ID). Enables PRAW mode.",
  )
  parser.add_argument(
      "--client-secret",
      default=os.environ.get("REDDIT_CLIENT_SECRET"),
      help="Reddit API client secret (or set REDDIT_CLIENT_SECRET)",
  )
  return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
  args = parse_args(argv)
  subreddit = args.subreddit.removeprefix("r/").strip("/")

  scraper = SubredditScraper(
      user_agent=args.user_agent,
      request_delay=args.delay,
      client_id=args.client_id,
      client_secret=args.client_secret,
  )
  output_dir = args.output / subreddit

  print(f"Scanning r/{subreddit} ({args.sort})...")
  try:
    result = scraper.scrape(subreddit, sort=args.sort, limit=args.limit)
  except requests.HTTPError as exc:
    print(f"Reddit API error: {exc}", file=sys.stderr)
    return 1

  print(
      f"Scanned {result.posts_scanned} posts — "
      f"found {result.images_found} images and {result.videos_found} videos "
      f"across {result.posts_with_media} posts."
  )

  if not result.items:
    print("No media found.")
    return 0

  output_dir.mkdir(parents=True, exist_ok=True)

  if not args.metadata_only:
    print(f"Downloading to {output_dir}...")
    scraper.download_media(result.items, output_dir)

  metadata_path = output_dir / "metadata.json"
  payload = {
      "subreddit": result.subreddit,
      "posts_scanned": result.posts_scanned,
      "posts_with_media": result.posts_with_media,
      "images_found": result.images_found,
      "videos_found": result.videos_found,
      "items": [asdict(item) for item in result.items],
  }
  metadata_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

  downloaded = sum(1 for item in result.items if item.downloaded)
  failed = sum(1 for item in result.items if item.error)
  print(f"Saved metadata to {metadata_path}")
  if not args.metadata_only:
    print(f"Downloaded {downloaded} files ({failed} failed).")

  return 0 if failed == 0 else 2


if __name__ == "__main__":
  raise SystemExit(main())
