"""M1-14 re-test (tester): the fixes for T14-1 to T14-10 attacked with fresh payloads.

Local stand-in servers and a stub transport only. Tests that need real time use real sockets and do
NOT replace time.sleep for the process (the first version of the `local_env` fixture did, which
made its server threads stop sleeping: see test_security_review_edges.py).
"""
import gzip
import http.server
import json
import random
import re
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import requests
import urllib3
from requests.adapters import HTTPAdapter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scraper  # noqa: E402
from test_security_review import (BOARD, GH, SHIPPED, FakeSession, Resp, StubAdapter,  # noqa: E402,F401
                                  clean_env, gh_job, ok, read_csv, redirect, serve,
                                  use_session, world, write_settings)
from test_security_review_edges import (HOST, LenientAdapter, lenient_session,  # noqa: E402
                                        raw_server, read_request)


@pytest.fixture
def real_time(clean_env, monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")


# ==========================================================================
# 1. T14-1: the address judged is the address the real adapter connects to
# ==========================================================================
_FRAGMENTS = [
    "https://", "http://", "//", "///", "////", "/", "\\", "\t", "\n", "\r", " ", "@", "#", "?", ":", ".", "..",
    "%2e", "%2E", "%40", "%5c", "%5C", "%00", "%09", "%0a", "%20", "%2f", "%23", "%3f", "%e3%80%82",
    "evil.test", "EVIL.TEST", "169.254.169.254", "127.1", "0x7f.1", "2130706433", "017700000001",
    "0177.0.0.1", "[::1]", "[::ffff:127.0.0.1]", "[", "]", "xn--evil", "\u00ad", "\u00a0", "\x7f", "\x85",
    "\uff10", "\uff0e", "\u3002", "\u2215", "\u0661", "\u00e9",
    HOST, HOST.upper(), HOST + ".", HOST + ":443", HOST + ":8443", "user", "user:pw", ":443", ":80", ":0",
    "/v1/boards/acme/jobs", "x", "a", "b",
]


def _wire(value: str) -> str:
    """How a header value reaches the client: UTF-8 bytes read as latin-1."""
    return value.encode("utf-8").decode("latin-1")


def _pool_of(request):
    return _pool_tuple(request)


def _pool_tuple(request):
    adapter = HTTPAdapter()
    if hasattr(adapter, "get_connection_with_tls_context"):   # requests 2.32 and later
        pool = adapter.get_connection_with_tls_context(request, verify=True)
    else:
        pool = adapter.get_connection(request.url)
    return pool.scheme, pool.host.lower().rstrip("."), pool.port


class Recording(LenientAdapter):
    pass


def _try(location):
    s, adapter = lenient_session({BOARD: redirect(_wire(location), 302)})
    s.get_redirect_target  # noqa: B018  (exists)
    try:
        s.get(BOARD, timeout=5)
    except (scraper.FetchFailed, requests.RequestException):
        pass
    return adapter


def _assert_only_the_boards_own_host(location):
    adapter = _try(location)
    for sent in adapter.sent[1:]:
        scheme, host, port = _pool_of(sent)
        assert (scheme, host, port) == ("https", HOST, 443), (location, sent.url)


def test_t14_1_fuzzed_locations_never_reach_another_pool_than_the_boards(clean_env):
    rnd = random.Random(20261216)
    for _ in range(3000):
        loc = "".join(rnd.choice(_FRAGMENTS) for _ in range(rnd.randint(1, 7)))
        _assert_only_the_boards_own_host(loc)


@pytest.mark.parametrize("loc", [
    "https://" + HOST + "#@evil.test/", "https://" + HOST + "?@evil.test/", "https://" + HOST + "/#@evil.test",
    "https:///evil.test/x", "https:////evil.test/x", "///evil.test/x", "////evil.test/x", "https:/evil.test/x",
    "https:evil.test/x", "https://127.1/x", "https://0x7f.1/x", "https://2130706433/x", "https://017700000001/x",
    "https://" + HOST + "%2e.evil.test/x", "https://" + HOST + "%00.evil.test/x", "https://evil.test%2f@" + HOST,
    "https://evil.test%23@" + HOST, "https://evil.test%3f@" + HOST, "https://[::ffff:127.0.0.1]/x",
    "https://" + HOST + ":0/x", "https://" + HOST + ":/x", "https://" + HOST + ":443:443/x",
    "https://\uff45vil.test/x", "https://" + HOST + "\uff0eevil.test/", "https://" + HOST + "\u3002evil.test/",
    "https://" + HOST + "\u2215@evil.test/", "https://evil.test\u2215@" + HOST + "/", "https://\u0661\u0662\u0667.0.0.1/",
    "HTTPS://EVIL.TEST/", "https://EVIL.test/",
])
def test_t14_1_fresh_payloads_reach_only_the_boards_own_pool(clean_env, loc):
    _assert_only_the_boards_own_host(loc)


@pytest.mark.parametrize("loc", ["/a", "a", "../a", "/a?x=1#f", "//" + HOST + "/a", "https://" + HOST + "/a",
                                 "https://" + HOST + ":443/a", "https://" + HOST + "./a", "https://" + HOST.upper() + "/a",
                                 "?q=1", "#frag", "/a%20b", "/a;b=c", "/%E2%82%AC"])
def test_t14_1_ordinary_redirects_inside_the_host_still_work(clean_env, loc):
    from urllib.parse import urljoin
    target = requests.Request("GET", urljoin(BOARD, loc)).prepare().url
    s, adapter = lenient_session({BOARD: redirect(loc, 302), target: ok()})
    assert s.get(BOARD, timeout=5).status_code == 200
    assert [_pool_of(r) for r in adapter.sent] == [("https", HOST, 443)] * 2


# ==========================================================================
# 2. T14-2: the deadline reader on real sockets
# ==========================================================================
def keepalive_server(delays):
    """HTTP/1.1 keep-alive server. delays[i] is the pause before the answer to the i-th request on a
    connection (default 0). Returns (port, connections, stop)."""
    def handler(c, n):
        i = 0
        while True:
            data = read_request(c)
            if not data:
                return
            time.sleep(delays[i] if i < len(delays) else 0)
            body = b'{"jobs": []}'
            c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(body) + body)
            i += 1
    return raw_server(handler)


def test_t14_2_a_kept_alive_connection_does_not_keep_the_short_wait_of_an_earlier_request(real_time, monkeypatch):
    port, conns, stop = keepalive_server([0, 2.5])
    try:
        s = scraper.SafeSession()
        monkeypatch.setattr(scraper, "MAX_REQUEST_SECONDS", 1.0)   # the first request shortens the socket wait
        s.get(f"http://127.0.0.1:{port}/a", timeout=20)
        monkeypatch.setattr(scraper, "MAX_REQUEST_SECONDS", 60)
        assert s.get(f"http://127.0.0.1:{port}/b", timeout=20).json() == {"jobs": []}   # 2.5 s is fine now
        assert len(conns) == 1   # and it really was the same connection
    finally:
        stop()


def test_t14_2_a_connection_used_by_two_threads_in_turn_is_judged_by_each_threads_own_deadline(real_time, monkeypatch):
    port, conns, stop = keepalive_server([0, 2.0, 0, 0])
    try:
        s = scraper.SafeSession()
        url = f"http://127.0.0.1:{port}/"
        monkeypatch.setattr(scraper, "MAX_REQUEST_SECONDS", 0.8)
        with ThreadPoolExecutor(1) as t1:
            t1.submit(s.get, url, timeout=20).result()   # thread 1: fast, leaves the connection in the pool
        monkeypatch.setattr(scraper, "MAX_REQUEST_SECONDS", 60)
        with ThreadPoolExecutor(1) as t2:   # thread 2 reuses it; its own deadline is 60 s, the reply takes 2 s
            assert t2.submit(s.get, url, timeout=20).result().status_code == 200
        monkeypatch.setattr(scraper, "MAX_REQUEST_SECONDS", 0.5)
        with ThreadPoolExecutor(1) as t3:   # a 0.5 s limit but an instant reply is fine
            assert t3.submit(s.get, url, timeout=20).result().status_code == 200
        assert len(conns) == 1
    finally:
        stop()


def test_t14_2_a_slow_board_in_one_thread_does_not_cut_off_a_fast_one_in_another_on_a_shared_keepalive_pool(real_time, monkeypatch):
    def handler(c, n):
        while True:
            data = read_request(c)
            if not data:
                return
            if b"/slow" in data:
                c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\n")
                for _ in range(100):
                    c.sendall(b" ")
                    time.sleep(0.2)
                return
            time.sleep(0.15)
            c.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: 12\r\n\r\n{"jobs": []}')

    port, conns, stop = raw_server(handler)
    monkeypatch.setattr(scraper, "MAX_REQUEST_SECONDS", 1.5)
    try:
        s = scraper.SafeSession()
        base = f"http://127.0.0.1:{port}"
        with ThreadPoolExecutor(8) as pool:
            slow = pool.submit(lambda: s.get(base + "/slow", timeout=20))
            fast = [pool.submit(lambda i=i: s.get(f"{base}/fast{i}", timeout=20).status_code) for i in range(24)]
            assert [f.result() for f in fast] == [200] * 24
            with pytest.raises(scraper.FetchFailed):
                slow.result()
    finally:
        stop()


# "slow" (cut off at the limit) is in test_request_deadline.py, for every stage of the reply.
@pytest.mark.parametrize("how", ["fine", "refused-redirect", "too-big", "connection-refused", "http-500"])
def test_t14_2_the_deadline_never_outlives_the_request_that_set_it(real_time, monkeypatch, how):
    monkeypatch.setattr(scraper, "MAX_REQUEST_SECONDS", 1.0)
    monkeypatch.setattr(scraper, "MAX_REPLY_BYTES", 100)
    stopped = threading.Event()

    def handler(c, n):
        data = read_request(c)
        if b"/redir" in data:
            c.sendall(b"HTTP/1.1 302 Found\r\nLocation: https://evil.test/\r\nContent-Length: 0\r\n\r\n")
        elif b"/big" in data:
            c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 500\r\n\r\n" + b" " * 500)
        elif b"/500" in data:
            c.sendall(b"HTTP/1.1 500 X\r\nContent-Length: 0\r\n\r\n")
        elif b"/slow" in data:
            c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 90\r\n\r\n")
            while not stopped.is_set():
                c.sendall(b" ")
                time.sleep(0.2)
        else:
            c.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: 12\r\nConnection: close\r\n\r\n{"jobs": []}')

    port, _, stop = raw_server(handler)
    path = {"fine": "/", "refused-redirect": "/redir", "too-big": "/big", "http-500": "/500", "slow": "/slow",
            "connection-refused": "/"}[how]
    url = f"http://127.0.0.1:{port if how != 'connection-refused' else 1}{path}"
    try:
        try:
            scraper.SafeSession().get(url, timeout=5)
        except (scraper.FetchFailed, requests.RequestException):
            pass
        assert getattr(scraper._clock, "deadline", None) is None
        # A plain read in this thread afterwards is not subject to any leftover limit.
        assert scraper._clock.__dict__.get("deadline") is None
    finally:
        stopped.set()
        stop()


def _chunked(parts, extra=b"", delay=0.0):
    def handler(c, n):
        read_request(c)
        c.sendall(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n" + extra + b"Connection: close\r\n\r\n")
        for p in parts:
            c.sendall(b"%x\r\n%s\r\n" % (len(p), p))
            time.sleep(delay)
        c.sendall(b"0\r\n\r\n")
    return handler


def test_t14_2_chunked_and_gzipped_bodies_are_read_whole_through_the_reader(real_time):
    body = json.dumps({"jobs": [{"t": "x" * 50}] * 400}).encode()
    packed = gzip.compress(body)
    pieces = [packed[i:i + 700] for i in range(0, len(packed), 700)]
    port, _, stop = raw_server(_chunked(pieces, b"Content-Encoding: gzip\r\n"))
    try:
        r = scraper.SafeSession().get(f"http://127.0.0.1:{port}/", timeout=5)
        assert r.json() == json.loads(body)
    finally:
        stop()
    port, _, stop = raw_server(_chunked([body[:10], body[10:5000], body[5000:]]))
    try:
        assert scraper.SafeSession().get(f"http://127.0.0.1:{port}/", timeout=5).content == body
    finally:
        stop()


def test_t14_2_a_chunked_body_that_drips_is_cut_off_at_the_limit(real_time, monkeypatch):
    monkeypatch.setattr(scraper, "MAX_REQUEST_SECONDS", 1.0)
    port, _, stop = raw_server(_chunked([b" "] * 60, delay=0.25))
    try:
        start = time.monotonic()
        with pytest.raises(scraper.FetchFailed):
            scraper.SafeSession().get(f"http://127.0.0.1:{port}/", timeout=10)
        assert 0.8 <= time.monotonic() - start < 6
    finally:
        stop()


def test_t14_2_a_gzip_body_that_drips_is_cut_off_at_the_limit(real_time, monkeypatch):
    monkeypatch.setattr(scraper, "MAX_REQUEST_SECONDS", 1.0)
    packed = gzip.compress(b'{"jobs": []}' + b" " * 2000)

    def handler(c, n):
        read_request(c)
        c.sendall(b"HTTP/1.1 200 OK\r\nContent-Encoding: gzip\r\nContent-Length: %d\r\n\r\n" % len(packed))
        for i in range(len(packed)):
            c.sendall(packed[i:i + 1])
            time.sleep(0.25)

    port, _, stop = raw_server(handler)
    try:
        start = time.monotonic()
        with pytest.raises(scraper.FetchFailed):
            scraper.SafeSession().get(f"http://127.0.0.1:{port}/", timeout=10)
        assert time.monotonic() - start < 6
    finally:
        stop()


@pytest.mark.parametrize("pause", [0.0, 0.2])
def test_t14_2_an_endless_run_of_1xx_replies_is_cut_off_at_the_limit(real_time, monkeypatch, pause):
    monkeypatch.setattr(scraper, "MAX_REQUEST_SECONDS", 1.0)
    stopped = threading.Event()

    def handler(c, n):
        read_request(c)
        while not stopped.is_set():
            c.sendall(b"HTTP/1.1 100 Continue\r\n\r\n")
            if pause:
                time.sleep(pause)

    port, _, stop = raw_server(handler)
    try:
        start = time.monotonic()
        with pytest.raises((scraper.FetchFailed, requests.RequestException)):
            scraper.SafeSession().get(f"http://127.0.0.1:{port}/", timeout=10)
        assert time.monotonic() - start < 6
    finally:
        stopped.set()
        stop()


def test_t14_2_a_wait_in_the_middle_of_the_reply_is_cut_to_what_is_left_of_the_limit(real_time, monkeypatch):
    """The socket wait is set once at the start (to the limit); each later read must shorten it to
    what is left. Limit 2 s, a header line every 1.5 s: read at 1.5 s has 0.5 s left, and must give up
    at 2.0 s, not wait the full 2 s for the line due at 3.0 s."""
    monkeypatch.setattr(scraper, "MAX_REQUEST_SECONDS", 2.0)
    stopped = threading.Event()

    def handler(c, n):
        read_request(c)
        c.sendall(b"HTTP/1.1 200 OK\r\n")
        for i in range(10):
            if stopped.wait(1.5):
                return
            c.sendall(b"X-%d: a\r\n" % i)

    port, _, stop = raw_server(handler)
    try:
        start = time.monotonic()
        with pytest.raises(scraper.FetchFailed):
            scraper.SafeSession().get(f"http://127.0.0.1:{port}/", timeout=20)
        elapsed = time.monotonic() - start
    finally:
        stopped.set()
        stop()
    assert 1.8 <= elapsed < 2.7, elapsed


def test_t14_2_a_normal_reply_after_two_100_continue_replies_is_read(real_time):
    def handler(c, n):
        read_request(c)
        c.sendall(b"HTTP/1.1 100 Continue\r\n\r\nHTTP/1.1 100 Continue\r\nX: y\r\n\r\n"
                  b'HTTP/1.1 200 OK\r\nContent-Length: 12\r\n\r\n{"jobs": []}')

    port, _, stop = raw_server(handler)
    try:
        assert scraper.SafeSession().get(f"http://127.0.0.1:{port}/", timeout=5).json() == {"jobs": []}
    finally:
        stop()


# ---- HTTPS, directly and through a CONNECT proxy -------------------------------------
@pytest.fixture
def tls(tmp_path):
    if shutil.which("openssl") is None:
        pytest.skip("needs the openssl command to make a throw-away certificate")
    key, crt = tmp_path / "k.pem", tmp_path / "c.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key), "-out", str(crt),
                    "-days", "2", "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1"],
                   check=True, capture_output=True)
    return key, crt


def tls_server(key, crt, handler):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(str(crt), str(key))
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(16)
    conns = []

    def loop():
        while True:
            try:
                c, _ = srv.accept()
            except OSError:
                return
            conns.append(c)

            def serve_one(c=c):
                try:
                    with ctx.wrap_socket(c, server_side=True) as t:
                        handler(t)
                except (OSError, ssl.SSLError):
                    pass
            threading.Thread(target=serve_one, daemon=True).start()
    threading.Thread(target=loop, daemon=True).start()
    return srv.getsockname()[1], lambda: (srv.close(), [x.close() for x in conns])


def connect_proxy(answer_connect=True, hold=None):
    """A CONNECT proxy: relays bytes both ways. With answer_connect=False it never answers."""
    seen = []

    def pump(a, b):
        try:
            while True:
                d = a.recv(65536)
                if not d:
                    break
                b.sendall(d)
        except OSError:
            pass
        finally:
            for x in (a, b):
                try:
                    x.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    def handler(c, n):
        data = read_request(c)
        seen.append(data.split(b"\r\n")[0])
        if not answer_connect:
            (hold or threading.Event()).wait(30)
            return
        host, port = data.split()[1].decode().rsplit(":", 1)
        up = socket.create_connection((host, int(port)))
        c.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
        t = threading.Thread(target=pump, args=(up, c), daemon=True)
        t.start()
        pump(c, up)
    port, _, stop = raw_server(handler)
    return port, seen, stop


def _https_ok(t):
    read_request(t)
    t.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: 12\r\nConnection: close\r\n\r\n{"jobs": []}')


def _https_trickle(t):
    read_request(t)
    t.sendall(b"HTTP/1.1 200 OK\r\n")
    for i in range(60):
        t.sendall(b"X-%d: a\r\n" % i)
        time.sleep(0.25)


@pytest.mark.parametrize("via_proxy", [False, True])
def test_t14_2_https_reply_is_read_and_a_trickling_one_is_cut_off_directly_and_through_a_connect_proxy(
        clean_env, monkeypatch, tls, via_proxy):
    key, crt = tls
    monkeypatch.setenv("REQUESTS_CA_BUNDLE", str(crt))
    proxy = None
    if via_proxy:
        pport, seen, pstop = connect_proxy()
        monkeypatch.setenv("HTTPS_PROXY", f"http://127.0.0.1:{pport}")
    else:
        monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    port, stop = tls_server(key, crt, _https_ok)
    try:
        r = scraper.SafeSession().get(f"https://127.0.0.1:{port}/", timeout=5)
        assert r.json() == {"jobs": []}
        if via_proxy:
            assert seen and seen[0].startswith(b"CONNECT 127.0.0.1:")
    finally:
        stop()
    monkeypatch.setattr(scraper, "MAX_REQUEST_SECONDS", 1.0)
    port, stop = tls_server(key, crt, _https_trickle)
    try:
        start = time.monotonic()
        with pytest.raises(scraper.FetchFailed):
            scraper.SafeSession().get(f"https://127.0.0.1:{port}/", timeout=10)
        assert 0.8 <= time.monotonic() - start < 6
    finally:
        stop()
        if via_proxy:
            pstop()


def test_t14_2_a_proxy_that_never_answers_connect_is_cut_off_at_the_limit(clean_env, monkeypatch):
    hold = threading.Event()
    pport, seen, pstop = connect_proxy(answer_connect=False, hold=hold)
    monkeypatch.setenv("HTTPS_PROXY", f"http://127.0.0.1:{pport}")
    monkeypatch.setattr(scraper, "MAX_REQUEST_SECONDS", 1.0)
    try:
        start = time.monotonic()
        with pytest.raises((scraper.FetchFailed, requests.RequestException)):
            scraper.SafeSession().get("https://board.invalid/x", timeout=15)
        assert time.monotonic() - start < 7, "the per-wait timeout (15 s) ran instead of the 1 s limit"
    finally:
        hold.set()
        pstop()


def test_t14_2_a_proxy_that_trickles_its_connect_answer_is_cut_off_at_the_limit(clean_env, monkeypatch):
    stopped = threading.Event()

    def handler(c, n):
        read_request(c)
        c.sendall(b"HTTP/1.1 200 ")
        for _ in range(60):
            if stopped.is_set():
                return
            c.sendall(b"x")
            time.sleep(0.25)

    pport, _, pstop = raw_server(handler)
    monkeypatch.setenv("HTTPS_PROXY", f"http://127.0.0.1:{pport}")
    monkeypatch.setattr(scraper, "MAX_REQUEST_SECONDS", 1.0)
    try:
        start = time.monotonic()
        with pytest.raises((scraper.FetchFailed, requests.RequestException)):
            scraper.SafeSession().get("https://board.invalid/x", timeout=15)
        assert time.monotonic() - start < 7
    finally:
        stopped.set()
        pstop()


def test_t14_2_the_timed_classes_are_really_the_ones_in_use(real_time):
    """If a future requests/urllib3 stops using these classes the limit would silently do nothing."""
    port, _, stop = raw_server(lambda c, n: (read_request(c), c.sendall(
        b'HTTP/1.1 200 OK\r\nContent-Length: 12\r\nConnection: close\r\n\r\n{"jobs": []}')))
    try:
        s = scraper.SafeSession()
        r = s.get(f"http://127.0.0.1:{port}/", timeout=5)
        adapter = s.get_adapter("https://x/")
        assert isinstance(adapter, scraper._TimedAdapter)
        assert adapter.poolmanager.pool_classes_by_scheme == scraper._TIMED_POOLS
        assert r.json() == {"jobs": []}
    finally:
        stop()
    seen = []
    orig = scraper._TimedResponse.__init__

    def spy(self, *a, **k):
        seen.append(1)
        orig(self, *a, **k)

    port, _, stop = raw_server(lambda c, n: (read_request(c), c.sendall(
        b'HTTP/1.1 200 OK\r\nContent-Length: 12\r\nConnection: close\r\n\r\n{"jobs": []}')))
    try:
        scraper._TimedResponse.__init__ = spy
        scraper.SafeSession().get(f"http://127.0.0.1:{port}/", timeout=5)
    finally:
        scraper._TimedResponse.__init__ = orig
        stop()
    assert seen == [1]


# ==========================================================================
# 3. Normal use
# ==========================================================================
def _big_server(body, headers=b""):
    def handler(c, n):
        read_request(c)
        c.sendall(b"HTTP/1.1 200 OK\r\n" + headers + b"Content-Length: %d\r\nConnection: close\r\n\r\n" % len(body))
        c.sendall(body)
    return raw_server(handler)


def test_normal_a_30_megabyte_plain_reply_is_read_correctly_and_not_much_slower_than_plain_requests(real_time):
    body = json.dumps({"jobs": [{"title": "Engineer %d" % i, "content": "x" * 900} for i in range(30000)]}).encode()
    assert len(body) > 25_000_000
    port, _, stop = _big_server(body)
    try:
        url = f"http://127.0.0.1:{port}/"
        t = time.perf_counter()
        r = scraper.SafeSession().get(url, timeout=20)
        safe = time.perf_counter() - t
        assert r.content == body
    finally:
        stop()
    port, _, stop = _big_server(body)
    try:
        t = time.perf_counter()
        requests.Session().get(f"http://127.0.0.1:{port}/", timeout=20)
        plain = time.perf_counter() - t
    finally:
        stop()
    assert safe < max(plain * 5, 2.0) and safe < 20, (safe, plain)


def test_normal_a_gzipped_reply_that_unpacks_to_40_megabytes_is_read_within_the_limits(real_time):
    body = (b'{"jobs": [' + b'{"t": "' + b"y" * 1000 + b'"},' * 40000 + b'{}]}')
    port, _, stop = _big_server(gzip.compress(body), b"Content-Encoding: gzip\r\n")
    try:
        start = time.perf_counter()
        r = scraper.SafeSession().get(f"http://127.0.0.1:{port}/", timeout=20)
        assert len(r.content) == len(body) and time.perf_counter() - start < 20
    finally:
        stop()


def test_normal_a_reply_one_byte_under_the_size_limit_is_read_and_one_over_is_not(real_time, monkeypatch):
    monkeypatch.setattr(scraper, "MAX_REPLY_BYTES", 5000)
    for size, good in ((5000, True), (5001, False)):
        port, _, stop = _big_server(b" " * size)
        try:
            if good:
                assert len(scraper.SafeSession().get(f"http://127.0.0.1:{port}/", timeout=5).content) == 5000
            else:
                with pytest.raises(scraper.ReplyTooBig):
                    scraper.SafeSession().get(f"http://127.0.0.1:{port}/", timeout=5)
        finally:
            stop()


def test_normal_get_takes_only_the_arguments_get_json_gives_it():
    import inspect
    names = list(inspect.signature(scraper.SafeSession.get).parameters)
    assert names == ["self", "url", "headers", "timeout"]
    # A caller passing stream= or allow_redirects= gets a clear TypeError, not a duplicate-keyword error.
    with pytest.raises(TypeError):
        scraper.SafeSession().get("https://x/", allow_redirects=True)


def test_normal_many_requests_in_a_row_are_not_slowed_by_the_reader(real_time):
    port, conns, stop = keepalive_server([])
    try:
        s = scraper.SafeSession()
        start = time.perf_counter()
        for i in range(300):
            assert s.get(f"http://127.0.0.1:{port}/{i}", timeout=5).status_code == 200
        assert time.perf_counter() - start < 10 and len(conns) == 1
    finally:
        stop()


# ==========================================================================
# 4. T14-6: longest phrase wins
# ==========================================================================
def _spans(term, place):
    """Every place the phrase stands, also where two of them overlap ("b b" twice in "b b b", T14R-3)."""
    n = len(term)
    return [(i, i + n) for i in range(len(place) - n + 1) if place[i:i + n] == term
            and not (i and place[i - 1].isalnum()) and not (i + n < len(place) and place[i + n].isalnum())]


def _oracle(place, inc, exc):
    """An included phrase counts unless an excluded one that overlaps it is at least as long."""
    E = [(e - s, s, e) for t in exc for s, e in _spans(t, place)]
    return any(not any(l >= e - s and st < e and s < en for l, st, en in E)
               for t in inc for s, e in _spans(t, place))


def _kept(place, inc, exc):
    """The real filter's answer for a role that is not remote (so without the fallback for "no place")."""
    job = scraper.Job(company="a", title="t", location=place, url="", source="s")
    return scraper.location_ok(job, {"include_locations": inc, "exclude_locations": exc})


def test_t14_6_the_longest_phrase_rule_matches_an_independent_oracle():
    rnd = random.Random(3)
    words = ["a", "b", "c", "d"]

    def phrases(n):
        return sorted({" ".join(rnd.choice(words) for _ in range(rnd.randint(1, 3))) for _ in range(n)})

    for _ in range(40000):
        inc, exc = phrases(rnd.randint(0, 3)), phrases(rnd.randint(0, 3))
        place = " ".join(rnd.choice(words) for _ in range(rnd.randint(0, 6)))
        assert _kept(place, inc, exc) == _oracle(place, inc, exc), (place, inc, exc)


def test_t14_11_the_answer_does_not_depend_on_the_order_of_the_exclude_list():
    a = _kept("aa bb cc", ["cc"], ["aa bb", "bb cc"])
    b = _kept("aa bb cc", ["cc"], ["bb cc", "aa bb"])
    assert a == b
    assert a is False   # "bb cc" hides "cc", whichever comes first


@pytest.mark.parametrize("place,inc,exc,expected", [
    ("great britain", ["britain"], ["great britain"], False),
    ("great britain", ["great britain"], ["britain"], True),
    ("united states of america", ["united"], ["united states of america"], False),
    ("new york", ["new"], ["new york"], False),
    ("new york", ["new york"], ["new"], True),
    ("york new york", ["york"], ["new york"], True),         # a separate "york" is a separate hit
    ("wales, new south wales", ["wales"], ["new south wales"], True),
    ("london", ["london"], ["london"], False),                # same phrase on both lists: excluded wins
    ("uk", ["uk"], [], True),
    ("", ["uk"], ["us"], False),
])
def test_t14_6_overlaps_in_both_directions(place, inc, exc, expected):
    assert _kept(place, inc, exc) is expected


def test_t14_6_the_shipped_lists_still_give_the_old_answers_on_the_shipped_acceptance_examples():
    for location, expected in (("London or New York", True), ("Remote - Brazil", False), ("Remote", True),
                               ("Remote (UK)", True), ("Sydney, New South Wales, Australia", False),
                               ("Remote, Great Britain", True), ("Belfast, Northern Ireland", True),
                               ("Dublin, Ireland", False), ("Cardiff, Wales", True)):
        job = scraper.Job(company="a", title="t", location=location, url="", source="s",
                          remote="remote" in location.lower())
        assert scraper.location_ok(job, SHIPPED) is expected, location


# ==========================================================================
# 5. T14-4: oversized boards among empty, missing and redirected ones
# ==========================================================================
class Boards:
    """A fake session: ROUTES maps a URL fragment to 'big' | 'empty' | 'missing' | 'redirect' | 'down' | 'ok'."""

    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def get(self, url, **kw):
        self.calls.append(url)
        for frag, kind in self.routes.items():
            if frag in url:
                if kind == "big":
                    raise scraper.ReplyTooBig("reply larger than 64 MB")
                if kind == "redirect":
                    raise scraper.RefusedReply("redirected to another host")
                if kind == "down":
                    raise requests.ConnectionError("down")
                if kind == "empty":
                    return Resp(200, [] if "lever" in url else {"jobs": []})
                if kind == "ok":
                    return Resp(200, {"jobs": [gh_job("Engineer", 1)]})
        return Resp(404)


def _discover(routes, name="Acme", cache=None):
    cache = {} if cache is None else cache
    sess = Boards(routes)
    out = scraper.scrape_company({"name": name}, cache, sess)
    return out, cache


def test_t14_4_big_plus_empty_gives_the_error_note_and_saves_nothing():
    (_, jobs, note), cache = _discover({"greenhouse": "big", "ashbyhq": "empty"})
    assert jobs is None and scraper.is_error_note(note) and "larger than 64 MB" in note and cache == {}
    assert "redirect" not in note and "empty board" not in note


def test_t14_4_big_plus_missing_everywhere_else_is_an_error():
    (_, jobs, note), _ = _discover({"greenhouse": "big"})
    assert scraper.is_error_note(note) and note.startswith(scraper.REFUSED_NOTE)


def test_t14_4_big_plus_a_redirected_guess_names_the_size_not_the_redirect():
    (_, jobs, note), _ = _discover({"greenhouse": "big", "lever": "redirect"})
    assert scraper.is_error_note(note) and "larger than 64 MB" in note and "redirected" not in note


# R5: these three once expected the search to go on after a reply that is too big. The board that is too
# big may be the right one, so a board found after it must be neither saved nor used: the search stops.
def test_r5_after_a_too_big_reply_a_board_on_another_system_is_neither_saved_nor_used():
    (_, jobs, note), cache = _discover({"greenhouse": "big", "ashbyhq": "ok"})
    assert jobs is None and cache == {}
    assert scraper.is_error_note(note) and "larger than 64 MB" in note


def test_r5_after_a_too_big_reply_a_board_for_the_second_name_guess_is_neither_saved_nor_used():
    sess = Boards({"boards/acmeinc/": "big", "boards/acme-inc/": "ok"})
    cache = {}
    _, jobs, note = scraper.scrape_company({"name": "Acme Inc"}, cache, sess)
    assert jobs is None and cache == {}
    assert scraper.is_error_note(note) and "larger than 64 MB" in note


def test_r5_the_search_stops_at_a_too_big_reply_so_a_later_outage_does_not_hide_the_reason():
    sess = Boards({"greenhouse": "big", "lever": "down"})
    _, jobs, note = scraper.scrape_company({"name": "Acme"}, {}, sess)
    assert jobs is None and note.startswith(scraper.REFUSED_NOTE) and "larger than 64 MB" in note
    assert len(sess.calls) == 1


def test_r5_a_board_found_before_the_too_big_one_is_still_used_and_saved():
    (_, jobs, note), cache = _discover({"greenhouse": "ok", "ashbyhq": "big"})
    assert jobs and cache == {"Acme": {"ats": "greenhouse", "slug": "acme"}}


def test_r5_a_pinned_board_is_the_way_round_a_too_big_namesake():
    sess = Boards({"boards/acme/": "big", "boards/acme-labs/": "ok"})
    _, jobs, note = scraper.scrape_company({"name": "Acme", "ats": "greenhouse", "slug": "acme-labs"}, {}, sess)
    assert jobs and len(sess.calls) == 1


def test_t14_4_without_any_big_reply_the_old_notes_are_unchanged():
    (_, _, note), _ = _discover({"greenhouse": "redirect"})
    assert note.startswith(scraper.MISSING_NOTE) and "redirected elsewhere" in note and not scraper.is_error_note(note)
    (_, _, note), _ = _discover({"ashbyhq": "empty", "greenhouse": "redirect"})
    assert note.startswith(scraper.EMPTY_NOTE) and not scraper.is_error_note(note)
    (_, _, note), _ = _discover({})
    assert note.startswith(scraper.MISSING_NOTE) and not scraper.is_error_note(note)


def test_t14_4_a_saved_board_that_grew_too_big_is_an_error_and_stays_saved():
    cache = {"Acme": {"ats": "greenhouse", "slug": "acme"}}
    (_, jobs, note), cache = _discover({"greenhouse": "big"}, cache=cache)
    assert jobs is None and scraper.is_error_note(note) and cache == {"Acme": {"ats": "greenhouse", "slug": "acme"}}


def _seed(world):
    (world / "out").mkdir()
    (world / "out" / "report.html").write_text("LAST GOOD")
    (world / "out" / "jobs.csv").write_text("LAST GOOD CSV")


@pytest.mark.parametrize("companies,routes,code", [
    (["Big"], {"boards/big/": "big"}, 1),
    (["Big", "Gone"], {"boards/big/": "big"}, 1),                                     # big + simply missing: error wins
    (["Big", "Redirected"], {"boards/big/": "big", "boards/redirected/": "redirect"}, 1),
    (["Big", "Empty"], {"boards/big/": "big", "ashbyhq.com/posting-api/job-board/empty": "empty"}, 1),
    (["Big", "Fine"], {"boards/big/": "big", "boards/fine/": "ok"}, 0),               # one readable board: report written
    (["Gone", "Redirected"], {"boards/redirected/": "redirect"}, 0),                  # no error at all: unchanged behaviour
    (["Gone"], {}, 0),
])
def test_t14_4_c2_result_for_each_mix(world, monkeypatch, capsys, companies, routes, code):
    use_session(monkeypatch, Boards(routes))
    _seed(world)
    args = write_settings(world, "companies:\n" + "".join(f"  - {{name: {c}}}\n" for c in companies))
    assert scraper.main(args) == code
    out = capsys.readouterr()
    if code == 1:
        assert (world / "out" / "report.html").read_text() == "LAST GOOD"
        assert (world / "out" / "jobs.csv").read_text() == "LAST GOOD CSV"
        assert "last report and history were kept" in out.err
    else:
        assert (world / "out" / "report.html").read_text() != "LAST GOOD"
    if "Big" in companies:
        assert "had a reply the tool refused" in out.out and "Big" in out.out


# ==========================================================================
# Other fixes, fresh variants
# ==========================================================================
@pytest.mark.parametrize("value", [
    "a &#" + "1" * 4300 + "; b", "a &#" + "1" * 4301 + "; b", "a &#" + "9" * 4000 + " b",
    "<p>a &#" + "1" * 9000 + ";</p> <b>b</b>", "&#" + "1" * 5000 + ";&#" + "2" * 5000 + ";x",
    "&amp;#" + "1" * 5000 + ";", "&#X" + "f" * 6000 + ";",
])
def test_t14_5_more_giant_references_never_raise(value):
    assert isinstance(scraper.strip_html(value), str)


def test_t14_5_a_normal_numeric_reference_still_decodes():
    assert scraper.strip_html("caf&#233; &#x1F600; &#65;") == "caf\u00e9 \U0001f600 A"


@pytest.mark.parametrize("bad", ["\u061c", "\u200e", "\u200f", "\u202a", "\u202b", "\u202c", "\u202d", "\u202e",
                                 "\u2066", "\u2067", "\u2068", "\u2069"])
def test_t14_7_a_title_with_direction_characters_is_clean_in_the_new_roles_list_and_the_problem_lines(
        world, monkeypatch, capsys, bad):
    payload = {"jobs": [gh_job(f"Engineer {bad}gnirts", 1)]}
    use_session(monkeypatch, FakeSession({GH + "acme": payload}))
    args = write_settings(world, f"companies:\n  - {{name: 'Ac{bad}me', ats: greenhouse, slug: acme}}\n")
    scraper.main(args)
    assert bad not in capsys.readouterr().out


@pytest.mark.parametrize("value", ["2026-11-03", "2026-11-03T10:00:00Z", "2026-11-03 10:00", "2026-11-03x"])
def test_t14_9_real_dates_still_count(value):
    assert scraper.valid_date(value) is True


@pytest.mark.parametrize("value", ["20261103", "2026-W45-1", "2026W451", "2026-1103", "2026103-1", "٢٠٢٦-١١-٠٣",
                                   "２０２６-１１-０３", " 2026-11-03", "2026-11-3", "26-11-03"])
def test_t14_9_other_shapes_do_not(value):
    assert scraper.valid_date(value) is False


def test_great_britain_is_kept_but_the_bare_abbreviation_gb_is_an_unlisted_place():
    for loc, expected in (("Remote - Great Britain", True), ("great britain", True), ("Remote, GB", False)):
        job = scraper.Job(company="a", title="t", location=loc, url="", source="s", remote=True)
        assert scraper.location_ok(job, SHIPPED) is expected, loc


def test_rebuild_auth_is_gone_and_netrc_is_still_not_used_across_a_same_host_redirect(clean_env, tmp_path, monkeypatch):
    assert "rebuild_auth" not in vars(scraper.SafeSession)
    netrc = tmp_path / "netrc"
    netrc.write_text("default login bob password hunter2\n")
    netrc.chmod(0o600)
    monkeypatch.setenv("NETRC", str(netrc))
    final = f"https://{HOST}/final"
    s, adapter = lenient_session({BOARD: redirect("/final", 301), final: redirect("/final2", 302),
                                  f"https://{HOST}/final2": ok()})
    s.get(BOARD, timeout=5)
    assert len(adapter.sent) == 3 and all("Authorization" not in r.headers for r in adapter.sent)
