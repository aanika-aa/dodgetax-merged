"""Fetch HTML content from state government source URLs and extract text."""

import hashlib
import logging
from datetime import datetime, timezone

import httpx
from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.exemption_rule import ExemptionRule, StateRate, exemption_rule_sources
from app.models.source import Source

from .schemas import FetchedContent

logger = logging.getLogger(__name__)

MAX_TEXT_LENGTH = 15_000
FETCH_TIMEOUT = 30.0
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)


async def fetch_state_sources(
    state_code: str,
    db: AsyncSession,
) -> list[FetchedContent]:
    """Gather and fetch all source URLs for a state."""
    urls = await _gather_urls(state_code, db)

    if not urls:
        logger.info(f"[{state_code}] No source URLs found")
        return []

    results: list[FetchedContent] = []
    async with httpx.AsyncClient(
        timeout=FETCH_TIMEOUT,
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
    ) as client:
        for url in urls:
            result = await _fetch_single_url(url, client, state_code, db)
            results.append(result)

    successful = sum(1 for r in results if r.success)
    logger.info(f"[{state_code}] Fetched {successful}/{len(results)} URLs successfully")
    return results


async def _gather_urls(state_code: str, db: AsyncSession) -> list[str]:
    """Collect all unique URLs for a state from state_rates and sources table."""
    urls: set[str] = set()

    result = await db.execute(
        select(StateRate).where(StateRate.state_code == state_code)
    )
    state_rate = result.scalar_one_or_none()
    if state_rate:
        for url_field in [state_rate.source_url, state_rate.fallback_source_url]:
            if url_field:
                for url in url_field.split(" ; "):
                    url = url.strip()
                    if url:
                        urls.add(url)

    result = await db.execute(
        select(Source.url)
        .join(exemption_rule_sources, Source.id == exemption_rule_sources.c.source_id)
        .join(ExemptionRule, ExemptionRule.id == exemption_rule_sources.c.exemption_rule_id)
        .where(ExemptionRule.state_code == state_code)
        .distinct()
    )
    for (url,) in result.all():
        urls.add(url)

    filtered = set()
    for url in urls:
        if url.lower().endswith(".pdf"):
            logger.debug(f"[{state_code}] Skipping PDF: {url}")
        else:
            filtered.add(url)

    return sorted(filtered)


async def _fetch_single_url(
    url: str,
    client: httpx.AsyncClient,
    state_code: str,
    db: AsyncSession,
) -> FetchedContent:
    """Fetch a single URL, extract text, update source tracking."""
    try:
        response = await client.get(url)
        response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")
        for tag in soup(["script", "style", "nav", "footer", "header"]):
            tag.decompose()

        text = soup.get_text(separator="\n", strip=True)
        if len(text) > MAX_TEXT_LENGTH:
            text = text[:MAX_TEXT_LENGTH] + "\n... (truncated)"

        content_hash = hashlib.sha256(text.encode()).hexdigest()
        await _update_source_tracking(url, content_hash, "success", db)

        return FetchedContent(
            url=url,
            text=text,
            content_hash=content_hash,
            success=True,
        )

    except httpx.HTTPStatusError as e:
        error_msg = f"HTTP {e.response.status_code}"
        logger.warning(f"[{state_code}] Fetch failed for {url}: {error_msg}")
        await _update_source_tracking(url, None, f"error:{e.response.status_code}", db)
        return FetchedContent(url=url, error=error_msg)

    except httpx.TimeoutException:
        logger.warning(f"[{state_code}] Timeout fetching {url}")
        await _update_source_tracking(url, None, "timeout", db)
        return FetchedContent(url=url, error="timeout")

    except Exception as e:
        error_msg = str(e)[:200]
        logger.warning(f"[{state_code}] Error fetching {url}: {error_msg}")
        await _update_source_tracking(url, None, "error", db)
        return FetchedContent(url=url, error=error_msg)


async def _update_source_tracking(
    url: str,
    content_hash: str | None,
    status: str,
    db: AsyncSession,
) -> None:
    """Update source fetch tracking columns."""
    result = await db.execute(select(Source).where(Source.url == url))
    source = result.scalar_one_or_none()
    if source:
        source.last_fetched_at = datetime.now(timezone.utc)
        source.fetch_status = status[:20]
        if content_hash:
            source.last_content_hash = content_hash
        await db.flush()
