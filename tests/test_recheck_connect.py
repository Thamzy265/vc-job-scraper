"""M1-14 re-check (tester), R7: connecting is held to what is left of the request's time limit.

Many silent addresses, a mix of IPv6 and IPv4, a handshake that follows a slow connect, a deadline
that is nearly spent or already past, refused addresses, a second hop of a redirect, a timeout of
None or of a (connect, read) pair. Real sockets on 127.0.0.1 only; "board.test" is made to have
whatever addresses a test wants by replacing the name lookup, and connecting to those addresses is
replaced so that nothing leaves the machine. Real time (MAX_REQUEST_SECONDS is set to 1 s).
"""
import errno
import socket
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import pytest
import requests
import urllib3

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scraper  # noqa: E402
from test_request_deadline import FAST, LIMIT, real_time, timed_get  # noqa: E402,F401
from test_security_review import clean_env  # noqa: E402,F401
from test_security_review_edges import raw_server, read_request  # noqa: E402
from test_security_review_retest import tls_server  # noqa: E402

V4 = [f"192.0.2.{i}" for i in range(1, 7)]          # TEST-NET-1: reserved, nothing answers there
V6 = "2001:db8::1"                                  # documentation prefix: nothing answers there either


class Net:
    """board.test and what happens when something connects to one of its addresses."""

    def __init__(self):
        self.addresses = list(V4)
        self.policy = lambda address, n: "silent"
        self.tried, self.lookups = [], []

    def rows(self, port):
        out = []
        for a in self.addresses:
            if ":" in a:
                out.append((socket.AF_INET6, socket.SOCK_STREAM, 6, "", (a, port, 0, 0)))
            else:
                out.append((socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, port)))
        return out


@pytest.fixture
def net(real_time, monkeypatch):
    n = Net()
    real_lookup, real_connect = socket.getaddrinfo, socket.socket.connect

    def lookup(host, port, *args, **kwargs):
        if host == "board.test":
            n.lookups.append(host)
            return n.rows(port)
        return real_lookup(host, port, *args, **kwargs)

    def connect(sock, address):
        if address[0] not in n.addresses:
            return real_connect(sock, address)
        n.tried.append((address[0], sock.gettimeout()))
        action = n.policy(address[0], len(n.tried))
        if action == "refuse":
            raise ConnectionRefusedError(errno.ECONNREFUSED, "refused")
        if action == "silent":
            time.sleep(sock.gettimeout() if sock.gettimeout() is not None else 0.01)
            raise TimeoutError("timed out")
        _, pause, port = action
        time.sleep(pause)
        return real_connect(sock, ("127.0.0.1", port))

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    monkeypatch.setattr(socket.socket, "connect", connect)
    yield n
    scraper._clock.deadline = None


def ordered(tried):
    return [a for a, _ in tried]


# ==========================================================================
# 1. Many addresses
# ==========================================================================
def test_two_hundred_refused_addresses_are_all_tried_one_after_the_other_and_fast(net):
    net.addresses = [f"192.0.2.{i % 250 + 1}" if i < 250 else f"198.51.100.{i - 249}" for i in range(200)]
    net.addresses = list(dict.fromkeys(net.addresses))
    net.policy = lambda a, n: "refuse"
    elapsed, exc = timed_get("http://board.test/", timeout=5)
    assert isinstance(exc, requests.ConnectionError), exc
    assert ordered(net.tried) == net.addresses and len(net.tried) == len(net.addresses) >= 190
    assert elapsed < 3 and net.lookups == ["board.test"]   # one name lookup however many addresses


def test_two_hundred_silent_addresses_end_at_the_limit_not_after_two_hundred_time_outs(net):
    net.addresses = [f"198.51.100.{i}" for i in range(1, 201)]
    elapsed, exc = timed_get("http://board.test/", timeout=0.05)
    assert isinstance(exc, scraper.FetchFailed) and not isinstance(exc, scraper.RefusedReply), exc
    assert LIMIT * 0.8 <= elapsed < LIMIT * 1.6, elapsed          # 200 x 0.05 s = 10 s without the limit
    assert 10 <= len(net.tried) <= 100


def test_a_refused_address_costs_no_time_so_the_next_one_still_gets_the_whole_of_what_is_left(net):
    port, _, stop = raw_server(lambda c, n: (read_request(c), c.sendall(FAST)))
    net.policy = lambda a, n: "refuse" if n < 5 else ("answer", 0, port)
    try:
        r = scraper.SafeSession().get("http://board.test/", timeout=0.3)
        assert r.json() == {"jobs": []}
    finally:
        stop()
    assert ordered(net.tried) == V4[:5]
    assert all(t <= 0.3 + 1e-9 for _, t in net.tried)


def test_the_time_out_given_to_each_address_never_exceeds_what_is_left(net):
    net.policy = lambda a, n: "silent"
    timed_get("http://board.test/", timeout=0.4)
    left = LIMIT
    for _, t in net.tried:
        assert t <= min(0.4, left) + 0.05
        left -= t
    assert left < 0.1 or len(net.tried) == len(V4)


@pytest.mark.parametrize("timeout,first", [((0.3, 5), 0.3), ((0.3, 0.1), 0.3), (0.3, 0.3)])
def test_a_connect_read_pair_gives_each_address_the_connect_part(net, timeout, first):
    net.policy = lambda a, n: "silent"
    timed_get("http://board.test/", timeout=timeout)
    assert net.tried[0][1] == pytest.approx(first, abs=1e-6)


def test_no_timeout_at_all_still_cannot_hold_a_silent_address_past_the_limit(net):
    elapsed, exc = timed_get("http://board.test/", timeout=None)
    assert isinstance(exc, scraper.FetchFailed), exc
    assert LIMIT * 0.8 <= elapsed < LIMIT * 1.6, elapsed
    assert net.tried[0][1] <= LIMIT


def test_ipv6_and_ipv4_addresses_mixed_are_tried_in_the_order_given_each_with_what_is_left(net):
    net.addresses = [V6, "192.0.2.7", "2001:db8::2", "192.0.2.8"] if urllib3.util.connection.HAS_IPV6 \
        else ["192.0.2.7", "192.0.2.8", "192.0.2.9", "192.0.2.10"]
    elapsed, exc = timed_get("http://board.test/", timeout=0.4)
    assert isinstance(exc, scraper.FetchFailed), exc
    assert ordered(net.tried) == net.addresses[:3]            # 0.4 + 0.4 + what is left
    assert LIMIT * 0.8 <= elapsed < LIMIT * 1.6, elapsed


def test_a_mixed_list_where_the_last_address_answers_is_read(net):
    port, _, stop = raw_server(lambda c, n: (read_request(c), c.sendall(FAST)))
    net.addresses = [V6, "192.0.2.7"] if urllib3.util.connection.HAS_IPV6 else ["192.0.2.6", "192.0.2.7"]
    net.policy = lambda a, n: "refuse" if n == 1 else ("answer", 0, port)
    try:
        assert scraper.SafeSession().get("http://board.test/", timeout=1).json() == {"jobs": []}
    finally:
        stop()
    assert ordered(net.tried) == net.addresses


# ==========================================================================
# 2. The deadline is nearly spent, or past, when connecting starts (the connection class itself)
# ==========================================================================
def _connection():
    return scraper._TimedHTTPConnection("board.test", 80, timeout=20)


def test_with_a_deadline_already_past_no_address_is_tried_and_it_ends_at_once(net):
    conn = _connection()
    scraper._clock.deadline = time.monotonic() - 1
    start = time.monotonic()
    with pytest.raises(urllib3.exceptions.ConnectTimeoutError):
        conn._new_conn()
    assert time.monotonic() - start < 0.5 and net.tried == []


def test_with_a_deadline_a_fifth_of_a_second_away_the_first_address_gets_no_more_than_that(net):
    conn = _connection()
    scraper._clock.deadline = time.monotonic() + 0.2
    start = time.monotonic()
    with pytest.raises(urllib3.exceptions.ConnectTimeoutError):
        conn._new_conn()
    assert time.monotonic() - start < 1.0
    assert 1 <= len(net.tried) <= 2 and net.tried[0][1] <= 0.2 + 1e-6, net.tried


@pytest.mark.parametrize("left", [0.0005, 0.001, 0.01])
def test_a_few_milliseconds_left_is_cut_short_and_never_waits_the_twenty_seconds(net, left):
    conn = _connection()
    scraper._clock.deadline = time.monotonic() + left
    start = time.monotonic()
    with pytest.raises(urllib3.exceptions.HTTPError):
        conn._new_conn()
    assert time.monotonic() - start < 1.0, left


def test_the_connection_gets_its_own_host_and_timeout_back_afterwards_whatever_happened(net):
    for how in ("silent", "refuse", "answer"):
        port, _, stop = raw_server(lambda c, n: c.close())
        net.tried.clear()
        net.policy = (lambda a, n, how=how: ("answer", 0, port) if how == "answer" else how)
        conn = _connection()
        scraper._clock.deadline = time.monotonic() + 0.3
        try:
            try:
                sock = conn._new_conn()
                sock.close()
            except urllib3.exceptions.HTTPError:
                pass
        finally:
            stop()
        assert conn._dns_host == "board.test" and conn.timeout == 20, how


def test_the_socket_that_is_returned_waits_no_longer_than_the_deadline_for_the_handshake(net):
    port, _, stop = raw_server(lambda c, n: c.close())
    net.policy = lambda a, n: ("answer", 0, port)
    conn = _connection()
    scraper._clock.deadline = time.monotonic() + 0.5
    try:
        sock = conn._new_conn()
        try:
            assert 0.001 <= sock.gettimeout() <= 0.5 + 1e-6, sock.gettimeout()
        finally:
            sock.close()
    finally:
        stop()


def test_without_a_deadline_the_connection_is_the_plain_one_and_tries_every_address(net):
    """Outside SafeSession.get there is no deadline: the plain urllib3 behaviour is kept."""
    net.policy = lambda a, n: "refuse"
    scraper._clock.deadline = None
    with pytest.raises(urllib3.exceptions.NewConnectionError):
        _connection()._new_conn()
    assert ordered(net.tried) == V4


def test_a_name_lookup_that_fails_in_any_of_the_usual_ways_is_a_network_error_not_a_crash(real_time, monkeypatch):
    for exc in (socket.gaierror(8, "not known"), OSError("no network"), UnicodeError("label too long"),
                socket.herror(1, "h")):
        def fails(*a, _exc=exc, **k):
            raise _exc
        monkeypatch.setattr(socket, "getaddrinfo", fails)
        with pytest.raises(requests.ConnectionError):
            scraper.SafeSession().get("http://board.test/", timeout=5)


# ==========================================================================
# 3. The handshake and the second hop get only what is left
# ==========================================================================
def test_a_handshake_that_follows_a_connect_that_used_nine_tenths_of_the_limit_gets_the_last_tenth(net):
    stopped = threading.Event()
    port, _, stop = raw_server(lambda c, n: stopped.wait(60))   # accepts, then says nothing
    net.policy = lambda a, n: ("answer", 0.9, port)
    try:
        elapsed, exc = timed_get("https://board.test/", timeout=30)
    finally:
        stopped.set()
        stop()
    assert isinstance(exc, scraper.FetchFailed) and not isinstance(exc, scraper.RefusedReply), exc
    assert 0.85 <= elapsed < 1.7, elapsed   # a full per-wait timeout would hold it for 30 s


def test_a_silent_handshake_on_the_first_address_is_not_followed_by_more_addresses_after_the_limit(net):
    stopped = threading.Event()
    port, _, stop = raw_server(lambda c, n: stopped.wait(60))
    net.policy = lambda a, n: ("answer", 0, port)
    try:
        elapsed, exc = timed_get("https://board.test/", timeout=30)
    finally:
        stopped.set()
        stop()
    assert isinstance(exc, scraper.FetchFailed) and LIMIT * 0.8 <= elapsed < LIMIT * 1.6, (exc, elapsed)
    assert len(net.tried) == 1   # the handshake failed after the connect: one connection, one limit


@pytest.fixture
def board_cert(tmp_path, monkeypatch):
    """A throw-away certificate for board.test, trusted for this test only."""
    key, crt = tmp_path / "k.pem", tmp_path / "c.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key), "-out", str(crt),
                    "-days", "2", "-subj", "/CN=board.test", "-addext", "subjectAltName=DNS:board.test"],
                   check=True, capture_output=True)
    monkeypatch.setenv("REQUESTS_CA_BUNDLE", str(crt))
    return key, crt


def test_the_second_hop_of_a_redirect_connects_with_only_what_is_left_after_the_first(net, board_cert):
    key, crt = board_cert

    def handler(t):
        read_request(t)
        time.sleep(0.5)
        t.sendall(b"HTTP/1.1 302 Found\r\nLocation: /next\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
    port, stop = tls_server(key, crt, handler)
    net.policy = lambda a, n: ("answer", 0, port) if n == 1 else "silent"   # only the first connection works
    try:
        elapsed, exc = timed_get("https://board.test/", timeout=30)
    finally:
        stop()
    assert isinstance(exc, scraper.FetchFailed) and not isinstance(exc, scraper.RefusedReply), exc
    assert LIMIT * 0.8 <= elapsed < LIMIT * 1.6, elapsed     # six silent addresses would take 6 x 0.5 s before the fix
    assert len(net.tried) >= 2 and all(t <= 0.51 for _, t in net.tried[1:])


def test_a_tls_board_that_answers_on_a_later_address_is_read_through_the_timed_connection(net, board_cert):
    key, crt = board_cert

    def handler(t):
        read_request(t)
        t.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: 12\r\nConnection: close\r\n\r\n{"jobs": []}')
    port, stop = tls_server(key, crt, handler)
    net.policy = lambda a, n: "refuse" if n < 3 else ("answer", 0, port)
    try:
        r = scraper.SafeSession().get("https://board.test/", timeout=2)
        assert r.json() == {"jobs": []}   # the name was checked against the certificate, not the address
    finally:
        stop()
    assert ordered(net.tried) == V4[:3]


def test_a_deadline_does_not_leak_from_a_cut_off_request_into_the_next_connection_in_the_thread(net):
    timed_get("http://board.test/", timeout=0.2)
    assert scraper._clock.deadline is None
    port, _, stop = raw_server(lambda c, n: (read_request(c), c.sendall(FAST)))
    net.policy = lambda a, n: ("answer", 0, port)
    try:
        time.sleep(0.2)
        assert scraper.SafeSession().get("http://board.test/", timeout=5).json() == {"jobs": []}
    finally:
        stop()


def test_get_json_does_not_retry_a_connection_that_ran_out_of_the_limit(net, monkeypatch):
    monkeypatch.setattr(scraper, "time", types.SimpleNamespace(**{**vars(time), "sleep": lambda s: None}))
    start = time.monotonic()
    with pytest.raises(scraper.FetchFailed):
        scraper.get_json("http://board.test/", scraper.SafeSession())
    assert time.monotonic() - start < LIMIT * 1.6   # one limit, not three
    assert len(net.tried) == 1                      # the first silent address used all that was left
