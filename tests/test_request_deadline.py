"""T14-2: MAX_REQUEST_SECONDS covers the whole of one request (connecting, headers and body).

These tests use real sockets on 127.0.0.1 and REAL time. They must not use the `local_env` fixture of
test_security_review_edges, which replaces time.sleep for the whole process (the server threads here
would then not slow down at all). Margins are wide: the limit is set to 1 s and a request must
end in well under 8 s, while the slow servers would need 15 to 60 s.
"""
import socket
import sys
import threading
import time
import types
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scraper  # noqa: E402
from test_security_review import BOARD, StubAdapter, clean_env, ok  # noqa: E402,F401
from test_security_review_edges import raw_server, read_request  # noqa: E402

LIMIT = 1.0      # the limit used in these tests, in seconds
WIDE = 8.0       # a limited request must be over long before this
# "Connection: close": these servers hang up after one reply, so a client must not reuse the connection
FAST = b'HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: 12\r\n\r\n{"jobs": []}'


@pytest.fixture
def real_time(clean_env, monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setattr(scraper, "MAX_REQUEST_SECONDS", LIMIT)


def timed_get(url, session=None, timeout=30):
    start = time.monotonic()
    try:
        (session or scraper.SafeSession()).get(url, timeout=timeout)
    except Exception as exc:   # noqa: BLE001 - the caller looks at the type
        return time.monotonic() - start, exc
    return time.monotonic() - start, None


def _slow_headers(c, n, stopped):
    """A reply that never ends: one header line every 0.2 s (well under any per-wait timeout)."""
    read_request(c)
    c.sendall(b"HTTP/1.1 200 OK\r\n")
    for i in range(75):
        if stopped.is_set():
            return
        c.sendall(b"X-%d: a\r\n" % i)
        time.sleep(0.2)


def _slow_status_line(c, n, stopped):
    read_request(c)
    for ch in b"HTTP/1.1 200 OK\r\n" * 3:
        if stopped.is_set():
            return
        c.sendall(bytes([ch]))
        time.sleep(0.3)


def _slow_inside_one_header(c, n, stopped):
    read_request(c)
    c.sendall(b"HTTP/1.1 200 OK\r\nX-Long: ")
    for _ in range(100):
        if stopped.is_set():
            return
        c.sendall(b"a")
        time.sleep(0.3)


def _silent(c, n, stopped):
    read_request(c)
    stopped.wait(60)


def _slow_body(c, n, stopped):
    read_request(c)
    c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\n")
    while not stopped.is_set():
        c.sendall(b" ")
        time.sleep(0.2)


SLOW = {"header-lines": _slow_headers, "status-line": _slow_status_line,
        "inside-a-header": _slow_inside_one_header, "silence-after-request": _silent,
        "body": _slow_body}


def slow_server(kind):
    stopped = threading.Event()
    port, conns, stop = raw_server(lambda c, n: SLOW[kind](c, n, stopped))

    def shut():
        stopped.set()
        stop()
    return port, conns, shut


@pytest.fixture
def no_pauses(monkeypatch):
    """get_json's pauses between tries are skipped. Only scraper's own `time` is replaced: the server
    threads of these tests keep the real time.sleep."""
    monkeypatch.setattr(scraper, "time", types.SimpleNamespace(monotonic=time.monotonic,
                                                               sleep=lambda s: None))


def settled(before, wait=5):
    """The threads that are still running and were not there `before`, once the servers have stopped."""
    end = time.monotonic() + wait
    while time.monotonic() < end and not set(threading.enumerate()) <= before:
        time.sleep(0.05)
    return set(threading.enumerate()) - before


@pytest.mark.parametrize("kind", SLOW)
def test_t14_2_every_stage_of_the_reply_is_held_to_the_total_limit_once_and_leaves_nothing_behind(
        real_time, no_pauses, kind):
    """One request through get_json, with a per-wait timeout of 20 s (TIMEOUT) that the server never
    trips: it is cut off at the 1 s limit (not early, not after 20 s), as a FetchFailed that is not a
    refusal, and it is not tried again. No thread or timer is left behind, and no deadline either."""
    before = set(threading.enumerate())
    port, conns, shut = slow_server(kind)
    try:
        start = time.monotonic()
        with pytest.raises(scraper.FetchFailed) as caught:
            scraper.get_json(f"http://127.0.0.1:{port}/", scraper.SafeSession())
        elapsed = time.monotonic() - start
        attempts = len(conns)
    finally:
        shut()
    assert not isinstance(caught.value, scraper.RefusedReply), caught.value
    assert LIMIT * 0.8 <= elapsed < WIDE, elapsed
    assert attempts == 1   # one limit, not three
    assert scraper._clock.deadline is None
    assert not settled(before)
    assert not [t for t in threading.enumerate() if isinstance(t, threading.Timer)]


def test_t14_2_a_tls_handshake_that_never_gets_an_answer_is_cut_off_too(real_time):
    stopped = threading.Event()
    port, conns, stop = raw_server(lambda c, n: stopped.wait(60))   # accepts, then says nothing
    try:
        elapsed, exc = timed_get(f"https://127.0.0.1:{port}/", timeout=30)
    finally:
        stopped.set()
        stop()
    assert isinstance(exc, (scraper.FetchFailed, requests.RequestException)) and elapsed < WIDE


def test_t14_2_a_normal_reply_is_untouched_by_the_limit(real_time):
    port, conns, stop = raw_server(lambda c, n: (read_request(c), c.sendall(FAST)))
    try:
        r = scraper.SafeSession().get(f"http://127.0.0.1:{port}/", timeout=5)
        assert r.json() == {"jobs": []}
    finally:
        stop()


def test_t14_2_a_fast_reply_that_arrives_in_pieces_is_fine(real_time):
    def pieces(c, n):
        read_request(c)
        for i in range(0, len(FAST), 7):
            c.sendall(FAST[i:i + 7])
            time.sleep(0.01)

    port, conns, stop = raw_server(pieces)
    try:
        assert scraper.SafeSession().get(f"http://127.0.0.1:{port}/", timeout=5).json() == {"jobs": []}
    finally:
        stop()


def test_t14_2_the_next_request_in_the_same_thread_gets_a_fresh_limit(real_time):
    slow_port, _, shut = slow_server("header-lines")
    fast_port, _, stop = raw_server(lambda c, n: (read_request(c), c.sendall(FAST)))
    session = scraper.SafeSession()
    try:
        _, exc = timed_get(f"http://127.0.0.1:{slow_port}/", session)
        assert isinstance(exc, scraper.FetchFailed)
        time.sleep(0.2)   # a stale deadline would now be in the past (it was cut off at the deadline)
        assert session.get(f"http://127.0.0.1:{fast_port}/", timeout=5).json() == {"jobs": []}
        assert scraper._clock.deadline is None   # nothing is left set in this thread
    finally:
        shut()
        stop()


def test_t14_2_one_shared_session_one_slow_board_does_not_disturb_the_other_workers(real_time):
    """8 workers share one session: half hit a server that never finishes, half a normal one. The
    normal ones all get their own answer, and the slow ones are each cut off at their own limit."""
    slow_port, _, shut = slow_server("header-lines")
    fast_port, fast_conns, stop = raw_server(lambda c, n: (read_request(c), c.sendall(FAST)))
    session = scraper.SafeSession()

    def one(i):
        port = slow_port if i % 2 == 0 else fast_port
        elapsed, exc = timed_get(f"http://127.0.0.1:{port}/?n={i}", session)
        return i, elapsed, exc

    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(one, range(16)))
        for i, elapsed, exc in results:
            if i % 2 == 0:
                assert isinstance(exc, scraper.FetchFailed) and elapsed < WIDE, (i, elapsed, exc)
            else:
                assert exc is None and elapsed < LIMIT, (i, elapsed, exc)
        # and the session still works afterwards
        assert session.get(f"http://127.0.0.1:{fast_port}/", timeout=5).json() == {"jobs": []}
    finally:
        shut()
        stop()


def test_t14_2_a_failure_before_the_limit_is_still_the_retried_kind(real_time, no_pauses):
    """A connection that is closed at once is an ordinary network error: three tries, as before."""
    port, conns, stop = raw_server(lambda c, n: read_request(c))   # reads, then closes without a reply
    try:
        with pytest.raises(scraper.FetchFailed):
            scraper.get_json(f"http://127.0.0.1:{port}/", scraper.SafeSession())
        time.sleep(0.2)
        attempts = len(conns)
    finally:
        stop()
    assert attempts == 3


# ---- the pieces ---------------------------------------------------------------------------
@pytest.mark.parametrize("timeout,left,expected", [
    (20, 60, (20, 20)), (20, 5, (5, 5)), ((3, 20), 10, (3, 10)), ((3, 20), 1, (1, 1)),
    (None, 7, (7, 7)), ((None, 4), 9, (9, 4)),
])
def test_t14_2_the_waits_for_connecting_and_reading_never_run_past_what_is_left(timeout, left, expected):
    assert scraper._within(timeout, left) == expected


def test_t14_2_the_timeout_given_to_the_transport_shrinks_with_the_time_used(clean_env, monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(scraper.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(scraper, "MAX_REQUEST_SECONDS", 35)
    seen = []

    class FirstHopTakes20(StubAdapter):
        def send(self, request, **kw):
            seen.append(kw["timeout"])
            if len(seen) == 1:
                clock[0] += 20
            return super().send(request, **kw)

    s = scraper.SafeSession()
    adapter = FirstHopTakes20({BOARD: (302, {"Location": "/b"}, b""),
                               "https://boards-api.greenhouse.io/b": ok()})
    s.mount("https://", adapter)
    s.get(BOARD, timeout=20)
    # 35 s allowed: the first hop may wait 20 (TIMEOUT), the second only the 15 that are left
    assert seen == [(20, 20), (15, 15)]


def test_t14_2_a_real_reply_is_read_through_the_timed_connection_classes(real_time):
    port, conns, stop = raw_server(lambda c, n: (read_request(c), c.sendall(FAST)))
    try:
        r = scraper.SafeSession().get(f"http://127.0.0.1:{port}/", timeout=5)
        assert isinstance(r.raw._fp, scraper._TimedResponse)
    finally:
        stop()


# ---- R7: connecting, when a host has many addresses ------------------------------------------------
ADDRESSES = [f"192.0.2.{i}" for i in range(1, 7)]   # reserved for documentation: nothing answers there


@pytest.fixture
def many_addresses(real_time, monkeypatch):
    """board.test has six addresses. Connecting to one waits as long as its socket allows and then times
    out, unless `answers` gives a port on 127.0.0.1 for it (after a pause). `tried` lists the attempts."""
    tried, answers = [], {}
    real_lookup, real_connect = socket.getaddrinfo, socket.socket.connect

    def lookup(host, port, *args, **kwargs):
        if host == "board.test":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, port)) for a in ADDRESSES]
        return real_lookup(host, port, *args, **kwargs)

    def connect(sock, address):
        if address[0] not in ADDRESSES:
            return real_connect(sock, address)
        tried.append((address[0], sock.gettimeout()))
        if address[0] in answers:
            pause, port = answers[address[0]]
            time.sleep(pause)
            return real_connect(sock, ("127.0.0.1", port))
        time.sleep(sock.gettimeout())
        raise TimeoutError("timed out")

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    monkeypatch.setattr(socket.socket, "connect", connect)
    return tried, answers


def test_r7_a_host_with_many_silent_addresses_is_held_to_the_total_limit(many_addresses):
    """The connect time-out counts per address: six of them could take six times the limit."""
    tried, _ = many_addresses
    elapsed, exc = timed_get("http://board.test/", timeout=0.4)
    assert isinstance(exc, scraper.FetchFailed) and not isinstance(exc, scraper.RefusedReply), exc
    assert LIMIT * 0.8 <= elapsed < LIMIT * 1.6, elapsed   # 2.4 s before the fix
    assert [a for a, _ in tried] == ADDRESSES[:3]          # 0.4 + 0.4 + what is left
    assert tried[0][1] == 0.4 and tried[2][1] < 0.3


def test_r7_the_next_address_is_still_tried_and_its_reply_is_read(many_addresses):
    tried, answers = many_addresses
    port, _, stop = raw_server(lambda c, n: (read_request(c), c.sendall(FAST)))
    answers[ADDRESSES[1]] = (0, port)
    try:
        r = scraper.SafeSession().get("http://board.test/", timeout=0.3)
        assert r.json() == {"jobs": []} and r.url == "http://board.test/"
        assert [a for a, _ in tried] == ADDRESSES[:2]
    finally:
        stop()


def test_r7_the_tls_handshake_after_a_slow_connection_gets_only_what_is_left(many_addresses, monkeypatch):
    monkeypatch.setattr(scraper, "MAX_REQUEST_SECONDS", 2.0)
    tried, answers = many_addresses
    stopped = threading.Event()
    port, _, stop = raw_server(lambda c, n: stopped.wait(60))   # accepts, then says nothing
    answers[ADDRESSES[0]] = (1.5, port)
    try:
        elapsed, exc = timed_get("https://board.test/", timeout=30)
    finally:
        stopped.set()
        stop()
    assert isinstance(exc, scraper.FetchFailed)
    assert 1.8 <= elapsed < 2.9, elapsed   # 3.5 s before the fix: the handshake had a full wait of its own


def test_r7_a_name_that_cannot_be_looked_up_is_an_ordinary_network_error(real_time, monkeypatch):
    def fails(*args, **kwargs):
        raise socket.gaierror(8, "nodename nor servname provided, or not known")
    monkeypatch.setattr(socket, "getaddrinfo", fails)
    with pytest.raises(requests.ConnectionError):
        scraper.SafeSession().get("https://board.test/", timeout=5)
