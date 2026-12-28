"""A polite client for SEC EDGAR.

The SEC asks automated tools to declare who they are in the User-Agent header and to stay under
10 requests a second (https://www.sec.gov/os/accessing-edgar-data). This client does both, keeps
well under the limit, and caches every download so each run only fetches what is new.
"""
import json
import os
import time
from pathlib import Path

import requests

DATA = "https://data.sec.gov"
WWW = "https://www.sec.gov"
MAX_PER_SECOND = 5  # half the SEC's limit


class SecClient:
    def __init__(self, cache_dir: Path, contact: str | None = None, max_age_hours: float = 12):
        contact = contact or os.environ.get("LEDGER_CONTACT")
        if not contact or "@" not in contact:
            raise ValueError("Set LEDGER_CONTACT to a name and email, e.g. 'The Ledger Room you@example.com'")
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": contact, "Accept-Encoding": "gzip, deflate"})
        self.cache = Path(cache_dir)
        self.cache.mkdir(parents=True, exist_ok=True)
        self.max_age = max_age_hours * 3600
        self._last = 0.0
        self.requests_made = 0

    def _wait(self):
        gap = 1.0 / MAX_PER_SECOND - (time.monotonic() - self._last)
        if gap > 0:
            time.sleep(gap)
        self._last = time.monotonic()

    def get(self, url: str, cache_name: str, binary: bool = False, max_age: float | None = None):
        path = self.cache / cache_name
        age_limit = self.max_age if max_age is None else max_age
        if path.exists() and (age_limit < 0 or time.time() - path.stat().st_mtime < age_limit):
            return path.read_bytes() if binary else path.read_text(encoding="utf-8")
        for attempt in range(4):
            self._wait()
            r = self.session.get(url, timeout=60)
            self.requests_made += 1
            if r.status_code == 200:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(r.content)
                return r.content if binary else r.text
            if r.status_code in (429, 500, 502, 503):
                time.sleep(2 ** attempt * 2)  # back off and try again
                continue
            r.raise_for_status()
        raise RuntimeError(f"SEC kept refusing {url}")

    def companyfacts(self, cik10: str) -> dict:
        return json.loads(self.get(f"{DATA}/api/xbrl/companyfacts/CIK{cik10}.json", f"companyfacts/CIK{cik10}.json"))

    def submissions(self, cik10: str) -> dict:
        return json.loads(self.get(f"{DATA}/submissions/CIK{cik10}.json", f"submissions/CIK{cik10}.json"))

    def filing_index(self, cik: int, accn: str) -> dict:
        folder = accn.replace("-", "")
        # a filed document never changes, so its cache never expires
        return json.loads(self.get(f"{WWW}/Archives/edgar/data/{cik}/{folder}/index.json", f"filings/{folder}/index.json", max_age=-1))

    def filing_file(self, cik: int, accn: str, name: str) -> bytes:
        folder = accn.replace("-", "")
        return self.get(f"{WWW}/Archives/edgar/data/{cik}/{folder}/{name}", f"filings/{folder}/{name}", binary=True, max_age=-1)


def filing_url(cik: int, accn: str) -> str:
    """The public page for a filing, used in every receipt."""
    return f"{WWW}/Archives/edgar/data/{cik}/{accn.replace('-', '')}/{accn}-index.htm"
