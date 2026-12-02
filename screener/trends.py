"""YouTube で「今どのテーマが見られているか」を測る（YouTube Data API v3・公式）。

認証: Google Cloud で YouTube Data API v3 を有効にし、API キーを環境変数 YOUTUBE_API_KEY に設定。

仕組み: キーワードごとに「直近 N 日に投稿された動画」を再生数順に検索し、
上位動画の合計再生数を関心度とする。

クォータ（1日の利用上限）: 標準で 10,000 ユニット/日。
  search.list = 100 ユニット、videos.list = 1 ユニット
  → 1キーワードあたり約101ユニット。1日に約90キーワードまで。
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

API = "https://www.googleapis.com/youtube/v3"


@dataclass
class Trend:
    keyword: str
    total_views: int
    videos: int
    top_title: str = ""
    top_url: str = ""
    top_views: int = 0


class YouTubeTrends:
    def __init__(self, api_key: str | None = None):
        import requests

        self.api_key = api_key or os.environ.get("YOUTUBE_API_KEY")
        if not self.api_key:
            raise RuntimeError("環境変数 YOUTUBE_API_KEY が未設定です")
        self.session = requests.Session()

    def _get(self, path: str, **params) -> dict:
        res = self.session.get(f"{API}/{path}", params={**params, "key": self.api_key}, timeout=30)
        if res.status_code != 200:
            raise RuntimeError(f"YouTube API {res.status_code}: {res.text[:200]}")
        return res.json()

    def keyword(self, kw: str, days: int = 7, n: int = 10) -> Trend:
        after = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        found = self._get("search", part="id", q=kw, type="video", order="viewCount",
                          publishedAfter=after, regionCode="JP", relevanceLanguage="ja", maxResults=n)
        ids = [it["id"]["videoId"] for it in found.get("items", [])]
        if not ids:
            return Trend(kw, 0, 0)
        stats = self._get("videos", part="statistics,snippet", id=",".join(ids))
        items = stats.get("items", [])
        views = [(int(v["statistics"].get("viewCount", 0)), v) for v in items]
        top_views, top = max(views, key=lambda x: x[0])
        return Trend(kw, sum(v for v, _ in views), len(items), top["snippet"]["title"],
                     f"https://www.youtube.com/watch?v={top['id']}", top_views)

    def measure(self, keywords: list[str], days: int = 7, verbose: bool = True) -> list[Trend]:
        out = []
        for kw in keywords:
            try:
                t = self.keyword(kw, days)
                out.append(t)
                if verbose:
                    print(f"  トレンド「{kw}」: 直近{days}日の上位{t.videos}本 合計{t.total_views:,}回")
            except Exception as e:
                if verbose:
                    print(f"  トレンド「{kw}」取得失敗: {e}")
                if "quota" in str(e).lower():
                    break
        return sorted(out, key=lambda t: t.total_views, reverse=True)
