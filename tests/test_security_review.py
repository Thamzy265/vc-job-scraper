"""M1-14: the scan is safe against bad replies (feature security review findings).

Every test uses fake sessions or local stand-in servers; none touches the internet.
"""
import csv
import io
import json
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scraper  # noqa: E402

ROOT = Path(scraper.ROOT)
SHIPPED = yaml.safe_load((ROOT / "config.yaml").read_text())
GH = "boards-api.greenhouse.io/v1/boards/"


# --------------------------------------------------------------------------
# Shared helpers
# --------------------------------------------------------------------------
class Resp:
    def __init__(self, status=200, payload=None):
        self.status_code, self._p = status, payload

    def json(self):
        return self._p


class FakeSession:
    """ROUTES maps a URL fragment to a payload (200), a Resp, or an exception to raise."""

    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def get(self, url, **kw):
        self.calls.append(url)
        for frag, r in self.routes.items():
            if frag in url:
                if isinstance(r, Exception):
                    raise r
                return r if isinstance(r, Resp) else Resp(200, r)
        return Resp(404)


@pytest.fixture
def world(tmp_path, monkeypatch):
    """Point every file the tool writes at tmp_path, with no sleeping and no env surprises."""
    monkeypatch.setattr(scraper, "STATE_FILE", tmp_path / "state" / "seen.json")
    monkeypatch.setattr(scraper, "DISCOVERY_CACHE", tmp_path / "state" / "ats_cache.json")
    monkeypatch.setattr(scraper, "OUT_DIR", tmp_path / "out")
    monkeypatch.setattr(scraper.time, "sleep", lambda s: None)
    monkeypatch.delenv("POSITIONS", raising=False)
    return tmp_path


def use_session(monkeypatch, session):
    """Make main() scan with a fake session instead of the network."""
    real_run = scraper.run
    monkeypatch.setattr(scraper, "run",
                        lambda *a, **k: real_run(*a, **{**k, "session": session}))


def write_settings(tmp_path, companies, config="positions: [engineer]\n"):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(config)
    comps = tmp_path / "companies.yaml"
    comps.write_text(companies)
    return ["--config", str(cfg), "--companies", str(comps)]


def gh_job(title, n, **over):
    j = {"title": title, "absolute_url": f"https://gh/{n}", "location": {"name": "London"},
         "updated_at": "2026-12-01", "content": "Python", "departments": [{"name": "Eng"}]}
    j.update(over)
    return j


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


# --------------------------------------------------------------------------
# C1: a lone surrogate in job text must not end the run
# --------------------------------------------------------------------------
def test_c1_one_bad_advert_among_good_ones_still_gives_both_reports(world, monkeypatch, capsys):
    payload = {"jobs": [gh_job("Good Engineer One", 1),
                        gh_job("Bad \ud83d Engineer", 2, content="Python \ude00 text"),
                        gh_job("Good Engineer Three", 3)]}
    use_session(monkeypatch, FakeSession({GH + "acme": payload}))
    args = write_settings(world, "companies:\n  - name: Acme\n    ats: greenhouse\n    slug: acme\n")
    assert scraper.main(args) == 0
    rows = read_csv(world / "out" / "jobs.csv")
    titles = sorted(r["title"] for r in rows)
    assert len(titles) == 3 and "Good Engineer One" in titles and "Good Engineer Three" in titles
    page = (world / "out" / "report.html").read_text(encoding="utf-8")
    for t in ("Good Engineer One", "Good Engineer Three"):
        assert t in page
    seen = json.loads((world / "state" / "seen.json").read_text())
    assert len(seen) == 3
    assert "\ud83d" not in capsys.readouterr().out   # also nothing odd printed


def test_c1_surrogates_are_replaced_in_every_text_field():
    j = scraper.Job(company="A\ud800", title="T\udfff", location="L\ud83d", url="https://x/\ud83d",
                    source="s", backers="B\ud83d", team="Te\ud83d", salary="S\ud83d",
                    posted="P\ud83d", description="D\ud83d\ude00", matched="M\ud83d")
    for name in ("company", "title", "location", "url", "backers", "team", "salary", "posted",
                 "description", "matched"):
        getattr(j, name).encode("utf-8")   # would raise UnicodeEncodeError on a surrogate
    assert j.title == "T\ufffd"


def test_c1_a_valid_emoji_is_left_alone():
    j = scraper.Job(company="A", title="Engineer \U0001f600", location="", url="", source="s")
    assert j.title == "Engineer \U0001f600"


def test_c1_surrogate_in_company_name_does_not_stop_the_run(world, monkeypatch, capsys):
    payload = {"jobs": [gh_job("Good Engineer", 1)]}
    use_session(monkeypatch, FakeSession({GH + "acme": payload}))
    args = write_settings(world, 'companies:\n  - name: "Acme \\ud83d"\n    ats: greenhouse\n'
                                 '    slug: acme\n    backers: ["Back \\ud83d"]\n')
    assert scraper.main(args) == 0
    assert read_csv(world / "out" / "jobs.csv")[0]["title"] == "Good Engineer"
    out = capsys.readouterr().out
    assert "Acme" in out


def test_c1_surrogate_in_a_discovered_company_name_is_saved_safely(world, monkeypatch):
    """The saved-boards file is written with the company name as its key."""
    payload = {"jobs": [gh_job("Good Engineer", 1)]}
    use_session(monkeypatch, FakeSession({GH + "acme": payload}))
    args = write_settings(world, 'companies:\n  - name: "Acme \\ud83d"\n    slugs: [acme]\n')
    assert scraper.main(args) == 0
    raw = (world / "state" / "ats_cache.json").read_bytes()
    raw.decode("utf-8")
    assert list(json.loads(raw))   # one saved board, readable again


# --------------------------------------------------------------------------
# S5: a formula start after a tab is made safe in the CSV
# --------------------------------------------------------------------------
def test_s5_formula_after_a_tab_gets_an_apostrophe():
    assert scraper.csv_safe("Engineer\t=1+1") == "Engineer\t'=1+1"
    assert scraper.csv_safe("Engineer\t @cmd") == "Engineer\t' @cmd"
    assert scraper.csv_safe("a\t\t=1") == "a\t'\t'=1"


def test_s5_plain_text_with_a_tab_is_unchanged():
    assert scraper.csv_safe("Senior\tEngineer") == "Senior\tEngineer"


def test_s5_written_csv_has_no_formula_after_a_tab(tmp_path):
    j = scraper.Job(company="A", title="Engineer\t=1+1", location="x\t-2", url="https://x.test/1",
                    source="s")
    scraper.write_csv([j], tmp_path / "jobs.csv")
    row = read_csv(tmp_path / "jobs.csv")[0]
    assert row["title"] == "Engineer\t'=1+1" and row["location"] == "x\t'-2"


def test_s5_links_still_work():
    url = "https://boards.example.test/acme/jobs/123?gh_jid=123&utm_source=a,b;c"
    assert scraper.csv_url(url) == url
    assert scraper.csv_url("https://x.test/a\t=1") == "https://x.test/a%09=1"
    assert scraper.csv_url("https://x.test/a;=1") == "https://x.test/a%3B=1"


# --------------------------------------------------------------------------
# P3: job links keep the report's address to themselves; the report is not indexed
# --------------------------------------------------------------------------
def _report(tmp_path):
    j = scraper.Job(company="A", title="Engineer", location="London", url="https://x.test/1",
                    source="s")
    stats = {"date": "2026-12-16", "matched": 1, "new": 0, "companies_ok": 1, "total": 1}
    scraper.write_html([j], tmp_path / "r.html", stats)
    return (tmp_path / "r.html").read_text(encoding="utf-8")


def test_p3_job_links_use_noopener_noreferrer(tmp_path):
    page = _report(tmp_path)
    assert 'rel="noopener noreferrer"' in page
    assert 'rel="noopener"' not in page


def test_p3_report_asks_search_engines_not_to_index_it(tmp_path):
    page = _report(tmp_path)
    assert '<meta name="robots" content="noindex">' in page
    assert page.index('name="robots"') < page.index("</head>")


# --------------------------------------------------------------------------
# S4: control characters in board text never reach the console
# --------------------------------------------------------------------------
BAD_CHARS = [chr(c) for c in range(0x20)] + ["\x7f"] + [chr(c) for c in range(0x80, 0xA0)] \
    + [" ", " "]


def test_s4_console_safe_replaces_each_control_character():
    assert len(BAD_CHARS) == 67
    for ch in BAD_CHARS:   # one loop for all 67: each one is named if it fails
        out = scraper.console_safe(f"a{ch}b")
        assert ch not in out and out.startswith("a") and out.endswith("b"), hex(ord(ch))


def test_s4_console_safe_keeps_normal_text():
    s = "Zoë Engineer — Café ★ \U0001f600 日本語 (London) 50% 🙂"
    assert scraper.console_safe(s) == s
    assert scraper.console_safe(None) == ""
    assert "\ud83d" not in scraper.console_safe("x\ud83dy")


def _no_control_lines(out):
    assert "\x1b" not in out and "\r" not in out and "\x07" not in out
    assert " " not in out and "\x85" not in out
    for line in out.splitlines():
        assert not line.lstrip().startswith("::"), line   # GitHub reads these as commands


def test_s4_titles_companies_and_locations_are_clean_in_the_new_roles_list(world, monkeypatch, capsys):
    evil = "Engineer\n::error::pwned\x1b[2J\r "
    payload = {"jobs": [gh_job(evil, 1, location={"name": "London\n::warning::x\x1b]0;t\x07"})]}
    use_session(monkeypatch, FakeSession({GH + "acme": payload}))
    args = write_settings(world, 'companies:\n  - name: "Acme\\n::error::co\\e[31m"\n'
                                 '    ats: greenhouse\n    slug: acme\n')
    assert scraper.main(args) == 0
    out = capsys.readouterr().out
    _no_control_lines(out)
    assert "★" in out and "pwned" in out   # still shown, as one harmless line


def test_s4_problem_lines_are_clean_too(world, monkeypatch, capsys):
    use_session(monkeypatch, FakeSession({}))   # every board is a clean 404
    args = write_settings(world, 'companies:\n  - name: "Ghost\\n::error::boo\\e[2J"\n'
                                 '  - name: Pinned\n    ats: greenhouse\n    slug: "nope\\n::error::x"\n')
    scraper.main(args)
    out = capsys.readouterr().out
    _no_control_lines(out)
    assert "boo" in out   # the problem is still reported


def test_s4_print_problems_cleans_names_and_notes(capsys):
    scraper.print_problems([("A\n::error::x", scraper.TEMP_NOTE),
                            ("B\x1b[2J", scraper.EMPTY_NOTE + " — empty board at gh:a\nb; pin")],
                           "file\n::error::y.yaml")
    _no_control_lines(capsys.readouterr().out)


# --------------------------------------------------------------------------
# S3 (part): strip_html takes time in proportion to its input
# --------------------------------------------------------------------------
import html as _html  # noqa: E402
import random  # noqa: E402
import re  # noqa: E402
import time  # noqa: E402

_OLD_TAG_RE = re.compile(r"<[^>]+>")


def _old_strip_html(value):
    """The version before M1-14, kept here to prove that normal HTML gives the same output."""
    stripped = _OLD_TAG_RE.sub(" ", _html.unescape(scraper.text(value)))
    return re.sub(r"\s+", " ", _html.unescape(stripped)).strip()


def test_s3_many_less_than_signs_are_cleaned_in_linear_time():
    start = time.perf_counter()
    out = scraper.strip_html("&lt;" * 200_000)
    assert time.perf_counter() - start < 2.0   # it took 18 s before
    assert out == "<" * 200_000


def test_s3_doubling_the_input_does_not_quadruple_the_time():
    def timed(n):
        t = time.perf_counter()
        scraper.strip_html("<" * n)
        return time.perf_counter() - t
    timed(1000)
    small, big = timed(100_000), timed(400_000)
    assert big < max(small, 0.01) * 12   # linear is about 4x; quadratic is about 16x


@pytest.mark.parametrize("html_in", [
    "<p>Hello <b>world</b></p>", "a < b and c > d", "<>", "<<>>", "x<>y<z>w", "no tags",
    "<a href='x>y'>t</a>", "1 &lt; 2 &gt; 0", "&lt;p&gt;Inside&lt;/p&gt;", "<br/>line<br>two",
    "<p\nclass='x'>multi\nline</p>", "tail <unclosed", "<!-- c --> text", "", None, 5,
    "<script>var a = 1 < 2;</script>ok", "&amp;lt;b&amp;gt;", "<a><b></a></b>",
])
def test_s3_strip_html_gives_the_same_output_on_normal_html(html_in):
    assert scraper.strip_html(html_in) == _old_strip_html(html_in)


def test_s3_strip_html_matches_the_old_version_on_random_text():
    rnd = random.Random(1234)
    alphabet = ["<", ">", "&lt;", "&gt;", "&amp;", "a", "b", " ", "\n", "/", "p", "=", "'"]
    for _ in range(4000):
        s = "".join(rnd.choice(alphabet) for _ in range(rnd.randint(0, 30)))
        assert scraper.strip_html(s) == _old_strip_html(s), repr(s)


# --------------------------------------------------------------------------
# S2 + S3: redirects, saved logins, reply size and time (stand-in transport and servers)
# --------------------------------------------------------------------------
import gzip  # noqa: E402
import http.server  # noqa: E402
import socketserver  # noqa: E402
import threading  # noqa: E402
import zlib  # noqa: E402
from urllib.parse import urljoin  # noqa: E402

import requests  # noqa: E402
import urllib3  # noqa: E402
from requests.adapters import BaseAdapter  # noqa: E402
from requests.structures import CaseInsensitiveDict  # noqa: E402

BOARD = "https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true"
OK_BODY = json.dumps({"jobs": []}).encode()


class StubAdapter(BaseAdapter):
    """A transport that answers from a table and records every request it is asked to send.
    routes: url -> (status, headers, body bytes)."""

    def __init__(self, routes):
        super().__init__()
        self.routes, self.sent = routes, []

    def send(self, request, **kwargs):
        self.sent.append(request)
        status, headers, body = self.routes[request.url]
        raw = urllib3.response.HTTPResponse(body=io.BytesIO(body), headers=headers, status=status,
                                            preload_content=False)
        r = requests.Response()
        r.status_code, r.headers, r.raw = status, CaseInsensitiveDict(headers), raw
        r.url, r.request = request.url, request
        return r

    def close(self):
        pass


def stub_session(routes):
    adapter = StubAdapter(routes)
    s = scraper.SafeSession()
    s.mount("https://", adapter)
    s.mount("http://", adapter)
    return s, adapter


def redirect(location, status=302):
    return (status, {"Location": location}, b"")


def ok(body=OK_BODY, headers=None):
    return (200, {"Content-Type": "application/json", **(headers or {})}, body)


@pytest.fixture
def clean_env(monkeypatch):
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy",
              "NO_PROXY", "no_proxy", "NETRC", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE"):
        monkeypatch.delenv(k, raising=False)


# ---- S2: redirects ---------------------------------------------------------------
@pytest.mark.parametrize("target", [
    "https://evil.test/steal",                       # another host
    "http://boards-api.greenhouse.io/v1/boards/x",   # same host, but not https
    "https://boards-api.greenhouse.io.evil.test/x",  # look-alike host
    "https://boards-api.greenhouse.io:8443/x",       # same host, another port
    "//evil.test/x",                                 # scheme-relative, another host
    "https://127.0.0.1/admin", "https://169.254.169.254/latest/meta-data/",
    "ftp://boards-api.greenhouse.io/x", "file:///etc/passwd",
])
def test_s2_a_redirect_that_leaves_the_host_or_https_is_refused_and_never_sent(clean_env, target):
    s, adapter = stub_session({BOARD: redirect(target)})
    with pytest.raises(scraper.RefusedReply):
        s.get(BOARD, timeout=5)
    assert [r.url for r in adapter.sent] == [BOARD]   # nothing was sent to the new place


def test_s2_a_refused_redirect_is_not_retried(clean_env, monkeypatch):
    sleeps = []
    monkeypatch.setattr(scraper.time, "sleep", sleeps.append)
    s, adapter = stub_session({BOARD: redirect("https://evil.test/x")})
    with pytest.raises(scraper.RefusedReply):
        scraper.get_json(BOARD, s)
    assert len(adapter.sent) == 1 and sleeps == []


@pytest.mark.parametrize("location", [
    "https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true&x=1",
    "https://BOARDS-API.greenhouse.io/moved",
    "/moved", "moved", "//boards-api.greenhouse.io/moved",
])
def test_s2_a_redirect_inside_the_same_host_over_https_still_works(clean_env, location):
    final = requests.Request("GET", urljoin(BOARD, location)).prepare().url   # host in lower case
    s, adapter = stub_session({BOARD: redirect(location, 301), final: ok()})
    assert scraper.get_json(BOARD, s) == {"jobs": []}
    assert len(adapter.sent) == 2


def test_s2_a_chain_of_redirects_is_cut_off(clean_env):
    routes = {f"https://boards-api.greenhouse.io/{i}": redirect(f"/{i + 1}") for i in range(50)}
    routes[BOARD] = redirect("/0")
    s, adapter = stub_session(routes)
    with pytest.raises(scraper.RefusedReply):
        s.get(BOARD, timeout=5)
    assert len(adapter.sent) <= scraper.MAX_REDIRECTS + 1


def test_s2_every_hop_is_checked_not_only_the_first(clean_env):
    mid = "https://boards-api.greenhouse.io/mid"
    s, adapter = stub_session({BOARD: redirect("/mid"), mid: redirect("https://evil.test/x")})
    with pytest.raises(scraper.RefusedReply):
        s.get(BOARD, timeout=5)
    assert [r.url for r in adapter.sent] == [BOARD, mid]


# ---- S2: .netrc ------------------------------------------------------------------
class Recorder(http.server.BaseHTTPRequestHandler):
    seen = []

    def do_GET(self):
        type(self).seen.append((self.path, self.headers.get("Authorization")))
        body = b'{"jobs": []}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


def serve(handler):
    srv = Server(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


@pytest.fixture
def local_server(clean_env, monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    handler = type("H", (Recorder,), {"seen": []})
    srv = serve(handler)
    yield f"http://127.0.0.1:{srv.server_address[1]}", handler
    srv.shutdown()
    srv.server_close()


def test_s2_a_default_netrc_login_is_not_sent(local_server, tmp_path, monkeypatch):
    base, handler = local_server
    netrc = tmp_path / "netrc"
    netrc.write_text("default login bob password hunter2\n")
    netrc.chmod(0o600)
    monkeypatch.setenv("NETRC", str(netrc))
    # Control: plain requests does send it, so the set-up is really exercising .netrc.
    requests.Session().get(base + "/plain", timeout=5)
    assert handler.seen[-1][1] is not None
    scraper.SafeSession().get(base + "/safe", timeout=5)
    assert handler.seen[-1] == ("/safe", None)


def test_s2_no_login_is_sent_after_a_redirect_either(clean_env, tmp_path, monkeypatch):
    netrc = tmp_path / "netrc"
    netrc.write_text("default login bob password hunter2\n")
    netrc.chmod(0o600)
    monkeypatch.setenv("NETRC", str(netrc))
    final = "https://boards-api.greenhouse.io/final"
    s, adapter = stub_session({BOARD: redirect("/final"), final: ok()})
    s.get(BOARD, timeout=5)
    assert all("Authorization" not in r.headers for r in adapter.sent)


# ---- S2: proxy settings keep working -----------------------------------------------
def test_s2_proxy_environment_variables_still_work(clean_env, monkeypatch):
    got = []

    class Proxy(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            got.append(self.path)   # a proxy is sent the full address of the page
            body = b'{"jobs": []}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = serve(Proxy)
    try:
        monkeypatch.setenv("HTTP_PROXY", f"http://127.0.0.1:{srv.server_address[1]}")
        s = scraper.SafeSession()
        assert s.trust_env is True
        assert s.get("http://job-board.invalid/v1/x", timeout=5).json() == {"jobs": []}
        assert got == ["http://job-board.invalid/v1/x"]
    finally:
        srv.shutdown()
        srv.server_close()


# ---- S3: reply size ------------------------------------------------------------------
def gzip_of_zeros(n_bytes):
    comp = zlib.compressobj(wbits=31)
    chunk, out = b"\0" * (1 << 20), []
    for _ in range(n_bytes >> 20):
        out.append(comp.compress(chunk))
    out.append(comp.flush())
    return b"".join(out)


def test_s3_a_small_compressed_reply_that_unpacks_huge_is_refused(clean_env):
    bomb = gzip_of_zeros(scraper.MAX_REPLY_BYTES + (8 << 20))
    assert len(bomb) < 1 << 20   # under 1 MB on the wire
    s, _ = stub_session({BOARD: ok(bomb, {"Content-Encoding": "gzip"})})
    with pytest.raises(scraper.RefusedReply):
        s.get(BOARD, timeout=5)


def test_s3_the_limit_is_on_unpacked_bytes_and_is_exact(clean_env, monkeypatch):
    monkeypatch.setattr(scraper, "MAX_REPLY_BYTES", 1000)
    body = b'{"a": "' + b"x" * 991 + b'"}'
    assert len(body) == 1000
    s, _ = stub_session({BOARD: ok(gzip.compress(body), {"Content-Encoding": "gzip"})})
    assert s.get(BOARD, timeout=5).json() == {"a": "x" * 991}
    s, _ = stub_session({BOARD: ok(gzip.compress(body + b" "), {"Content-Encoding": "gzip"})})
    with pytest.raises(scraper.RefusedReply):
        s.get(BOARD, timeout=5)


def test_s3_a_plain_oversized_reply_is_refused_and_not_retried(clean_env, monkeypatch):
    monkeypatch.setattr(scraper, "MAX_REPLY_BYTES", 100)
    sleeps = []
    monkeypatch.setattr(scraper.time, "sleep", sleeps.append)
    s, adapter = stub_session({BOARD: ok(b" " * 101)})
    with pytest.raises(scraper.RefusedReply):
        scraper.get_json(BOARD, s)
    assert len(adapter.sent) == 1 and sleeps == []


def test_s3_a_normal_reply_is_read_whole_and_gives_json(clean_env):
    payload = {"jobs": [{"title": "x" * 100} for _ in range(5000)]}
    body = json.dumps(payload).encode()
    s, _ = stub_session({BOARD: ok(gzip.compress(body), {"Content-Encoding": "gzip"})})
    r = s.get(BOARD, timeout=5)
    assert r.status_code == 200 and r.json() == payload and r.content == body


def test_s3_limits_leave_generous_room_for_the_biggest_real_boards():
    # Measured on 2026-12-16: the largest of seven big boards was 15.7 MB unpacked, 1.4 s.
    assert scraper.MAX_REPLY_BYTES >= 4 * 16 * 1000 * 1000
    assert scraper.MAX_REQUEST_SECONDS >= 30


# ---- S3: total time ------------------------------------------------------------------
class Drip(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", "1000")
        self.end_headers()
        try:
            for _ in range(1000):   # one byte every 0.1 s: never quiet for long, never finishes
                self.wfile.write(b" ")
                self.wfile.flush()
                time.sleep(0.1)
        except OSError:
            pass

    def log_message(self, *a):
        pass


def test_s3_a_reply_that_trickles_in_is_cut_off_by_the_total_time(clean_env, monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setattr(scraper, "MAX_REQUEST_SECONDS", 1.0)
    srv = serve(Drip)
    try:
        start = time.monotonic()
        with pytest.raises(scraper.FetchFailed):
            scraper.SafeSession().get(f"http://127.0.0.1:{srv.server_address[1]}/", timeout=5)
        assert time.monotonic() - start < 4   # the per-gap timeout (5 s) alone would never fire
    finally:
        srv.shutdown()
        srv.server_close()


def test_s3_total_time_covers_the_redirects_too(clean_env, monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(scraper.time, "monotonic", lambda: clock[0])

    class Slow(StubAdapter):
        def send(self, request, **kw):
            clock[0] += 40   # every hop takes 40 s
            return super().send(request, **kw)

    adapter = Slow({BOARD: redirect("/b"), "https://boards-api.greenhouse.io/b": redirect("/c"),
                    "https://boards-api.greenhouse.io/c": ok()})
    s = scraper.SafeSession()
    s.mount("https://", adapter)
    with pytest.raises(scraper.FetchFailed):
        s.get(BOARD, timeout=5)
    assert len(adapter.sent) == 2   # 60 s allowed: the third hop was never started


# ---- S2/S3: how a refusal shows up for the person running the tool ---------------------
class RefusingSession:
    def get(self, url, **kw):
        raise scraper.RefusedReply("redirected to another host")


def test_refused_reply_becomes_a_clear_note_for_that_company_only():
    name, jobs, note = scraper.scrape_company(
        {"name": "Acme", "ats": "greenhouse", "slug": "acme"}, {}, RefusingSession())
    assert jobs is None and note.startswith(scraper.REFUSED_NOTE) and "another host" in note
    assert scraper.TEMP_NOTE not in note


class GuessRefusedOnGreenhouse:
    """Greenhouse answers every guess with a redirect to another host; Lever has the board."""

    def __init__(self):
        self.calls = []

    def get(self, url, **kw):
        self.calls.append(url)
        if "greenhouse" in url:
            raise scraper.RefusedReply("redirected to another host")
        if "api.lever.co/v0/postings/acme" in url:
            return Resp(200, [{"text": "Lever Engineer", "hostedUrl": "https://lv/1", "categories": {}}])
        return Resp(404)


def test_l4_a_refused_redirect_on_a_guess_means_not_here_and_discovery_goes_on():
    cache, sess = {}, GuessRefusedOnGreenhouse()
    name, jobs, note = scraper.scrape_company({"name": "Acme"}, cache, sess)
    assert jobs and jobs[0].source == "lever" and "lever:acme" in note
    assert cache == {"Acme": {"ats": "lever", "slug": "acme"}}   # found on the next system


def test_l4_if_nothing_is_found_the_refusal_is_mentioned_but_is_not_an_error():
    sess = RefusingSession()
    _, jobs, note = scraper.scrape_company({"name": "Ghost"}, {}, sess)
    assert jobs is None and note.startswith(scraper.MISSING_NOTE)
    assert "refused" in note and not scraper.is_error_note(note)


def test_l4_an_empty_board_elsewhere_keeps_its_own_note_and_mentions_the_refusal():
    class S:
        def get(self, url, **kw):
            if "greenhouse" in url:
                raise scraper.RefusedReply("redirected to another host")
            if "ashbyhq" in url and "ghost" in url:
                return Resp(200, {"jobs": []})
            return Resp(404)
    _, jobs, note = scraper.scrape_company({"name": "Ghost"}, {}, S())
    assert jobs is None and note.startswith(scraper.EMPTY_NOTE) and "refused" in note


def test_l4_a_temporary_failure_still_ends_the_search(monkeypatch):
    monkeypatch.setattr(scraper.time, "sleep", lambda s: None)
    class S:
        def get(self, url, **kw):
            raise requests.ConnectionError("down")
    _, jobs, note = scraper.scrape_company({"name": "Ghost"}, {}, S())
    assert jobs is None and note.startswith(scraper.TEMP_NOTE)


def test_l4_a_pinned_board_that_is_refused_is_still_a_problem():
    _, jobs, note = scraper.scrape_company(
        {"name": "Acme", "ats": "greenhouse", "slug": "acme"}, {}, RefusingSession())
    assert jobs is None and note.startswith(scraper.REFUSED_NOTE) and scraper.is_error_note(note)


def test_refusal_of_a_saved_board_is_reported_the_same_way():
    cache = {"Acme": {"ats": "greenhouse", "slug": "acme"}}
    _, jobs, note = scraper.scrape_company({"name": "Acme"}, cache, RefusingSession())
    assert jobs is None and note.startswith(scraper.REFUSED_NOTE)
    assert cache == {"Acme": {"ats": "greenhouse", "slug": "acme"}}   # the saved board is kept


def test_one_refused_company_does_not_crash_the_run_and_has_its_own_line(world, monkeypatch, capsys):
    class Mixed:
        def get(self, url, **kw):
            if "evilco" in url:
                raise scraper.RefusedReply("redirected to another host")
            return Resp(200, {"jobs": [gh_job("Good Engineer", 1)]})

    use_session(monkeypatch, Mixed())
    args = write_settings(world, "companies:\n  - {name: Evil, ats: greenhouse, slug: evilco}\n"
                                 "  - {name: Fine, ats: greenhouse, slug: fine}\n")
    assert scraper.main(args) == 0
    out = capsys.readouterr().out
    assert "✗ Evil: reply refused" in out and "another host" in out
    assert re.search(r"1 company had a reply the tool refused[^\n]*:\n  Evil\n", out)
    assert read_csv(world / "out" / "jobs.csv")[0]["title"] == "Good Engineer"


def test_run_makes_its_session_with_make_session(world, monkeypatch):
    assert isinstance(scraper.make_session(), scraper.SafeSession)
    made = []
    monkeypatch.setattr(scraper, "make_session",
                        lambda: made.append(1) or FakeSession({GH + "acme": {"jobs": []}}))
    scraper.run([{"name": "Acme", "ats": "greenhouse", "slug": "acme"}], SHIPPED, quiet=True)
    assert made == [1]


# --------------------------------------------------------------------------
# C2: no board readable because of errors -> keep the last good files, exit 1
# --------------------------------------------------------------------------
def _seed_last_good_run(world):
    (world / "out").mkdir()
    (world / "state").mkdir()
    files = {"out/report.html": "<html>last good report</html>", "out/jobs.csv": "title\nlast good\n",
             "state/seen.json": '{"old": "2026-12-01"}', "state/ats_cache.json": '{"X": 1}'}
    for rel, content in files.items():
        (world / rel).write_text(content)
    return files


def _unchanged(world, files):
    return all((world / rel).read_text() == content for rel, content in files.items())


class AllBroken:
    def __init__(self, error):
        self.error = error

    def get(self, url, **kw):
        raise self.error


@pytest.mark.parametrize("error", [
    requests.ConnectionError("down"),   # temporary error
    scraper.RefusedReply("redirected to another host"),
])
def test_c2_all_boards_failing_with_errors_keeps_the_last_report_and_exits_1(
        world, monkeypatch, capsys, error):
    files = _seed_last_good_run(world)
    use_session(monkeypatch, AllBroken(error))
    args = write_settings(world, "companies:\n  - {name: A, ats: greenhouse, slug: a}\n"
                                 "  - {name: B, ats: greenhouse, slug: b}\n")
    assert scraper.main(args) == 1
    assert _unchanged(world, files)
    err = capsys.readouterr().err.strip().splitlines()
    assert len(err) == 1 and "kept" in err[0] and "report" in err[0]
    assert "Traceback" not in err[0]


def test_c2_the_error_line_does_not_carry_company_text(world, monkeypatch, capsys):
    _seed_last_good_run(world)
    use_session(monkeypatch, AllBroken(requests.ConnectionError("down")))
    args = write_settings(world, 'companies:\n  - {name: "Evil\\n::error::x", ats: greenhouse, slug: a}\n')
    scraper.main(args)
    assert "::error::" not in capsys.readouterr().err


def test_c2_all_boards_failing_with_no_earlier_report_writes_nothing_and_exits_1(
        world, monkeypatch):
    use_session(monkeypatch, AllBroken(requests.ConnectionError("down")))
    args = write_settings(world, "companies:\n  - {name: A, ats: greenhouse, slug: a}\n")
    assert scraper.main(args) == 1
    assert not (world / "out" / "report.html").exists()


def test_c2_companies_with_simply_no_public_board_keep_todays_behaviour(world, monkeypatch, capsys):
    _seed_last_good_run(world)
    use_session(monkeypatch, FakeSession({}))   # every board is a clean 404, no errors
    args = write_settings(world, "companies:\n  - {name: Ghost}\n")
    assert scraper.main(args) == 0
    assert "last good report" not in (world / "out" / "report.html").read_text()
    assert capsys.readouterr().err == ""


def test_c2_a_pinned_board_that_is_not_found_is_not_an_error(world, monkeypatch):
    use_session(monkeypatch, FakeSession({}))
    args = write_settings(world, "companies:\n  - {name: A, ats: greenhouse, slug: gone}\n")
    assert scraper.main(args) == 0


def test_c2_one_readable_board_among_failures_still_writes_the_reports(world, monkeypatch):
    class Mixed:
        def get(self, url, **kw):
            if "bad" in url:
                raise requests.ConnectionError("down")
            return Resp(200, {"jobs": [gh_job("Good Engineer", 1)]})

    use_session(monkeypatch, Mixed())
    args = write_settings(world, "companies:\n  - {name: Bad, ats: greenhouse, slug: bad}\n"
                                 "  - {name: Fine, ats: greenhouse, slug: fine}\n")
    assert scraper.main(args) == 0
    assert read_csv(world / "out" / "jobs.csv")[0]["title"] == "Good Engineer"


def test_c2_the_daily_workflow_does_not_publish_when_the_scan_fails():
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "daily.yml").read_text())
    scan, publish = wf["jobs"]["scan"], wf["jobs"]["publish"]
    assert publish["needs"] == "scan" or publish["needs"] == ["scan"]
    # publish has no condition that lets it run after a failed scan (always() / failure())
    assert "always" not in str(publish.get("if", "")) and "failure" not in str(publish.get("if", ""))
    steps = scan["steps"]
    run_idx = next(i for i, s in enumerate(steps) if s.get("run") == "python scraper.py")
    assert not steps[run_idx].get("continue-on-error")
    # no later scan step can run after the failed scan step and hand a bundle on
    for s in steps[run_idx + 1:]:
        assert "always" not in str(s.get("if", "")) and "failure" not in str(s.get("if", ""))
        assert not s.get("continue-on-error")


# --------------------------------------------------------------------------
# C3: "Remote" with no place is kept; a named place is judged on its own
# --------------------------------------------------------------------------
def loc_ok(location, remote=None, **cfg_over):
    if remote is None:
        remote = "remote" in location.lower()   # what the Greenhouse reader does
    job = scraper.Job("Acme", "Engineer", location, "https://x/1", "greenhouse", remote=remote)
    return scraper.location_ok(job, {**SHIPPED, **cfg_over})


@pytest.mark.parametrize("location", [
    "Remote", "Remote (UK)", "London or New York", "London, UK; Sydney, Australia",
    "Cardiff, Wales", "Remote, Full-time", "London", "South Wales", "Remote - UK or Brazil",
    "UK / Remote", "Remote - Europe", "New York / London",
])
def test_c3_still_kept_with_the_shipped_settings(location):
    assert loc_ok(location)


@pytest.mark.parametrize("location", [
    "Remote - Brazil", "Sydney, New South Wales, Australia", "Remote, Germany",
    "Remote / Brazil", "Remote - US", "Sydney, Australia", "New York", "Remote - Brazil; Remote - Chile",
])
def test_c3_now_left_out_with_the_shipped_settings(location):
    assert not loc_ok(location)


def test_c3_the_remote_fallback_still_needs_the_setting_to_be_on():
    assert loc_ok("Remote", accept_unspecified_remote=True)
    assert not loc_ok("Remote", accept_unspecified_remote=False)


@pytest.mark.parametrize("location", ["Hybrid", "Anywhere", "", "Worldwide", "Remote, Full-time"])
def test_c3_no_place_named_follows_the_remote_flag(location):
    assert loc_ok(location, remote=True)
    assert not loc_ok(location, remote=False) or "remote" in location.lower()


def test_c3_each_listed_place_is_judged_separately():
    cfg = {"include_locations": ["london"], "exclude_locations": ["paris"],
           "accept_unspecified_remote": True}
    job = lambda loc: scraper.Job("A", "T", loc, "u", "s", remote=True)   # noqa: E731
    assert scraper.location_ok(job("Paris; London"), cfg)
    assert scraper.location_ok(job("Paris or London"), cfg)
    assert not scraper.location_ok(job("Paris"), cfg)
    assert not scraper.location_ok(job("Remote - Paris"), cfg)
    assert not scraper.location_ok(job("Paris / Berlin"), cfg)   # Berlin is a named place too


def test_c3_an_excluded_phrase_hides_the_included_word_inside_it():
    cfg = {"include_locations": ["wales"], "exclude_locations": ["new south wales"],
           "accept_unspecified_remote": True}
    j = lambda loc: scraper.Job("A", "T", loc, "u", "s")   # noqa: E731
    assert not scraper.location_ok(j("Sydney, New South Wales"), cfg)
    assert scraper.location_ok(j("Cardiff, Wales"), cfg)
    assert scraper.location_ok(j("Newport, South Wales"), cfg)


def test_c3_shipped_exclude_list_names_new_south_wales():
    assert "new south wales" in SHIPPED["exclude_locations"]


# --------------------------------------------------------------------------
# C4: a missing settings key is reported at the start, before the scan
# --------------------------------------------------------------------------
class NoNetwork:
    calls = 0

    def get(self, url, **kw):
        type(self).calls += 1
        raise AssertionError("the scan must not start")


def _shipped_without(world, monkeypatch, *keys):
    data = {k: v for k, v in SHIPPED.items() if k not in keys}
    cfg = world / "shipped.yaml"
    cfg.write_text(yaml.safe_dump(data))
    comps = world / "companies.yaml"
    comps.write_text("companies:\n  - {name: A, ats: greenhouse, slug: a}\n")
    monkeypatch.setattr(scraper, "CONFIG_FILE", cfg)
    monkeypatch.setattr(scraper, "COMPANIES_FILE", comps)
    return cfg


@pytest.mark.parametrize("key", ["title_bonus", "stack", "seniority_bonus", "home_locations",
                                 "include_locations", "exclude_locations", "weights"])
def test_c4_a_missing_key_is_reported_before_the_scan(world, monkeypatch, capsys, key):
    cfg = _shipped_without(world, monkeypatch, key)
    use_session(monkeypatch, NoNetwork())
    NoNetwork.calls = 0
    assert scraper.main([]) == 1
    cap = capsys.readouterr()
    assert NoNetwork.calls == 0 and "Scanning" not in cap.out
    lines = cap.err.strip().splitlines()
    assert len(lines) == 1 and cfg.name in lines[0] and f"'{key}'" in lines[0]
    assert "KeyError" not in cap.err and not (world / "out").exists()


def test_c4_all_missing_keys_are_named_in_one_line(world, monkeypatch, capsys):
    _shipped_without(world, monkeypatch, "title_bonus", "stack")
    use_session(monkeypatch, NoNetwork())
    assert scraper.main([]) == 1
    err = capsys.readouterr().err
    assert "'title_bonus'" in err and "'stack'" in err and len(err.strip().splitlines()) == 1


def test_c4_a_partial_config_file_falls_back_to_the_shipped_settings(world, monkeypatch):
    use_session(monkeypatch, FakeSession({GH + "a": {"jobs": [gh_job("Good Engineer", 1)]}}))
    part = world / "mine.yaml"
    part.write_text("positions: [engineer]\n")   # no stack, weights, locations ...
    comps = world / "c.yaml"
    comps.write_text("companies:\n  - {name: A, ats: greenhouse, slug: a}\n")
    assert scraper.main(["--config", str(part), "--companies", str(comps)]) == 0


def test_c4_an_empty_list_is_not_a_missing_key(world, monkeypatch):
    use_session(monkeypatch, FakeSession({GH + "a": {"jobs": [gh_job("Good Engineer", 1)]}}))
    part = world / "mine.yaml"
    part.write_text("positions: [engineer]\ntitle_bonus:\nstack: []\n")
    comps = world / "c.yaml"
    comps.write_text("companies:\n  - {name: A, ats: greenhouse, slug: a}\n")
    assert scraper.main(["--config", str(part), "--companies", str(comps)]) == 0


def test_c4_the_shipped_file_itself_is_complete():
    assert scraper.missing_settings(SHIPPED) == []


# --------------------------------------------------------------------------
# C5: accented letters are converted, not dropped, when guessing a board name
# --------------------------------------------------------------------------
@pytest.mark.parametrize("name,expected", [
    ("Zoë", "zoe"), ("Café Society", "cafesociety"), ("Müller & Söhne", "mullerandsohne"),
    ("Søren", "soren"), ("Łódź Labs", "lodzlabs"), ("Straße", "strasse"), ("Ærø", "aero"),
    ("Œuvre", "oeuvre"), ("Đorđe", "dorde"), ("Þór", "thor"), ("Ñandú", "nandu"),
    ("İstanbul", "istanbul"), ("Ħal", "hal"), ("Plain Co", "plainco"),
    ("école", "ecole"),   # an "e" followed by a separate accent mark
])
def test_c5_accented_letters_are_converted_in_the_first_guess(name, expected):
    assert scraper.slug_candidates(name, [])[0] == expected


def test_c5_both_guesses_are_converted_and_extra_slugs_are_kept():
    assert scraper.slug_candidates("Zoë Labs", ["zoe-co"]) == ["zoe-co", "zoelabs", "zoe-labs"]


def test_c5_letters_with_no_latin_form_are_still_dropped_not_crashing():
    assert scraper.slug_candidates("日本 Co", [])[0] == "co"
    assert scraper.slug_candidates("日本", []) == []


# --------------------------------------------------------------------------
# C6: Greenhouse "Posted" is the first publication date when the board gives one
# --------------------------------------------------------------------------
def _gh_posted(**fields):
    s = FakeSession({GH + "acme": {"jobs": [gh_job("Engineer", 1, **fields)]}})
    return scraper.fetch_greenhouse("acme", "Acme", "", s)[0].posted


def test_c6_first_published_wins_when_present():
    assert _gh_posted(first_published="2026-03-02T09:00:00-05:00",
                      updated_at="2026-12-01T10:00:00-05:00") == "2026-03-02"


@pytest.mark.parametrize("bad", [None, "", "yesterday", "2026-13-45", 5, [], {}, "2026"])
def test_c6_an_unusable_first_published_falls_back_to_updated_at(bad):
    assert _gh_posted(first_published=bad, updated_at="2026-12-01T10:00:00-05:00") == "2026-12-01"


def test_c6_without_first_published_it_is_updated_at_as_before():
    assert _gh_posted(updated_at="2026-12-01T10:00:00-05:00") == "2026-12-01"


def test_c6_with_neither_it_is_empty():
    assert _gh_posted(updated_at=None) == ""


# --------------------------------------------------------------------------
# P2, P5: the README is right about privacy
# --------------------------------------------------------------------------
README = (ROOT / "README.md").read_text(encoding="utf-8")
HOSTING = README.split("## Hosting: your own server or GitHub")[1].split("## Updating the pinned packages")[0]
FLAT = " ".join(HOSTING.split())


def test_p5_the_readme_no_longer_says_nothing_leaves_the_machine():
    assert "Nothing leaves your machine" not in README
    assert "never leave your machine" not in README


def test_p5_it_says_results_stay_and_company_names_go_to_the_job_boards():
    option1 = " ".join(HOSTING.split("### Option 1")[1].split("### Option 2")[0].split())
    assert "results stay on your machine" in option1.lower()
    assert "company names" in option1 and "job boards" in option1
    table = HOSTING.split("### Option 1")[0]
    row = next(l for l in table.splitlines() if l.startswith("| Privacy"))
    assert "company names" in row and "never leave" not in row


def test_p2_it_says_pages_sites_are_public_even_from_a_private_repository():
    assert "Pages site is public even when" in FLAT or "Pages sites are public even when" in FLAT
    table_row = next(l for l in HOSTING.splitlines() if l.startswith("| Read the report"))
    assert "public" in table_row


def test_p2_it_says_a_fork_of_a_public_repository_is_public_and_stays_so():
    assert "fork of a public repository is public" in FLAT
    assert "cannot be made private" in FLAT or "cannot change that" in FLAT


def test_p2_it_tells_how_to_keep_a_search_private():
    assert "new private repository" in FLAT and "not a fork" in FLAT
    assert "Option 1" in FLAT.split("new private repository")[1]
    assert "Pages off" in FLAT or "leave Pages off" in FLAT


def test_p2_the_old_advice_is_gone():
    assert "use a private repo or Option 1" not in README
    assert "stay private. Pick GitHub if you want it to run" not in " ".join(README.split())


# --------------------------------------------------------------------------
# L1: common remote wordings that name no place are still kept (C3 regression)
# --------------------------------------------------------------------------
@pytest.mark.parametrize("location", [
    "Fully Remote", "100% Remote", "Remote-first", "Remote only", "Remote (Flexible)",
    "Work from home", "Home based / Remote", "Remote, Multiple Locations", "Remote position",
    "Remote, Permanent", "In-office / Remote",
    # more working-mode, contract-type and "several locations" wordings
    "Remote - Fixed term", "Remote, Contract", "Remote (Part-time)", "Remote / Hybrid",
    "Work From Home (WFH)", "Home-based", "Remote, Various Locations", "Remote - Several locations",
    "Fully distributed", "Remote worldwide", "Remote - Global", "Virtual", "On-site / Remote",
    "Remote, Temporary", "Remote Freelance", "100% remote position", "REMOTE", " remote ",
])
def test_l1_remote_wordings_that_name_no_place_are_kept(location):
    assert loc_ok(location, remote=True)
    if "remote" in location.lower():
        assert loc_ok(location)   # with the flag the Greenhouse reader would set


@pytest.mark.parametrize("location", [
    "Remote - Brazil", "Remote, Germany", "Sydney, New South Wales, Australia",
    "Fully Remote - Brazil", "Remote, Multiple Locations; Berlin", "Remote - Leeds",
    "Remote (Tokyo)", "Remote, Texas", "Work from home - Chile", "Remote Permanent Madrid",
])
def test_l1_a_named_place_that_is_not_listed_is_still_left_out(location):
    assert not loc_ok(location, remote=True)


def test_l1_unknown_words_are_treated_as_a_place_so_the_role_is_left_out():
    assert not loc_ok("Remote, Zorkland", remote=True)
    assert not loc_ok("Remote, Gibberish Wording", remote=True)


def test_l1_the_list_of_words_is_one_plain_tuple_that_is_easy_to_extend():
    assert isinstance(scraper.NO_PLACE_WORDS, tuple) and "remote" in scraper.NO_PLACE_WORDS
    assert all(w == w.lower() and w.strip() == w for w in scraper.NO_PLACE_WORDS)


def test_l1_a_word_added_to_the_list_stops_counting_as_a_place(monkeypatch):
    assert not loc_ok("Remote, Zorkland", remote=True)
    monkeypatch.setattr(scraper, "NO_PLACE_WORDS", scraper.NO_PLACE_WORDS + ("zorkland",))
    assert loc_ok("Remote, Zorkland", remote=True)


# --------------------------------------------------------------------------
# L2: Northern Ireland is part of the UK
# --------------------------------------------------------------------------
@pytest.mark.parametrize("location", ["Remote - Northern Ireland", "Belfast, Northern Ireland",
                                      "Northern Ireland"])
def test_l2_northern_ireland_is_kept(location):
    assert loc_ok(location)


@pytest.mark.parametrize("location", ["Dublin, Ireland", "Ireland", "Remote - Ireland", "Cork, Ireland"])
def test_l2_the_republic_of_ireland_is_still_left_out(location):
    assert not loc_ok(location)


def test_l2_shipped_include_list_has_northern_ireland_beside_the_other_nations():
    inc = SHIPPED["include_locations"]
    assert all(n in inc for n in ("england", "scotland", "wales", "northern ireland"))


@pytest.mark.parametrize("location", ["Great Britain", "Remote - Great Britain", "Remote, Great Britain",
                                      "Cardiff, Great Britain", "GREAT BRITAIN"])
def test_great_britain_is_kept(location):
    assert loc_ok(location)


def test_shipped_include_list_has_great_britain_beside_the_united_kingdom():
    inc = SHIPPED["include_locations"]
    assert "great britain" in inc and "united kingdom" in inc


def test_l2_the_readme_says_a_remote_role_with_an_unlisted_town_is_left_out():
    flat = " ".join(README.split())
    assert '"Remote - Leeds"' in flat and "include_locations" in flat.split('"Remote - Leeds"')[1][:200]
