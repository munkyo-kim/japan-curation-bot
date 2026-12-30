#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""✈️ 일본 여행·항공권·엔화·신상 굿즈 — 데일리 다이제스트 수집기 (MVP)

- Python 3 표준 라이브러리만 사용합니다. (requests, feedparser 등 설치 불필요)
- 기본 동작은 '드라이런': output/sample_digest.md 를 만들고 표준출력으로 찍습니다.
- 텔레그램 발송은 --send 플래그와 환경변수 TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID 가
  '둘 다' 있을 때만 일어납니다. 플래그 없이 환경변수만 있어도 발송하지 않습니다.

사용 예:
    python3 collector.py                       # 드라이런 (--dry-run 과 동일)
    python3 collector.py --dry-run
    python3 collector.py --send                # 실제 발송 (GitHub Secrets 필요)
    python3 collector.py --config config.json --output output/sample_digest.md

종료 코드:
    0  성공
    1  수집 실패로 다이제스트를 만들 수 없음
    2  --send 를 줬는데 텔레그램 환경변수가 없음
    3  텔레그램 발송 실패
"""

from __future__ import annotations

import argparse
import email.utils
import http.client
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

try:
    from zoneinfo import ZoneInfo

    KST = ZoneInfo("Asia/Seoul")
except Exception:  # pragma: no cover - tzdata 없는 환경 대비
    KST = timezone(timedelta(hours=9))

BASE_DIR = Path(__file__).resolve().parent
WEEKDAYS_KO = ["월", "화", "수", "목", "금", "토", "일"]
DEFAULT_USER_AGENT = "JapanCurationDigest/1.0 (personal Telegram curation bot; low-volume RSS reader)"


# ---------------------------------------------------------------------------
# 공통 유틸
# ---------------------------------------------------------------------------
def log(msg: str) -> None:
    print(msg, file=sys.stderr)


class MissingSecretsError(RuntimeError):
    """--send 인데 텔레그램 환경변수가 없을 때."""


def load_config(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        cfg = json.load(fh)
    if not isinstance(cfg, dict):
        raise ValueError("config.json 최상위는 객체여야 합니다.")
    if "feeds" not in cfg or not isinstance(cfg["feeds"], list):
        raise ValueError("config.json 에 feeds 목록이 없습니다.")
    return cfg


def _describe_http_error(err: BaseException) -> str:
    if isinstance(err, urllib.error.HTTPError):
        return f"HTTP {err.code}"
    if isinstance(err, urllib.error.URLError):
        return f"연결 오류: {err.reason}"
    return f"{type(err).__name__}: {err}"


def http_get(url: str, coll_cfg: dict[str, Any], accept: str | None = None) -> bytes:
    """GET 요청 + 짧은 재시도. 실패 시 RuntimeError."""
    timeout = float(coll_cfg.get("timeout_seconds", 15))
    retries = int(coll_cfg.get("retry_count", 1))
    headers = {
        "User-Agent": coll_cfg.get("user_agent", DEFAULT_USER_AGENT),
        "Accept": accept
        or "application/rss+xml, application/atom+xml, application/xml, application/json;q=0.9, */*;q=0.8",
        "Accept-Language": "ko-KR,ko;q=0.9,ja;q=0.8,en;q=0.7",
    }
    last_err: BaseException | None = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except (OSError, http.client.HTTPException, ValueError) as err:  # URLError/HTTPError/timeout 포함
            last_err = err
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
    assert last_err is not None
    raise RuntimeError(_describe_http_error(last_err))


def fmt_date_long(dt: datetime) -> str:
    return f"{dt.year}년 {dt.month}월 {dt.day}일 ({WEEKDAYS_KO[dt.weekday()]})"


def fmt_item_time(dt: datetime | None, now: datetime) -> str:
    if dt is None:
        return ""
    if dt.year != now.year:
        return f"{dt.year}.{dt.month:02d}.{dt.day:02d} {dt:%H:%M}"
    return f"{dt.month:02d}.{dt.day:02d} {dt:%H:%M}"


# ---------------------------------------------------------------------------
# 환율
# ---------------------------------------------------------------------------
def fetch_fx(fx_cfg: dict[str, Any], coll_cfg: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """무료 공개 환율 API에서 JPY→KRW 를 가져온다.

    반환: (fx_dict | None, 오류메시지 | None)
    fx_dict = {
      "rate_per_100": 818.35,       # 100엔당 원화
      "rate_per_unit": 8.1835,      # 1엔당 원화
      "unit": 100,
      "quote": "KRW",
      "provider": "exchangerate-api.com",
      "updated_at": datetime(KST) | None,
      "updated_is_date_only": bool,
    }
    """
    quote = str(fx_cfg.get("quote", "KRW")).upper()
    unit = float(fx_cfg.get("unit", 100))
    candidates: list[tuple[str, str, str]] = []
    if fx_cfg.get("api_url"):
        candidates.append(("exchangerate-api.com", str(fx_cfg["api_url"]), "erapi"))
    if fx_cfg.get("fallback_api_url"):
        candidates.append(("frankfurter.dev (ECB)", str(fx_cfg["fallback_api_url"]), "frankfurter"))

    errors: list[str] = []
    for provider, url, kind in candidates:
        try:
            data = json.loads(http_get(url, coll_cfg, accept="application/json").decode("utf-8"))
            if kind == "erapi":
                if data.get("result") != "success":
                    raise RuntimeError(f"result={data.get('result')}")
                per_unit = float(data["rates"][quote])
                ts = data.get("time_last_update_unix")
                updated = (
                    datetime.fromtimestamp(int(ts), tz=timezone.utc).astimezone(KST) if ts else None
                )
                date_only = False
            else:  # frankfurter: {"amount":1.0,"base":"JPY","date":"2026-12-29","rates":{"KRW":8.17}}
                if str(data.get("base", "")).upper() != "JPY":
                    raise RuntimeError(f"base={data.get('base')}")
                per_unit = float(data["rates"][quote])
                d = data.get("date")
                updated = (
                    datetime.strptime(d, "%Y-%m-%d").replace(tzinfo=KST) if isinstance(d, str) else None
                )
                date_only = True
            if per_unit <= 0:
                raise RuntimeError("환율 값이 0 이하")
            return (
                {
                    "rate_per_100": round(per_unit * unit, 2),
                    "rate_per_unit": per_unit,
                    "unit": int(unit),
                    "quote": quote,
                    "provider": provider,
                    "updated_at": updated,
                    "updated_is_date_only": date_only,
                },
                None,
            )
        except Exception as err:  # noqa: BLE001 - 다음 후보 API로 넘어감
            errors.append(f"{provider}: {_describe_http_error(err) if isinstance(err, (OSError, http.client.HTTPException)) else err}")
    return None, " / ".join(errors) if errors else "환율 API가 설정되지 않음"


def evaluate_fx(fx: dict[str, Any], fx_cfg: dict[str, Any]) -> dict[str, Any]:
    """목표가 기준으로 환율 문구·강조 여부를 정한다."""
    rate = float(fx["rate_per_100"])
    target = float(fx_cfg.get("target_krw_per_100jpy", 900))
    extra_low = float(fx_cfg.get("extra_low_krw_per_100jpy", target))
    expensive = float(fx_cfg.get("expensive_at_or_above_krw_per_100jpy", 1050))
    labels = fx_cfg.get("labels", {})
    gap = abs(rate - target)
    fmt_ctx = {
        "target": f"{target:,.0f}",
        "gap": f"{gap:,.2f}",
        "expensive": f"{expensive:,.0f}",
        "rate": f"{rate:,.2f}",
    }

    def label(key: str, default: str) -> str:
        try:
            return str(labels.get(key, default)).format(**fmt_ctx)
        except (KeyError, IndexError, ValueError):
            return default.format(**fmt_ctx)

    if rate <= extra_low:
        tone, highlight = "extra_low", True
        text = label("extra_low", "🔥🔥 역대급 엔저 구간! 목표가({target}원)보다 {gap}원이나 싸요")
    elif rate <= target:
        tone, highlight = "below_target", True
        text = label("below_target", "🔥 목표가({target}원) 이하! 지금 환전·결제하기 좋은 구간이에요")
    elif rate <= target * 1.03:
        tone, highlight = "near_target", False
        text = label("near_target", "👀 목표가({target}원) 근접! 조금만 더 내려가면 좋아요")
    elif rate >= expensive:
        tone, highlight = "expensive", False
        text = label("expensive", "💸 엔화가 비싼 구간이에요 (기준 {expensive}원 이상)")
    else:
        tone, highlight = "above_target", False
        text = label("above_target", "🙂 목표가({target}원) 위 — 아직은 관망 구간")

    if rate <= target:
        gap_text = f"목표가 {fmt_ctx['target']}원보다 {fmt_ctx['gap']}원 낮음"
    else:
        gap_text = f"목표가 {fmt_ctx['target']}원보다 {fmt_ctx['gap']}원 높음"
    return {
        "rate_per_100": rate,
        "tone": tone,
        "highlight": highlight,
        "label": text,
        "gap_text": gap_text,
        "target": target,
    }


# ---------------------------------------------------------------------------
# RSS 수집
# ---------------------------------------------------------------------------
@dataclass
class Article:
    title: str
    url: str
    source: str
    published: datetime | None
    feed_id: str
    feed_name: str
    section: str
    key: str = ""


@dataclass
class CollectStats:
    feeds_total: int = 0
    feeds_ok: int = 0
    skipped_duplicates: int = 0
    skipped_seen: int = 0
    collected: int = 0
    per_feed: list[tuple[str, int]] = field(default_factory=list)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _parse_date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    raw = raw.strip()
    try:
        dt = email.utils.parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(KST)
    except (TypeError, ValueError, IndexError):
        pass
    try:
        iso = raw.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(KST)
    except ValueError:
        return None


def clean_title_and_source(raw_title: str, raw_source: str) -> tuple[str, str]:
    """Google News 제목의 ' - 출처' 꼬리를 떼어내고 제목·출처를 분리한다."""
    title = re.sub(r"\s+", " ", raw_title or "").strip()
    source = re.sub(r"\s+", " ", raw_source or "").strip()
    if " - " in title:
        head, tail = title.rsplit(" - ", 1)
        tail_s = tail.strip()
        if source and tail_s == source:
            title = head.strip()
        elif not source and 0 < len(tail_s) <= 30:
            title = head.strip()
            source = tail_s
    # '＜画像5 / 10＞' 같은 이미지 갤러리 접두어 제거
    title = re.sub(r"^[＜<]?이미지\s*\d+\s*/\s*\d+\s*[＞>]?\s*", "", title)
    title = re.sub(r"^[＜<]?画像\s*\d+\s*/\s*\d+\s*[＞>]?\s*", "", title)
    # 출처가 URL 로만 오는 경우 도메인만 남긴다. (예: https://www.diarypoint.com/ -> diarypoint.com)
    if source.startswith(("http://", "https://")):
        netloc = urllib.parse.urlparse(source).netloc
        if netloc:
            source = netloc[4:] if netloc.startswith("www.") else netloc
    return title.strip(), source.strip()


def dedupe_key(title: str) -> str:
    norm = unicodedata.normalize("NFKC", title).lower()
    return re.sub(r"[\W_]+", "", norm)


def passes_filters(title: str, feed: dict[str, Any]) -> bool:
    """피드별 선택 필터 (제목 기준). config.json 에서 include_any / exclude_keywords 로 조절."""
    low = title.lower()
    include_any = [str(k) for k in (feed.get("include_any") or []) if str(k).strip()]
    if include_any and not any(k.lower() in low for k in include_any):
        return False
    exclude_keywords = [str(k) for k in (feed.get("exclude_keywords") or []) if str(k).strip()]
    if any(k.lower() in low for k in exclude_keywords):
        return False
    return True


def parse_feed(raw: bytes, feed: dict[str, Any], max_age_days: int, now: datetime) -> list[Article]:
    """RSS 2.0 / Atom XML 을 Article 목록으로 (최신순, 피드 내 중복 제거)."""
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as err:
        raise RuntimeError(f"XML 파싱 실패: {err}") from None

    # RSS 2.0: rss/channel/item, Atom: feed/entry
    nodes = [el for el in root.iter() if _local(el.tag) in ("item", "entry")]
    cutoff = now - timedelta(days=max_age_days)
    articles: list[Article] = []
    seen_local: set[str] = set()

    for node in nodes:
        title_raw = ""
        link = ""
        source = ""
        date_raw = ""
        for child in node:
            name = _local(child.tag)
            if name == "title":
                title_raw = (child.text or "").strip()
            elif name == "link":
                href = child.get("href")
                if href and child.get("rel", "alternate") == "alternate":
                    link = href.strip()
                elif not href and (child.text or "").strip():
                    link = (child.text or "").strip()
            elif name == "source":
                source = (child.text or "").strip()
            elif name in ("pubDate", "published", "updated", "date"):
                if not date_raw or name == "pubDate":
                    date_raw = (child.text or "").strip()
        if not title_raw or not link:
            continue
        published = _parse_date(date_raw)
        if published is not None and published < cutoff:
            continue
        title, src = clean_title_and_source(title_raw, source)
        if not title:
            continue
        if not passes_filters(title, feed):
            continue
        key = dedupe_key(title)
        if not key or key in seen_local:
            continue
        seen_local.add(key)
        articles.append(
            Article(
                title=title,
                url=link,
                source=src,
                published=published,
                feed_id=str(feed.get("id", "")),
                feed_name=str(feed.get("name", feed.get("id", ""))),
                section=str(feed.get("section", "📰 소식")),
                key=key,
            )
        )

    # 최신순 정렬 (날짜 없는 항목은 뒤로)
    articles.sort(key=lambda a: (a.published is not None, a.published or datetime.min.replace(tzinfo=KST)), reverse=True)
    return articles


def collect_articles(
    cfg: dict[str, Any], exclude_keys: set[str] | None = None
) -> tuple[dict[str, list[Article]], list[str], CollectStats]:
    coll = cfg.get("collection", {})
    max_age_days = int(coll.get("max_age_days", 21))
    default_limit = int(coll.get("max_items_per_feed", 4))
    now = datetime.now(tz=KST)

    exclude = set(exclude_keys or ())
    in_run_keys: set[str] = set()
    sections: dict[str, list[Article]] = {}
    errors: list[str] = []
    stats = CollectStats()

    for feed in cfg.get("feeds", []):
        if not feed.get("enabled", True):
            continue
        stats.feeds_total += 1
        limit = int(feed.get("max_items") or default_limit)
        name = str(feed.get("name") or feed.get("id") or "feed")
        try:
            if not feed.get("url"):
                raise RuntimeError("url 없음")
            raw = http_get(str(feed["url"]), coll)
            parsed = parse_feed(raw, feed, max_age_days, now)
        except Exception as err:  # noqa: BLE001 - 한 피드 실패가 전체를 막지 않게
            errors.append(f"{name}: {_describe_http_error(err) if isinstance(err, (OSError, http.client.HTTPException)) else err}")
            stats.per_feed.append((name, 0))
            continue

        stats.feeds_ok += 1
        kept: list[Article] = []
        for art in parsed:
            if art.key in exclude:
                stats.skipped_seen += 1
                continue
            if art.key in in_run_keys:
                stats.skipped_duplicates += 1
                continue
            in_run_keys.add(art.key)
            kept.append(art)
            if len(kept) >= limit:
                break
        stats.per_feed.append((name, len(kept)))
        stats.collected += len(kept)
        if kept:
            sections.setdefault(art_section(kept[0], feed), []).extend(kept)

    return sections, errors, stats


def art_section(article: Article, feed: dict[str, Any]) -> str:
    return str(feed.get("section") or article.section or "📰 소식")


# ---------------------------------------------------------------------------
# 렌더링 (Markdown / Telegram HTML)
# ---------------------------------------------------------------------------
def _esc(text: str) -> str:
    """텔레그램 HTML 모드에서 지원하는 엔티티(&lt; &gt; &amp;)만으로 이스케이프한다."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _esc_attr(text: str) -> str:
    return _esc(text).replace('"', "&quot;")


def _md_link_text(title: str) -> str:
    return title.replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")


def build_blocks(
    cfg: dict[str, Any],
    fx: dict[str, Any] | None,
    fx_error: str | None,
    sections: dict[str, list[Article]],
    errors: list[str],
    stats: CollectStats,
    now: datetime,
    *,
    html_mode: bool,
) -> list[str]:
    """다이제스트를 '블록'(문단) 목록으로 만든다. 텔레그램 분할은 블록 단위로 한다."""
    channel = cfg.get("channel", {})
    fx_cfg = cfg.get("fx", {})
    tpl = cfg.get("templates", {})
    name = str(channel.get("name", "✈️ 일본 여행·항공권·엔화·신상 굿즈"))
    slot = "아침 편" if now.hour < 12 else "저녁 편"
    blocks: list[str] = []

    # 1) 헤더
    if html_mode:
        blocks.append(f"<b>{_esc(name)}</b>\n{fmt_date_long(now)} {slot} · {now:%H:%M} KST 기준")
    else:
        blocks.append(f"# {name}\n{fmt_date_long(now)} {slot} · {now:%H:%M} KST 기준")
    tagline = str(channel.get("tagline", "")).strip()
    if tagline:
        blocks.append(tagline)

    # 2) 엔화 환율
    if fx is not None:
        ev = evaluate_fx(fx, fx_cfg)
        rate_s = f"{ev['rate_per_100']:,.2f}"
        per_unit_s = f"{fx['rate_per_unit']:,.2f}"
        head = f"💴 오늘의 엔화 — {fx['unit']}엔 = {rate_s}원"
        lines = [f"<b>{_esc(head)}</b>" if html_mode else f"**{head}**"]
        if ev["highlight"]:
            lines.append(f"<b>{_esc(ev['label'])}</b>" if html_mode else f"**{ev['label']}**")
        else:
            lines.append(ev["label"])
        lines.append(f"· {ev['gap_text']} · 1엔 = {per_unit_s}원")
        upd = fx.get("updated_at")
        if upd is not None:
            if fx.get("updated_is_date_only"):
                lines.append(f"· 환율 기준일 {upd.year}-{upd.month:02d}-{upd.day:02d} · {fx['provider']}")
            else:
                lines.append(f"· 환율 고지 {upd.year}-{upd.month:02d}-{upd.day:02d} {upd:%H:%M} KST · {fx['provider']}")
        else:
            lines.append(f"· 출처 {fx['provider']}")
        blocks.append("\n".join(lines))
    else:
        head = "💴 오늘의 엔화"
        note = str(tpl.get("fx_failed_note", "환율 정보를 지금 불러오지 못했어요."))
        lines = [f"<b>{_esc(head)}</b>" if html_mode else f"**{head}**", note]
        if fx_error:
            lines.append(f"· ({fx_error})")
        blocks.append("\n".join(lines))

    # 3) 섹션별 기사
    if not sections:
        blocks.append(str(tpl.get("no_new_items_note", "새로 올라온 소식은 없어요.")))

    for section, articles in sections.items():
        blocks.append(f"<b>{_esc(section)}</b>" if html_mode else f"## {section}")
        for idx, art in enumerate(articles, 1):
            when = fmt_item_time(art.published, now)
            meta_bits = [art.source] if art.source else []
            if when:
                meta_bits.append(when)
            meta = " · ".join(meta_bits)
            if html_mode:
                line1 = f"<b>{idx}.</b> <a href=\"{_esc_attr(art.url)}\">{_esc(art.title)}</a>"
            else:
                line1 = f"{idx}. [{_md_link_text(art.title)}]({art.url})"
            lines = [line1]
            if meta:
                lines.append(f"    · {meta}")
            blocks.append("\n".join(lines))

    # 4) 고지·면책
    footer = ["📌 참고"]
    disclaimer = str(tpl.get("disclaimer", "")).strip()
    if disclaimer:
        footer.append(f"· {disclaimer}")
    copyright_note = str(tpl.get("copyright_note", "")).strip()
    if copyright_note:
        footer.append(f"· {copyright_note}")
    if bool(tpl.get("include_affiliate_notice", False)):
        aff = str(tpl.get("affiliate_notice", "")).strip()
        if aff:
            footer.append(f"· {aff}")
    blocks.append("\n".join(footer))

    # 5) 수집 메타
    meta_lines = ["🛠 수집 메타"]
    meta_lines.append(f"· 조회 시각: {now.year}-{now.month:02d}-{now.day:02d} {now:%H:%M} KST")
    meta_lines.append(
        f"· RSS {stats.feeds_ok}/{stats.feeds_total}개 피드 정상 · 새 소식 {stats.collected}건"
        + (f" (중복 {stats.skipped_duplicates + stats.skipped_seen}건 제외)" if (stats.skipped_duplicates + stats.skipped_seen) else "")
    )
    if fx_error:
        meta_lines.append(f"· 환율 API 상태: 실패 ({fx_error})")
    for err in errors:
        meta_lines.append(f"· ⚠️ 수집 실패 — {err}")
    blocks.append("\n".join(meta_lines))
    return blocks


def pack_blocks(blocks: list[str], limit: int) -> list[str]:
    """블록들을 텔레그램 메시지 길이 한도 안이 되게 순서대로 묶는다."""
    chunks: list[str] = []
    cur = ""

    def emit(piece: str) -> None:
        nonlocal cur
        piece = piece.strip()
        if not piece:
            return
        cand = piece if not cur else cur + "\n\n" + piece
        if len(cand) <= limit:
            cur = cand
        else:
            if cur:
                chunks.append(cur)
            cur = piece

    for block in blocks:
        block = block.strip()
        if not block:
            continue
        if len(block) <= limit:
            emit(block)
            continue
        # 한 블록이 한도보다 길면 줄 단위로 쪼갠다.
        sub = ""
        for line in block.split("\n"):
            while len(line) > limit:
                if sub:
                    emit(sub)
                    sub = ""
                emit(line[:limit])
                line = line[limit:]
            cand = line if not sub else sub + "\n" + line
            if len(cand) <= limit:
                sub = cand
            else:
                emit(sub)
                sub = line
        if sub:
            emit(sub)
    if cur:
        chunks.append(cur)
    return chunks


# ---------------------------------------------------------------------------
# 텔레그램 발송
# ---------------------------------------------------------------------------
def telegram_credentials(cfg: dict[str, Any]) -> tuple[str, str, str]:
    tg = cfg.get("telegram", {})
    token = os.environ.get(str(tg.get("token_env", "TELEGRAM_BOT_TOKEN")), "").strip()
    chat_id = os.environ.get(str(tg.get("chat_id_env", "TELEGRAM_CHAT_ID")), "").strip()
    # 테스트용으로만 쓰는 선택적 오버라이드 (기본값: https://api.telegram.org)
    api_base = os.environ.get("TELEGRAM_API_BASE", str(tg.get("api_base", "https://api.telegram.org"))).strip()
    return token, chat_id, api_base.rstrip("/")


def send_telegram(cfg: dict[str, Any], chunks: list[str]) -> list[int]:
    tg = cfg.get("telegram", {})
    token, chat_id, api_base = telegram_credentials(cfg)
    if not token or not chat_id:
        raise MissingSecretsError(
            "텔레그램 발송에 필요한 환경변수가 없습니다: "
            "TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID (GitHub Secrets에 등록하세요)."
        )
    parse_mode = str(tg.get("parse_mode", "HTML"))
    max_retries = int(tg.get("max_retries_on_429", 2))
    message_ids: list[int] = []

    for idx, text in enumerate(chunks, 1):
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": parse_mode,
            "link_preview_options": {"is_disabled": bool(tg.get("disable_link_preview", True))},
        }
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        url = f"{api_base}/bot{token}/sendMessage"
        for attempt in range(max_retries + 1):
            req = urllib.request.Request(
                url, data=body, headers={"Content-Type": "application/json; charset=utf-8"}, method="POST"
            )
            try:
                with urllib.request.urlopen(req, timeout=20) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                if not data.get("ok"):
                    raise RuntimeError(f"Telegram 응답 오류: {data.get('description')}")
                message_ids.append(int((data.get("result") or {}).get("message_id", 0)))
                break
            except urllib.error.HTTPError as err:
                raw = err.read().decode("utf-8", "replace")
                try:
                    err_data = json.loads(raw)
                except ValueError:
                    err_data = {}
                desc = err_data.get("description") or raw[:200]
                if err.code == 429 and attempt < max_retries:
                    retry_after = int((err_data.get("parameters") or {}).get("retry_after", 3))
                    wait_s = min(max(retry_after, 1), 30)
                    log(f"Telegram 429 한도 — {wait_s}초 후 재시도 ({idx}/{len(chunks)})")
                    time.sleep(wait_s)
                    continue
                raise RuntimeError(f"텔레그램 발송 실패 (HTTP {err.code}): {desc}") from None
            except (urllib.error.URLError, OSError, http.client.HTTPException) as err:
                raise RuntimeError(f"텔레그램 연결 실패: {_describe_http_error(err)}") from None
    return message_ids


# ---------------------------------------------------------------------------
# 중복 발송 방지 상태 파일 (--send 일 때만 읽고 씀)
# ---------------------------------------------------------------------------
def state_path_for(cfg: dict[str, Any], base_dir: Path) -> Path:
    return base_dir / str(cfg.get("state", {}).get("file", "state/sent_links.json"))


def load_seen(cfg: dict[str, Any], base_dir: Path) -> dict[str, float]:
    st = cfg.get("state", {})
    if not st.get("enabled", True):
        return {}
    cutoff = time.time() - float(st.get("retention_days", 14)) * 86400
    path = state_path_for(cfg, base_dir)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if isinstance(raw, dict):
        return {str(k): float(v) for k, v in raw.items() if isinstance(v, (int, float)) and v >= cutoff}
    if isinstance(raw, list):
        return {str(k): time.time() for k in raw}
    return {}


def save_seen(cfg: dict[str, Any], base_dir: Path, seen: dict[str, float], new_keys: list[str]) -> None:
    st = cfg.get("state", {})
    if not st.get("enabled", True):
        return
    now_ts = time.time()
    cutoff = now_ts - float(st.get("retention_days", 14)) * 86400
    merged = {k: v for k, v in seen.items() if v >= cutoff}
    for k in new_keys:
        merged[k] = now_ts
    path = state_path_for(cfg, base_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(merged, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")
    tmp.replace(path)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="일본 여행·항공권·엔화·신상 굿즈 데일리 다이제스트 생성기 (기본: 드라이런)"
    )
    parser.add_argument("--config", default=str(BASE_DIR / "config.json"), help="설정 파일 경로 (기본: config.json)")
    parser.add_argument(
        "--output",
        default=None,
        help="다이제스트 마크다운 저장 경로 (기본: 드라이런=output/sample_digest.md, 발송=output/digest_YYYYMMDD_HHMM.md)",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", help="(기본) 텔레그램 발송 없이 파일 생성 + 표준출력")
    group.add_argument("--send", action="store_true", help="텔레그램 채널로 실제 발송 (환경변수 필요)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    config_path = Path(args.config).resolve()
    base_dir = config_path.parent
    try:
        cfg = load_config(config_path)
    except (OSError, ValueError) as err:
        log(f"[오류] 설정 파일을 읽지 못했습니다: {err}")
        return 1

    now = datetime.now(tz=KST)
    send_mode = bool(args.send)
    coll = cfg.get("collection", {})

    # --send 인데 Secrets 가 없으면 네트워크 작업 전에 바로 알려 준다.
    if send_mode:
        token, chat_id, _ = telegram_credentials(cfg)
        if not token or not chat_id:
            log(
                "[오류] --send 에는 TELEGRAM_BOT_TOKEN 과 TELEGRAM_CHAT_ID 환경변수가 모두 필요합니다. "
                "GitHub 저장소 Secrets 에 등록했는지 확인하세요."
            )
            return 2

    # 1) 환율
    fx, fx_error = fetch_fx(cfg.get("fx", {}), coll)
    if fx_error:
        log(f"[환율] 실패: {fx_error}")

    # 2) 기사 수집
    seen = load_seen(cfg, base_dir) if send_mode else {}
    sections, errors, stats = collect_articles(cfg, exclude_keys=set(seen.keys()) if send_mode else None)
    for err in errors:
        log(f"[RSS] 실패: {err}")

    if fx is None and stats.collected == 0:
        log("[오류] 환율과 RSS 모두 실패해 다이제스트를 만들 수 없습니다.")
        return 1

    # 3) 렌더링
    md_blocks = build_blocks(cfg, fx, fx_error, sections, errors, stats, now, html_mode=False)
    html_blocks = build_blocks(cfg, fx, fx_error, sections, errors, stats, now, html_mode=True)
    md_text = "\n\n".join(md_blocks).strip() + "\n"

    if args.output:
        out_path = Path(args.output)
    elif send_mode:
        out_path = base_dir / "output" / f"digest_{now:%Y%m%d_%H%M}.md"
    else:
        out_path = base_dir / "output" / "sample_digest.md"
    if not out_path.is_absolute():
        out_path = (Path.cwd() / out_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(md_text, encoding="utf-8")

    if not send_mode:
        # 드라이런: 표준출력으로 다이제스트 전체를 찍고 끝.
        sys.stdout.write(md_text)
        log(
            f"[드라이런] 저장: {out_path} · RSS {stats.feeds_ok}/{stats.feeds_total} 정상 · "
            f"새 소식 {stats.collected}건 · 텔레그램 발송 안 함"
        )
        return 0

    # 4) 텔레그램 발송
    limit = int(cfg.get("telegram", {}).get("max_message_chars", 3900))
    chunks = pack_blocks(html_blocks, limit)
    try:
        message_ids = send_telegram(cfg, chunks)
    except MissingSecretsError as err:
        log(f"[오류] {err}")
        return 2
    except RuntimeError as err:
        log(f"[오류] {err}")
        return 3

    all_keys = [art.key for arts in sections.values() for art in arts]
    save_seen(cfg, base_dir, seen, all_keys)

    print(
        f"텔레그램 발송 완료: 메시지 {len(message_ids)}개 (message_id={message_ids}) · "
        f"새 소식 {stats.collected}건 · RSS {stats.feeds_ok}/{stats.feeds_total} 정상 · 마크다운: {out_path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
