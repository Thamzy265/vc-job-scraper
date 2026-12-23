"""Independent edge tests for M1-12: the "no old profile words" check over tracked files.

No old word appears here. The check is exercised with a harmless made-up word placed in a temporary
word list that OLD_PROFILE_WORDS_FILE points to (D9: the real list is a git-ignored local file).
The last section checks title matching for positions with made-up names.
"""
import dataclasses
import importlib.util
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml

HERE = Path(__file__).resolve().parent
CHECK_FILE = HERE / "test_no_old_profile.py"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, CHECK_FILE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


chk = _load("old_profile_check")

sys.path.insert(0, str(HERE.parent))
import scraper  # noqa: E402

FAKE = "zebrafish"  # harmless stand-in word


@pytest.fixture(autouse=True)
def fake_list(monkeypatch, tmp_path_factory):
    path = tmp_path_factory.mktemp("words") / "words.txt"
    path.write_text(f"# made-up words\n{FAKE}\n")
    monkeypatch.setenv(chk.ENV_VAR, str(path))


@pytest.fixture
def real_list(monkeypatch):
    """Point the check at the real local list again; skip when this machine has none."""
    monkeypatch.delenv(chk.ENV_VAR, raising=False)
    if not (HERE.parent / chk.DEFAULT_LIST).is_file():
        pytest.skip("local word list absent: create it before release (docs/release.md)")


def _repo(tmp_path, monkeypatch, files):
    """A throwaway git repo (inside tmp) with `files` tracked; the check is pointed at it."""
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    for name, data in files.items():
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else data.encode())
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    monkeypatch.setattr(chk, "ROOT", tmp_path)
    return tmp_path


# ---- the helper itself ----------------------------------------------------
@pytest.mark.parametrize("line", [
    FAKE, FAKE.upper(), FAKE.title(), "ZeBrAfIsH",
    f"{FAKE},", f"({FAKE})", f"{FAKE}.", f'"{FAKE}"', f"[{FAKE}]", f"{FAKE};", f"{FAKE}:",
    f"- {FAKE}", f"{FAKE} at start", f"at end {FAKE}", f"\t{FAKE}\t",
    f"a/{FAKE}/b", f"a-{FAKE}-b", f"a_{FAKE}_b", f"<b>{FAKE}</b>", f"key: {FAKE}", f"`{FAKE}`",
    f"**{FAKE}**", f"# {FAKE} heading", f"x = '{FAKE}'  # note", f"&amp;{FAKE}",
    "." + FAKE, f"Use .{FAKE.upper()} now", f"x {FAKE}",
])
def test_word_is_caught_in_context(line):
    assert chk.has_old_profile_word(line)


@pytest.mark.parametrize("line", ["", "   ", "zebra fish", "zebra-fish", "zebrafis", "nothing here", "fish zebra"])
def test_ordinary_lines_are_not_flagged(line):
    assert not chk.has_old_profile_word(line)


def test_no_hash_or_salt_is_left_in_the_check():
    assert not any(hasattr(chk, n) for n in ("OLD_PROFILE_HASHES", "SALT", "_hash"))


def test_real_local_list_is_non_empty_and_has_no_duplicates(real_list):
    # Count first: an assertion on the words themselves would print them when it fails.
    count, distinct = (lambda words: (len(words), len(set(words))))(_load("fresh").read_word_list(HERE.parent / chk.DEFAULT_LIST))
    assert count and count == distinct


# ---- file handling ----------------------------------------------------------
@pytest.mark.parametrize("name", ["a.md", "b.yaml", "c.py", "d.html", "e.csv", "f.txt", "g", "dir/h.yml"])
def test_hit_is_reported_for_each_file_type_as_file_and_line(tmp_path, monkeypatch, name):
    _repo(tmp_path, monkeypatch, {name: f"ok\nok\nsay {FAKE}\nok\n"})
    assert chk.old_profile_hits() == [f"{name}:3"]


def test_hit_report_is_file_and_line_only(tmp_path, monkeypatch):
    _repo(tmp_path, monkeypatch, {"notes.md": f"intro\nsecret {FAKE} here\n"})
    hits = chk.old_profile_hits()
    assert hits == ["notes.md:2"] and all(FAKE not in h for h in hits)


def test_failure_message_of_the_real_test_names_location_not_word(tmp_path, monkeypatch):
    _repo(tmp_path, monkeypatch, {"notes.md": f"line1\n{FAKE}\n"})
    with pytest.raises(AssertionError) as exc:
        chk.test_no_tracked_file_has_an_old_profile_word()
    assert "notes.md:2" in str(exc.value) and FAKE not in str(exc.value)


def test_every_hit_line_is_listed_in_order(tmp_path, monkeypatch):
    _repo(tmp_path, monkeypatch, {"a.md": f"{FAKE}\nx\n{FAKE}\n", "b.md": f"x {FAKE}"})
    assert chk.old_profile_hits() == ["a.md:1", "a.md:3", "b.md:1"]


def test_no_trailing_newline_and_crlf_endings(tmp_path, monkeypatch):
    _repo(tmp_path, monkeypatch, {"a.txt": f"x\r\n{FAKE}\r\ny".encode(), "b.txt": f"x\n{FAKE}".encode()})
    assert chk.old_profile_hits() == ["a.txt:2", "b.txt:2"]


def test_binary_file_with_nul_is_skipped_even_when_it_holds_the_word(tmp_path, monkeypatch):
    _repo(tmp_path, monkeypatch, {"x.png": b"\x89PNG\0\0" + FAKE.encode(), "ok.md": "fine"})
    assert chk.old_profile_hits() == []


def test_tracked_file_deleted_in_working_tree_is_ignored(tmp_path, monkeypatch):
    _repo(tmp_path, monkeypatch, {"gone.md": FAKE, "kept.md": "fine"})
    (tmp_path / "gone.md").unlink()
    assert "gone.md" in chk.tracked_files()
    assert chk.old_profile_hits() == []


def test_missing_path_and_directory_path_do_not_crash(tmp_path, monkeypatch):
    _repo(tmp_path, monkeypatch, {"a.md": FAKE})
    assert chk.old_profile_hits(["no/such/file.md", "."]) == []


def test_non_utf8_text_does_not_crash_and_still_finds_the_word(tmp_path, monkeypatch):
    _repo(tmp_path, monkeypatch, {"l1.txt": b"caf\xe9 \xff\xfe " + FAKE.encode() + b"\n", "l2.txt": b"\xc3\x28 ok\n"})
    assert chk.old_profile_hits() == ["l1.txt:1"]


def test_empty_file_and_blank_lines(tmp_path, monkeypatch):
    _repo(tmp_path, monkeypatch, {"e.md": b"", "b.md": b"\n\n\n"})
    assert chk.old_profile_hits() == []


def test_tracked_names_with_spaces_and_unicode_are_handled(tmp_path, monkeypatch):
    _repo(tmp_path, monkeypatch, {"my notes/café file.md": f"{FAKE}\n"})
    assert chk.old_profile_hits() == ["my notes/café file.md:1"]


def test_scans_sixty_thousand_lines_quickly(tmp_path, monkeypatch):
    body = "Software Engineer, London, Python and Django role\n" * 20000
    _repo(tmp_path, monkeypatch, {f"f{i}.md": body for i in range(3)})
    start = time.perf_counter()
    assert chk.old_profile_hits() == []
    assert time.perf_counter() - start < 5


def test_real_tracked_tree_is_clean_with_the_real_list(real_list):
    assert _load("fresh2").old_profile_hits() == []


def test_the_check_files_do_not_trip_on_themselves(real_list):
    fresh = _load("fresh3")
    assert fresh.old_profile_hits(["tests/test_no_old_profile.py", "tests/test_no_old_profile_edges.py"]) == []


# ---- known limits (strict xfail: they flip loudly if someone fixes them) ----------------------
@pytest.mark.xfail(strict=True, reason="Known limit: a word glued into a longer word is not split, so it is not caught.")
def test_limit_word_glued_into_a_longer_word_is_caught():
    assert chk.has_old_profile_word(f"my{FAKE}shop")


def test_a_symbol_entry_is_caught_straight_after_a_name(tmp_path):
    only_symbol = tmp_path / "s.txt"
    only_symbol.write_text("+" + FAKE + "\n")
    assert chk.has_old_profile_word(f"we use quokkaland+{FAKE}", chk.load_words(only_symbol))


@pytest.mark.xfail(strict=True, reason="Known limit: UTF-16 text contains NUL bytes, so it is treated as binary and skipped.")
def test_limit_utf16_text_file_is_scanned(tmp_path, monkeypatch):
    _repo(tmp_path, monkeypatch, {"u.txt": f"hello {FAKE}\n".encode("utf-16")})
    assert chk.old_profile_hits() == ["u.txt:1"]


@pytest.mark.xfail(strict=True, reason="Known limit: a zero-width space inside the word hides it from the tokenizer.")
def test_limit_zero_width_space_inside_word_is_caught():
    assert chk.has_old_profile_word(FAKE[:4] + "​" + FAKE[4:])


@pytest.mark.xfail(strict=True, reason="Known limit: str.splitlines also splits on U+2028 and form feed, so reported line numbers can differ from an editor's.")
def test_limit_line_numbers_match_editor_lines(tmp_path, monkeypatch):
    _repo(tmp_path, monkeypatch, {"a.md": f"one two\n{FAKE}\n"})
    assert chk.old_profile_hits() == ["a.md:2"]


# ---- title matching for positions with made-up names -------------------------------------------
BASE_CFG = yaml.safe_load((Path(scraper.ROOT) / "config.yaml").read_text())


def _job(title, i):
    vals = {}
    for f in dataclasses.fields(scraper.Job):
        if f.default is not dataclasses.MISSING:
            vals[f.name] = f.default
        elif f.default_factory is not dataclasses.MISSING:
            vals[f.name] = f.default_factory()
        else:
            vals[f.name] = ""
    vals.update(title=title, url=f"https://gh/{i}")
    return scraper.Job(**vals)


def _kept(titles, positions):
    cfg = {**BASE_CFG, "min_score": 0, "positions": positions}
    return {t for i, t in enumerate(titles) if scraper.title_ok(_job(t, i), cfg)}


def test_symbol_prefixed_position_needs_the_symbol():
    assert _kept(["#Quokka Developer", "Quokka Developer", "Senior #Quokka Dev", "x#Quokka Developer"], ["#quokka"]) == {
        "#Quokka Developer", "Senior #Quokka Dev"}


def test_plain_position_matches_with_or_without_a_symbol():
    assert _kept(["#Quokka Developer", "Quokka Developer", "Xquokka Developer"], ["quokka"]) == {"#Quokka Developer", "Quokka Developer"}


def test_symbol_prefixed_position_survives_comma_splitting():
    assert scraper.parse_positions(["#quokka, c++"]) == ["#quokka", "c++"]


# ==== second-round attack on the literal matcher and the list reader (M1-12 re-test) ==============
# Made-up words only. A finding id (T2-n) names the bug a test reproduces. T2-1 to T2-5 and the round-3
# findings T3-1 and T3-2 are fixed and now plain tests.
def _list_bytes(tmp_path, raw: bytes):
    p = tmp_path / "raw-words.txt"
    p.write_bytes(raw)
    return p


def _list_problems(raw: bytes):
    """Line numbers (never the text) of list content that would make an entry silently dead.

    Test helper used on the real local list at release time: bytes that are not strict UTF-8 (the reader now
    fails on those too; this names the line), NUL, a byte-order mark anywhere but the very start (the reader drops
    one at the start), invisible or format characters, a non-breaking or other odd space inside an entry, and
    text that is not in composed (NFC) form. A leading byte-order mark and a letter whose lower case is longer (the
    dotted capital I) are fine: the reader handles both.
    """
    import unicodedata
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return ["not valid UTF-8 (re-save the list as UTF-8)"]
    problems = []
    for n, line in enumerate(text.splitlines(), 1):
        body = line.strip()
        if not body or body.startswith("#"):
            continue
        if any(unicodedata.category(ch) in {"Cc", "Cf", "Zl", "Zp"} or (unicodedata.category(ch) == "Zs" and ch != " ")
               for ch in body):
            problems.append(f"line {n}: invisible, control or odd-space character")
        if unicodedata.normalize("NFC", body) != body:
            problems.append(f"line {n}: not in composed (NFC) form")
    return problems


def test_list_problem_helper_flags_each_kind_of_dead_entry_by_line_number_only():
    assert _list_problems(f"# ok\n{FAKE}\nquokka fish\n".encode()) == []
    assert _list_problems(b"\xef\xbb\xbf" + FAKE.encode()) == []  # a leading mark is dropped by the reader
    assert _list_problems(f"{FAKE}\n\ufeffquokka\n".encode()) == ["line 2: invisible, control or odd-space character"]
    assert _list_problems(f"{FAKE}\nquokka\0\n".encode()) == ["line 2: invisible, control or odd-space character"]
    assert _list_problems("quokka\n".encode("utf-16")) and _list_problems(b"caf\xe9\n")
    assert _list_problems(f"{FAKE}\nquokka​\n".encode()) == ["line 2: invisible, control or odd-space character"]
    assert _list_problems(f"{FAKE}\nquokka fish\n".encode()) == ["line 2: invisible, control or odd-space character"]
    assert _list_problems("café\n".encode()) == ["line 1: not in composed (NFC) form"]
    assert _list_problems("İstanbul\n".encode()) == []  # the reader keeps this letter matchable
    assert all(FAKE not in p and "quokka" not in p for p in _list_problems(f"x\n{FAKE}​\n".encode()))


def test_real_local_list_has_no_dead_entry(real_list):
    """Release guard: every byte of the real list must be plain UTF-8 text that the matcher can really match."""
    # The bytes stay out of the assertion and out of the local variables: pytest prints both when it fails.
    problems = _list_problems((HERE.parent / chk.DEFAULT_LIST).read_bytes())
    assert not problems, "; ".join(problems)


# -- list reading: regression locks ------------------------------------------------------------
@pytest.mark.parametrize("raw", [b"", b"\n\n", b"   \n\t\n", b"# only\n# comments\n", b"#\n  # x\n"])
def test_a_list_with_no_entry_makes_the_real_check_fail_not_pass_or_skip(tmp_path, monkeypatch, raw):
    """Locks: an empty, blank or comment-only list must be a red run (an assertion), never green and never a skip."""
    (tmp_path / "lists").mkdir()
    monkeypatch.setenv(chk.ENV_VAR, str(_list_bytes(tmp_path / "lists", raw)))
    (tmp_path / "repo").mkdir()
    _repo(tmp_path / "repo", monkeypatch, {"a.md": "fine"})
    with pytest.raises(AssertionError) as exc:
        chk.test_no_tracked_file_has_an_old_profile_word()
    assert "no words" in str(exc.value)


def test_a_list_path_that_is_a_directory_fails_and_does_not_skip(tmp_path, monkeypatch):
    """Lead's decision (2026-12-16): only an absent list skips; an env var that names a directory is a red run."""
    monkeypatch.setenv(chk.ENV_VAR, str(tmp_path))
    with pytest.raises(AssertionError):
        chk.require_words()


@pytest.mark.parametrize("raw", [
    f"{FAKE}\r\nquokka\r\n".encode(),            # CRLF
    f"{FAKE}\rquokka\r".encode(),                # bare CR
    f"  {FAKE} \t\nquokka  \n".encode(),     # trailing spaces, tab and a non-breaking space
    f"{FAKE}\nquokka".encode(),                  # no final newline
])
def test_list_line_endings_and_trailing_spaces_do_not_change_the_entries(tmp_path, raw):
    assert chk.load_words(_list_bytes(tmp_path, raw)) == {FAKE, "quokka"}


def test_duplicate_entries_with_different_case_collapse(tmp_path):
    assert chk.load_words(_list_bytes(tmp_path, f"{FAKE}\n{FAKE.upper()}\n  {FAKE.title()}\n".encode())) == {FAKE}


# -- list reading: bugs found in round 2, fixed (T2-1 to T2-3) -----------------------------------------------
def test_t2_1_list_with_a_byte_order_mark_still_catches_its_first_entry(tmp_path):
    words = chk.load_words(_list_bytes(tmp_path, b"\xef\xbb\xbf" + b"quokka\nemu\n"))
    assert chk.has_old_profile_word("we like quokka", words)


@pytest.mark.parametrize("raw", [
    pytest.param("quokka\nemu\n".encode("utf-16"), id="utf16"),
    pytest.param("quokka\nemu\n".encode("utf-16-le"), id="utf16le"),
    pytest.param("café\nemu\n".encode("latin-1"), id="latin1"),
])
def test_t2_2_a_list_that_is_not_utf8_fails_loudly_or_works(tmp_path, raw):
    try:
        words = chk.load_words(_list_bytes(tmp_path, raw))
    except Exception:
        return  # a loud failure is acceptable
    text = "quokka" if b"q" in raw or b"q\x00" in raw else "café"
    assert chk.has_old_profile_word(f"see {text} here", words)


def test_t2_3_entry_with_a_dotted_capital_i_matches_its_own_text(tmp_path):
    words = chk.load_words(_list_bytes(tmp_path, "İstanbulx\n".encode()))
    assert chk.has_old_profile_word("İstanbulx", words)


# -- scanning: gaps found in round 2, fixed (T2-4, T2-5) ---------------------------------------------------
def test_t2_4_a_tracked_file_name_holding_an_entry_is_reported(tmp_path, monkeypatch):
    _repo(tmp_path, monkeypatch, {f"docs/{FAKE}-notes.md": "fine\n"})
    hits = chk.old_profile_hits()
    assert hits and all(FAKE not in h for h in hits)


def test_t2_5_multi_word_entry_wrapped_over_two_lines_is_caught(tmp_path, monkeypatch):
    words = {"quokka fish"}
    _repo(tmp_path, monkeypatch, {"a.md": "we like the quokka\nfish a lot\n"})
    assert chk.old_profile_hits(words=words)


def test_a_utf8_byte_order_mark_at_the_start_of_a_scanned_file_does_not_hide_line_one(tmp_path, monkeypatch):
    _repo(tmp_path, monkeypatch, {"a.md": b"\xef\xbb\xbf" + FAKE.encode() + b" first\nok\n"})
    assert chk.old_profile_hits() == ["a.md:1"]


# -- matcher: regression locks -----------------------------------------------------------------
@pytest.mark.parametrize("entry,line,expected", [
    # regex metacharacters are literal
    ("a.b", "axb", False), ("a.b", "a.b", True), ("c++", "c++11", True), ("c++", "cc", False),
    ("(x)", "call (x) now", True), ("(x)", "x", False), ("a|b", "a", False), ("a|b", "a|b", True),
    ("[ab]", "a", False), ("[ab]", "[ab]", True), ("a*", "aaa", False), ("a*", "a*", True),
    ("^ab", "^ab", True), ("ab$", "ab$", True), ("ab$", "ab", False), ("\\dx", "5x", False), ("\\dx", "\\dx", True),
    ("a?b", "ab", False), ("a{2}", "aa", False), ("a{2}", "a{2}", True), ("(?i)ab", "AB", False),
    # case folding
    ("Quokka", "QUOKKA", True), ("QUOKKA", "quokka", True), ("straße", "STRAßE", True),
    # accents are exact: a composed entry does not match the bare or the decomposed form (documented limit)
    ("café", "cafe", False), ("café", "CAFÉ", True),
    # entry at the line start and end, next to punctuation, quotes, slashes and markdown
    ("quokka", "quokka at start", True), ("quokka", "at the end quokka", True), ("quokka", "quokka", True),
    ("quokka", '"quokka"', True), ("quokka", "'quokka'", True), ("quokka", "“quokka”", True),
    ("quokka", "a/quokka/b", True), ("quokka", "a\\quokka\\b", True), ("quokka", "**quokka**", True),
    ("quokka", "[quokka](http://x)", True), ("quokka", "`quokka`", True), ("quokka", "| quokka |", True),
    ("quokka", "quokka.md", True), ("quokka", "x.quokka", True), ("quokka", "quokka's", True),
    ("quokka", "<quokka>", True), ("quokka", "(quokka)", True), ("quokka", "quokka,quokka", True),
    ("quokka", "quokka—fish", True), ("quokka", "•quokka", True),
    ("quokka fish", "**Quokka Fish**", True), ("quokka fish", "(quokka fish)", True),
    # still not inside a longer word
    ("quokka", "quokka2", False), ("quokka", "2quokka", False), ("quokka", "Quokkaland", False),
    ("quokka", "équokka", False), ("quokka", "quokkaé", False),
    # an entry that ends or starts with a symbol needs no boundary on that side
    ("c++", "c++plus", True), ("+c", "a+c", True),
    # a space in an entry matches any whitespace, hyphen or underscore (lead's decision, 2026-12-16)
    ("quokka fish", "quokka_fish", True), ("quokka fish", "quokka\tfish", True), ("quokka fish", "quokka fish", True),
])
def test_matcher_edge_table(entry, line, expected):
    assert chk.has_old_profile_word(line, {entry}) is expected, (entry, line)


@pytest.mark.parametrize("words,line,expected", [
    # one entry is a prefix of another: the shorter alone decides, longer ones still match on their own
    ({"quokka", "quokka fish"}, "quokka fishy", True),
    ({"quokka", "quokka fish"}, "quokkas", False),
    ({"quokka fish", "quokka"}, "x quokka y", True),
    ({"quokka fish", "quokka fishy"}, "a quokka fishy b", True),
    ({"quokka fish", "quokka fishy"}, "a quokka fishyx b", False),
    ({"quokka#", "quokka"}, "quokka#x", True),
    ({"+quokka", "quokka"}, "x+quokka", True),
    ({"ab", "abc"}, "abd", False),
    ({"ab", "abc"}, "xabc", False),
])
def test_overlapping_entries_never_hide_each_other(words, line, expected):
    assert chk.has_old_profile_word(line, words) is expected, (words, line)


def test_every_entry_of_a_big_list_still_matches_on_its_own():
    words = {f"quokka{i}x{'+' * (i % 3)}" for i in range(300)} | {FAKE}
    for w in words:
        assert chk.has_old_profile_word(f"say {w.upper()} now", words), w
    assert not chk.has_old_profile_word("say quokka301x", words)


def test_an_entry_split_by_a_zero_width_or_soft_hyphen_is_not_caught_known_limit():
    """Locks the documented limit so a silent change is noticed (also see the ZWSP xfail above)."""
    assert not chk.has_old_profile_word("quok­ka", {"quokka"})


def test_an_empty_entry_set_matches_nothing_and_blank_entries_are_ignored():
    """Locks the matcher against an empty alternation (an empty regex matches every line)."""
    assert not chk.has_old_profile_word("anything at all", set())
    assert not chk.has_old_profile_word("anything at all", {"", "   "})
    assert chk.has_old_profile_word(f"say {FAKE}", {"", FAKE})


# ==== round 3: attack on the new reader, name checks and output (made-up words only) ================
@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0, reason="needs file modes and a non-root user")
@pytest.mark.parametrize("flags", [["--full-trace"], ["-l"], ["-l", "--full-trace", "-vv"]], ids=["full-trace", "locals", "loudest"])
def test_t3_1_an_error_while_scanning_never_prints_the_list(tmp_path, flags):
    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    (repo / "closed.txt").write_text("fine\n")
    subprocess.run(["git", "add", "closed.txt"], cwd=repo, check=True)
    (repo / "closed.txt").chmod(0)
    copy = repo / "tests" / "test_no_old_profile.py"
    copy.write_text(CHECK_FILE.read_text())
    words = tmp_path / "words.txt"
    words.write_text("wombatzz\nemuzz fishzz\n")
    try:
        run = subprocess.run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *flags,
                              f"{copy}::test_no_tracked_file_has_an_old_profile_word"],
                             cwd=repo, env={**os.environ, chk.ENV_VAR: str(words)},
                             capture_output=True, text=True, timeout=60)
    finally:
        (repo / "closed.txt").chmod(0o600)
    out = run.stdout + run.stderr
    assert run.returncode == 1 and "PermissionError" in out  # the run really died inside the scan
    assert "wombatzz" not in out and "emuzz" not in out


def test_t3_2_a_file_with_twenty_thousand_hits_is_scanned_in_reasonable_time():
    text = "see quokka fish here ok\n" * 20000
    start = time.perf_counter()
    assert len(chk._hit_lines(text, {"quokka fish"})) == 20000
    assert time.perf_counter() - start < 1.5


def test_scanning_many_kilobytes_of_text_with_the_wide_separators_stays_linear():
    """Locks the no-hit case: `[\\s_-]+` between words must not backtrack badly on long runs of separators."""
    words = {"quokka fish", "emu big fish", "caf\u00e9", "+c++"}
    for text in ("quokka" + " " * 300_000 + "z", "-" * 300_000, "_ " * 150_000, "quokka " * 40_000):
        start = time.perf_counter()
        assert chk._hit_lines(text, words) == set()
        assert time.perf_counter() - start < 3


@pytest.mark.parametrize("raw", [b"\xef\xbb\xbf", b"\xef\xbb\xbf# only a comment\n", b"wombat\n\0\n", b"\0"])
def test_unusable_lists_fail_the_real_check_never_skip_or_pass(tmp_path, monkeypatch, raw):
    """A bare byte-order mark, a mark plus a comment, or a NUL byte: a red run."""
    monkeypatch.setenv(chk.ENV_VAR, str(_list_bytes(tmp_path, raw)))
    with pytest.raises(AssertionError):
        chk.require_words()


def test_info_a_second_byte_order_mark_in_the_list_is_not_dropped_but_the_release_guard_flags_it(tmp_path):
    """Info: two joined files leave a mark mid-list that kills that entry. Only the guard helper sees it."""
    raw = b"\xef\xbb\xbf" + b"quokka\n" + b"\xef\xbb\xbf" + b"emu\n"
    assert not chk.has_old_profile_word("emu", chk.load_words(_list_bytes(tmp_path, raw)))
    assert _list_problems(raw) == ["line 2: invisible, control or odd-space character"]


def test_a_link_name_and_target_are_both_checked(tmp_path, monkeypatch):
    (tmp_path / f"{FAKE}-link").symlink_to("harmless-target")
    (tmp_path / "other-link").symlink_to(f"../{FAKE}/x")
    monkeypatch.setattr(chk, "ROOT", tmp_path)
    hits = chk.old_profile_hits([f"{FAKE}-link", "other-link"], words={FAKE})
    assert hits == ["tracked file #1 (its name)", "other-link:1"]
    assert all(FAKE not in h for h in hits)


# ---- gaps the round-3 mutations showed in the developer's tests --------------------------------
def _make_folder(p):
    p.mkdir()


def _make_dangling_link(p):
    p.symlink_to(p.parent / "nowhere.txt")


def _make_unreadable(p):
    p.write_text(FAKE)
    p.chmod(0)


def _make_in_closed_folder(p):
    p.parent.mkdir(exist_ok=True)
    p.write_text(FAKE)
    p.parent.chmod(0)


def _make_without_entries(p):
    p.write_text("# only a comment\n\n")


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0, reason="needs file modes and a non-root user")
@pytest.mark.parametrize("make,says", [
    (_make_folder, "cannot be read"), (_make_dangling_link, "cannot be read"), (_make_unreadable, "cannot be read"),
    (_make_in_closed_folder, "cannot be read"), (_make_without_entries, "has no words"),
], ids=["folder", "dangling link", "no permission", "closed folder", "no entries"])
def test_a_list_that_is_there_but_unusable_is_a_failure_and_not_a_skip(tmp_path, monkeypatch, make, says):
    """A skip raised inside `pytest.raises(AssertionError)` turns the test into a skip, not a failure, so a
    reader that wrongly treated these as 'absent' would pass the suite. Here a skip is made a hard failure."""
    path = tmp_path / ("closed/words.txt" if make is _make_in_closed_folder else "words.txt")
    make(path)
    monkeypatch.setenv(chk.ENV_VAR, str(path))
    try:
        for use, args in ((chk.require_words, ()), (chk.old_profile_hits, ()), (chk.has_old_profile_word, ("any text",))):
            try:
                use(*args)
            except AssertionError as exc:
                message = str(exc)
            except pytest.skip.Exception:
                pytest.fail(f"{use.__name__} skipped on a list that exists but cannot be used")
            else:
                pytest.fail(f"{use.__name__} accepted a list that exists but cannot be used")
            assert says in message and chk.DEFAULT_LIST in message and chk.ENV_VAR in message
    finally:
        if path.parent != tmp_path:
            path.parent.chmod(0o700)
        elif not path.is_symlink():
            path.chmod(0o700 if path.is_dir() else 0o600)


def test_a_wrapped_entry_does_not_hide_a_second_entry_that_starts_inside_it(tmp_path, monkeypatch):
    """The earlier table also held a third, short entry that caught the second one anyway, so it could not tell."""
    (tmp_path / "a.md").write_bytes(b"a\nquokka\nfish\nemu\nb\n")
    monkeypatch.setattr(chk, "ROOT", tmp_path)
    assert chk.old_profile_hits(["a.md"], words={"quokka fish", "fish emu"}) == ["a.md:2", "a.md:3"]
