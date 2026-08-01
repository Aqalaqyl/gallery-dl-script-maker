"""Tests for subreddit_scraper media extraction (no live Reddit calls)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from subreddit_scraper import MediaItem, SubredditScraper


@pytest.fixture
def scraper() -> SubredditScraper:
  return SubredditScraper(request_delay=0)


def test_extract_direct_image(scraper: SubredditScraper) -> None:
  post = {
      "id": "abc123",
      "title": "Sunset",
      "url": "https://i.redd.it/sunset.jpg",
      "permalink": "/r/pics/comments/abc123/sunset/",
      "domain": "i.redd.it",
      "post_hint": "image",
  }
  media = scraper.extract_media(post)
  assert media == [("image", "https://i.redd.it/sunset.jpg")]


def test_extract_reddit_video(scraper: SubredditScraper) -> None:
  post = {
      "id": "vid001",
      "title": "Clip",
      "url": "https://v.redd.it/abc",
      "permalink": "/r/videos/comments/vid001/clip/",
      "is_video": True,
      "media": {
          "reddit_video": {
              "fallback_url": "https://v.redd.it/abc/DASH_720.mp4?source=fallback",
          }
      },
  }
  media = scraper.extract_media(post)
  assert len(media) == 1
  assert media[0][0] == "video"
  assert media[0][1] == "https://v.redd.it/abc/DASH_720.mp4"


def test_extract_gallery(scraper: SubredditScraper) -> None:
  post = {
      "id": "gal001",
      "title": "Gallery",
      "url": "https://www.reddit.com/gallery/gal001",
      "permalink": "/r/pics/comments/gal001/gallery/",
      "is_gallery": True,
      "gallery_data": {
          "items": [{"media_id": "img1"}, {"media_id": "img2"}],
      },
      "media_metadata": {
          "img1": {"s": {"u": "https://i.redd.it/one.jpg"}},
          "img2": {"s": {"u": "https://i.redd.it/two.jpg"}},
      },
  }
  media = scraper.extract_media(post)
  assert len(media) == 2
  assert all(item[0] == "image" for item in media)


def test_text_post_returns_no_media(scraper: SubredditScraper) -> None:
  post = {
      "id": "txt001",
      "title": "Discussion thread",
      "url": "https://www.reddit.com/r/python/comments/txt001/discussion/",
      "domain": "self.python",
      "post_hint": "self",
  }
  assert scraper.extract_media(post) == []


def test_scrape_uses_submissions_only(scraper: SubredditScraper) -> None:
  sample_posts = [
      {
          "id": "img1",
          "title": "Photo",
          "url": "https://i.redd.it/photo.png",
          "permalink": "/r/test/comments/img1/photo/",
          "domain": "i.redd.it",
          "post_hint": "image",
      },
      {
          "id": "txt1",
          "title": "Text only",
          "url": "https://www.reddit.com/r/test/comments/txt1/text/",
          "domain": "self.test",
      },
  ]

  with patch.object(scraper, "fetch_posts", return_value=sample_posts):
    result = scraper.scrape("test", limit=2)

  assert result.posts_scanned == 2
  assert result.posts_with_media == 1
  assert result.images_found == 1
  assert len(result.items) == 1
  assert result.items[0].media_type == "image"


def test_download_media_writes_files(scraper: SubredditScraper, tmp_path: Path) -> None:
  items = [
      MediaItem(
          post_id="a1",
          post_title="Test",
          post_url="https://reddit.com/r/t/1",
          media_type="image",
          media_url="https://example.com/img.jpg",
          filename="a1_test_01.jpg",
      )
  ]

  mock_response = MagicMock()
  mock_response.iter_content.return_value = [b"fake-image-data"]
  mock_response.raise_for_status = MagicMock()

  with patch.object(scraper.session, "get", return_value=mock_response):
    scraper.download_media(items, tmp_path)

  assert (tmp_path / "images" / "a1_test_01.jpg").read_bytes() == b"fake-image-data"
  assert items[0].downloaded is True
