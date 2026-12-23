#!/usr/bin/env python3
"""
VC-backed startup job scraper.

Pulls open roles straight from the public job APIs that most startups use
(Greenhouse, Lever, Ashby, Workable), filters them for your stack and
location, scores them, and writes a report that highlights anything new
since the last run.

Usage:
    python scraper.py                 # fetch, filter, write report
    python scraper.py --all           # skip filters (see everything)
    python scraper.py --company Monzo # just one company (handy for testing)
    python scraper.py --positions "mobile developer" backend   # your own positions
"""
from __future__ import annotations

import argparse
import csv
import html
import http.client
import io
import json
import math
import os
import re
import sys
import shutil
import socket
import tempfile
import threading
import time
import unicodedata
import uuid
import zlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests
import requests.adapters
import urllib3
import yaml

ROOT = Path(__file__).resolve().parent
OUT_DIR = ROOT / "output"
CONFIG_FILE = ROOT / "config.yaml"
COMPANIES_FILE = ROOT / "companies.yaml"
DEFAULT_COMPANIES_FILE = "your companies file"   # how notes name the list when none was passed
STATE_FILE = ROOT / "state" / "seen.json"
DISCOVERY_CACHE = ROOT / "state" / "ats_cache.json"

HEADERS = {"User-Agent": "vc-job-scraper/1.0"}
TIMEOUT = 20   # seconds of silence allowed on the connection (not a limit on the whole request)

# Limits on one request, so a board that is broken or hostile cannot use up the machine. They leave
# generous room: in December 2026 the largest of seven big boards (Greenhouse, Lever, Ashby) was
# 15.7 MB unpacked and took 1.4 s, so the size limit is about four times that and the time limit
# about forty times that. The time limit holds for the whole request (connecting to each address of
# the host, headers and body, redirects included): see _TimedConnect and _DeadlineReader. Only a DNS
# lookup, which Python cannot time-limit, can run past it (and, through a SOCKS proxy, connecting).
MAX_REPLY_BYTES = 64 * 1024 * 1024   # size after unpacking (a small gzip reply can unpack to gigabytes)
MAX_REQUEST_SECONDS = 60             # for one request, redirects and reading the reply included
MAX_REDIRECTS = 5


# --------------------------------------------------------------------------
# Data model
# --------------------------------------------------------------------------
# A lone surrogate (such as "\ud83d", which JSON and YAML both allow) cannot be written as UTF-8:
# it would end the run with a traceback. It is replaced by the usual "replacement character".
_SURROGATES = re.compile("[\ud800-\udfff]")


def no_surrogates(value: str) -> str:
    return _SURROGATES.sub("\ufffd", value)


@dataclass
class Job:
    company: str
    title: str
    location: str
    url: str
    source: str                      # greenhouse | lever | ashby | workable
    backers: str = ""
    team: str = ""
    remote: bool = False
    salary: str = ""
    posted: str = ""
    description: str = field(default="", repr=False)
    score: int = 0
    matched: str = ""
    is_new: bool = False

    def __post_init__(self) -> None:
        # Job APIs often send null instead of leaving a field out.
        for name in ("company", "title", "location", "url", "source", "backers",
                     "team", "salary", "posted", "description", "matched"):
            value = getattr(self, name)
            if not isinstance(value, str):
                value = "" if value is None else str(value)
            # A NUL can hide a formula start from our checks but not from LibreOffice.
            setattr(self, name, no_surrogates(value.replace("\x00", "")))
        self.url = self.url.strip(" \t\n\r\f")   # stray whitespace must not unlink a real link

    @property
    def key(self) -> str:
        return f"{self.company}|{self.title}|{self.url}".lower()


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
SALARY_RE = re.compile(
    r"£\s?\d{2,3}(?:[,.]\d{3}|k)?(?:\s?(?:-|–|to)\s?£?\s?\d{2,3}(?:[,.]\d{3}|k)?)?",
    re.IGNORECASE,
)


def text(value) -> str:
    """Job APIs send null or numbers where text is expected: always give back a str."""
    if value is None:
        return ""
    return value if isinstance(value, str) else str(value)


def dicts(value) -> list[dict]:
    """The dict entries of a list; null, non-lists and null/odd entries give nothing."""
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def obj(value) -> dict:
    """The value if it is a dict, else an empty dict (for .get chains)."""
    return value if isinstance(value, dict) else {}


# Text from a job board is printed to the console. A line break in it could fake a line such as
# "::error::" (GitHub reads those as commands), and an escape code could clear or retitle a terminal.
# So before printing, control characters (C0, DEL, C1), the line/paragraph separators and the
# text-direction characters (which can make a terminal show a line in another order) become a space,
# and a lone surrogate (which cannot be printed) becomes the replacement character.
_CONSOLE_UNSAFE = re.compile("[\x00-\x1f\x7f-\x9f\u2028\u2029\u061c\u200e\u200f\u202a-\u202e"
                             "\u2066-\u2069]")


def console_safe(value) -> str:
    return no_surrogates(_CONSOLE_UNSAFE.sub(" ", text(value)))


def _drop_tags(value: str) -> str:
    """Replace every "<...>" with a space. The same result as re.sub(r"<[^>]+>", " ", value), but
    each character is looked at once: that regex starts a new scan to the end of the text at every
    "<" that has no ">" after it, which takes quadratic time (200,000 of them took 18 seconds)."""
    out, pos = [], 0
    while True:
        start = value.find("<", pos)
        if start < 0:
            break
        end = value.find(">", start + 1)
        if end < 0:   # no ">" is left, so no later "<" can start a tag either
            break
        if end == start + 1:   # "<>" is not a tag: keep the "<" and look further on
            out.append(value[pos:start + 1])
            pos = start + 1
            continue
        out.append(value[pos:start])
        out.append(" ")
        pos = end + 1
    out.append(value[pos:])
    return "".join(out)


# Python refuses to turn a decimal number of more than 4300 digits into an integer, so html.unescape
# raises ValueError on "&#" followed by that many digits (a hexadecimal one has no such limit).
# html.unescape gives the replacement character for any number past U+10FFFF; this does the same.
_HUGE_DECIMAL_REF = re.compile(r"&#[0-9]{4000,};?")


def unescape(value: str) -> str:
    """html.unescape that cannot fail on a giant numeric character reference."""
    try:
        return html.unescape(value)
    except ValueError:
        return html.unescape(_HUGE_DECIMAL_REF.sub("\ufffd", value))


def strip_html(value) -> str:
    stripped = _drop_tags(unescape(text(value)))
    return re.sub(r"\s+", " ", unescape(stripped)).strip()


def find_salary(text: str) -> str:
    m = SALARY_RE.search(text or "")
    return m.group(0).strip() if m else ""


def iso_from_ms(ms) -> str:
    if isinstance(ms, bool):   # true and false are numbers to Python (1 and 0), not dates
        return ""
    try:
        return datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc).date().isoformat()
    except (TypeError, ValueError, OverflowError, OSError):   # 1e20 gives one of the last two
        return ""


def short_date(value) -> str:
    return str(value)[:10] if value else ""


_DATE_START = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def valid_date(value) -> bool:
    """True for text that starts with a real date written YYYY-MM-DD (Python 3.12's fromisoformat
    also takes "20261103" and "2026-W45-1", which would then be shown as they are)."""
    if not isinstance(value, str) or not _DATE_START.match(value):
        return False
    try:
        date.fromisoformat(value[:10])
    except ValueError:
        return False
    return True


class FetchFailed(Exception):
    """A request failed for now (5xx, 429, network error, unreadable reply).
    This is not the same as 'board not found', which get_json returns as None."""


class RefusedReply(FetchFailed):
    """The tool would not use a reply (a redirect somewhere else, or a reply that is far too big).
    Trying again would not help, so it is never retried. `reason` says why, in plain words.
    Plain RefusedReply is a refused redirect; the board search reads it as "not here"."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class ReplyTooBig(RefusedReply):
    """A reply past MAX_REPLY_BYTES. Unlike a refused redirect this is an error: the board may be
    there, so the board search must not read it as "not here"."""


class _NoAuth(requests.auth.AuthBase):
    """Does nothing. Giving a session an auth object stops requests from looking in ~/.netrc."""

    def __call__(self, r):
        return r


# The time limit of one request, for the whole of it. A socket timeout limits one wait, not the
# sum of them: a server that sends a header line (or a byte of the body) every few seconds is never
# "quiet" for long, yet never finishes. So every read from the connection looks at the clock first and
# waits no longer than what is left. It lives in the thread that makes the request (one session is
# shared by all the workers), is read only by that thread, and needs no timer, thread or closing of
# a connection: nothing can be left behind, and no other request's connection can be touched.
_clock = threading.local()   # .deadline: the time.monotonic() value the current request must end by


class _DeadlineReader(io.RawIOBase):
    """What a reply is read through (in place of the socket's own reader): refuses to read once the
    request's deadline has passed, and never waits past it."""

    def __init__(self, raw, sock):
        super().__init__()
        self._raw, self._sock = raw, sock

    def readable(self):
        return True

    def readinto(self, buffer):
        deadline = getattr(_clock, "deadline", None)
        if deadline is not None:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError("the time limit for one request ran out")
            wait = self._sock.gettimeout()
            self._sock.settimeout(left if wait is None else min(wait, left))
        return self._raw.readinto(buffer)

    def close(self):
        try:
            self._raw.close()
        finally:
            super().close()


class _TimedResponse(http.client.HTTPResponse):
    """An HTTP reply whose status line, headers and body are all read through _DeadlineReader."""

    def __init__(self, sock, *args, **kwargs):
        super().__init__(sock, *args, **kwargs)
        self.fp = io.BufferedReader(_DeadlineReader(self.fp.detach(), sock))


class _TimedConnect:
    """Connecting within the deadline. A host can have many addresses, and urllib3 gives each of them the
    whole connect time-out, so here they are tried one by one, each with no more than what is left."""

    def _new_conn(self):
        deadline = getattr(_clock, "deadline", None)
        if deadline is None:
            return super()._new_conn()
        host, timeout, error = self._dns_host, self.timeout, None
        try:
            found = socket.getaddrinfo(host.strip("[]"), self.port,
                                       urllib3.util.connection.allowed_gai_family(), socket.SOCK_STREAM)
        except (OSError, UnicodeError) as exc:
            raise urllib3.exceptions.NewConnectionError(self, f"cannot look up {host}: {exc}") from exc
        try:
            for *_, address in found:
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                self._dns_host, self.timeout = address[0], _within(timeout, left)[0]
                try:
                    sock = super()._new_conn()
                except (urllib3.exceptions.ConnectTimeoutError,
                        urllib3.exceptions.NewConnectionError) as exc:
                    error = exc
                    continue
                # The TLS handshake comes next and waits as long as the socket allows.
                sock.settimeout(max(0.001, min(self.timeout, deadline - time.monotonic())))
                return sock
        finally:
            self._dns_host, self.timeout = host, timeout
        raise error or urllib3.exceptions.ConnectTimeoutError(self, f"no time left to connect to {host}")


class _TimedHTTPConnection(_TimedConnect, urllib3.connection.HTTPConnection):
    response_class = _TimedResponse


class _TimedHTTPSConnection(_TimedConnect, urllib3.connection.HTTPSConnection):
    response_class = _TimedResponse


class _TimedHTTPPool(urllib3.HTTPConnectionPool):
    ConnectionCls = _TimedHTTPConnection


class _TimedHTTPSPool(urllib3.HTTPSConnectionPool):
    ConnectionCls = _TimedHTTPSConnection


_TIMED_POOLS = {"http": _TimedHTTPPool, "https": _TimedHTTPSPool}


class _TimedAdapter(requests.adapters.HTTPAdapter):
    """The usual adapter, with connections that are made, and read, within the deadline."""

    def init_poolmanager(self, *args, **kwargs):
        super().init_poolmanager(*args, **kwargs)
        self.poolmanager.pool_classes_by_scheme = _TIMED_POOLS

    def proxy_manager_for(self, proxy, **kwargs):
        manager = super().proxy_manager_for(proxy, **kwargs)
        if isinstance(manager, urllib3.ProxyManager):   # a SOCKS proxy keeps its own classes
            manager.pool_classes_by_scheme = _TIMED_POOLS
        return manager


def _within(timeout, left: float) -> tuple:
    """`timeout` (seconds, a (connect, read) pair, or None) cut so that it cannot run past `left`."""
    pair = timeout if isinstance(timeout, tuple) else (timeout, timeout)
    return tuple(left if t is None else min(t, left) for t in pair)


_DEFAULT_PORTS = {"http": 80, "https": 443}


def _origins(url: str) -> set[tuple[str, str, int | None]]:
    """The (scheme, host, port) of an address as each of the two parsers that matter reads it:
    urllib.parse (requests picks the connection pool with it) and urllib3 (requests builds the
    address with it, and urllib3 connects by it). They disagree about some crafted addresses, such
    as "https://evil.test\\@board.example/": so more than one entry means the address cannot be
    trusted. Raises ValueError for an address one of them cannot read."""
    parts, other = urlsplit(url), urllib3.util.parse_url(url)
    found = set()
    for scheme, host, port in ((parts.scheme, parts.hostname, parts.port),
                               (other.scheme, other.host, other.port)):
        scheme = (scheme or "").lower()
        found.add((scheme, (host or "").lower().strip("[]").rstrip("."),
                   port or _DEFAULT_PORTS.get(scheme)))
    return found


def _plain_address(url: str) -> bool:
    """False for an address with a backslash, a space or another control character, or user info
    ("user@host"). These are the ways two readers of one address come to different hosts."""
    return not (any(c == "\\" or c <= " " or "\x7f" <= c <= "\x9f" for c in url)
                or "@" in urlsplit(url).netloc)


def _vet_redirect(url: str, origin: tuple[str, str, int | None]) -> None:
    """Raise RefusedReply unless the address is https, plainly written, and has the scheme, host
    and port of the first request, as both parsers read it."""
    try:
        if not _plain_address(url):
            raise ValueError(url)
        seen = _origins(url)
    except ValueError:
        raise RefusedReply("redirected to an address it could not read") from None
    if any(scheme != "https" for scheme, _, _ in seen):
        raise RefusedReply("redirected away from https")
    if seen != {origin}:
        raise RefusedReply("redirected to another host")


class SafeSession(requests.Session):
    """A requests session that
    - never follows a redirect unless its scheme, host and port all match the first request's
      (and it is https), judged on the address that is really going to be sent; the new place is
      not contacted at all. At most MAX_REDIRECTS are followed;
    - never sends a login from ~/.netrc (a `default` entry there is sent to every site), while
      still reading proxy settings from the environment (trust_env stays on);
    - reads at most MAX_REPLY_BYTES after unpacking, in at most MAX_REQUEST_SECONDS in total."""

    def __init__(self):
        super().__init__()
        self.auth = _NoAuth()
        for scheme in ("https://", "http://"):
            self.mount(scheme, _TimedAdapter())

    def resolve_redirects(self, resp, req, **kwargs):
        # get() follows redirects itself, one checked step at a time. Without this, requests would
        # still prepare the next hop of every redirect reply on its own (even with
        # allow_redirects=False), before get() has looked at where it leads, and an address it
        # cannot read would escape as a bare ValueError.
        return iter(())

    def get(self, url, headers=None, timeout=None):
        """One GET with everything above. A request that runs out of time (connecting, headers or
        body) raises FetchFailed, which get_json does not retry."""
        deadline = time.monotonic() + MAX_REQUEST_SECONDS
        _clock.deadline = deadline
        try:
            return self._get(url, headers, timeout, deadline)
        except requests.RequestException as exc:   # what the reads above turn a cut-off into
            if time.monotonic() >= deadline:
                raise FetchFailed(f"too slow: {url}") from exc
            raise
        finally:
            _clock.deadline = None

    def _get(self, url, headers, timeout, deadline):
        origin = None
        for _ in range(MAX_REDIRECTS + 1):
            if time.monotonic() >= deadline:
                raise FetchFailed(f"too slow: {url}")
            if origin is not None:
                _vet_redirect(url, origin)   # the address as written ...
            try:
                prepared = self.prepare_request(requests.Request("GET", url, headers=headers))
                if origin is not None:
                    _vet_redirect(prepared.url, origin)   # ... and as requests will really send it
            except ValueError:   # includes requests' InvalidURL
                if origin is None:
                    raise
                raise RefusedReply("redirected to an address it could not read") from None
            if origin is None:   # the first request: the board's own address
                first = _origins(prepared.url)
                if len(first) != 1:
                    raise RefusedReply("an address it could not read")
                (origin,) = first
            settings = self.merge_environment_settings(prepared.url, {}, True, None, None)
            r = self.send(prepared, timeout=_within(timeout, deadline - time.monotonic()),
                          allow_redirects=False, **settings)
            try:
                target = self.get_redirect_target(r)
                if target is not None:
                    url = urljoin(r.url, target)
            except ValueError:   # includes a Location that is not valid UTF-8
                r.close()
                raise RefusedReply("redirected to an address it could not read") from None
            if target is None:
                return self._read_whole(r, deadline)
            r.close()
        raise RefusedReply("redirected too many times")

    @staticmethod
    def _pieces(r):
        """The reply in pieces, unpacked. Each piece is whatever has arrived (read1), so the size
        limit and the clock are checked even when the other side sends one byte at a time (the
        time limit is also kept by _DeadlineReader inside every read)."""
        raw = r.raw
        if not hasattr(raw, "read1"):
            yield from r.iter_content(4096)
            return
        while True:
            data = raw.read1(64 * 1024, decode_content=True)
            if not data:
                return
            yield data

    def _read_whole(self, r, deadline):
        chunks, size = [], 0
        try:
            for chunk in self._pieces(r):   # unpacked bytes, so a gzip bomb is caught
                size += len(chunk)
                if size > MAX_REPLY_BYTES:
                    raise ReplyTooBig(f"reply larger than {MAX_REPLY_BYTES // (1024 * 1024)} MB")
                chunks.append(chunk)
                if time.monotonic() > deadline:
                    raise FetchFailed(f"too slow: {r.url}")
        except (urllib3.exceptions.HTTPError, zlib.error) as exc:
            # A reply that breaks off, is not packed as it says, or is not read in time. Reading it
            # in pieces lets these through unchanged; requests used to turn them into a
            # RequestException, which get_json retries.
            r.close()
            raise requests.exceptions.ConnectionError(f"reply broke off ({type(exc).__name__})") from exc
        except BaseException:
            r.close()
            raise
        r._content, r._content_consumed = b"".join(chunks), True
        r.close()   # all was read, so this hands the connection back for reuse
        return r


def make_session() -> requests.Session:
    return SafeSession()


TEMP_NOTE = "temporary error — try again later"
PINNED_NOTE = "pinned board not found"
EMPTY_NOTE = "no board with open roles found"
MISSING_NOTE = "no public board found"
UNEXPECTED_NOTE = "unexpected reply"
REFUSED_NOTE = "reply refused"


def is_error_note(note: str) -> bool:
    """True for a problem that is an error (outage, unreadable or refused reply), False for a
    board that simply is not there (no public board, empty board, pinned board not found)."""
    return note.startswith((TEMP_NOTE, UNEXPECTED_NOTE, REFUSED_NOTE))


def failed_note(exc: FetchFailed, kept: str) -> str:
    """The note for a company whose request failed. `kept` says what was left unchanged."""
    if isinstance(exc, RefusedReply):
        return f"{REFUSED_NOTE} — {exc.reason}"
    return f"{TEMP_NOTE} ({kept})"


def get_json(url: str, session: requests.Session):
    """Return parsed JSON, or None if the board doesn't exist (404/400/410).
    Raise FetchFailed if the request still fails after 3 attempts."""
    for attempt in range(3):
        try:
            r = session.get(url, headers=HEADERS, timeout=TIMEOUT)
        except requests.RequestException:
            time.sleep(1 + attempt)
            continue
        if r.status_code == 200:
            try:
                data = r.json()
            except ValueError:
                raise FetchFailed(url) from None
            if data is None:   # JSON null is not a board
                raise FetchFailed(url)
            return data
        if r.status_code in (404, 400, 410):
            return None
        if r.status_code == 429:
            time.sleep(3 + attempt * 3)
            continue
        time.sleep(1 + attempt)
    raise FetchFailed(url)


# --------------------------------------------------------------------------
# ATS fetchers — each returns a list[Job], None if the board isn't found, or raises FetchFailed
# --------------------------------------------------------------------------
def fetch_greenhouse(slug, company, backers, session):
    data = get_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true", session)
    if data is None:   # get_json: board does not exist
        return None
    if not isinstance(data, dict) or "jobs" not in data:
        raise FetchFailed(slug)   # a reply we cannot read as a board
    jobs = []
    for j in dicts(data["jobs"]):
        desc = strip_html(j.get("content"))
        loc = text(obj(j.get("location")).get("name"))
        depts = ", ".join(text(d.get("name")) for d in dicts(j.get("departments")))
        jobs.append(Job(
            company=company, title=j.get("title", ""), location=loc,
            url=j.get("absolute_url", ""), source="greenhouse", backers=backers,
            team=depts, remote="remote" in loc.lower(), salary=find_salary(desc),
            # "updated_at" is the last edit; "first_published" is when the role appeared.
            posted=short_date(j["first_published"] if valid_date(j.get("first_published"))
                              else j.get("updated_at")),
            description=desc,
        ))
    return jobs


def lever_salary(rng) -> str:
    rng = obj(rng)
    if isinstance(rng.get("min"), bool) or isinstance(rng.get("max"), bool):
        return ""   # true and false are numbers to Python (1 and 0), not amounts
    try:
        low = int(rng["min"])
        high = int(rng.get("max") or low)
    except (KeyError, TypeError, ValueError, OverflowError):   # 1e999 in JSON is infinity
        return ""
    if low <= 0 or high < 0:   # no amount, or one below zero, is not a salary
        return ""
    currency = text(rng.get("currency"))
    cur = "£" if currency == "GBP" else (currency + " " if currency else "")
    return f"{cur}{low:,}–{cur}{high:,}"


def fetch_lever(slug, company, backers, session):
    # EU-hosted accounts live on a separate host. The second host is called only after a
    # clean "not found" on the first: any failure (or unreadable reply) raises at once.
    data = None
    for host in ("api.lever.co", "api.eu.lever.co"):
        data = get_json(f"https://{host}/v0/postings/{slug}?mode=json", session)
        if data is not None and not isinstance(data, list):
            raise FetchFailed(slug)   # a reply we cannot read as a board
        if data is not None:
            break
    if not isinstance(data, list):
        return None
    jobs = []
    for j in dicts(data):
        cats = obj(j.get("categories"))
        locs = cats.get("allLocations")
        if not isinstance(locs, list) or not locs:
            locs = [cats.get("location")]
        loc = " / ".join(text(l) for l in locs if l)
        desc = text(j.get("descriptionPlain")) + " " + " ".join(
            strip_html(l.get("content")) for l in dicts(j.get("lists")))
        workplace = text(j.get("workplaceType")).lower()
        jobs.append(Job(
            company=company, title=j.get("text", ""), location=loc,
            url=j.get("hostedUrl", ""), source="lever", backers=backers,
            team=cats.get("team"), remote=workplace == "remote" or "remote" in loc.lower(),
            salary=lever_salary(j.get("salaryRange")) or find_salary(desc), posted=iso_from_ms(j.get("createdAt")),
            description=desc.strip(),
        ))
    return jobs


def fetch_ashby(slug, company, backers, session):
    data = get_json(
        f"https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true", session)
    if data is None:   # get_json: board does not exist
        return None
    if not isinstance(data, dict) or "jobs" not in data:
        raise FetchFailed(slug)   # a reply we cannot read as a board
    jobs = []
    for j in dicts(data["jobs"]):
        if j.get("isListed") is False:
            continue
        locs = [text(j.get("location"))] + [
            text(s.get("location")) for s in dicts(j.get("secondaryLocations"))]
        loc = " / ".join(l for l in locs if l)
        desc = text(j.get("descriptionPlain")) or strip_html(j.get("descriptionHtml"))
        comp = text(obj(j.get("compensation")).get("compensationTierSummary"))
        jobs.append(Job(
            company=company, title=j.get("title", ""), location=loc,
            url=j.get("jobUrl", ""), source="ashby", backers=backers,
            team=j.get("team") or j.get("department") or "",
            remote=bool(j.get("isRemote")) or text(j.get("workplaceType")).lower() == "remote",
            salary=comp or find_salary(desc), posted=short_date(j.get("publishedAt")),
            description=desc,
        ))
    return jobs


def fetch_workable(slug, company, backers, session):
    data = get_json(f"https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true", session)
    if data is None:   # get_json: board does not exist
        return None
    if not isinstance(data, dict) or "jobs" not in data:
        raise FetchFailed(slug)   # a reply we cannot read as a board
    jobs = []
    for j in dicts(data["jobs"]):
        loc = ", ".join(text(x) for x in (j.get("city"), j.get("country")) if x)
        desc = strip_html(j.get("description"))
        remote = bool(j.get("telecommuting"))
        jobs.append(Job(
            company=company, title=j.get("title", ""),
            location=(loc + (" (Remote)" if remote else "")).strip(),
            url=j.get("url") or j.get("shortlink", ""), source="workable", backers=backers,
            team=j.get("department", ""), remote=remote, salary=find_salary(desc),
            posted=short_date(j.get("published_on")), description=desc,
        ))
    return jobs


FETCHERS = {
    "greenhouse": fetch_greenhouse,
    "lever": fetch_lever,
    "ashby": fetch_ashby,
    "workable": fetch_workable,
}


# --------------------------------------------------------------------------
# Auto-discovery: work out which ATS a company uses from its name
# --------------------------------------------------------------------------
# Letters that Unicode does not take apart into "a letter plus an accent mark" (so "ø" would just
# be dropped): their usual plain spelling.
_PLAIN_LETTERS = str.maketrans({"ø": "o", "ł": "l", "đ": "d", "ð": "d", "ħ": "h", "ı": "i"}
                               | {"ß": "ss", "æ": "ae", "œ": "oe", "þ": "th"})


def plain_letters(value: str) -> str:
    """"Zoë" -> "zoe", "Søren" -> "soren", "Straße" -> "strasse"; the result is lower case."""
    value = unicodedata.normalize("NFKD", value.lower().translate(_PLAIN_LETTERS))
    return "".join(c for c in value if not unicodedata.combining(c))


def slug_candidates(name: str, extra: list[str]) -> list[str]:
    base = plain_letters(name).replace("&", "and")
    base = re.sub(r"[^a-z0-9 \-]", "", base).strip()
    cands = list(extra) + [base.replace(" ", ""), base.replace(" ", "-")]
    seen, out = set(), []
    for c in cands:
        if c and c not in seen:
            seen.add(c)
            out.append(c)
    return out


class StateFileUnreadable(Exception):
    """A state file exists but cannot be read (permissions, a directory, ...)."""

    def __init__(self, path: Path, reason: str):
        super().__init__(f"State file {path} cannot be read ({reason}). Fix its permissions or remove it, "
                         "then run again.")


def check_state_file(path: Path) -> None:
    """Raise StateFileUnreadable if the file exists but cannot be read."""
    try:
        path.read_bytes()
    except FileNotFoundError:
        pass
    except OSError as exc:
        raise StateFileUnreadable(path, exc.strerror or type(exc).__name__) from exc


def load_state_file(path: Path) -> dict:
    """Read a state file. A damaged one gives a warning and a fresh start (its contents are
    copied to <name>.damaged first); one that cannot be read raises StateFileUnreadable."""
    check_state_file(path)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text())
        if isinstance(data, dict):
            return data
    except (ValueError, RecursionError):
        pass
    aside = path.with_name(path.name + ".damaged")
    try:
        shutil.copyfile(path, aside)
        msg = f"starting fresh for damaged state file; the old contents were kept in {aside.name}."
    except OSError:
        msg = (f"starting fresh for damaged state file {path.name}; its old contents could "
               "not be copied aside and will be lost.")
    print(f"Warning: {msg}", file=sys.stderr)
    return {}


def save_state_file(path: Path, data: dict) -> None:
    """Write to a temporary file next to the real target (following a symlink), then move it
    into place."""
    real = Path(os.path.realpath(path))
    real.parent.mkdir(exist_ok=True)
    try:
        mode = real.stat().st_mode & 0o777   # an existing file keeps its mode
    except OSError:
        mode = None   # a new file gets 0o666 & ~umask from the kernel
    tmp = real.parent / f"{real.name}.{uuid.uuid4().hex}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(json.dumps(data, indent=2, sort_keys=True))
            f.flush()
            os.fsync(f.fileno())
        if mode is not None:
            os.chmod(tmp, mode)
        os.replace(tmp, real)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def load_cache() -> dict:
    return load_state_file(DISCOVERY_CACHE)


def save_cache(cache: dict) -> None:
    save_state_file(DISCOVERY_CACHE, cache)


def scrape_company(entry: dict, cache: dict, session,
                   companies_file: str = DEFAULT_COMPANIES_FILE) -> tuple[str, list[Job] | None, str]:
    """Returns (company, jobs or None, note). `companies_file` is named in the advice."""
    name = entry["name"]
    backers = ", ".join(entry.get("backers", []))

    # 1. Explicitly pinned ATS + slug in companies.yaml
    if entry.get("ats") and entry.get("slug"):
        try:
            jobs = FETCHERS[entry["ats"]](entry["slug"], name, backers, session)
        except FetchFailed as exc:
            return name, None, failed_note(exc, "pinned board kept")
        return name, jobs, f"{entry['ats']}:{entry['slug']}" if jobs is not None else PINNED_NOTE

    # 2. Previously discovered. A temporary failure keeps the saved board and tries nothing else.
    if name in cache:
        ats, slug = cache[name]["ats"], cache[name]["slug"]
        try:
            jobs = FETCHERS[ats](slug, name, backers, session)
        except FetchFailed as exc:
            return name, None, failed_note(exc, "saved board kept")
        if jobs is not None:
            return name, jobs, f"{ats}:{slug}"

    # 3. Try every ATS x slug guess. Stop at the first temporary failure (nothing saved), and at a
    #    reply that is too big: the board may be there, so a board found after it could belong to
    #    another company of that name. It is an error with its own reason, not "no public board".
    #    A board with 0 roles is skipped: many unrelated or dormant accounts share common names.
    order = [entry["ats"]] if entry.get("ats") else list(FETCHERS)
    #    A guess that is redirected to another host (and refused) means "not here": the next guess
    #    and the next job system are still tried. If nothing is found, the note says it happened.
    first_empty, refused = None, ""
    for slug in slug_candidates(name, entry.get("slugs", [])):
        for ats in order:
            try:
                jobs = FETCHERS[ats](slug, name, backers, session)
            except ReplyTooBig as exc:
                return name, None, failed_note(exc, "nothing saved")
            except RefusedReply:
                refused = "; a guessed address was redirected elsewhere and refused"
                continue
            except FetchFailed as exc:
                return name, None, failed_note(exc, "nothing saved")
            if jobs:
                cache[name] = {"ats": ats, "slug": slug}
                return name, jobs, f"{ats}:{slug} (discovered)"
            if jobs is not None and first_empty is None:
                first_empty = f"{ats}:{slug}"
    if first_empty:
        return name, None, (f"{EMPTY_NOTE} — empty board at {first_empty}; "
                            f"pin ats/slug in {companies_file} if that is right{refused}")
    return name, None, f"{MISSING_NOTE} — pin ats/slug in {companies_file}{refused}"


# --------------------------------------------------------------------------
# Filtering and scoring
# --------------------------------------------------------------------------
def word_hit(term: str, text: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(term.lower())}(?![a-z0-9])", text) is not None


# A location that is made only of the words below names no place at all ("Fully Remote", "Work from
# home", "Remote or Hybrid", "Remote, Multiple Locations"); only such a location gets the
# accept_unspecified_remote fallback. To teach the tool another wording, add its words here (one
# word each, lower case; digits and "%" never count). A word that is NOT listed is treated as the
# name of a place, so the role is left out: the safer side, because a missing word costs one missed
# remote role, while a place wrongly treated as "no place" would let in roles you do not want.
# "in", "on" and "or" are also state and province codes: written in capitals after another word, and
# with no word after them, they name a place ("Remote - ON" is Ontario, "Remote (IN)" Indiana,
# "Remote, OR" Oregon). Another word after them makes them filler, and so does a "-" or "/" with a
# word right after it; so do small letters, or no word before them: "Remote in", "On site", "REMOTE OR
# HYBRID", "HYBRID / ON-SITE", "Hybrid (IN-OFFICE)", "REMOTE/OR/HYBRID" and plain "OR" stay filler.
NO_PLACE_WORDS = (
    # working mode
    "remote", "remotely", "fully", "first", "only", "flexible", "hybrid", "anywhere", "worldwide",
    "global", "globally", "distributed", "virtual", "online", "home", "based", "work", "from", "wfh",
    "office", "in", "on", "site", "onsite", "telework", "teleworking", "telecommute",
    "telecommuting",
    # contract type
    "full", "part", "time", "fulltime", "parttime", "permanent", "contract", "contractor",
    "temporary", "fixed", "term", "freelance", "seasonal",
    # "several locations", and filler
    "or", "and", "multiple", "several", "various", "many", "any", "locations", "location", "tbd", "tbc",
    "position", "role", "job", "opportunity", "team", "friendly", "the", "world",
)
# "u.k.", "U.S.A" and "d.c.": single letters with dots between them. The last dot goes too, unless a
# word follows it directly.
_DOTTED = re.compile(r"(?<!\w)([a-z](?:\.[a-z])+)(?!\w)(?:\.(?!\w))?")
# Real locations are far shorter than this, even a role listed in every country a board offers (Lever
# and Ashby join all of a role's locations with " / "; 58 countries come to about 1,150 characters).
# Only this much of one is read (whole words only), so one advert with a giant location cannot stall
# the scan: at this size the shipped settings judge any location in about 15 ms.
MAX_LOCATION_CHARS = 10_000
_LOCATION_START = re.compile(r".{0,%d}(?!\w)" % MAX_LOCATION_CHARS, re.DOTALL)


_WORD = re.compile(r"[^\W_]+")
# Spaces, and then no other word: a sign such as "," or ")" follows, or the text ends there. A "-" or
# "/" with a word right after it ("ON-SITE", "OR/HYBRID") counts as a word after.
_NO_WORD_AFTER = re.compile(r"\s*+(?![^\W_]|[-/][^\W_])")


def names_a_place(loc: str) -> bool:
    """True when the text has a word that is not in NO_PLACE_WORDS (and is not just a number), or a
    two-letter word in capitals that comes after another word and has no word after it ("Remote - ON";
    not "ON-SITE" or "OR/HYBRID", where "-" or "/" joins it to the next word).
    Give the text as the advert writes it: the capitals count."""
    if any(not w.isdigit() and w not in NO_PLACE_WORDS for w in _WORD.findall(_plain_location(loc))):
        return True
    return any(len(m.group()) == 2 and m.group().isupper() and _NO_WORD_AFTER.match(loc, m.end())
               for m in list(_WORD.finditer(loc))[1:])


def _plain_location(loc: str) -> str:
    """Lower case, with "u.k." read as "uk". Used for the advert and for the places in the settings."""
    return _DOTTED.sub(lambda m: m.group(1).replace(".", ""), loc.lower())


def _term(term: str):
    # Whole words: no letter or digit of any alphabet may touch the phrase ("uk" is not in "Łuków").
    # "_" is not a letter here, as in names_a_place. The lookahead matches nothing itself, so every
    # start is tried, also inside an earlier hit: "a a" stands twice in "a a a" (0-3 and 2-5).
    return re.compile(rf"(?=(?<![^\W_])({re.escape(_plain_location(term))})(?![^\W_]))")


def _spans(terms: list[str], loc: str) -> list[tuple[int, int]]:
    return [m.span(1) for term in terms for m in _term(term).finditer(loc)]


def location_ok(job: Job, cfg: dict) -> bool:
    """A role is kept when an included phrase is in its location, wherever that is and whatever else
    is listed there ("London or New York"). An included phrase does not count where an excluded one
    of the same length or longer overlaps it: "wales" is not a hit inside the excluded "new south
    wales", but the excluded "ireland" does not hide the included "northern ireland"."""
    read = _LOCATION_START.match(job.location)
    read = read.group() if read else ""
    loc = _plain_location(read)
    excluded = _spans(cfg["exclude_locations"], loc)
    for start, end in _spans(cfg["include_locations"], loc):
        if not any(s < end and start < e and e - s >= end - start for s, e in excluded):
            return True
    # The fallback is for a role that names no place at all ("Remote", "Hybrid", "Anywhere", empty):
    # "Remote - Brazil" names Brazil, which is not one of your places. The part of a very long location
    # that was not read could name a place, so such a role does not count as naming none. An excluded
    # word drops the role here as well ("hybrid" in exclude_locations).
    return (job.remote and cfg.get("accept_unspecified_remote", True) and not excluded
            and len(job.location) <= MAX_LOCATION_CHARS and not names_a_place(read))


def title_ok(job: Job, cfg: dict) -> bool:
    t = job.title.lower()
    if any(word_hit(x, t) for x in cfg.get("exclude_titles") or []):
        return False
    return any(word_hit(x, t) for x in wanted_positions(cfg))


def wanted_positions(cfg: dict) -> list[str]:
    """The positions to look for ("include_titles" is the old name for the same list)."""
    return parse_positions(cfg.get("positions")) or parse_positions(cfg.get("include_titles"))


def parse_positions(values) -> list[str]:
    """Accepts ['mobile developer', 'backend,ios'] or 'a, b' and returns a clean list."""
    if isinstance(values, str):
        values = [values]
    out = []
    for value in values or []:
        for part in str(value).split(","):
            part = part.strip().lower()
            if part and part not in out:
                out.append(part)
    return out


def score(job: Job, cfg: dict) -> None:
    text = f"{job.title} {job.description}".lower()
    hits = [k for k in cfg["stack"] if word_hit(k, text)]
    s = len(hits) * cfg["weights"]["stack_hit"]
    t = job.title.lower()
    if any(word_hit(x, t) for x in cfg["seniority_bonus"]):
        s += cfg["weights"]["seniority"]
    if any(word_hit(x, t) for x in cfg["title_bonus"]):
        s += cfg["weights"]["title"]
    if any(word_hit(p, job.location.lower()) for p in cfg["home_locations"]):
        s += cfg["weights"]["home_location"]
    if job.remote:
        s += cfg["weights"]["remote"]
    if job.salary:
        s += cfg["weights"]["has_salary"]
    job.score, job.matched = s, ", ".join(hits)


# --------------------------------------------------------------------------
# State (what we've seen before)
# --------------------------------------------------------------------------
def load_seen() -> dict:
    return load_state_file(STATE_FILE)


def save_seen(seen: dict) -> None:
    save_state_file(STATE_FILE, seen)


# --------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------
CSV_FIELDS = ["is_new", "score", "company", "title", "location", "remote", "salary",
              "matched", "team", "backers", "posted", "source", "url"]


# A formula start (= + - @ tab CR) at the start of a cell, or after ";" "," a tab or a line break inside
# it (a spreadsheet set to ";" or tab as its separator splits there, and a line break starts a new line).
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
_AFTER_SEPARATOR = re.compile(r"[;,\t\r\n](?=[ ]*[=+\-@\t\r])")


def csv_safe(value):
    """Text that a spreadsheet could read as a formula gets an apostrophe, so it shows as text.
    One goes at the start of the cell, and one right after every ";" "," or line break that is
    followed (after optional spaces) by a formula start: a spreadsheet in a ";" locale starts a new
    cell there. Numbers are left alone."""
    if not isinstance(value, str):
        return value
    out = _AFTER_SEPARATOR.sub(lambda m: m.group() + "'", value)
    return "'" + out if value[:1] in _FORMULA_START else out


def csv_url(url: str) -> str:
    """A web link stays a working link: only a separator that is followed by a formula start is
    percent-encoded. Any other url is quoted like normal text."""
    if is_web_url(url):
        return _AFTER_SEPARATOR.sub(lambda m: "%%%02X" % ord(m.group()), url)
    return csv_safe(url)


def write_csv(jobs: list[Job], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS, extrasaction="ignore")
        w.writeheader()
        for j in jobs:
            w.writerow({k: csv_url(v) if k == "url" else csv_safe(v) for k, v in asdict(j).items()})


def is_web_url(url: str) -> bool:
    """Only http(s) links are clickable. No stripping: browsers ignore leading spaces and control
    characters, so a URL that does not start with the scheme itself is not linked."""
    return url.lower().startswith(("http://", "https://"))


def write_html(jobs: list[Job], path: Path, stats: dict) -> None:
    e = html.escape
    rows = []
    for j in jobs:
        if is_web_url(j.url):
            role = (f'<a href="{e(j.url)}" target="_blank" rel="noopener noreferrer">{e(j.title)}'
                    f'<span class="sr"> (opens in a new tab)</span></a>')
        else:
            role = e(j.title)
        rows.append(
            f'<tr class="{"new" if j.is_new else ""}" data-remote="{int(j.remote)}">'
            f'<td>{"<span class=badge>NEW</span>" if j.is_new else ""}</td>'
            f'<td class=num>{j.score}</td>'
            f'<td>{role}'
            f'<div class=sub>{e(j.team)}</div></td>'
            f'<td>{e(j.company)}<div class=sub>{e(j.backers)}</div></td>'
            f'<td>{e(j.location)}{" · <b>Remote</b>" if j.remote and "remote" not in j.location.lower() else ""}</td>'
            f'<td>{e(j.salary)}</td>'
            f'<td class=sub>{e(j.matched)}</td>'
            f'<td class=sub>{e(j.posted)}</td></tr>'
        )
    if stats.get("filters_off"):   # an --all report: nothing was filtered or recorded as seen
        summary = f"{stats['matched']} roles, filters off (not recorded as seen)"
    else:
        summary = f"{stats['matched']} matching roles ({stats['new']} new)"
    heads = "".join(
        f'<th scope="col"><button type="button">{h}<span class="arrow" aria-hidden="true"></span></button></th>'
        for h in ("Score", "Role", "Company", "Location", "Salary", "Stack match", "Posted"))
    page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex">
<title>Startup job report — {stats['date']}</title>
<style>
:root{{--bg:#fafaf9;--fg:#1c1917;--mut:#78716c;--ctl:#78716c;--line:#e7e5e4;--acc:#0f766e;--new:#ecfdf5}}
@media(prefers-color-scheme:dark){{:root{{--bg:#1c1917;--fg:#f5f5f4;--mut:#a8a29e;--ctl:#a8a29e;--line:#292524;--acc:#5eead4;--new:#022c22}}}}
body{{font:14px/1.45 system-ui,-apple-system,sans-serif;background:var(--bg);color:var(--fg);margin:0;padding:24px}}
h1{{font-size:20px;margin:0 0 4px}} .meta{{color:var(--mut);margin-bottom:16px}}
.controls{{display:flex;gap:8px 16px;flex-wrap:wrap;align-items:center;margin-bottom:8px}}
input,label,button{{font:inherit}} .controls label{{display:inline-flex;align-items:center;gap:6px;min-height:24px;cursor:pointer}}
input[type=search]{{padding:6px 10px;border:1px solid var(--ctl);border-radius:6px;background:transparent;color:inherit;min-width:270px;max-width:100%;box-sizing:border-box}}
input[type=search]:hover{{border-color:var(--fg)}}
input::placeholder{{color:var(--mut);opacity:1}}
input[type=checkbox]{{appearance:none;-webkit-appearance:none;width:18px;height:18px;margin:0;border:2px solid var(--ctl);border-radius:3px;background:transparent;cursor:pointer;flex:none;display:inline-grid;place-content:center}}
input[type=checkbox]:checked{{background:var(--acc);border-color:var(--acc)}}
input[type=checkbox]:checked::after{{content:"";width:4px;height:9px;border:solid var(--bg);border-width:0 2px 2px 0;transform:rotate(45deg) translate(-1px,-1px)}}
.count{{margin:0 0 12px;color:var(--mut)}}
.tw{{overflow-x:auto;position:relative}}
table{{border-collapse:collapse;width:100%}} th,td{{text-align:left;padding:8px;border-bottom:1px solid var(--line);vertical-align:top}}
th{{font-weight:600;color:var(--mut);font-size:12px;text-transform:uppercase;letter-spacing:.03em}}
th button{{background:none;border:0;padding:0;min-height:24px;color:inherit;font-size:inherit;font-weight:inherit;text-transform:inherit;letter-spacing:inherit;cursor:pointer;text-align:left}}
th button:hover{{text-decoration:underline}} .arrow{{margin-left:4px}}
a:focus-visible,input:focus-visible,button:focus-visible,.tw:focus-visible{{outline:2px solid var(--acc);outline-offset:2px}}
.sr{{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}}
a{{color:var(--acc);text-decoration:none;font-weight:600}} a:hover{{text-decoration:underline}}
.sub{{color:var(--mut);font-size:12px}} .num{{font-variant-numeric:tabular-nums}}
tr.new{{background:var(--new)}} .badge{{background:var(--acc);color:var(--bg);font-size:10px;font-weight:700;padding:2px 6px;border-radius:4px}}
@media(max-width:699px){{td:nth-child(7),th:nth-child(7),td:nth-child(8),th:nth-child(8){{display:none}}}}
</style></head><body>
<h1>Startup engineering roles</h1>
<div class="meta">{stats['date']} · {summary} from {stats['companies_ok']} companies · {stats['total']} roles scanned</div>
<section class="controls" aria-label="Filters">
<label for="q">Search roles</label>
<input type="search" id="q" placeholder="Keyword, company or location">
<label><input type="checkbox" id="newOnly"> New only</label>
<label><input type="checkbox" id="remoteOnly"> Remote only</label>
</section>
<p class="count" id="count" aria-live="polite">Showing {len(rows)} of {len(rows)} roles</p>
<div class="tw" role="region" aria-label="Roles table" tabindex="0">
<table id="t"><caption class="sr">Roles</caption><thead><tr><th scope="col">New</th>{heads}</tr></thead>
<tbody id="data">{''.join(rows)}</tbody>
<tbody><tr id="empty"{'' if not rows else ' hidden'}><td colspan="8">No roles match. Clear the search or untick the filters.</td></tr></tbody></table>
</div>
<script>
const q=document.getElementById('q'),n=document.getElementById('newOnly'),r=document.getElementById('remoteOnly');
const count=document.getElementById('count'),empty=document.getElementById('empty');
const NUM=/^-?\\d+(\\.\\d+)?$/;
const rows=[...document.querySelectorAll('#data tr')];
const cellText=td=>{{const c=td.cloneNode(true);c.querySelectorAll('.sr').forEach(x=>x.remove());return c.textContent.trim();}};
rows.forEach(tr=>{{tr._c=[...tr.cells].map(cellText);}});
function f(){{const s=q.value.toLowerCase();let shown=0;rows.forEach(tr=>{{const ok=(!s||tr._c.join('').toLowerCase().includes(s))&&(!n.checked||tr.classList.contains('new'))&&(!r.checked||tr.dataset.remote==='1');tr.style.display=ok?'':'none';if(ok)shown++;}});
 const msg='Showing '+shown+' of '+rows.length+' roles';if(count.textContent!==msg)count.textContent=msg;empty.hidden=shown>0;}}
[q,n,r].forEach(el=>el.addEventListener('input',f));
document.querySelectorAll('th button').forEach(btn=>btn.addEventListener('click',()=>{{
 const th=btn.parentElement,i=th.cellIndex,asc=th.getAttribute('aria-sort')!=='ascending';
 document.querySelectorAll('th').forEach(h=>{{h.removeAttribute('aria-sort');const a=h.querySelector('.arrow');if(a)a.textContent='';}});
 th.setAttribute('aria-sort',asc?'ascending':'descending');btn.querySelector('.arrow').textContent=asc?'▲':'▼';
 const tb=document.getElementById('t').tBodies[0];
 rows.sort((a,b)=>{{const x=a._c[i],y=b._c[i];const nx=NUM.test(x),ny=NUM.test(y);const c=nx&&ny?x-y:nx!==ny?(nx?-1:1):x.localeCompare(y);return asc?c:-c;}}).forEach(tr=>tb.appendChild(tr));
}}));
f();
</script></body></html>"""
    path.write_text(page, encoding="utf-8")


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def run(companies: list[dict], cfg: dict, apply_filters: bool = True, workers: int = 8,
        session=None, quiet: bool = False, companies_file: str = DEFAULT_COMPANIES_FILE) -> tuple[list[Job], dict]:
    """Scrape and score. Never saves the "seen" history: it is returned as stats["seen"]
    (None when it must not change, i.e. with filters off) and the caller saves it, in main()
    only after both reports were written."""
    session = session or make_session()
    cache = load_cache()
    cache_before = json.loads(json.dumps(cache))
    all_jobs: list[Job] = []
    problems: list[tuple[str, str]] = []
    ok = 0

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(scrape_company, c, cache, session, companies_file=companies_file):
                   text(c.get("name"))
                   for c in companies}
        for fut in as_completed(futures):
            try:
                name, jobs, note = fut.result()
            except Exception as exc:   # one bad board must not abort the whole run
                name, jobs = futures[fut], None
                note = f"{UNEXPECTED_NOTE} ({type(exc).__name__})"
            if jobs is None:
                problems.append((name, note))
                if not quiet:
                    print(f"  ✗ {console_safe(name)}: {console_safe(note)}")
                continue
            ok += 1
            all_jobs.extend(jobs)
            if not quiet:
                print(f"  ✓ {console_safe(name)}: {len(jobs)} roles  [{console_safe(note)}]")
    if cache != cache_before:   # never rewrite the file when nothing was discovered
        save_cache(cache)

    matched = [j for j in all_jobs if not apply_filters or (title_ok(j, cfg) and location_ok(j, cfg))]
    for j in matched:
        score(j, cfg)
    matched = [j for j in matched if not apply_filters or j.score >= cfg.get("min_score", 0)]

    # De-duplicate (same role posted in several locations)
    uniq: dict[str, Job] = {}
    for j in matched:
        uniq.setdefault(j.key, j)
    matched = list(uniq.values())

    seen = load_seen()
    now = datetime.now(timezone.utc).date().isoformat()
    for j in matched:
        if j.key not in seen:
            j.is_new = True
            if apply_filters:   # an unfiltered (--all) run never records anything as seen
                seen[j.key] = now

    matched.sort(key=lambda j: (not j.is_new, -j.score, j.company.lower()))
    stats = {
        "date": now, "total": len(all_jobs), "matched": len(matched),
        "new": sum(j.is_new for j in matched), "companies_ok": ok, "problems": problems,
        "seen": seen if apply_filters else None, "filters_off": not apply_filters,
    }
    return matched, stats


# --------------------------------------------------------------------------
# Settings files: shipped examples plus optional private overrides
# --------------------------------------------------------------------------
# config.local.yaml sits next to config.yaml; each top-level key in it replaces that key in
# config.yaml as a whole (no deep merge). companies.local.yaml sits next to companies.yaml; its
# `companies` list replaces the shipped list. A file named with --config / --companies is used
# on its own, except that a named config file is laid over the shipped config.yaml, so keys it
# leaves out keep the shipped value. No local file is looked for beside a named file.
CONFIG_LIST_KEYS = ("positions", "include_titles", "exclude_titles", "include_locations",
                    "exclude_locations", "home_locations", "stack", "seniority_bonus",
                    "title_bonus")
WEIGHT_KEYS = ("stack_hit", "seniority", "title", "home_location", "remote", "has_salary")


class SettingsError(Exception):
    """A settings file cannot be used; the message is one line naming the file and key."""


def _kind(value) -> str:
    if value is None:
        return "empty"
    if isinstance(value, bool):
        return "a yes/no value"
    if isinstance(value, (int, float)):
        return "a number"
    if isinstance(value, str):
        return "text"
    if isinstance(value, dict):
        return "a mapping"
    if isinstance(value, list):
        return "a list"
    if isinstance(value, (datetime, date)):
        return "a date"
    return "another kind of value"


def _is_number(value) -> bool:
    """A real, finite number (not yes/no, not .nan or .inf)."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:   # an integer too big to be a float
        return False


def local_path(path: Path) -> Path:
    """config.yaml -> config.local.yaml, in the same folder."""
    return path.with_name(f"{path.stem}.local{path.suffix}")


def _read_mapping(path: Path) -> dict | None:
    """The settings in a YAML file; None when the file holds nothing."""
    raw = ""
    try:
        if path.is_dir():
            if path.name in (local_path(CONFIG_FILE).name, local_path(COMPANIES_FILE).name):
                raise SettingsError(f"{path.name}: this is a folder, not a file. If Docker made it "
                                    "(a -v mount of a file that did not exist), delete the folder "
                                    "and use --mount instead (see the README).")
            raise SettingsError(f"{path.name}: this is a folder, not a file; name the YAML file.")
        raw = path.read_text(encoding="utf-8")
        data = yaml.safe_load(raw)
    except (OSError, UnicodeDecodeError) as exc:
        raise SettingsError(f"{path.name}: cannot read the file ({type(exc).__name__}).")
    except RecursionError:
        raise SettingsError(f"{path.name}: nested too deeply to read.")
    except (ValueError, OverflowError):   # e.g. 2026-13-45, !!int abc, a 4400-digit number
        raise SettingsError(f"{path.name}: a value cannot be read (an impossible date or "
                            "number); put quotes around it if it is meant to be text.")
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" near line {mark.line + 1}" if mark else ""
        lines = raw.splitlines()
        tab = (" That line has a tab: YAML needs spaces, not tabs."
               if mark and mark.line < len(lines) and "\t" in lines[mark.line] else "")
        raise SettingsError(f"{path.name}: not valid YAML{where}.{tab}")
    if data is None:
        return None
    if not isinstance(data, dict):
        raise SettingsError(f"{path.name}: must be a mapping of settings (key: value), "
                            f"but it is {_kind(data)}.")
    return data or None


def _text_list(value, file: str, where: str) -> list[str]:
    """One value is a list of one; nothing is an empty list; anything else must be a list of text."""
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    elif not isinstance(value, list):
        raise SettingsError(f"{file}: {where} must be a list of text, but it is {_kind(value)}.")
    for i, item in enumerate(value, 1):
        if not isinstance(item, str):
            raise SettingsError(f"{file}: {where} item {i} must be text, but it is "
                                f"{_kind(item)} (put quotes around it).")
    return [no_surrogates(item) for item in value if item.strip()]


def _check_config(data: dict, file: str) -> dict:
    out = dict(data)
    for key in CONFIG_LIST_KEYS:
        if key in out:
            out[key] = _text_list(out[key], file, f"'{key}'")
            if key in ("positions", "include_titles"):
                out[key] = parse_positions(out[key])
    if "include_titles" in out and "positions" not in out:   # the old name for the same list
        out["positions"] = list(out["include_titles"])
    if "accept_unspecified_remote" in out and not isinstance(out["accept_unspecified_remote"], bool):
        raise SettingsError(f"{file}: 'accept_unspecified_remote' must be true or false, "
                            f"but it is {_kind(out['accept_unspecified_remote'])}.")
    if "min_score" in out and not _is_number(out["min_score"]):
        raise SettingsError(f"{file}: 'min_score' must be a number, "
                            f"but it is {_kind(out['min_score'])}.")
    if "weights" in out:
        w = out["weights"]
        if not isinstance(w, dict) or not all(_is_number(v) for v in w.values()):
            raise SettingsError(f"{file}: 'weights' must be a mapping of names to numbers.")
        unknown = [k for k in w if k not in WEIGHT_KEYS]
        if unknown:
            raise SettingsError(f"{file}: 'weights' has unknown name {', '.join(map(str, unknown))}; "
                                f"use only {', '.join(WEIGHT_KEYS)}.")
        out["weights"] = {**{k: 0 for k in WEIGHT_KEYS}, **w}   # a weight left out counts as 0
    return out


# Settings the scan cannot run without. config.yaml supplies them, so a key is only missing when it
# was deleted from there (a settings file of your own may leave any of them out).
REQUIRED_KEYS = ("stack", "seniority_bonus", "title_bonus", "home_locations", "include_locations",
                 "exclude_locations", "weights")


def missing_settings(cfg: dict) -> list[str]:
    return [k for k in REQUIRED_KEYS if k not in cfg]


def _check_companies(data: dict, file: str) -> list[dict]:
    entries = data.get("companies")
    if "companies" not in data:
        raise SettingsError(f"{file}: needs a 'companies' list.")
    if not isinstance(entries, list):
        raise SettingsError(f"{file}: 'companies' must be a list, but it is {_kind(entries)}.")
    out = []
    for i, entry in enumerate(entries, 1):
        name = entry.get("name") if isinstance(entry, dict) else None
        if not isinstance(name, str) or not name.strip():
            raise SettingsError(f"{file}: companies[{i}] must be a mapping with a 'name' (text).")
        entry = dict(entry)
        entry["name"] = name = no_surrogates(name)
        who = f"companies[{i}] ({name})"
        for key in ("backers", "slugs"):
            if key in entry:
                entry[key] = _text_list(entry[key], file, f"{who}: '{key}'")
        if "ats" in entry and (not isinstance(entry["ats"], str) or entry["ats"] not in FETCHERS):
            raise SettingsError(f"{file}: {who}: 'ats' must be one of "
                                f"{', '.join(FETCHERS)}, but it is {entry['ats']!r}.")
        if "slug" in entry and (not isinstance(entry["slug"], str) or not entry["slug"].strip()):
            raise SettingsError(f"{file}: {who}: 'slug' must be text, but it is "
                                f"{_kind(entry['slug'])}; put quotes around it "
                                "(a number like 0123 is read by YAML as a different number).")
        if isinstance(entry.get("slug"), str):
            entry["slug"] = no_surrogates(entry["slug"])
        out.append(entry)
    return out


def _load_layered(path: Path, layer: Path | None, check, combine):
    """The file at `path`, then the file at `layer` (if there is one) on top of it."""
    files = [path.name]
    result = check(_read_mapping(path) or {}, path.name)
    if layer is not None and layer.exists():
        data = _read_mapping(layer)
        if data is None:
            files.append(f"{layer.name} (empty, ignored)")
        else:
            result = combine(result, check(data, layer.name))
            files.append(layer.name)
    return result, files


def load_config(path: Path, use_local: bool = True, base: Path | None = None) -> tuple[dict, list[str]]:
    """The settings and the names of the files they came from. Local keys replace shipped keys.

    With `base`, `path` is a named file: it is layered over `base` (the shipped config.yaml) the
    same way, and no local file is looked for."""
    path = Path(path)
    merge = lambda shipped, local: {**shipped, **local}
    if base is not None:
        shipped = _check_config(_read_mapping(Path(base)) or {}, Path(base).name)
        data = _read_mapping(path)   # a named file must exist: a missing one is an error
        if data is None:
            return shipped, [Path(base).name, f"{path.name} (empty, ignored)"]
        named = _check_config(data, path.name)
        # The shipped file is listed only when it supplied something the named file left out.
        files = [path.name] if set(shipped) <= set(named) else [Path(base).name, path.name]
        return merge(shipped, named), files
    return _load_layered(path, local_path(path) if use_local else None, _check_config, merge)


def load_companies(path: Path, use_local: bool = True) -> tuple[list[dict], list[str]]:
    """The company entries and the names of the files they came from. A local list replaces."""
    path = Path(path)
    return _load_layered(path, local_path(path) if use_local else None, _check_companies,
                         lambda shipped, local: local)


def _fix_wording() -> str:
    """The one-line fix. Uses this process's ids where the platform has them."""
    try:
        return f"run: sudo chown -R {os.getuid()}:{os.getgid()} output state"
    except AttributeError:   # Windows has no user ids
        return "give your own user ownership of the output and state folders (chown -R)"


def check_writable_folder(folder: Path) -> None:
    """Create the folder if missing; raise OSError with a one-line fix if it cannot be written.
    (A Linux folder made by the old root image, or by Docker itself, belongs to root.)"""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        writable = os.access(folder, os.W_OK | os.X_OK)
        if writable:   # os.access can say yes on a shared drive: really create (and remove) a file
            with tempfile.TemporaryFile(dir=folder):
                pass
    except OSError:
        writable = False
    if not writable:
        raise OSError(f"Cannot write to the {folder.name} folder ({folder}); {_fix_wording()}")


def check_writable_file(path: Path) -> None:
    """An existing file (for example left by the old root image) must be writable too."""
    if not path.exists():
        return
    writable = os.access(path, os.W_OK)
    if writable:   # os.access can say yes on a shared drive: really open it (append: changes nothing)
        try:
            with open(path, "ab"):
                pass
        except OSError:
            writable = False
    if not writable:
        raise OSError(f"Cannot write to the {path.name} file ({path}); {_fix_wording()}")


def print_problems(problems: list[tuple[str, str]], companies_file: str) -> None:
    """One block per reason, so every company is listed under the reason that is true for it."""
    groups = {"missing": [], "empty": [], "pinned": [], "unexpected": [], "refused": [], "temp": []}
    for name, note in problems:
        if note.startswith(TEMP_NOTE):
            groups["temp"].append(name)
        elif note.startswith(REFUSED_NOTE):
            groups["refused"].append(name)
        elif note.startswith(EMPTY_NOTE):
            m = re.search(r"empty board at ([^;\s]+)", note)
            groups["empty"].append(f"{name} ({m.group(1)})" if m else name)
        elif note.startswith(PINNED_NOTE):
            groups["pinned"].append(name)
        elif note.startswith(UNEXPECTED_NOTE):
            groups["unexpected"].append(name)
        else:
            groups["missing"].append(name)
    heads = {
        "missing": f"had no public board found (pin their ats/slug in {companies_file})",
        "empty": f"had only an empty board with no open roles (pin ats/slug in {companies_file} "
                 "if the board shown is right)",
        "pinned": f"had a pinned board that was not found (check its ats and slug in {companies_file})",
        "unexpected": "gave a reply the tool could not read (try again later)",
        "refused": "had a reply the tool refused to use (it sent the tool to another place, or was far "
                   "too big; nothing was changed)",
        "temp": "had a temporary error (try again later; no saved board was changed)",
    }
    for key, names in groups.items():
        if names:
            who = "company" if len(names) == 1 else "companies"
            print(f"\n{len(names)} {who} {console_safe(heads[key])}:")
            print("  " + ", ".join(console_safe(n) for n in names))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--all", action="store_true", help="skip role/location filters")
    ap.add_argument("--company", help="only scrape companies whose name contains this")
    ap.add_argument("--config", help="settings file to use instead of config.local.yaml; "
                    "keys it leaves out keep the config.yaml value")
    ap.add_argument("--companies", help="company list to use instead of companies.yaml and "
                    "companies.local.yaml (the whole list)")
    ap.add_argument("--positions", nargs="+", metavar="POSITION",
                    help='positions to look for, e.g. --positions "mobile developer" backend '
                         "(replaces the positions in your settings files; the POSITIONS environment "
                         "variable does the same, comma-separated)")
    args = ap.parse_args(argv)

    config_path = Path(args.config) if args.config else CONFIG_FILE
    companies_path = Path(args.companies) if args.companies else COMPANIES_FILE
    try:   # a named file is used alone; otherwise the local file beside the shipped one is added
        cfg, cfg_files = load_config(config_path, use_local=not args.config,
                                     base=CONFIG_FILE if args.config else None)
        companies, comp_files = load_companies(companies_path, use_local=not args.companies)
    except SettingsError as exc:
        print(exc, file=sys.stderr)
        return 1
    print("Settings: " + ", ".join(" + ".join(f) for f in (cfg_files, comp_files)))
    positions = parse_positions(args.positions) or parse_positions(os.environ.get("POSITIONS"))
    if positions:
        cfg["positions"] = positions
    if not wanted_positions(cfg) and not args.all:
        where = args.config if args.config else "your settings file"
        print(f"No positions set. Add a 'positions' list to {where} or pass --positions.")
        return 1
    missing = missing_settings(cfg)
    if missing:   # found now, not after the whole scan
        names = ", ".join(f"'{k}'" for k in missing)
        print(f"{CONFIG_FILE.name}: {names} {'is' if len(missing) == 1 else 'are'} missing. Put "
              f"{'it' if len(missing) == 1 else 'them'} back (a fresh copy of the file is in the "
              "repository), or set the value in your own settings file.", file=sys.stderr)
        return 1
    if not args.all:
        print("Positions: " + ", ".join(console_safe(p) for p in wanted_positions(cfg)))
    if args.company:
        companies = [c for c in companies if args.company.lower() in c["name"].lower()]
        if not companies:
            print(f"No company matching '{args.company}' in {' + '.join(comp_files)}")
            return 1

    try:   # stop before any network call if a state file cannot be read
        check_state_file(STATE_FILE)
        check_state_file(DISCOVERY_CACHE)
    except StateFileUnreadable as exc:
        print(exc, file=sys.stderr)
        return 1

    try:   # stop before scraping if the report or history cannot be written
        for folder in (OUT_DIR, STATE_FILE.parent, DISCOVERY_CACHE.parent):
            check_writable_folder(folder)
        for name in ("jobs.csv", "report.html"):
            check_writable_file(OUT_DIR / name)
    except OSError as exc:
        print(exc, file=sys.stderr)
        return 1

    print(f"Scanning {len(companies)} companies…")
    jobs, stats = run(companies, cfg, apply_filters=not args.all,
                      companies_file=args.companies or DEFAULT_COMPANIES_FILE)

    # Every board failed with an error (outage, refused reply): an empty report would replace the last
    # good one, and the daily workflow would publish it. Keep the files, say so, and fail the run.
    if stats["companies_ok"] == 0 and any(is_error_note(note) for _, note in stats["problems"]):
        print_problems(stats["problems"], args.companies or DEFAULT_COMPANIES_FILE)
        print("No board could be read because of errors, so the last report and history were kept. "
              "Try again later.", file=sys.stderr)
        return 1

    try:   # a write can still fail (disk full): one line, and nothing is recorded as seen
        OUT_DIR.mkdir(exist_ok=True)
        write_csv(jobs, OUT_DIR / "jobs.csv")
        write_html(jobs, OUT_DIR / "report.html", stats)
    except OSError as exc:
        print(f"Could not write the report files: {exc}; no roles were recorded as seen.",
              file=sys.stderr)
        return 1
    if stats.get("seen") is not None:   # only after both reports were written
        save_seen(stats["seen"])

    if args.all:   # nothing is recorded in an --all run, so "new" would mislead
        print(f"\n{stats['matched']} roles shown, filters off (not recorded as seen) "
              f"from {stats['companies_ok']}/{len(companies)} companies.")
    else:
        print(f"\n{stats['matched']} matching roles ({stats['new']} new) "
              f"from {stats['companies_ok']}/{len(companies)} companies.")
        for j in [j for j in jobs if j.is_new][:15]:
            print(f"  ★ [{j.score:>2}] {console_safe(j.title)} — {console_safe(j.company)} "
                  f"({console_safe(j.location)})")
    print_problems(stats["problems"], args.companies or DEFAULT_COMPANIES_FILE)
    print(f"\nReport: {OUT_DIR / 'report.html'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
