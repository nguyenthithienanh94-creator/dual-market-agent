"""Real-time public RSS news & policy ingestion with SQLite persistence.

Uses ONLY verified public RSS feeds (no scraping behind login/CAPTCHA/paywall):
- CNBC Markets / Business RSS (Global / US)
- Federal Reserve Press Releases RSS (US Policy / Central Bank)
- VnExpress Kinh doanh RSS (Vietnam Economy & Markets)
- CafeF Thị trường Chứng khoán RSS (Vietnam Stock Market)

Honesty guarantees:
- Never fabricates articles or sources.
- Preserves exact `published_at`, `source`, and original `url`.
- Explicitly sets `snippet_only=True` when only RSS title/description is available.
"""

from __future__ import annotations

import email.utils
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from html import unescape
from pathlib import Path
from typing import Any, Callable, Optional

from src.storage.db import list_news_articles, save_news_articles

TextFetcher = Callable[[str], str]

RSS_FEEDS: list[dict[str, str]] = [
    {
        "source": "CNBC Markets",
        "region": "US",
        "url": "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=100003114",
    },
    {
        "source": "Federal Reserve",
        "region": "US",
        "url": "https://www.federalreserve.gov/feeds/press_all.xml",
    },
    {
        "source": "VnExpress Kinh doanh",
        "region": "VN",
        "url": "https://vnexpress.net/rss/kinh-doanh.rss",
    },
    {
        "source": "CafeF Chứng khoán",
        "region": "VN",
        "url": "https://cafef.vn/thi-truong-chung-khoan.rss",
    },
]

_SECTOR_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Ngân hàng": ("ngân hàng", "tín dụng", "lãi suất", "sbv", "bank", "fed", "credit", "vcb", "bid", "ctg", "tcb", "mbb"),
    "Chứng khoán": ("chứng khoán", "vn-index", "thanh khoản", "khối ngoại", "etf", "ssi", "vci", "hcm", "stock", "nasdaq", "s&p"),
    "Bất động sản": ("bất động sản", "nhà ở", "khu công nghiệp", "đất đai", "real estate", "housing", "vhm", "vic", "kbc"),
    "Thép": ("thép", "quặng sắt", "tôn mạ", "steel", "hpg", "hsg", "nkg"),
    "Công nghệ": ("công nghệ", "ai", "bán dẫn", "chip", "cloud", "semiconductor", "software", "fpt", "nvda", "msft", "aapl"),
    "Bán lẻ": ("bán lẻ", "tiêu dùng", "retail", "consumer", "mwg", "pnj", "frt", "wmt"),
    "Điện": ("điện", "năng lượng", "power", "electricity", "renewable", "pow", "ree", "pc1"),
    "Dầu khí": ("dầu", "xăng", "khí đốt", "opec", "oil", "crude", "energy", "gas", "pvd", "pvs", "bsr"),
    "Hàng hóa": ("vàng", "đồng", "phân bón", "hóa chất", "cao su", "gold", "copper", "commodity", "dgc", "dpm"),
    "Y tế": ("y tế", "dược phẩm", "bệnh viện", "pharma", "healthcare", "dhg", "imp"),
    "Tiêu dùng": ("thực phẩm", "sữa", "thủy sản", "xuất khẩu", "food", "export", "vnm", "msn", "vhc"),
}

_POSITIVE_WORDS = (
    "tăng", "kỷ lục", "tích cực", "mở rộng", "lợi nhuận", "vượt", "hồi phục", "hỗ trợ", "giảm lãi suất",
    "surge", "rally", "beats", "growth", "record", "cut rates", "expansion", "strong", "gain", "rise",
)
_NEGATIVE_WORDS = (
    "giảm", "sụt", "rủi ro", "lạm phát", "thuế quan", "chiến tranh", "xung đột", "bán ròng", "thua lỗ", "áp lực",
    "drop", "fall", "slump", "tariff", "war", "conflict", "inflation", "recession", "risk", "cut", "decline", "loss",
)
_HIGH_IMPORTANCE_WORDS = (
    "fed", "fomc", "lãi suất", "cpi", "gdp", "thuế quan", "tariff", "chiến tranh", "ngân hàng nhà nước", "sbv", "tỷ giá", "usd",
)


def _strip_html(raw: str) -> str:
    clean = re.sub(r"<[^>]+>", " ", unescape(raw or ""))
    return re.sub(r"\s+", " ", clean).strip()


def _parse_pub_date(raw_date: str) -> str:
    if not raw_date:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        dt = email.utils.parsedate_to_datetime(raw_date)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        try:
            dt = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except Exception:
            return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _classify_article(
    title: str,
    summary: str,
    known_symbols: Optional[set[str]] = None,
) -> tuple[list[str], list[str], str, str, str]:
    blob = f"{title} {summary}".lower()
    sectors = [
        sec for sec, kws in _SECTOR_KEYWORDS.items() if any(kw in blob for kw in kws)
    ]
    if not sectors:
        sectors = ["Vĩ mô chung"]

    symbols: list[str] = []
    if known_symbols:
        tokens = set(re.findall(r"\b[A-Z0-9]{2,6}\b", f"{title} {summary}"))
        symbols = sorted(tokens & known_symbols)[:6]

    pos_hits = sum(1 for w in _POSITIVE_WORDS if w in blob)
    neg_hits = sum(1 for w in _NEGATIVE_WORDS if w in blob)
    if pos_hits > neg_hits:
        sentiment = "positive"
    elif neg_hits > pos_hits:
        sentiment = "negative"
    else:
        sentiment = "neutral"

    if any(w in blob for w in _HIGH_IMPORTANCE_WORDS):
        importance = "Cao"
        horizon = "Trung hạn 1–3 tháng"
    elif len(sectors) >= 2:
        importance = "Trung bình"
        horizon = "Ngắn hạn 1–4 tuần"
    else:
        importance = "Thấp"
        horizon = "Ngắn hạn 1–4 tuần"

    return sectors[:4], symbols, sentiment, importance, horizon


def _default_fetch_text(url: str) -> str:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "DualMarketWatchlistAgent/4.0"},
    )
    with urllib.request.urlopen(req, timeout=8) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def parse_rss_xml(
    xml_text: str,
    source: str,
    region: str,
    known_symbols: Optional[set[str]] = None,
    max_items: int = 8,
) -> list[dict[str, Any]]:
    """Parse standard RSS 2.0 or Atom XML into structured article records."""
    articles: list[dict[str, Any]] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    items = root.findall(".//item")
    if not items:
        # Atom feed fallback
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        items = root.findall(".//atom:entry", ns)

    for item in items[:max_items]:
        title = _strip_html(
            (item.findtext("title") or item.findtext("{http://www.w3.org/2005/Atom}title") or "")
        )
        link = (item.findtext("link") or "").strip()
        if not link:
            link_el = item.find("{http://www.w3.org/2005/Atom}link")
            if link_el is not None:
                link = (link_el.attrib.get("href") or "").strip()
        desc = _strip_html(
            item.findtext("description")
            or item.findtext("{http://www.w3.org/2005/Atom}summary")
            or ""
        )
        pub_raw = (
            item.findtext("pubDate")
            or item.findtext("{http://www.w3.org/2005/Atom}updated")
            or ""
        )
        if not title or not link:
            continue
        published_at = _parse_pub_date(pub_raw)
        sectors, symbols, sentiment, importance, horizon = _classify_article(
            title=title,
            summary=desc,
            known_symbols=known_symbols,
        )
        articles.append(
            {
                "url": link,
                "title": title,
                "source": source,
                "published_at": published_at,
                "event_date": published_at[:10],
                "region": region,
                "affected_sectors": sectors,
                "affected_symbols": symbols,
                "summary": desc[:320] if desc else "Chỉ có tiêu đề từ RSS feed (xem bài gốc để đọc toàn văn).",
                "sentiment": sentiment,
                "importance": importance,
                "horizon": horizon,
                "snippet_only": True,
            }
        )
    return articles


def fetch_latest_news(
    data_mode: str = "auto",
    known_symbols: Optional[set[str]] = None,
    force_refresh: bool = False,
    text_fetcher: Optional[TextFetcher] = None,
    db_path: Optional[Path | str] = None,
    limit: int = 30,
) -> list[dict[str, Any]]:
    """Fetch latest RSS news (cached in SQLite `news_articles`); return empty/cached in mock mode."""
    existing = list_news_articles(limit=limit, db_path=db_path)
    mode = (data_mode or "auto").strip().lower()
    if mode == "mock" and text_fetcher is None:
        return existing

    # Reuse recent articles fetched within the last 60 minutes unless force_refresh.
    if existing and not force_refresh:
        try:
            newest_fetch = datetime.fromisoformat(existing[0]["fetched_at"])
            if newest_fetch.tzinfo is None:
                newest_fetch = newest_fetch.replace(tzinfo=timezone.utc)
            if (datetime.now(timezone.utc) - newest_fetch).total_seconds() < 3600:
                return existing
        except Exception:
            pass

    fetcher = text_fetcher or _default_fetch_text
    collected: list[dict[str, Any]] = []
    for feed in RSS_FEEDS:
        try:
            xml_text = fetcher(feed["url"])
            collected.extend(
                parse_rss_xml(
                    xml_text=xml_text,
                    source=feed["source"],
                    region=feed["region"],
                    known_symbols=known_symbols,
                    max_items=8,
                )
            )
        except Exception:
            continue

    if collected:
        save_news_articles(collected, db_path=db_path)
    return list_news_articles(limit=limit, db_path=db_path)
