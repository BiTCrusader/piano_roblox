"""SheetMusicGo integration service with strict robots.txt & access compliance."""

from __future__ import annotations

from dataclasses import dataclass
import logging
import re
from typing import Optional
from urllib.parse import quote_plus, urlparse
from urllib.robotparser import RobotFileParser
import webbrowser

from bs4 import BeautifulSoup
import requests

logger = logging.getLogger("RobloxAutoPiano.SheetMusicGo")

SHEETMUSICGO_HOME = "https://www.sheetmusicgo.com/en/robloxpiano"
ALLOWED_DOMAINS = {"sheetmusicgo.com", "www.sheetmusicgo.com"}
USER_AGENT = "RobloxAutoPiano/1.0 (+local-desktop-app)"


@dataclass
class SheetMusicGoResult:
    success: bool
    title: str = ""
    notes: str = ""
    bpm: Optional[int] = None
    source_url: str = ""
    blocked_reason: str = ""
    message: str = ""


class SheetMusicGoService:
    """Validates SheetMusicGo URLs, respects robots.txt, and provides browser fallback."""

    def __init__(self, timeout: float = 10.0) -> None:
        self.timeout = timeout

    @staticmethod
    def validate_url(url: str) -> tuple[bool, str]:
        cleaned = url.strip()
        if not cleaned:
            return False, "URL cannot be empty."
        parsed = urlparse(cleaned)
        if parsed.scheme not in ("http", "https"):
            return False, "URL must start with http:// or https://."
        host = (parsed.netloc or "").lower().split(":")[0]
        if host not in ALLOWED_DOMAINS:
            return False, "URL must belong to sheetmusicgo.com."
        return True, cleaned

    @staticmethod
    def open_sheetmusicgo() -> None:
        webbrowser.open(SHEETMUSICGO_HOME)

    @staticmethod
    def search_song(query: str) -> str:
        q = query.strip()
        if q:
            target = f"https://www.google.com/search?q={quote_plus('site:sheetmusicgo.com/en/robloxpiano ' + q)}"
        else:
            target = SHEETMUSICGO_HOME
        webbrowser.open(target)
        return target

    def check_robots_allowed(self, url: str) -> tuple[bool, str]:
        """Check robots.txt for User-agent: * / RobloxAutoPiano."""
        parsed = urlparse(url)
        robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        try:
            resp = requests.get(
                robots_url,
                headers={"User-Agent": USER_AGENT},
                timeout=self.timeout,
            )
            if resp.status_code != 200:
                return True, ""
            rp = RobotFileParser()
            rp.parse(resp.text.splitlines())
            if not rp.can_fetch(USER_AGENT, url) or not rp.can_fetch("*", url):
                return (
                    False,
                    "SheetMusicGo robots.txt disallows automated fetching (User-agent: * Disallow: /). "
                    "Please open SheetMusicGo in your browser, copy the piano notes manually, and paste them into the editor.",
                )
            return True, ""
        except requests.RequestException as exc:
            logger.warning("Could not check robots.txt: %s", exc)
            return False, f"Network error while checking robots.txt: {exc}"

    def import_from_url(self, url: str) -> SheetMusicGoResult:
        """Attempt to import a song from SheetMusicGo if permitted by robots.txt and site access."""
        ok, valid_or_err = self.validate_url(url)
        if not ok:
            return SheetMusicGoResult(success=False, source_url=url, blocked_reason="invalid_url", message=valid_or_err)

        target_url = valid_or_err
        allowed, robots_msg = self.check_robots_allowed(target_url)
        if not allowed:
            return SheetMusicGoResult(
                success=False,
                source_url=target_url,
                blocked_reason="robots_disallow",
                message=robots_msg,
            )

        try:
            resp = requests.get(
                target_url,
                headers={"User-Agent": USER_AGENT},
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            return SheetMusicGoResult(
                success=False,
                source_url=target_url,
                blocked_reason="network_error",
                message=f"Failed to connect to SheetMusicGo: {exc}",
            )

        if resp.status_code in (401, 403, 429, 503) or "challenges.cloudflare.com" in resp.text:
            return SheetMusicGoResult(
                success=False,
                source_url=target_url,
                blocked_reason="access_restricted",
                message=(
                    f"SheetMusicGo returned HTTP {resp.status_code} / access protection. "
                    "Automated access is restricted; please open the URL in your browser and paste the notes manually."
                ),
            )

        if resp.status_code != 200:
            return SheetMusicGoResult(
                success=False,
                source_url=target_url,
                blocked_reason="http_error",
                message=f"SheetMusicGo returned HTTP {resp.status_code}.",
            )

        return self.extract_from_html(resp.text, source_url=target_url)

    @staticmethod
    def extract_from_html(html: str, source_url: str = "") -> SheetMusicGoResult:
        """Extract title, BPM (if present), and piano notes from allowed HTML."""
        soup = BeautifulSoup(html, "html.parser")
        title = ""
        h1 = soup.find("h1")
        if h1 and h1.get_text(strip=True):
            title = h1.get_text(strip=True)
        elif soup.title and soup.title.get_text(strip=True):
            title = soup.title.get_text(strip=True)

        bpm: Optional[int] = None
        full_text = soup.get_text("\n")
        bpm_match = re.search(r"\b(\d{2,3})\s*BPM\b", full_text, re.IGNORECASE)
        if bpm_match:
            val = int(bpm_match.group(1))
            if 20 <= val <= 300:
                bpm = val

        # Look for likely sheet containers (<pre>, <code>, <textarea>, or note paragraphs)
        notes = ""
        for tag_name in ("textarea", "pre", "code"):
            for el in soup.find_all(tag_name):
                candidate = el.get_text("\n").strip()
                if len(candidate) >= 4 and re.search(r"[\[\]0-9a-zA-Z]", candidate):
                    notes = candidate
                    break
            if notes:
                break

        if not notes:
            return SheetMusicGoResult(
                success=False,
                title=title,
                bpm=bpm,
                source_url=source_url,
                blocked_reason="no_notes_found",
                message="Could not locate piano notes on this page. Please copy and paste the notes manually.",
            )

        return SheetMusicGoResult(
            success=True,
            title=title or "Imported Song",
            notes=notes,
            bpm=bpm,
            source_url=source_url,
            message="Imported successfully.",
        )
