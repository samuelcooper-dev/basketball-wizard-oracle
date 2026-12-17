"""Thin ESPN site API client. Every call has a timeout, bounded retries, and returns None on failure."""

from __future__ import annotations

import logging
import time
from typing import Any

import requests

log = logging.getLogger("pipeline.espn")

BASE = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
TIMEOUT = 20
RETRIES = 2  # total attempts = 1 + RETRIES
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; basketball-wizard-oracle/0.1; non-commercial)"}

_session = requests.Session()
_session.headers.update(HEADERS)


def get_json(path: str, params: dict[str, Any] | None = None) -> dict[str, Any] | None:
    url = f"{BASE}/{path}"
    for attempt in range(RETRIES + 1):
        try:
            r = _session.get(url, params=params, timeout=TIMEOUT)
            if r.status_code == 200:
                return r.json()
            log.warning("GET %s %s -> HTTP %s", path, params, r.status_code)
        except (requests.RequestException, ValueError) as exc:
            log.warning("GET %s %s failed: %s", path, params, exc)
        time.sleep(1.5 * (attempt + 1))
    return None


def scoreboard(date_yyyymmdd: str) -> dict[str, Any] | None:
    return get_json("scoreboard", {"dates": date_yyyymmdd, "limit": 100})


def summary(event_id: str) -> dict[str, Any] | None:
    return get_json("summary", {"event": event_id})
