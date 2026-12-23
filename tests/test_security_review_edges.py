"""M1-14 (tester): edge cases and abuse cases for the security-review fixes.

Offline only: fake sessions, a stub transport, and servers on 127.0.0.1. Nothing touches a real job
board. A test marked `xfail(strict=True)` with a "T14-n" reason is a repro for a bug found by the
tester; it turns into a failure (XPASS) the moment the bug is fixed, so the marker must then go.
"""
import csv
import html as _html
import io
import json
import random
import re
import socket
import sys
import threading
import time
import types
import zlib
import gzip
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import requests
import urllib3
import yaml
from requests.adapters import HTTPAdapter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scraper  # noqa: E402
from test_security_review import (BOARD, GH, OK_BODY, SHIPPED, FakeSession, Resp,  # noqa: E402,F401
                                  StubAdapter, clean_env, gh_job, ok, read_csv, redirect,
                                  serve, stub_session, use_session, world, write_settings)

ROOT = Path(scraper.ROOT)
HOST = "boards-api.greenhouse.io"


class LenientAdapter(StubAdapter):
    """Like StubAdapter, but an address that is not in the table answers 404 (not a KeyError)."""

    def send(self, request, **kwargs):
        if request.url not in self.routes:
            self.routes[request.url] = (404, {}, b"")
        return super().send(request, **kwargs)


def lenient_session(routes):
    adapter = LenientAdapter(routes)
    s = scraper.SafeSession()
    s.mount("https://", adapter)
    s.mount("http://", adapter)
    return s, adapter


def connect_host(url):
    """The host urllib3 would really connect to for this prepared address."""
    return urllib3.util.parse_url(url).host


def raw_server(handler):
    """A TCP server on 127.0.0.1 that hands each connection to handler(conn, n). Returns
    (port, connections list, stop function)."""
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    srv.listen(64)
    conns = []

    def loop():
        while True:
            try:
                c, _ = srv.accept()
            except OSError:
                return
            conns.append(c)
            threading.Thread(target=_safe, args=(c, len(conns)), daemon=True).start()

    def _safe(c, n):
        try:
            handler(c, n)
        except OSError:
            pass
        finally:
            try:
                c.close()
            except OSError:
                pass

    threading.Thread(target=loop, daemon=True).start()

    def stop():
        srv.close()
        for c in conns:
            try:
                c.close()
            except OSError:
                pass
    return srv.getsockname()[1], conns, stop


def read_request(c):
    data = b""
    while b"\r\n\r\n" not in data:
        d = c.recv(4096)
        if not d:
            break
        data += d
    return data


@pytest.fixture
def local_env(clean_env, monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    # Only scraper's own `time` loses its pauses (get_json waits between tries). Patching
    # scraper.time.sleep would patch the one shared time module, and the stand-in server threads
    # of these tests would stop sleeping too (the old version of this fixture did exactly that).
    monkeypatch.setattr(scraper, "time", types.SimpleNamespace(monotonic=time.monotonic,
                                                               sleep=lambda s: None))


# ==========================================================================
# S2: redirects. The host check must agree with the host that is really contacted.
# ==========================================================================
_TRICKY_TARGETS = [
    pytest.param(r"https://evil.test\@" + HOST + "/x", id="backslash-before-at"),
    pytest.param(r"https://evil.test:8443\@" + HOST + "/x", id="backslash-and-port"),
    pytest.param(r"https://169.254.169.254\@" + HOST + "/x", id="backslash-internal-address"),
    "https://evil.test%5c@" + HOST + "/x",
    "https://evil.test\t@" + HOST + "/x",
    "https://evil.test\n@" + HOST + "/x",
    "https://" + HOST + "@evil.test/x",
    "https://" + HOST + ":443@evil.test/x",
    "https://" + HOST + "%2f@evil.test/x",
    "https://" + HOST + r"\@evil.test/x",
    "https://user:pw@" + HOST + "/x",
    "https://" + HOST + "./x",
    "https://" + HOST.upper() + ":443/x",
    "https://" + HOST + " .evil.test/x",
]


@pytest.mark.parametrize("target", _TRICKY_TARGETS)
def test_t14_1_every_request_goes_to_the_host_the_redirect_check_approved(clean_env, target):
    """Whatever the Location looks like, nothing may be sent to a host other than the board's."""
    try:
        prepared = requests.Request("GET", target).prepare().url
    except requests.RequestException:
        prepared = target
    s, adapter = lenient_session({BOARD: redirect(target, 302), prepared: ok()})
    try:
        s.get(BOARD, timeout=5)
    except (scraper.FetchFailed, requests.RequestException):
        pass
    for sent in adapter.sent:
        assert connect_host(sent.url).lower().rstrip(".") == HOST, sent.url


@pytest.mark.parametrize("target", [
    r"https://evil.test\@" + HOST + "/x", r"https://evil.test:8443\@" + HOST + "/x",
    r"https://169.254.169.254\@" + HOST + "/x", r"https://" + HOST + r"\@evil.test/x",
    "https://evil.test\t@" + HOST + "/x", "https://evil.test\n@" + HOST + "/x",
    "https://evil.test\x00@" + HOST + "/x", "https://evil.test\x7f@" + HOST + "/x",
    "https://evil.test\x85@" + HOST + "/x", "https://" + HOST + " .evil.test/x",
    "https://" + HOST + "/a b", "https://" + HOST + "/a\\b",
    "https://user@" + HOST + "/x", "https://user:pw@" + HOST + "/x", "https://:@" + HOST + "/x",
    "https://" + HOST + "@evil.test/x", "https://" + HOST + ":443@evil.test/x",
    "https://evil.test%5c@" + HOST + "/x",
])
def test_t14_1_an_odd_looking_redirect_target_is_refused_and_never_sent(clean_env, target):
    """Backslashes, control characters, spaces and user info are refused outright, whatever host
    the two parsers would have read; only the first request is ever made."""
    s, adapter = lenient_session({BOARD: redirect(target, 302)})
    with pytest.raises(scraper.RefusedReply):
        s.get(BOARD, timeout=5)
    assert [r.url for r in adapter.sent] == [BOARD]


@pytest.mark.parametrize("location", ["https://" + HOST + "/moved?next=a@b", "https://" + HOST + "/moved#x@y",
                                      "https://" + HOST + "/%5Cmoved", "https://" + HOST + ":443/moved",
                                      "https://" + HOST + "./moved", "https://" + HOST.upper() + "/moved"])
def test_t14_1_plain_redirects_inside_the_host_are_still_followed(clean_env, location):
    final = requests.Request("GET", location).prepare().url
    s, adapter = lenient_session({BOARD: redirect(location, 302), final: ok()})
    assert s.get(BOARD, timeout=5).status_code == 200
    assert len(adapter.sent) == 2


def test_t14_1_the_two_readers_of_an_address_are_both_asked(clean_env, monkeypatch):
    """If urllib.parse and urllib3 ever read the host of an approved-looking address differently,
    the address is refused. Simulated here by making urllib3 read another host."""
    real = scraper.urllib3.util.parse_url

    def liar(url):
        parsed = real(url)
        return parsed._replace(host="evil.test") if url.endswith("/moved") else parsed

    monkeypatch.setattr(scraper.urllib3.util, "parse_url", liar)
    s, adapter = lenient_session({BOARD: redirect("/moved"), f"https://{HOST}/moved": ok()})
    with pytest.raises(scraper.RefusedReply):
        s.get(BOARD, timeout=5)
    assert len(adapter.sent) == 1


def test_t14_1_the_pool_the_real_adapter_would_open_is_for_the_boards_host(clean_env):
    """Same repro, but through the real HTTPAdapter's connection pool choice (no network)."""
    target = r"https://evil.test\@" + HOST + "/x"
    seen = []

    class Spy(HTTPAdapter):
        calls = 0

        def send(self, request, **kw):
            seen.append((self.get_connection_with_tls_context(request, verify=True) if
                         hasattr(self, "get_connection_with_tls_context") else self.get_connection(request.url)).host)
            r = requests.Response()
            Spy.calls += 1
            if Spy.calls == 1:
                r.status_code = 302
                r.headers = requests.structures.CaseInsensitiveDict({"Location": target})
            else:
                r.status_code = 200
                r.headers = requests.structures.CaseInsensitiveDict()
            r.raw = urllib3.response.HTTPResponse(body=io.BytesIO(b"{}"), status=r.status_code,
                                                  preload_content=False)
            r.url, r.request = request.url, request
            return r

    s = scraper.SafeSession()
    s.mount("https://", Spy())
    try:
        s.get(BOARD, timeout=5)
    except scraper.FetchFailed:
        pass
    assert set(seen) == {HOST}, seen


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_s2_every_redirect_status_is_followed_inside_the_host(clean_env, status):
    final = f"https://{HOST}/moved"
    s, adapter = lenient_session({BOARD: redirect("/moved", status), final: ok()})
    assert scraper.get_json(BOARD, s) == {"jobs": []}
    assert [r.url for r in adapter.sent] == [BOARD, final]


@pytest.mark.parametrize("status", [300, 304, 305])
def test_s2_a_status_that_is_not_a_redirect_is_not_followed(clean_env, monkeypatch, status):
    monkeypatch.setattr(scraper.time, "sleep", lambda s: None)
    s, adapter = lenient_session({BOARD: (status, {"Location": "https://evil.test/x"}, b"")})
    with pytest.raises(scraper.FetchFailed):
        scraper.get_json(BOARD, s)
    assert {r.url for r in adapter.sent} == {BOARD}   # tried 3 times, never went anywhere else


def test_s2_exactly_five_redirects_inside_the_host_are_followed_the_sixth_is_refused(clean_env):
    def chain(n):
        routes = {BOARD: redirect("/h1")}
        for i in range(1, n):
            routes[f"https://{HOST}/h{i}"] = redirect(f"/h{i + 1}")
        routes[f"https://{HOST}/h{n}"] = ok()
        return routes
    s, adapter = lenient_session(chain(5))
    assert s.get(BOARD, timeout=5).json() == {"jobs": []}
    assert len(adapter.sent) == 6
    s, adapter = lenient_session(chain(6))
    with pytest.raises(scraper.RefusedReply):
        s.get(BOARD, timeout=5)
    assert len(adapter.sent) == 6   # the seventh request was never made


def test_s2_a_redirect_loop_between_two_addresses_is_cut_off(clean_env):
    a, b = f"https://{HOST}/a", f"https://{HOST}/b"
    s, adapter = lenient_session({BOARD: redirect("/a"), a: redirect("/b"), b: redirect("/a")})
    with pytest.raises(scraper.RefusedReply) as e:
        s.get(BOARD, timeout=5)
    assert "too many" in e.value.reason and len(adapter.sent) <= scraper.MAX_REDIRECTS + 1


def test_s2_an_empty_location_is_a_loop_to_itself_and_is_cut_off(clean_env):
    s, adapter = lenient_session({BOARD: redirect("", 302)})
    with pytest.raises(scraper.RefusedReply):
        s.get(BOARD, timeout=5)
    assert len(adapter.sent) <= scraper.MAX_REDIRECTS + 1


def test_s2_a_redirect_with_no_location_is_just_a_failed_reply_not_a_crash(clean_env, monkeypatch):
    monkeypatch.setattr(scraper.time, "sleep", lambda s: None)
    s, adapter = lenient_session({BOARD: (302, {}, b"")})
    with pytest.raises(scraper.FetchFailed):
        scraper.get_json(BOARD, s)
    assert len(adapter.sent) == 3 and {r.url for r in adapter.sent} == {BOARD}


@pytest.mark.parametrize("location", ["https://[::1]:notaport/x", "https://host:99999/x"])
def test_s2_a_location_that_cannot_be_read_is_refused_not_a_crash(clean_env, location):
    s, adapter = lenient_session({BOARD: redirect(location)})
    with pytest.raises(scraper.RefusedReply) as e:
        s.get(BOARD, timeout=5)
    assert "could not read" in e.value.reason and len(adapter.sent) == 1


def test_t14_10_a_location_with_an_unbalanced_bracket_is_refused_cleanly(clean_env):
    s, adapter = lenient_session({BOARD: redirect("http://[::1")})
    with pytest.raises((scraper.RefusedReply, scraper.FetchFailed, requests.RequestException)):
        s.get(BOARD, timeout=5)


@pytest.mark.parametrize("location", ["http://[::1", "https://[::1/x", "https://[/x", "//[::1"])
def test_t14_10_an_unbalanced_bracket_gets_the_tools_own_could_not_read_refusal(clean_env, location):
    s, adapter = lenient_session({BOARD: redirect(location)})
    with pytest.raises(scraper.RefusedReply) as e:
        s.get(BOARD, timeout=5)
    assert "could not read" in e.value.reason and len(adapter.sent) == 1


def test_t14_10_the_note_for_such_a_company_is_the_refusal_not_unexpected_reply(clean_env):
    s, _ = lenient_session({f"https://{HOST}/v1/boards/acme/jobs?content=true": redirect("http://[::1")})
    _, jobs, note = scraper.scrape_company({"name": "Acme", "ats": "greenhouse", "slug": "acme"}, {}, s)
    assert jobs is None and note.startswith(scraper.REFUSED_NOTE) and "could not read" in note


def test_t14_10_in_a_run_that_location_costs_only_that_company_and_is_an_error_note(clean_env):
    """Lock: whatever the exception is called, the run goes on and the note is an error note."""
    s, _ = lenient_session({f"https://{HOST}/v1/boards/acme/jobs?content=true": redirect("http://[::1")})
    got, stats = scraper.run([{"name": "Acme", "ats": "greenhouse", "slug": "acme"}], SHIPPED,
                             session=s, quiet=True, workers=1)
    assert got == [] and stats["companies_ok"] == 0 and scraper.is_error_note(stats["problems"][0][1])


@pytest.mark.parametrize("location", ["javascript:alert(1)", "data:text/html,hi", "gopher://" + HOST + "/x",
                                      "ws://" + HOST + "/x", "HTTP://" + HOST + "/x"])
def test_s2_other_schemes_are_refused(clean_env, location):
    s, adapter = lenient_session({BOARD: redirect(location)})
    with pytest.raises((scraper.RefusedReply, requests.RequestException)):
        s.get(BOARD, timeout=5)
    assert len(adapter.sent) <= 1


def test_s2_ipv6_hosts_compare_by_address_and_port(clean_env):
    start = "https://[::1]/a"
    s, adapter = lenient_session({start: redirect("https://[::1]:443/b"),
                                  "https://[::1]:443/b": ok()})
    assert s.get(start, timeout=5).status_code == 200
    s, adapter = lenient_session({start: redirect("https://[::2]/b")})
    with pytest.raises(scraper.RefusedReply):
        s.get(start, timeout=5)
    assert len(adapter.sent) == 1
    s, adapter = lenient_session({start: redirect("https://[::1]:8443/b")})
    with pytest.raises(scraper.RefusedReply):
        s.get(start, timeout=5)


def test_s2_the_authorization_header_is_never_added_by_the_session_on_any_hop(clean_env, tmp_path, monkeypatch):
    netrc = tmp_path / "netrc"
    netrc.write_text(f"machine {HOST} login bob password hunter2\n")
    netrc.chmod(0o600)
    monkeypatch.setenv("NETRC", str(netrc))
    final = f"https://{HOST}/final"
    s, adapter = lenient_session({BOARD: redirect("/final", 307), final: ok()})
    s.get(BOARD, timeout=5)
    assert len(adapter.sent) == 2 and all("Authorization" not in r.headers for r in adapter.sent)


@pytest.mark.parametrize("entry", [f"machine {HOST} login bob password hunter2\n",
                                   "default login bob password hunter2\n"])
def test_s2_no_netrc_login_is_sent_on_any_hop_of_a_redirect_inside_the_host(clean_env, tmp_path, monkeypatch, entry):
    """SafeSession has no rebuild_auth of its own: its own auth object stops requests looking in
    .netrc for the first request, and get() sends every later hop as a request of its own."""
    netrc = tmp_path / "netrc"
    netrc.write_text(entry)
    netrc.chmod(0o600)
    monkeypatch.setenv("NETRC", str(netrc))
    final = f"https://{HOST}/final"
    routes = {BOARD: redirect("/final", 302), final: ok()}
    # Control: a plain requests session over the same transport does send the login, on both hops.
    _, plain_adapter = lenient_session(dict(routes))
    plain = requests.Session()
    plain.mount("https://", plain_adapter)
    plain.get(BOARD, timeout=5)
    assert len(plain_adapter.sent) == 2 and all("Authorization" in r.headers for r in plain_adapter.sent)
    s, adapter = lenient_session(dict(routes))
    s.get(BOARD, timeout=5)
    assert len(adapter.sent) == 2 and all("Authorization" not in r.headers for r in adapter.sent)
    assert "rebuild_auth" not in vars(scraper.SafeSession)


# ---- .netrc, however it is found ---------------------------------------------------------
def _auth_server():
    import http.server
    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.headers.get("Authorization"))
            body = b'{"jobs": []}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    srv = serve(H)
    return srv, seen


@pytest.mark.parametrize("how", ["NETRC variable, machine entry", "HOME/.netrc, default entry",
                                 "HOME/.netrc, machine entry"])
def test_s2_no_netrc_login_is_sent_however_the_file_is_found(clean_env, tmp_path, monkeypatch, how):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    entry = "default login bob password hunter2\n" if "default" in how else \
        "machine 127.0.0.1 login bob password hunter2\n"
    if how.startswith("NETRC"):
        f = tmp_path / "netrc"
        monkeypatch.setenv("NETRC", str(f))
    else:
        f = tmp_path / ".netrc"
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.setenv("USERPROFILE", str(tmp_path))
    f.write_text(entry)
    f.chmod(0o600)
    srv, seen = _auth_server()
    try:
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        requests.Session().get(base + "/control", timeout=5)
        assert seen[-1] is not None, "set-up: plain requests must send the login"
        scraper.SafeSession().get(base + "/safe", timeout=5)
        assert seen[-1] is None
    finally:
        srv.shutdown()
        srv.server_close()


def test_s2_a_proxy_in_the_environment_is_skipped_by_no_proxy(clean_env, monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")   # nothing listens on the discard port
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    srv, seen = _auth_server()
    try:
        r = scraper.SafeSession().get(f"http://127.0.0.1:{srv.server_address[1]}/", timeout=5)
        assert r.json() == {"jobs": []}
    finally:
        srv.shutdown()
        srv.server_close()


def test_s2_scraper_makes_its_requests_only_through_the_session_get():
    """Regression lock: only SafeSession.get has the redirect, size and time rules. A new
    session.post/head/request call, or a bare requests.get, would skip them."""
    src = (ROOT / "scraper.py").read_text()
    assert re.findall(r"\brequests\.(?:get|post|put|head|request|delete|patch)\(", src) == []
    assert re.findall(r"\brequests\.Session\(", src) == []
    assert set(re.findall(r"\bsession\.(\w+)\(", src)) == {"get"}


# ==========================================================================
# S3: size and time, on real sockets
# ==========================================================================
def test_t14_2_a_trickle_in_the_reply_headers_is_cut_off_by_the_total_time(local_env, monkeypatch):
    """The 60 s limit is only checked between body pieces. A server that drips header lines
    (or one header byte at a time) holds the worker for as long as it likes."""
    monkeypatch.setattr(scraper, "MAX_REQUEST_SECONDS", 1.0)
    stopped = threading.Event()

    def drip(c, n):
        read_request(c)
        c.sendall(b"HTTP/1.1 200 OK\r\n")
        for i in range(30):   # 30 header lines, one every 0.25 s: 7.5 s, well under any per-gap timeout
            if stopped.is_set():
                return
            c.sendall(b"X-%d: a\r\n" % i)
            time.sleep(0.25)
        body = b'{"jobs": []}'
        c.sendall(b"Content-Length: %d\r\n\r\n" % len(body) + body)

    port, _, stop = raw_server(drip)
    try:
        start = time.monotonic()
        try:
            scraper.SafeSession().get(f"http://127.0.0.1:{port}/", timeout=5)
        except (scraper.FetchFailed, requests.RequestException):
            pass
        elapsed = time.monotonic() - start
    finally:
        stopped.set()
        stop()
    assert elapsed < 5, f"the 1 s limit let a header trickle run for {elapsed:.1f} s"


def test_s3_a_slow_reply_is_given_up_on_once_not_retried_three_times(local_env, monkeypatch):
    monkeypatch.setattr(scraper, "MAX_REQUEST_SECONDS", 0.6)
    stopped = threading.Event()

    def slow(c, n):
        read_request(c)
        c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\n")
        while not stopped.is_set():
            c.sendall(b" ")
            time.sleep(0.1)

    port, conns, stop = raw_server(slow)
    try:
        start = time.monotonic()
        with pytest.raises(scraper.FetchFailed):
            scraper.get_json(f"http://127.0.0.1:{port}/", scraper.SafeSession())
        assert time.monotonic() - start < 5
        assert len(conns) == 1   # a hostile board costs one limit, not three
    finally:
        stopped.set()
        stop()


@pytest.mark.parametrize("payload", [
    pytest.param(b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\nabc", id="body-shorter-than-content-length"),
    pytest.param(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\nzz\r\nabc\r\n0\r\n\r\n", id="chunk-size-not-hex"),
    pytest.param(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n-5\r\nabc\r\n0\r\n\r\n", id="chunk-size-negative"),
    pytest.param(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\nffffffffffffffffff\r\nabc", id="chunk-size-huge"),
    # "Connection: close": this body is read to its end, so the connection would go back to the pool and the
    # next try could reuse it just as the server hangs up (then there are three tries on two connections).
    pytest.param(b"HTTP/1.1 200 OK\r\nContent-Encoding: gzip\r\nConnection: close\r\nContent-Length: 11\r\n\r\n"
                 b"notgzipdata", id="not-gzip-but-says-gzip"),
])
def test_t14_3_a_reply_that_breaks_in_the_middle_is_retried_like_any_other_network_error(
        local_env, payload):
    """Before M1-14, requests turned these into ChunkedEncodingError / ContentDecodingError (a
    RequestException), and get_json tried three times. Reading with read1() lets the raw urllib3
    errors through, so get_json gives up at once and the board shows as 'unexpected reply'."""
    def handler(c, n):
        read_request(c)
        c.sendall(payload)

    port, conns, stop = raw_server(handler)
    try:
        try:
            scraper.get_json(f"http://127.0.0.1:{port}/", scraper.SafeSession())
        except Exception:
            pass
        # the server counts a connection when its accept loop gets to it, which can lag on a busy machine
        waited = time.monotonic() + 3
        while len(conns) < 3 and time.monotonic() < waited:
            time.sleep(0.05)
        time.sleep(0.3)   # and a fourth attempt, if there were one, would show by now
        attempts = len(conns)
    finally:
        stop()
    if urllib3.__version__.startswith("1.") and ("Content-Length: 100" in payload.decode() or b"-5" in payload):
        # urllib3 1.26 does not check the length of a body, so these two replies read "successfully"
        # as short text; that is what plain requests did before M1-14 too (the board is then 'unreadable').
        assert attempts == 1
    else:
        assert attempts == 3


class _BreaksOnce(StubAdapter):
    """The first reply breaks off while its body is read, with `exc`; the second is fine."""

    def __init__(self, exc):
        super().__init__({})
        self.exc = exc

    def send(self, request, **kwargs):
        self.sent.append(request)
        raw = urllib3.response.HTTPResponse(body=io.BytesIO(b'{"jobs": []}'), status=200,
                                            preload_content=False)
        if len(self.sent) == 1:
            def broken(*a, **kw):
                raise self.exc
            raw.read1 = broken
        r = requests.Response()
        r.status_code, r.raw, r.url, r.request = 200, raw, request.url, request
        return r


@pytest.mark.parametrize("exc", [
    urllib3.exceptions.ProtocolError("Connection broken"), urllib3.exceptions.DecodeError("bad gzip"),
    urllib3.exceptions.IncompleteRead(3, 100), urllib3.exceptions.ReadTimeoutError(None, "x", "slow"),
    urllib3.exceptions.SSLError("bad record"), zlib.error("bad data"),
])
def test_t14_3_each_kind_of_break_while_reading_the_body_is_retried_and_then_succeeds(clean_env, monkeypatch, exc):
    monkeypatch.setattr(scraper.time, "sleep", lambda s: None)
    adapter = _BreaksOnce(exc)
    s = scraper.SafeSession()
    s.mount("https://", adapter)
    assert scraper.get_json(BOARD, s) == {"jobs": []}
    assert len(adapter.sent) == 2


def test_t14_3_a_reply_that_keeps_breaking_is_the_temporary_kind_after_three_tries(clean_env, monkeypatch):
    monkeypatch.setattr(scraper.time, "sleep", lambda s: None)

    class AlwaysBreaks(_BreaksOnce):
        def send(self, request, **kwargs):
            r = super().send(request, **kwargs)
            if len(self.sent) > 1:   # break every time, not just the first
                def broken(*a, **kw):
                    raise self.exc
                r.raw.read1 = broken
            return r

    adapter = AlwaysBreaks(urllib3.exceptions.ProtocolError("x"))
    s = scraper.SafeSession()
    s.mount("https://", adapter)
    with pytest.raises(scraper.FetchFailed) as e:
        scraper.get_json(BOARD, s)
    assert not isinstance(e.value, scraper.RefusedReply) and len(adapter.sent) == 3
    _, jobs, note = scraper.scrape_company({"name": "A", "ats": "greenhouse", "slug": "a"}, {}, s)
    assert jobs is None and note.startswith(scraper.TEMP_NOTE)


@pytest.mark.parametrize("exc", [
    urllib3.exceptions.ProtocolError("Connection broken"),
    urllib3.exceptions.DecodeError("bad gzip"),
    urllib3.exceptions.ReadTimeoutError(None, "x", "slow"),
    zlib.error("bad data"),
    ValueError("something odd"),
    UnicodeError("bad text"),
    OSError("reset"),
    OverflowError("big"),
])
def test_s3_any_error_while_reading_one_board_leaves_the_other_boards_alone(world, monkeypatch, capsys, exc):
    class Mixed:
        def get(self, url, **kw):
            if "badco" in url:
                raise exc
            return Resp(200, {"jobs": [gh_job("Good Engineer", 1)]})

    use_session(monkeypatch, Mixed())
    args = write_settings(world, "companies:\n  - {name: Bad, ats: greenhouse, slug: badco}\n"
                                 "  - {name: Fine, ats: greenhouse, slug: fine}\n")
    assert scraper.main(args) == 0
    out = capsys.readouterr().out
    assert "✗ Bad: " in out and "✓ Fine: 1 roles" in out
    assert read_csv(world / "out" / "jobs.csv")[0]["title"] == "Good Engineer"


@pytest.mark.parametrize("exc", [urllib3.exceptions.ProtocolError("x"), zlib.error("x"), ValueError("x")])
def test_c2_when_every_board_dies_in_reading_the_last_report_is_kept(world, monkeypatch, capsys, exc):
    class Dead:
        def get(self, url, **kw):
            raise exc

    use_session(monkeypatch, Dead())
    (world / "out").mkdir()
    (world / "out" / "report.html").write_text("LAST GOOD")
    args = write_settings(world, "companies:\n  - {name: A, ats: greenhouse, slug: a}\n"
                                 "  - {name: B, ats: greenhouse, slug: b}\n")
    assert scraper.main(args) == 1
    assert (world / "out" / "report.html").read_text() == "LAST GOOD"


def test_s3_many_threads_share_one_session_and_get_their_own_answers(local_env):
    """One SafeSession is shared by 8 workers. Every reply must reach the caller that asked."""
    import http.server

    class Echo(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        ports = set()

        def do_GET(self):
            type(self).ports.add(self.client_address[1])
            body = json.dumps({"path": self.path, "pad": "x" * 5000}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    handler = type("E", (Echo,), {"ports": set()})
    srv = serve(handler)
    try:
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        session = scraper.SafeSession()

        def one(i):
            return i, scraper.get_json(f"{base}/item/{i}", session)["path"]

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(one, range(160)))
        assert all(path == f"/item/{i}" for i, path in results)
        assert len(handler.ports) < 160   # connections were handed back and reused
    finally:
        srv.shutdown()
        srv.server_close()


def test_s3_after_a_refused_reply_the_same_session_still_works(local_env, monkeypatch):
    import http.server

    class H(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self):
            body = b"x" * 5000 if self.path == "/big" else b'{"ok": true}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = serve(H)
    try:
        monkeypatch.setattr(scraper, "MAX_REPLY_BYTES", 1000)
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        s = scraper.SafeSession()
        for _ in range(3):
            with pytest.raises(scraper.RefusedReply):
                s.get(base + "/big", timeout=5)
            assert s.get(base + "/ok", timeout=5).json() == {"ok": True}
    finally:
        srv.shutdown()
        srv.server_close()


@pytest.mark.parametrize("encoding,pack", [
    ("gzip", gzip.compress),
    ("deflate", zlib.compress),
    ("deflate", lambda b: (lambda c: c.compress(b) + c.flush())(zlib.compressobj(wbits=-15))),
])
def test_s3_gzip_and_both_kinds_of_deflate_are_unpacked(clean_env, encoding, pack):
    body = json.dumps({"jobs": [{"t": "é" * 20}] * 50}).encode()
    s, _ = lenient_session({BOARD: ok(pack(body), {"Content-Encoding": encoding})})
    assert s.get(BOARD, timeout=5).json() == json.loads(body)


def test_s3_two_layers_of_gzip_are_unpacked_and_counted_after_both(clean_env, monkeypatch):
    body = b'{"a": "' + b"x" * 200 + b'"}'
    twice = gzip.compress(gzip.compress(body))
    s, _ = lenient_session({BOARD: ok(twice, {"Content-Encoding": "gzip, gzip"})})
    assert s.get(BOARD, timeout=5).content == body
    monkeypatch.setattr(scraper, "MAX_REPLY_BYTES", 100)
    s, _ = lenient_session({BOARD: ok(twice, {"Content-Encoding": "gzip, gzip"})})
    with pytest.raises(scraper.RefusedReply):
        s.get(BOARD, timeout=5)


def test_s3_a_bomb_inside_a_redirected_reply_is_caught_too(clean_env, monkeypatch):
    monkeypatch.setattr(scraper, "MAX_REPLY_BYTES", 10_000)
    comp = zlib.compressobj(wbits=31)
    bomb = comp.compress(b"\0" * 5_000_000) + comp.flush()
    final = f"https://{HOST}/final"
    s, _ = lenient_session({BOARD: redirect("/final"), final: ok(bomb, {"Content-Encoding": "gzip"})})
    with pytest.raises(scraper.RefusedReply):
        s.get(BOARD, timeout=5)


def test_s3_an_oversized_error_page_is_never_read_in_full(clean_env, monkeypatch):
    """A 500 reply with a huge body is also read through the limit (not only 200 replies)."""
    monkeypatch.setattr(scraper, "MAX_REPLY_BYTES", 1000)
    monkeypatch.setattr(scraper.time, "sleep", lambda s: None)
    s, adapter = lenient_session({BOARD: (500, {}, b"x" * 5000)})
    with pytest.raises(scraper.RefusedReply):
        scraper.get_json(BOARD, s)
    assert len(adapter.sent) == 1


def test_s3_a_not_found_reply_with_a_big_body_still_means_no_board(clean_env):
    s, _ = lenient_session({BOARD: (404, {}, b"<html>" + b"x" * 50_000 + b"</html>")})
    assert scraper.get_json(BOARD, s) is None


def test_s3_the_reply_text_is_decoded_as_before(clean_env):
    payload = {"jobs": [{"title": "Caf\u00e9 \u4e2d\u6587 \U0001f600"}]}
    for headers in ({}, {"Content-Type": "application/json; charset=utf-8"}):
        s, _ = lenient_session({BOARD: ok(json.dumps(payload, ensure_ascii=False).encode(), headers)})
        assert s.get(BOARD, timeout=5).json() == payload


# ==========================================================================
# L5: a reply that is too big during the board search
# ==========================================================================
def _oversized_world(monkeypatch, big_urls):
    monkeypatch.setattr(scraper, "MAX_REPLY_BYTES", 100)
    routes = {u: ok(b" " * 500) for u in big_urls}
    return lenient_session(routes)


def test_l5_an_oversized_pinned_board_is_reported_as_too_big(clean_env, monkeypatch):
    s, _ = _oversized_world(monkeypatch, [f"https://{HOST}/v1/boards/big/jobs?content=true"])
    _, jobs, note = scraper.scrape_company({"name": "Big", "ats": "greenhouse", "slug": "big"}, {}, s)
    assert jobs is None and scraper.is_error_note(note) and "larger than" in note


def test_t14_4_an_oversized_board_found_by_the_search_is_not_called_a_redirect(clean_env, monkeypatch):
    s, adapter = _oversized_world(monkeypatch, [f"https://{HOST}/v1/boards/big/jobs?content=true"])
    _, jobs, note = scraper.scrape_company({"name": "Big"}, {}, s)
    assert jobs is None
    assert "redirect" not in note, note
    assert "larger than" in note or "too big" in note or "too large" in note, note


def test_t14_4_when_every_board_is_oversized_the_last_report_is_kept(world, monkeypatch, capsys):
    monkeypatch.setattr(scraper, "MAX_REPLY_BYTES", 100)
    session, _ = lenient_session({f"https://{HOST}/v1/boards/{slug}/jobs?content=true": ok(b" " * 500)
                                  for slug in ("big", "huge")})
    use_session(monkeypatch, session)
    (world / "out").mkdir()
    (world / "out" / "report.html").write_text("LAST GOOD")
    args = write_settings(world, "companies:\n  - {name: Big}\n  - {name: Huge}\n")
    assert scraper.main(args) == 1
    assert (world / "out" / "report.html").read_text() == "LAST GOOD"


class _GreenhouseRaises:
    """Greenhouse raises `exc` for every guess; every other system says 404."""

    def __init__(self, exc):
        self.exc = exc

    def get(self, url, **kw):
        if "greenhouse" in url:
            raise self.exc
        return Resp(404)


def test_t14_4_the_search_tells_the_two_refusals_apart_by_type_not_by_wording():
    # a too-big reply with words that say nothing about size is still an error ...
    _, jobs, note = scraper.scrape_company({"name": "Acme"}, {}, _GreenhouseRaises(scraper.ReplyTooBig("odd")))
    assert jobs is None and scraper.is_error_note(note) and "odd" in note
    # ... and a plain refusal that talks about size is still "not here".
    _, jobs, note = scraper.scrape_company(
        {"name": "Acme"}, {}, _GreenhouseRaises(scraper.RefusedReply("reply larger than 64 MB")))
    assert jobs is None and note.startswith(scraper.MISSING_NOTE) and not scraper.is_error_note(note)


def test_t14_4_a_too_big_reply_is_not_hidden_by_an_empty_board_found_later_in_the_search(clean_env, monkeypatch):
    monkeypatch.setattr(scraper, "MAX_REPLY_BYTES", 100)
    s, _ = lenient_session({f"https://{HOST}/v1/boards/acme/jobs?content=true": ok(b" " * 500),
                            "https://api.ashbyhq.com/posting-api/job-board/acme?includeCompensation=true":
                                ok(b'{"jobs": []}')})
    cache = {}
    _, jobs, note = scraper.scrape_company({"name": "Acme"}, cache, s)
    assert jobs is None and scraper.is_error_note(note) and "larger than" in note and cache == {}


def test_r5_a_board_found_after_an_oversized_guess_is_not_used_or_saved(clean_env, monkeypatch):
    """The big board on Greenhouse may be the right one, so the one on Lever may belong to a namesake.
    (L5 once expected the Lever board to be used; R5 found that it was then saved for every later run.)"""
    monkeypatch.setattr(scraper, "MAX_REPLY_BYTES", 2000)
    lever = "https://api.lever.co/v0/postings/acme?mode=json"
    jobs_json = json.dumps([{"text": "Lever Engineer", "hostedUrl": "https://lv/1", "categories": {}}]).encode()
    s, _ = lenient_session({f"https://{HOST}/v1/boards/acme/jobs?content=true": ok(b" " * 5000),
                            lever: ok(jobs_json)})
    cache = {}
    _, jobs, note = scraper.scrape_company({"name": "Acme"}, cache, s)
    assert jobs is None and cache == {} and scraper.is_error_note(note) and "larger than" in note


# ==========================================================================
# strip_html (S3 / C1)
# ==========================================================================
_OLD_TAG = re.compile(r"<[^>]+>")


def _old_strip(value):
    stripped = _OLD_TAG.sub(" ", _html.unescape(scraper.text(value)))
    return re.sub(r"\s+", " ", _html.unescape(stripped)).strip()


@pytest.mark.parametrize("seed,alphabet", [
    (1, ["<", ">", "a", " "]),
    (2, ["<", ">", "&lt;", "&gt;", "&amp;", "&#60;", "&#x3e;", "x", "\n"]),
    (3, ["<", ">", "\x00", "\t", "\u00a0", "\u2028", "\ud83d\ude00", "é", "/", "!", "-"]),
    (4, ["<a", ">", "<b>", "</b>", "<", "=", "'", '"', " ", "&", ";", "#"]),
])
def test_s3_strip_html_equals_the_old_regex_on_random_text(seed, alphabet):
    rnd = random.Random(seed)
    for _ in range(15000):
        s = "".join(rnd.choice(alphabet) for _ in range(rnd.randint(0, 40)))
        assert scraper.strip_html(s) == _old_strip(s), repr(s)


def test_s3_strip_html_equals_the_old_regex_on_every_short_string_over_a_tiny_alphabet():
    import itertools
    for n in range(0, 9):
        for combo in itertools.product("<>a ", repeat=n):
            s = "".join(combo)
            assert scraper.strip_html(s) == _old_strip(s), repr(s)


@pytest.mark.parametrize("shape", [
    "<" * 400_000, "<a" * 200_000, "<>" * 200_000, "<" * 400_000 + ">", "&amp;" * 200_000,
    "&lt;" * 200_000, "&amp;lt;" * 100_000, " \n\t" * 300_000, "&" * 400_000, "&#" * 200_000,
    "<!--" * 100_000, ">" * 400_000, "< " * 200_000, "<<>" * 100_000, "&lt;" * 100_000 + "<" * 100_000,
    "<a href=" * 80_000, "x" * 2_000_000,
], ids=lambda s: f"{s[:6]!r}x{len(s)}")
def test_s3_hostile_shapes_are_cleaned_in_well_under_the_quadratic_time(shape):
    start = time.perf_counter()
    scraper.strip_html(shape)
    assert time.perf_counter() - start < 3.0   # the old regex needed 18 s for 200,000 "<"


def test_s3_a_description_of_ten_megabytes_is_cleaned_in_seconds():
    start = time.perf_counter()
    scraper.strip_html("<p>Engineer &amp; builder</p> " * 350_000)
    assert time.perf_counter() - start < 10


def test_s3_strip_html_of_none_numbers_and_bytes_like_values_does_not_crash():
    for v in (None, 0, 1.5, True, [], {}, ["<b>x</b>"], b"<b>x</b>"):
        assert isinstance(scraper.strip_html(v), str)


_BIG_ENTITY = "a &#" + "1" * 5000 + "; b"


def test_t14_5_an_advert_with_a_giant_numeric_entity_is_cleaned_not_a_crash():
    assert scraper.strip_html(_BIG_ENTITY).startswith("a")


def test_t14_5_one_such_advert_does_not_cost_the_company_its_other_roles(world, monkeypatch):
    payload = {"jobs": [gh_job("Good Engineer One", 1), gh_job("Bad Engineer", 2, content=_BIG_ENTITY),
                        gh_job("Good Engineer Three", 3)]}
    use_session(monkeypatch, FakeSession({GH + "acme": payload}))
    args = write_settings(world, "companies:\n  - {name: Acme, ats: greenhouse, slug: acme}\n")
    scraper.main(args)
    titles = sorted(r["title"] for r in read_csv(world / "out" / "jobs.csv"))
    assert "Good Engineer One" in titles and "Good Engineer Three" in titles


@pytest.mark.parametrize("value", [
    "a &#" + "1" * 5000 + "; b", "a &#" + "1" * 5000 + " b", "a &amp;#" + "1" * 5000 + "; b",
    "a &#" + "0" * 5000 + "65; b", "a &#" + "1" * 200_000 + " b",
])
def test_t14_5_a_giant_decimal_reference_becomes_the_replacement_character_at_any_depth(value):
    """Past U+10FFFF html.unescape gives U+FFFD; here, as before, only the number is replaced."""
    assert scraper.strip_html(value) == "a \ufffd b"


def test_c1_a_giant_hexadecimal_entity_is_fine():
    scraper.strip_html("a &#x" + "f" * 100_000 + "; b")   # must not raise (hex has no digit limit)


# ==========================================================================
# C3: the location filter, one place at a time
# ==========================================================================
def loc_ok(location, remote=None, cfg=None):
    if remote is None:
        remote = "remote" in location.lower()
    job = scraper.Job(company="a", title="t", location=location, url="", source="s", remote=remote)
    return scraper.location_ok(job, cfg or SHIPPED)


@pytest.mark.parametrize("location", [
    "London & Berlin", "London + Remote", "London \u2022 Paris", "London - Remote", "London\nBerlin",
    "London\u2028Berlin", "Remote (UK or Ireland)", "Remote, UK and US", "UK and US", "US and UK",
    "Reading, UK", "Andover, UK", "Portland, Oregon or London", "Remote - Brazil or London",
    "Remote - US, UK", "US/UK", "US | UK", "Remote in the UK", "Remote - UK/Ireland",
    "Edinburgh, Scotland", "Remote, EU", "Asia/London", "Remote \u2014 UK", "Remote \u2013 UK",
    "Remote \u2022 UK", "UK, Remote", "Mid-Wales", "Remote, Europe (CET)", "LONDON", "london",
    "Great Britain and Northern Ireland", "England and Wales", "Wales, New South Wales",
    "Remote;UK", "Remote;London", "Cardiff, Wales; Sydney, New South Wales",
])
def test_c3_places_that_include_a_listed_one_are_kept(location):
    assert loc_ok(location) is True


@pytest.mark.parametrize("location", [
    "Work, Cornwall", "Home, Kansas", "Reading", "Andover", "Tyne and Wear", "Trinidad and Tobago",
    "Remote - Trinidad and Tobago", "Remote, Trinidad and Tobago", "Sandwich", "Oregon",
    "Berlin, Germany", "Leeds | New York | Remote", "Remote - M\u00e9xico", "Remote - Asia",
    "Spain (Remote)", "remote: Spain", "USA or Remote", "Sydney, New South Wales",
    "New South Wales", "Remote - New South Wales", "Remote - Brazil", "Remote (Mars)",
    "Remote - Bosnia and Herzegovina", "Remote - Antigua and Barbuda", "Remote - Turks and Caicos",
])
def test_c3_places_with_no_listed_one_are_left_out(location):
    assert loc_ok(location) is False   # "remote" in the text sets the remote flag, as the fetchers do


@pytest.mark.parametrize("location", ["", "   ", ";", "/", "|", " or ", "and", " and ", "Remote",
                                      "Remote ", "REMOTE", "Remote, 100%", "Remote 2", "Hybrid",
                                      "Remote or Hybrid", "Remote / Hybrid", "Remote (Hybrid)",
                                      "Remote Worldwide", "Remote (Anywhere)", "100% Remote"])
def test_c3_a_remote_role_that_names_no_place_follows_the_setting(location):
    assert loc_ok(location, remote=True) is True
    assert loc_ok(location, remote=False) is False
    assert loc_ok(location, remote=True, cfg={**SHIPPED, "accept_unspecified_remote": False}) is False


def test_c3_the_shipped_lists_give_the_old_answer_on_random_simple_locations_except_new_south_wales():
    """Differential: locations made only of listed words and filler words (no 'and'/'or'/';'/'/')
    must be judged exactly as before, except where 'new south wales' hides 'wales'."""
    def old(job, cfg):
        loc = job.location.lower()
        if any(scraper.word_hit(b, loc) for b in cfg["exclude_locations"]):
            return any(scraper.word_hit(p, loc) for p in cfg["include_locations"])
        if any(scraper.word_hit(p, loc) for p in cfg["include_locations"]):
            return True
        return job.remote and cfg.get("accept_unspecified_remote", True)

    vocab = (SHIPPED["include_locations"] + SHIPPED["exclude_locations"] + list(scraper.NO_PLACE_WORDS)
             + [",", "-", "(", ")"])
    rnd = random.Random(5)
    for _ in range(30000):
        loc = " ".join(rnd.choice(vocab) for _ in range(rnd.randint(0, 4))).replace(" ,", ",")
        if re.search(r"\b(?:or|and)\b", loc):
            continue
        job = scraper.Job(company="a", title="t", location=loc, url="", source="s",
                          remote=rnd.random() < 0.5)
        new, before = scraper.location_ok(job, SHIPPED), old(job, SHIPPED)
        if new != before:
            assert "new south wales" in loc and new is False, (loc, job.remote)


def test_c3_random_unicode_never_raises():
    rnd = random.Random(9)
    pool = list("abc ,;/|&+-()\n\t\u2022\u00e9\u00fc\u0130\u0131\u4e2d\u0391\u042f\ud83d") + \
        ["or", "and", "remote", "uk", "new south wales", "\u00a0", "\u200b"]
    for _ in range(5000):
        loc = "".join(rnd.choice(pool) for _ in range(rnd.randint(0, 25)))
        assert isinstance(loc_ok(loc.replace("\ud83d", ""), remote=rnd.random() < 0.5), bool)


def test_c3_a_users_own_lists_in_another_language_work():
    cfg = {"include_locations": ["londres", "espa\u00f1a", "madrid"], "exclude_locations": ["estados unidos"],
           "accept_unspecified_remote": True}
    assert loc_ok("Madrid, Espa\u00f1a", cfg=cfg) is True
    assert loc_ok("ESPA\u00d1A o Estados Unidos", cfg=cfg) is True    # "o" is not a separator: one place, "espa\u00f1a" is on it
    assert loc_ok("Estados Unidos", cfg=cfg) is False
    assert loc_ok("Remoto - Estados Unidos", remote=True, cfg=cfg) is False
    assert loc_ok("Londres; Estados Unidos", cfg=cfg) is True
    assert loc_ok("Par\u00eds", cfg=cfg) is False


def test_c3_non_ascii_names_in_the_included_list_match_in_any_letter_case():
    cfg = {"include_locations": ["z\u00fcrich", "\u03b1\u03b8\u03ae\u03bd\u03b1", "\u043c\u043e\u0441\u043a\u0432\u0430"],
           "exclude_locations": [], "accept_unspecified_remote": False}
    for place in ("Z\u00dcRICH", "z\u00fcrich", "\u0391\u0398\u0389\u039d\u0391", "\u041c\u043e\u0441\u043a\u0432\u0430, \u0420\u043e\u0441\u0441\u0438\u044f"):
        assert loc_ok(place, cfg=cfg) is True, place


@pytest.mark.parametrize("location,include,exclude", [
    ("Belfast, Northern Ireland", ["northern ireland"], ["ireland"]),
    ("Remote US", ["remote us"], ["us"]),
    ("United Kingdom", ["united kingdom"], ["kingdom"]),
])
def test_t14_6_an_included_phrase_that_contains_an_excluded_word_still_matches(location, include, exclude):
    cfg = {"include_locations": include, "exclude_locations": exclude, "accept_unspecified_remote": False}
    assert loc_ok(location, cfg=cfg) is True


@pytest.mark.parametrize("location,include,exclude,expected", [
    ("Sydney, New South Wales", ["wales"], ["new south wales"], False),       # the longer, excluded phrase wins
    ("Cardiff, Wales; Sydney, New South Wales", ["wales"], ["new south wales"], True),
    ("Wales, New South Wales", ["wales"], ["new south wales"], True),         # a separate "wales" still counts
    ("Dublin, Ireland", ["northern ireland"], ["ireland"], False),
    ("Ireland or Northern Ireland", ["northern ireland"], ["ireland"], True),
    ("Remote Europe", ["europe"], ["europe"], False),                         # same phrase in both: excluded
    ("Remote Europe", ["remote europe"], ["europe"], True),
    ("Great Britain", ["britain"], ["great britain"], False),
])
def test_t14_6_the_longer_phrase_wins_where_an_included_and_an_excluded_one_overlap(
        location, include, exclude, expected):
    cfg = {"include_locations": include, "exclude_locations": exclude, "accept_unspecified_remote": False}
    assert loc_ok(location, cfg=cfg) is expected


def test_c3_the_excluded_word_alone_is_still_left_out_when_a_longer_phrase_is_included():
    cfg = {"include_locations": ["northern ireland"], "exclude_locations": ["ireland"],
           "accept_unspecified_remote": False}
    assert loc_ok("Dublin, Ireland", cfg=cfg) is False


def test_c3_empty_lists_do_not_crash():
    base = {"accept_unspecified_remote": True}
    assert loc_ok("London", cfg={**base, "include_locations": [], "exclude_locations": []}) is False
    assert loc_ok("Remote", remote=True, cfg={**base, "include_locations": [], "exclude_locations": []}) is True
    assert loc_ok("London", cfg={**base, "include_locations": ["london"], "exclude_locations": []}) is True


def test_c3_regex_characters_in_a_users_terms_are_taken_literally():
    cfg = {"include_locations": ["c++ land", "a.b", "(x)"], "exclude_locations": ["."],
           "accept_unspecified_remote": False}
    assert loc_ok("C++ Land", cfg=cfg) is True
    assert loc_ok("aXb", cfg=cfg) is False
    assert loc_ok("(x)", cfg=cfg) is True


def test_c3_a_missing_accept_unspecified_remote_key_defaults_to_on():
    cfg = {k: v for k, v in SHIPPED.items() if k != "accept_unspecified_remote"}
    assert loc_ok("Remote", remote=True, cfg=cfg) is True


# ==========================================================================
# S4 / C1: what reaches the console, the files and the saved state
# ==========================================================================
def _lines(out):
    return out.replace("\r", "\\r").split("\n")


def test_s4_a_company_or_title_that_starts_with_a_workflow_command_is_never_at_the_start_of_a_line(
        world, monkeypatch, capsys):
    evil = "::error::boom"
    payload = {"jobs": [gh_job(evil, 1, location={"name": "\n::set-output name=x::1\rLondon"}),
                        gh_job("Engineer\n::error::second", 2)]}
    use_session(monkeypatch, FakeSession({GH + "acme": payload}))
    args = write_settings(world, f"companies:\n  - {{name: '{evil}', ats: greenhouse, slug: acme}}\n"
                                 "  - {name: Plain, ats: greenhouse, slug: gone}\n")
    scraper.main(args)
    out = capsys.readouterr()
    for line in _lines(out.out) + _lines(out.err):
        assert not line.lstrip().startswith("::"), line
        assert "\x1b" not in line and "\r" not in line


@pytest.mark.parametrize("bad", ["\x1b[2J\x1b]0;pwned\x07", "a\x00b", "a\x7fb", "a\x85b", "a\x9bb", "a\u2028b",
                                 "a\u2029b", "a\x08\x08b", "a\x0bb", "a\x0cb"])
def test_s4_no_control_character_in_any_printed_job_field(world, monkeypatch, capsys, bad):
    payload = {"jobs": [gh_job("Engineer " + bad, 1, location={"name": "London " + bad})]}
    use_session(monkeypatch, FakeSession({GH + "acme": payload}))
    args = write_settings(world, "companies:\n  - {name: Acme, ats: greenhouse, slug: acme}\n")
    scraper.main(args)
    out = capsys.readouterr().out
    assert not re.search("[\x00-\x08\x0b-\x1f\x7f-\x9f\u2028\u2029]", out)
    assert "Engineer" in out   # the role is still listed


@pytest.mark.parametrize("bidi", ["\u202e", "\u202d", "\u2066", "\u2067", "\u2069"])
def test_t14_7_bidi_overrides_in_job_text_do_not_reach_the_console(bidi):
    assert bidi not in scraper.console_safe(f"Engineer {bidi}gnirts")


_ALL_DIRECTION_CHARS = ["\u061c", "\u200e", "\u200f"] + [chr(c) for c in range(0x202a, 0x202f)] + \
    [chr(c) for c in range(0x2066, 0x206a)]


def test_t14_7_every_text_direction_character_becomes_a_space_and_its_neighbours_are_untouched():
    for ch in _ALL_DIRECTION_CHARS:
        assert scraper.console_safe(f"a{ch}b") == "a b", hex(ord(ch))
    assert scraper.console_safe("\u200b\u200c\u200dab\u2060\u00ad") == "\u200b\u200c\u200dab\u2060\u00ad"


def test_s4_console_safe_takes_none_numbers_and_lists():
    for v in (None, 5, 1.5, ["a\nb"], {"a": "b\nc"}):
        out = scraper.console_safe(v)
        assert isinstance(out, str) and "\n" not in out


def _read_bytes_tree(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def test_c1_surrogates_in_every_field_reach_no_output_file_or_console(world, monkeypatch, capsys):
    s = "\ud83d"
    job = gh_job("Engineer" + s, 1, location={"name": "London" + s}, content="Python " + s,
                 departments=[{"name": "Dept" + s}], absolute_url="https://gh/1" + s)
    use_session(monkeypatch, FakeSession({GH + "acme": {"jobs": [job]}}))
    args = write_settings(world, "companies:\n  - name: \"Ac\\uD83Dme\"\n    ats: greenhouse\n"
                                 "    slug: acme\n    backers: [\"Back\\uD83Der\"]\n")
    assert scraper.main(args) == 0
    capsys.readouterr().out.encode("utf-8")
    for path in (world / "out").iterdir():
        path.read_bytes().decode("utf-8")   # strict: would raise on a lone surrogate
    for path in (world / "state").iterdir():
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"\\ud[89a-f][0-9a-f]{2}", text, re.I), path.name
    page = (world / "out" / "report.html").read_text(encoding="utf-8")
    assert "Engineer\ufffd" in page


def test_c1_a_saved_state_file_with_surrogates_does_not_stop_the_run(world, monkeypatch, capsys):
    (world / "state").mkdir()
    (world / "state" / "seen.json").write_text(json.dumps({"Ac\ud83dme|Eng\ud83d|Lon": "2026-01-01"}))
    (world / "state" / "ats_cache.json").write_text(
        json.dumps({"Ac\ud83dme": {"ats": "greenhouse", "slug": "ac\ud83dme"}}))
    s = "\ud83d"
    job = gh_job("Eng" + s, 1)
    use_session(monkeypatch, FakeSession({GH + "acme": {"jobs": [job]}, GH: Resp(404)}))
    args = write_settings(world, "companies:\n  - name: \"Ac\\uD83Dme\"\n    slugs: [acme]\n")
    assert scraper.main(args) == 0
    for path in list((world / "out").iterdir()) + list((world / "state").iterdir()):
        path.read_bytes().decode("utf-8")
    json.loads((world / "state" / "seen.json").read_text())


@pytest.mark.parametrize("where", ["backers", "slugs", "slug", "name", "positions", "stack", "include_locations"])
def test_c1_a_surrogate_in_a_settings_file_does_not_end_the_run(world, monkeypatch, capsys, where):
    use_session(monkeypatch, FakeSession({GH + "acme": {"jobs": [gh_job("Good Engineer", 1)]}}))
    comp = {"name": "Acme", "ats": "greenhouse", "slug": "acme"}
    cfg = "positions: [engineer]\n"
    bad = "\\uD83D"
    if where == "backers":
        comp["backers"] = ["X"]
    comps = yaml.safe_dump({"companies": [comp]})
    if where == "backers":
        comps = comps.replace("- X", f'- "B{bad}"')
    elif where == "slugs":
        comps = comps.replace("slug: acme", f'slug: acme\n  slugs: ["a{bad}"]')
    elif where == "slug":
        comps = comps.replace("slug: acme", f'slug: "acme{bad}"')
    elif where == "name":
        comps = comps.replace("name: Acme", f'name: "Ac{bad}me"')
    elif where == "positions":
        cfg = f'positions: ["engineer", "x{bad}"]\n'
    elif where == "stack":
        cfg += f'stack: ["python", "x{bad}"]\n'
    elif where == "include_locations":
        cfg += f'include_locations: ["london", "x{bad}"]\n'
    args = write_settings(world, comps, config=cfg)
    code = scraper.main(args)
    cap = capsys.readouterr()
    cap.out.encode("utf-8")
    cap.err.encode("utf-8")
    assert code in (0, 1) and "Traceback" not in cap.err


def test_s5_a_formula_after_each_separator_is_defused_in_the_written_csv(tmp_path):
    values = ["a,=1+1", "a;=1+1", "a\t=1+1", "a\n=1+1", "a\r=1+1", "a, =1+1", "a;\t@x", "a\t\t-1",
              "=1+1", "\t=1+1", "@SUM(1)", "-1", "+1", "a|=1", "a:=1"]
    jobs = [scraper.Job(company="C", title=v, location=v, url="https://x/1", source="s", salary=v,
                        team=v, backers=v) for v in values]
    path = tmp_path / "jobs.csv"
    scraper.write_csv(jobs, path)
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        for col in ("title", "location", "salary", "team", "backers"):
            cell = row[col]
            assert not re.match(r"[=+\-@\t\r]", cell), (col, cell)
            for m in re.finditer(r"[;,\t\r\n]", cell):
                assert not re.match(r" *[=+\-@\t\r]", cell[m.end():]), (col, cell)


def test_s5_a_tab_inside_a_url_is_encoded_not_left_as_a_separator(tmp_path):
    jobs = [scraper.Job(company="C", title="t", location="", url="https://x/a\t=cmd", source="s")]
    path = tmp_path / "jobs.csv"
    scraper.write_csv(jobs, path)
    cell = read_csv(path)[0]["url"]
    assert "\t=" not in cell


def test_p3_every_link_in_the_report_has_noopener_and_noreferrer_and_the_page_is_noindex(tmp_path):
    jobs = [scraper.Job(company="C", title=f"T{i}", location="London", url=f"https://x/{i}", source="s")
            for i in range(5)]
    jobs.append(scraper.Job(company="C", title="NoLink", location="London", url="javascript:alert(1)", source="s"))
    path = tmp_path / "r.html"
    scraper.write_html(jobs, path, {"date": "2026-12-16", "total": 6, "matched": 6, "new": 0,
                                    "companies_ok": 1, "problems": [], "filters_off": False})
    page = path.read_text(encoding="utf-8")
    anchors = re.findall(r"<a\b[^>]*>", page)
    assert anchors and all("noreferrer" in a and "noopener" in a for a in anchors if "target=" in a)
    assert 'javascript:' not in " ".join(a for a in anchors)
    assert len(re.findall(r'<meta name="robots" content="noindex">', page)) == 1
    assert page.index('name="robots"') < page.index("</head>")


# ==========================================================================
# C2: keep the last good report when no board could be read because of errors
# ==========================================================================
class Down:
    def __init__(self, handler=None):
        self.handler = handler

    def get(self, url, **kw):
        if self.handler:
            r = self.handler(url)
            if r is not None:
                return r
        raise requests.ConnectionError("down")


def _seed(world):
    (world / "out").mkdir(exist_ok=True)
    (world / "state").mkdir(exist_ok=True)
    files = {"out/report.html": b"LAST GOOD REPORT \xc3\xa9", "out/jobs.csv": b"a,b\n1,2\n",
             "state/seen.json": b'{"k": "2026-01-01"}', "state/ats_cache.json": b'{"A": {"ats": "greenhouse", "slug": "a"}}'}
    for rel, data in files.items():
        (world / rel).write_bytes(data)
    return files


def _unchanged_bytes(world, files):
    for rel, data in files.items():
        assert (world / rel).read_bytes() == data, rel
    assert sorted(p.name for p in (world / "out").iterdir()) == ["jobs.csv", "report.html"]
    assert sorted(p.name for p in (world / "state").iterdir()) == ["ats_cache.json", "seen.json"]


@pytest.mark.parametrize("flags", [[], ["--all"], ["--company", "a"], ["--all", "--company", "b"],
                                   ["--positions", "backend"]])
def test_c2_every_way_of_running_keeps_the_files_byte_for_byte_when_all_boards_error(
        world, monkeypatch, capsys, flags):
    files = _seed(world)
    use_session(monkeypatch, Down())
    args = write_settings(world, "companies:\n  - {name: A, ats: greenhouse, slug: a}\n"
                                 "  - {name: B, ats: lever, slug: b}\n")
    assert scraper.main(args + flags) == 1
    _unchanged_bytes(world, files)
    cap = capsys.readouterr()
    assert "last report and history were kept" in cap.err
    assert "had a temporary error" in cap.out


def test_c2_an_error_next_to_boards_that_simply_are_not_there_still_keeps_the_files(world, monkeypatch, capsys):
    files = _seed(world)
    use_session(monkeypatch, Down(lambda url: Resp(404) if "ghost" in url else None))
    args = write_settings(world, "companies:\n  - {name: Broken, ats: greenhouse, slug: a}\n"
                                 "  - {name: Ghost, ats: greenhouse, slug: ghost}\n")
    assert scraper.main(args) == 1
    _unchanged_bytes(world, files)


def test_c2_one_good_board_with_no_matching_roles_still_counts_as_a_successful_scan(world, monkeypatch, capsys):
    _seed(world)
    use_session(monkeypatch, Down(lambda url: Resp(200, {"jobs": []}) if "/fine/" in url else None))
    args = write_settings(world, "companies:\n  - {name: Broken, ats: greenhouse, slug: a}\n"
                                 "  - {name: Fine, ats: greenhouse, slug: fine}\n")
    assert scraper.main(args) == 0
    assert (world / "out" / "report.html").read_bytes() != b"LAST GOOD REPORT \xc3\xa9"


def test_c2_an_empty_companies_list_is_not_an_error_run(world, monkeypatch, capsys):
    use_session(monkeypatch, Down())
    args = write_settings(world, "companies: []\n")
    assert scraper.main(args) == 0


def test_c2_the_failed_run_does_not_touch_the_discovery_cache_even_when_a_board_was_guessed_wrongly(
        world, monkeypatch, capsys):
    files = _seed(world)
    use_session(monkeypatch, Down())
    args = write_settings(world, "companies:\n  - {name: Unpinned Co}\n")
    assert scraper.main(args) == 1
    _unchanged_bytes(world, files)


# ==========================================================================
# C4: settings keys
# ==========================================================================
@pytest.mark.parametrize("line", ["stack:", "stack: null", "stack: ~", "include_locations:", "exclude_locations:",
                                  "home_locations:", "seniority_bonus:", "title_bonus:"])
def test_c4_a_key_that_is_present_but_empty_in_your_own_file_does_not_crash_or_hide_the_message(
        world, monkeypatch, capsys, line):
    use_session(monkeypatch, FakeSession({GH + "a": {"jobs": [gh_job("Good Engineer", 1)]}}))
    part = world / "mine.yaml"
    part.write_text(f"positions: [engineer]\n{line}\n")
    comps = world / "c.yaml"
    comps.write_text("companies:\n  - {name: A, ats: greenhouse, slug: a}\n")
    code = scraper.main(["--config", str(part), "--companies", str(comps)])
    cap = capsys.readouterr()
    assert "Traceback" not in cap.err and "KeyError" not in cap.err + cap.out
    assert code in (0, 1)
    if code == 1:   # an error message in one line is also fine
        assert cap.err.strip() and len(cap.err.strip().splitlines()) == 1


@pytest.mark.parametrize("key", ["stack", "weights"])
def test_c4_missing_keys_are_reported_even_with_the_positions_flag_and_all(world, monkeypatch, capsys, key):
    data = {k: v for k, v in SHIPPED.items() if k != key}
    cfg = world / "shipped.yaml"
    cfg.write_text(yaml.safe_dump(data))
    comps = world / "companies.yaml"
    comps.write_text("companies:\n  - {name: A, ats: greenhouse, slug: a}\n")
    monkeypatch.setattr(scraper, "CONFIG_FILE", cfg)
    monkeypatch.setattr(scraper, "COMPANIES_FILE", comps)
    use_session(monkeypatch, FakeSession({}))
    for flags in (["--positions", "backend"], ["--all"], ["--company", "a"]):
        assert scraper.main(flags) == 1
        err = capsys.readouterr().err
        assert f"'{key}'" in err and "Traceback" not in err


def test_c4_a_user_file_can_supply_a_key_the_shipped_file_lost(world, monkeypatch, capsys):
    data = {k: v for k, v in SHIPPED.items() if k != "stack"}
    cfg = world / "shipped.yaml"
    cfg.write_text(yaml.safe_dump(data))
    comps = world / "companies.yaml"
    comps.write_text("companies:\n  - {name: A, ats: greenhouse, slug: a}\n")
    mine = world / "mine.yaml"
    mine.write_text("positions: [engineer]\nstack: [python]\n")
    monkeypatch.setattr(scraper, "CONFIG_FILE", cfg)
    use_session(monkeypatch, FakeSession({GH + "a": {"jobs": [gh_job("Good Engineer", 1)]}}))
    assert scraper.main(["--config", str(mine), "--companies", str(comps)]) == 0


def test_c4_the_missing_key_message_is_the_only_thing_written_and_nothing_is_created(world, monkeypatch, capsys):
    data = {k: v for k, v in SHIPPED.items() if k != "weights"}
    cfg = world / "shipped.yaml"
    cfg.write_text(yaml.safe_dump(data))
    comps = world / "companies.yaml"
    comps.write_text("companies:\n  - {name: A, ats: greenhouse, slug: a}\n")
    monkeypatch.setattr(scraper, "CONFIG_FILE", cfg)
    monkeypatch.setattr(scraper, "COMPANIES_FILE", comps)
    use_session(monkeypatch, FakeSession({}))
    assert scraper.main([]) == 1
    assert not (world / "out").exists() and not (world / "state").exists()


# ==========================================================================
# C5: company names to board names
# ==========================================================================
@pytest.mark.parametrize("name,expected", [
    ("Zo\u00eb", ["zoe"]), ("S\u00f8ren & S\u00f8n", ["sorenandson", "soren-and-son"]),
    ("Stra\u00dfe", ["strasse"]), ("\u0141\u00f3d\u017a Tech", ["lodztech", "lodz-tech"]),
    ("\u0130stanbul Labs", ["istanbullabs", "istanbul-labs"]),   # dotted capital I
    ("I\u015f\u0131k", ["isik"]),                                  # dotless i
    ("\uff21\uff23\uff2d\uff25", ["acme"]),                       # full-width letters
    ("M\u00e6rsk", ["maersk"]), ("Cr\u00e8me  Br\u00fbl\u00e9e", ["cremebrulee", "creme--brulee"]),
    ("\ufb01nance", ["finance"]),                                  # fi ligature
    ("Zoe\u0308", ["zoe"]),                                        # already decomposed
])
def test_c5_names_are_converted_to_plain_letters(name, expected):
    got = scraper.slug_candidates(name, [])
    assert got[0] == expected[0]
    assert [g for g in got if g in expected] == [e for e in expected if e in got]


@pytest.mark.parametrize("name", ["\u65e5\u672c", "\u041f\u0440\u0438\u0432\u0435\u0442", "\u0395\u03bb\u03bb\u03ac\u03b4\u03b1", "!!!",
                                  "  ", "\u0627\u0644\u0639\u0631\u0628\u064a\u0629", "\u202e", "\u0301"])
def test_c5_a_name_with_no_latin_letters_gives_no_guess_and_no_request(name):
    assert scraper.slug_candidates(name, []) == []

    class NoCalls:
        def get(self, url, **kw):
            raise AssertionError("a guess with an empty name must not be requested: " + url)

    _, jobs, note = scraper.scrape_company({"name": name}, {}, NoCalls())
    assert jobs is None and note.startswith(scraper.MISSING_NOTE)


def test_c5_extra_slugs_still_work_for_a_name_that_converts_to_nothing():
    got = scraper.slug_candidates("\u0395\u03bb\u03bb\u03ac\u03b4\u03b1", ["hellas"])
    assert got == ["hellas"]


def test_c5_two_names_that_become_the_same_board_name_do_not_collide_in_the_cache():
    class S:
        def get(self, url, **kw):
            if "/zoe/" in url:
                return Resp(200, {"jobs": [gh_job("Engineer", 1)]})
            return Resp(404)

    cache = {}
    a = scraper.scrape_company({"name": "Zo\u00eb"}, cache, S())
    b = scraper.scrape_company({"name": "Zoe"}, cache, S())
    assert a[1] and b[1] and set(cache) == {"Zo\u00eb", "Zoe"}


@pytest.mark.parametrize("name", ["Acme\u2122", "Acme\u2120", "Acme\u00ae", "Acme\u00a9"])
def test_c5_trade_mark_and_similar_signs_are_dropped_not_spelt_out(name):
    """Regression lock: NFKD turns a trade mark sign into capital letters, which the later
    a-z filter drops. If the order of lower() and normalize() ever changes, 'acmetm' appears."""
    assert scraper.slug_candidates(name, []) == ["acme"]


def test_c5_the_plain_ascii_name_gives_the_same_guesses_as_before():
    def old(name, extra):
        base = name.lower().replace("&", "and")
        base = re.sub(r"[^a-z0-9 \-]", "", base).strip()
        cands = list(extra) + [base.replace(" ", ""), base.replace(" ", "-")]
        out = []
        for c in cands:
            if c and c not in out:
                out.append(c)
        return out
    rnd = random.Random(11)
    pool = list("abcXYZ019 -&._'") + ["and", "Labs"]
    for _ in range(5000):
        name = "".join(rnd.choice(pool) for _ in range(rnd.randint(0, 14)))
        extra = rnd.choice([[], ["x"], ["a", "a"]])
        assert scraper.slug_candidates(name, extra) == old(name, extra), repr(name)


# ==========================================================================
# C6: Greenhouse "Posted"
# ==========================================================================
def _posted(**fields):
    job = {"title": "Engineer", "absolute_url": "https://gh/1", "location": {"name": "London"},
           "content": "x", "updated_at": "2026-12-01T10:00:00Z", **fields}
    return scraper.fetch_greenhouse("a", "A", "", FakeSession({GH + "a": {"jobs": [job]}}))[0].posted


@pytest.mark.parametrize("first", ["2026-11-03T10:00:00-05:00", "2026-11-03T10:00:00.123Z", "2026-11-03",
                                   "2024-02-29T00:00:00Z"])
def test_c6_a_real_first_published_wins(first):
    assert _posted(first_published=first) == first[:10]


@pytest.mark.parametrize("bad", [None, "", " ", "  2026-11-03", "2026-02-30T00:00:00Z", "2025-02-29",
                                 "0000-00-00", "0001-01-00", "2026-00-10", "2026-11-0", "yesterday",
                                 "T2026-11-03", 0, 20261103, 1.5, True, False, [], ["2026-11-03"], {}, {"a": 1},
                                 "\u0662\u0660\u0662\u0666-\u0661\u0661-\u0660\u0663", "2026/11/03", "03-11-2026"])
def test_c6_anything_unusable_falls_back_to_updated_at_and_never_crashes(bad):
    assert _posted(first_published=bad) == "2026-12-01"


@pytest.mark.parametrize("odd", ["20261103", "2026-W45-1", "2026W451"])
def test_t14_9_only_year_month_day_counts_as_a_date(odd):
    assert _posted(first_published=odd) == "2026-12-01"


def test_c6_the_missing_updated_at_and_first_published_gives_an_empty_cell():
    job = {"title": "Engineer", "absolute_url": "https://gh/1", "location": {"name": "London"}, "content": "x"}
    assert scraper.fetch_greenhouse("a", "A", "", FakeSession({GH + "a": {"jobs": [job]}}))[0].posted == ""


def test_c6_other_boards_keep_their_own_date_field():
    lever = [{"text": "E", "hostedUrl": "https://lv/1", "categories": {}, "createdAt": 1764547200000}]
    jobs = scraper.fetch_lever("a", "A", "", FakeSession({"api.lever.co": lever}))
    assert jobs[0].posted == scraper.short_date(jobs[0].posted)
