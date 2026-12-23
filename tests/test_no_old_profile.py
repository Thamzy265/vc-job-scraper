"""M1-12 / D8 / D9: no trace of the old personal search profile in any tracked file.

The entries live only in a git-ignored local file on the PM's machine (default `.old-profile-words.txt` in
the project root, or the path in the env var OLD_PROFILE_WORDS_FILE), saved as UTF-8. One entry per line; a line
that starts with `#` is a comment (there are no inline comments). Entries may contain spaces or symbols. Each one
is matched literally and case-insensitively, but a space in it matches any run of whitespace (a line break and a
non-breaking space too), hyphens and underscores. It is not matched inside a longer word: a letter or digit may
not touch an end of the entry when that end is itself a letter or digit. This file holds no entry and no hash
of one.

Only when the local file is absent does the check skip. Create it before release (see docs/release.md). A list
that is there but is a folder, cannot be read, is not UTF-8 or holds no entry is a failure.

Every tracked text file is searched for each entry, and so is the full name of every tracked file, binary and
generated ones included. A failure gives the file and the line where the entry starts, never the entry. A file
whose name holds an entry is given by its position in `git ls-files`.

Known limits (kept on purpose): an entry glued into a longer word ("xyzword") is not caught; a file that holds
NUL bytes (UTF-16 text too) counts as binary, so only its name is checked; characters that look alike (a
zero-width space, a decomposed accent) are not folded together. An entry with a space is also missed when
something else stands between its words: markup that starts the second line of a wrapped phrase (`#`, `>`, `*`,
`//`, `|` and so on), an escaped line break inside a string (a backslash and an `n`), a slash in a path, or a
space written as `&nbsp;` or `%20`. An entry written with a hyphen or an underscore is matched literally, so it
does not match the same words with a space.
"""
import os
import re
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LIST = ".old-profile-words.txt"
ENV_VAR = "OLD_PROFILE_WORDS_FILE"
LIST_NAME = f"the local word list ({DEFAULT_LIST}, or the file named by {ENV_VAR})"
LOOK_UP = "(to see the name of a 'tracked file #N', run in the project root: git ls-files | sed -n 'Np')"
# Files the daily workflow writes from live job adverts; they can hold any real place name.
GENERATED_FILES = {"docs/index.html"}
GENERATED_DIRS = ("output/", "state/")
# A letter or digit (the underscore is not one: "a_word_b" holds the word).
ALNUM = r"[^\W_]"
# What a space inside an entry matches: any whitespace (line breaks too), hyphens and underscores.
SPACE = r"[\s_-]+"


def words_path() -> Path:
    return Path(os.environ.get(ENV_VAR) or ROOT / DEFAULT_LIST)


def _utf8_text(raw: bytes):
    """The text, or None when the bytes are not UTF-8. UTF-16 can pass as UTF-8, but then it holds NUL."""
    try:
        text = raw.decode("utf-8-sig")  # -sig drops a byte-order mark, which would stay glued to the first entry
    except UnicodeDecodeError:
        return None
    return None if "\0" in text else text


def _lower(text: str) -> str:
    """Lower case, letter by letter, keeping a letter whose lower case is longer (the matcher ignores case anyway)."""
    return "".join(ch.lower() if len(ch.lower()) == 1 else ch for ch in text)


def read_word_list(path: Path) -> list:
    """Words in file order (duplicates kept), lower-cased; blank lines and `#` lines are dropped."""
    try:
        text = _utf8_text(path.read_bytes())
    except OSError as exc:
        raise AssertionError(f"{LIST_NAME} cannot be read: {exc.strerror}") from None
    if text is None:
        # Raised here, not where the bytes are: pytest can print the error's cause and every local variable.
        raise AssertionError(f"{LIST_NAME} is not a UTF-8 text file, so the old-profile check cannot read it: "
                             "open it in an editor and save it as UTF-8")
    out = []
    for raw in text.splitlines():
        line = _lower(raw.strip())
        if line and not line.startswith("#"):
            out.append(line)
    return out


def load_words(path=None):
    """The set of old-profile words, or None when the local list file is absent."""
    path = Path(path) if path is not None else words_path()
    try:
        path.lstat()
    except FileNotFoundError:
        return None
    except OSError:
        pass  # something is there, or may be: read_word_list says why it cannot be read
    return set(read_word_list(path))


def require_words(path=None) -> set:
    """The words. Skips the test when the list is absent; fails when it is there but gives no words."""
    words = load_words(path)
    if words is None:
        pytest.skip(f"local word list {DEFAULT_LIST} not found (or the file named by {ENV_VAR}): "
                    "create it before release so the old-profile check really runs, see docs/release.md")
    if not words:
        raise AssertionError(f"{LIST_NAME} has no words: fill it before release")
    return words


def _entry_pattern(entry: str) -> str:
    """Regex for one entry: literal but for its spaces (see SPACE), and no letter or digit touching an end that
    is itself a letter or digit."""
    left = rf"(?<!{ALNUM})" if re.match(ALNUM, entry[0]) else ""
    right = rf"(?!{ALNUM})" if re.match(ALNUM, entry[-1]) else ""
    return left + SPACE.join(re.escape(part) for part in entry.split()) + right


@lru_cache(maxsize=8)
def _matcher(words: frozenset):
    entries = sorted((w.strip() for w in words if w.strip()), key=len, reverse=True)
    # The look-ahead takes up no text, so a match never hides another one that starts inside it.
    return re.compile(f"(?={'|'.join(map(_entry_pattern, entries))})", re.IGNORECASE) if entries else None


def _hit_lines(text: str, words) -> set:
    """The numbers of the lines where an entry starts. The text is searched whole: an entry may be wrapped."""
    matcher = _matcher(frozenset(words))
    lines, line, done = set(), 1, 0
    for match in matcher.finditer(text) if matcher else ():
        # Count on from the last hit, not from the start of the text. The "x" stands for the entry's first letter.
        line += len((text[done:match.start()] + "x").splitlines()) - 1
        done = match.start()
        lines.add(line)
    return lines


def has_old_profile_word(line: str, words=None) -> bool:
    """True when the text holds an entry of the list. With no list given, uses the local file (skips if absent)."""
    words = require_words() if words is None else words
    matcher = _matcher(frozenset(words))
    return bool(matcher and matcher.search(line))


def is_generated(rel: str) -> bool:
    return rel in GENERATED_FILES or rel.startswith(GENERATED_DIRS)


def tracked_files():
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    return [p for p in out.decode().split("\0") if p]


def _texts(data: bytes) -> list:
    """The file as text. When it is not UTF-8 it is read as Latin-1 too, so an accented entry is still found."""
    text = data.decode("utf-8", errors="replace")  # not "ignore": that would glue the words around a bad byte
    return [text, data.decode("latin-1")] if "\ufffd" in text else [text]


def _scan(paths, words):
    """The hits, and what went wrong (or None). It never raises: pytest could print its variables, the list too."""
    hits, n = [], 0
    try:
        for n, rel in enumerate(paths if paths is not None else tracked_files(), 1):
            path, label = ROOT / rel, rel
            if has_old_profile_word(rel, words):
                label = f"tracked file #{n}"
                hits.append(f"{label} (its name)")
            if is_generated(rel) or not (path.is_symlink() or path.is_file()):
                continue
            # Git publishes the target of a link, not the file it leads to.
            data = os.fsencode(os.readlink(path)) if path.is_symlink() else path.read_bytes()
            if b"\0" in data:
                continue
            lines = {line for text in _texts(data) for line in _hit_lines(text, words)}
            hits += [f"{label}:{line}" for line in sorted(lines)]
    except Exception as exc:
        # Only the type of the error: its text can hold a path or file content.
        return hits, f"{f'tracked file #{n}' if n else 'listing the tracked files'} ({type(exc).__name__})"
    return hits, None


def old_profile_hits(paths=None, words=None):
    """Return 'file:line' for each line where an old-profile word starts. Binary and generated files are skipped.

    The name (the full path) of every file is checked too, also of the skipped ones. A name that holds a word is
    never shown: it is given as 'tracked file #N', its position in the paths, which is that of `git ls-files`.
    Any error, such as a file that cannot be read, fails the check.
    """
    # Do not store the local list in a variable here: this function raises, and `pytest -l` prints its variables.
    hits, problem = _scan(paths, require_words() if words is None else words)
    if problem:
        raise AssertionError(f"the old-profile check could not finish, it stopped at: {problem} {LOOK_UP}")
    return hits


def test_no_tracked_file_has_an_old_profile_word():
    hits = old_profile_hits()  # the words stay out of this function: `pytest -l` prints its local variables
    assert not hits, f"old personal search profile words found at: {', '.join(hits)} {LOOK_UP}"


# ---- self-tests: made-up words only ------------------------------------------------------------
FAKE = "zebrafish"


def _list(tmp_path, text):
    p = tmp_path / "words.txt"
    p.write_text(text)
    return p


def test_the_list_is_read_with_comments_blank_lines_and_case(tmp_path):
    p = _list(tmp_path, f"# comment\n\n  {FAKE.upper()}  \n+{FAKE}\n# {FAKE}x\n")
    assert read_word_list(p) == [FAKE, "+" + FAKE]
    assert load_words(p) == {FAKE, "+" + FAKE}


NOT_UTF8 = {
    "utf-16": "wombat\nemu\n".encode("utf-16"),
    "utf-16 without a mark": "wombat\nemu\n".encode("utf-16-le"),
    "latin-1": "emu\nwombaté\n".encode("latin-1"),
}


@pytest.mark.parametrize("raw", NOT_UTF8.values(), ids=NOT_UTF8)
def test_a_list_that_is_not_utf8_fails_and_says_how_to_fix_it(tmp_path, monkeypatch, raw):
    p = tmp_path / "words.txt"
    p.write_bytes(raw)
    monkeypatch.setenv(ENV_VAR, str(p))
    with pytest.raises(AssertionError) as exc:
        require_words()
    assert "UTF-8" in str(exc.value) and DEFAULT_LIST in str(exc.value) and ENV_VAR in str(exc.value)
    # A decode error kept as the cause would carry the bytes of the list.
    assert exc.value.__cause__ is None and exc.value.__context__ is None


def _loudest_pytest_output(list_file):
    """What pytest prints for the real check with every local variable and the full traceback shown."""
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "-l", "--full-trace", "-vv", "-p", "no:cacheprovider",
         f"{Path(__file__)}::test_no_tracked_file_has_an_old_profile_word"],
        cwd=ROOT, env={**os.environ, ENV_VAR: str(list_file)}, capture_output=True, text=True, timeout=60)
    assert run.returncode == 1, "the check must fail"
    return run.stdout + run.stderr


@pytest.mark.parametrize("raw", NOT_UTF8.values(), ids=NOT_UTF8)
def test_the_output_for_a_list_that_is_not_utf8_shows_none_of_it(tmp_path, raw):
    p = tmp_path / "words.txt"
    p.write_bytes(raw)
    out = _loudest_pytest_output(p)
    assert "save it as UTF-8" in out
    assert [part for part in ("wombat", "emu", "w\\x00", "\\xe9", "0xe9") if part in out] == []


def test_the_output_for_a_real_hit_shows_the_place_and_not_the_word(tmp_path):
    out = _loudest_pytest_output(_list(tmp_path, "quokka\n"))  # this file is full of it
    assert "tests/test_no_old_profile.py:" in out
    assert "quokka" not in out


def test_only_a_line_that_starts_with_a_hash_is_a_comment(tmp_path):
    p = _list(tmp_path, "#whole line\n   # indented\nquokka#\nquokka # fish\nfish#quokka\n#\n")
    assert read_word_list(p) == ["quokka#", "quokka # fish", "fish#quokka"]


def test_a_missing_list_gives_none_and_the_check_skips(tmp_path, monkeypatch):
    monkeypatch.setenv(ENV_VAR, str(tmp_path / "absent.txt"))
    assert load_words() is None
    with pytest.raises(pytest.skip.Exception) as exc:
        require_words()
    assert DEFAULT_LIST in str(exc.value) and "docs/release.md" in str(exc.value)


def test_the_env_var_names_the_list(tmp_path, monkeypatch):
    monkeypatch.setenv(ENV_VAR, str(_list(tmp_path, FAKE)))
    assert load_words() == {FAKE}


def test_the_default_list_is_ignored_by_git_and_docker():
    for name in (".gitignore", ".dockerignore"):
        lines = [ln.strip() for ln in (ROOT / name).read_text().splitlines()]
        assert DEFAULT_LIST in lines, name
    ignored = subprocess.run(["git", "check-ignore", "-q", DEFAULT_LIST], cwd=ROOT).returncode
    assert ignored == 0


def test_the_check_catches_the_words_and_ignores_ordinary_text():
    words = {FAKE, "quokka"}
    for text in (f"We use {FAKE.upper()}, ok", "Use QUOKKA now", "quokka"):
        assert has_old_profile_word(text, words), text
    assert not has_old_profile_word("Bristol, Svelte, Django, Elixir and a Wombat project; zebra fish", words)


# Each entry is matched literally and case-insensitively, except that a space in it matches any run of
# whitespace, hyphens and underscores (the lead's decision of 2026-12-16). A letter or digit may not touch an end of the
# entry when that end is itself a letter or digit; an underscore does not count as a letter.
MATCHES = [
    ("quokka fish", "We like Quokka Fish here"),
    ("quokka fish", "x\nquokka fish\ny"),
    ("quokka fish", "quokka  fish"),
    ("quokka fish", "quokka\tfish"),
    ("quokka fish", "quokka\u00a0fish"),
    ("quokka fish", "quokka\nfish"),
    ("quokka fish", "quokka\r\n    fish"),
    ("quokka fish", "quokka-fish"),
    ("quokka fish", "QUOKKA_FISH"),
    ("quokka fish", "quokka - fish"),
    ("quokka  fish", "quokka fish"),
    ("quokka\u00a0fish", "quokka fish"),
    ("quokka big fish", "quokka-big_fish"),
    ("quokka -fish", "quokka -fish"),
    ("quokka-fish", "x QUOKKA-FISH y"),
    ("quokka.fish", "see quokka.fish."),
    ("quokka#fish", "a quokka#fish b"),
    ("quokka#", "we use quokka# daily"),
    ("quokka#", "quokka#x"),
    ("quokka+", "quokka+fish"),
    ("café", "un CAFÉ noir"),
    ("+quokka", "see +quokka now"),
    ("+quokka", "fish+quokka"),
    (".quokka", "fish.quokka"),
    ("@quokka", "mail@quokka"),
    ("quokka", "a_quokka_b"),
    ("quokka", "see https://example.quokka/page"),
]
NO_MATCH = [
    ("quokka fish", "quokkafish"),
    ("quokka fish", "quokka.fish"),
    ("quokka fish", "quokka and fish"),
    ("quokka fish", "quokka - fishes"),
    ("quokka-fish", "quokka fish"),
    ("quokka_fish", "quokka fish"),
    ("quokka.fish", "quokkaXfish"),
    ("quokka#fish", "quokkafish"),
    ("quokka#", "quokka"),
    ("café", "cafe"),
    ("café", "cafés"),
    ("quokka", "quokkaé"),
    ("quokka", "quokkas"),
    ("quokka", "xquokka"),
    ("quokka", "x1quokka"),
    ("+quokka", "quokka"),
    (".quokka", "quokka"),
    ("@quokka", "quokka"),
    ("+quokka", "+quokkas"),
]


@pytest.mark.parametrize("entry,line", MATCHES)
def test_an_entry_is_matched_literally_and_not_inside_a_longer_word(entry, line):
    assert has_old_profile_word(line, {entry}), (entry, line)


@pytest.mark.parametrize("entry,line", NO_MATCH)
def test_an_entry_does_not_match_a_different_or_longer_word(entry, line):
    assert not has_old_profile_word(line, {entry}), (entry, line)


def test_an_entry_that_starts_with_a_symbol_does_not_match_the_bare_word():
    for entry in ("+quokka", ".quokka", "@quokka", "-quokka", "#quokka"):
        assert not has_old_profile_word("quokka and quokkas", {entry}), entry


def test_hits_for_entries_with_spaces_and_symbols_are_file_and_line_only(tmp_path, monkeypatch):
    words = load_words(_list(tmp_path, "# made-up\nquokka fish\nquokka#\ncafé\nquokka-fish\n+emu\n"))
    (tmp_path / "a.md").write_text("ok\nsee Quokka Fish\nok\nuse quokka# now\nun café\nkeep quokka-fish\nx+emu\nquokkafish\n")
    monkeypatch.setattr(sys.modules[__name__], "ROOT", tmp_path)
    hits = old_profile_hits(["a.md"], words=words)
    assert hits == ["a.md:2", "a.md:4", "a.md:5", "a.md:6", "a.md:7"]
    assert not any("quokka" in h for h in hits)


@pytest.mark.parametrize("text,lines", [
    ("ok\nthe quokka\nfish\n", [2]),
    ("ok\r\nthe quokka\r\n  fish\r\n", [2]),
    ("quokka\n\n\nfish", [1]),
    ("a quokka fish\nquokka\nfish and quokka fish", [1, 2, 3]),
    ("quokka fish, quokka fish\n", [1]),            # two on one line: the line is named once
    ("a\nquokka\nfish emu\nb\n", [2, 3]),           # the wrapped entry does not hide the next one
    ("a\nquokka\nemu\n", [3]),
])
def test_a_hit_names_the_line_where_the_entry_starts(tmp_path, monkeypatch, text, lines):
    (tmp_path / "a.md").write_bytes(text.encode())
    monkeypatch.setattr(sys.modules[__name__], "ROOT", tmp_path)
    assert old_profile_hits(["a.md"], words={"quokka fish", "fish emu", "emu"}) == [f"a.md:{n}" for n in lines]


@pytest.mark.parametrize("data", [
    "ok\nun café noir\n".encode("latin-1"),         # an accented entry in a Latin-1 file
    b"ok\nsee\xa0quokka\n",                         # a Latin-1 non-breaking space must not glue two words together
    "ok\nun café noir\n".encode() + b"\xff\n",      # UTF-8 with one stray byte
])
def test_a_tracked_file_that_is_not_utf8_is_still_searched(tmp_path, monkeypatch, data):
    (tmp_path / "a.txt").write_bytes(data)
    monkeypatch.setattr(sys.modules[__name__], "ROOT", tmp_path)
    assert old_profile_hits(["a.txt"], words={"café", "quokka"}) == ["a.txt:2"]


def test_the_target_of_a_tracked_link_is_searched(tmp_path, monkeypatch):
    (tmp_path / "link").symlink_to(f"/home/{FAKE}/notes.md")
    monkeypatch.setattr(sys.modules[__name__], "ROOT", tmp_path)
    assert old_profile_hits(["link"], words={FAKE}) == ["link:1"]


def test_binary_files_are_skipped(tmp_path, monkeypatch):
    blob = tmp_path / "x.bin"
    blob.write_bytes(b"\0\1" + FAKE.encode())
    monkeypatch.setattr(sys.modules[__name__], "ROOT", tmp_path)
    assert old_profile_hits(["x.bin"], words={FAKE}) == []


def test_generated_paths_are_excluded(tmp_path, monkeypatch):
    names = ["docs/index.html", "output/report.html", "output/sub/jobs.csv", "state/seen.json", "docs/other.html"]
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    for name in names:
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"say {FAKE}\n")
    subprocess.run(["git", "add", "-f", "-A"], cwd=tmp_path, check=True)
    monkeypatch.setattr(sys.modules[__name__], "ROOT", tmp_path)
    assert set(tracked_files()) == set(names)
    assert old_profile_hits(words={FAKE}) == ["docs/other.html:1"]
    assert old_profile_hits(["docs/index.html", "output/report.html"], words={FAKE}) == []


def test_a_tracked_name_that_holds_an_entry_is_reported_by_its_position_only(tmp_path, monkeypatch):
    files = {
        "a.md": b"fine", "b/Quokka_Fish/c.md": b"fine", f"docs/{FAKE}.md": f"ok\n{FAKE}\n".encode(),
        f"img/{FAKE}.png": b"\0", f"output/{FAKE}.csv": FAKE.encode(), "z caf\u00e9.md": FAKE.encode(),
    }
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    for name, data in files.items():
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    subprocess.run(["git", "add", "-f", "-A"], cwd=tmp_path, check=True)
    (tmp_path / "b/Quokka_Fish/c.md").unlink()  # deleted on disk, but the name is still tracked
    monkeypatch.setattr(sys.modules[__name__], "ROOT", tmp_path)
    monkeypatch.setenv(ENV_VAR, str(_list(tmp_path, f"{FAKE}\nquokka fish\n")))
    with pytest.raises(AssertionError) as exc:
        test_no_tracked_file_has_an_old_profile_word()
    message = str(exc.value)
    assert old_profile_hits() == [
        "tracked file #2 (its name)", "tracked file #3 (its name)", "tracked file #3:2",
        "tracked file #4 (its name)", "tracked file #5 (its name)", "z caf\u00e9.md:1"]
    assert FAKE not in message and "quokka" not in message.lower()
    # The message says how to look a number up, and that command gives the right file.
    assert "git ls-files | sed -n 'Np'" in message
    for n, name in enumerate(files, 1):
        shown = subprocess.run(f"git -c core.quotePath=false ls-files | sed -n '{n}p'", shell=True, cwd=tmp_path,
                               capture_output=True, text=True, check=True).stdout
        assert shown == name + "\n"


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read anything")
@pytest.mark.parametrize("closed", [f"docs/{FAKE}.md", "docs"], ids=["file", "folder"])
def test_a_tracked_file_that_cannot_be_read_fails_and_is_named_by_its_position_only(tmp_path, monkeypatch, closed):
    (tmp_path / "docs").mkdir()
    (tmp_path / "a.md").write_text("fine")
    (tmp_path / f"docs/{FAKE}.md").write_text("fine")
    monkeypatch.setattr(sys.modules[__name__], "ROOT", tmp_path)
    (tmp_path / closed).chmod(0)
    try:
        with pytest.raises(AssertionError) as exc:
            old_profile_hits(["a.md", f"docs/{FAKE}.md"], words={FAKE})
    finally:
        (tmp_path / closed).chmod(0o700)
    assert "tracked file #2" in str(exc.value) and "PermissionError" in str(exc.value)
    assert FAKE not in str(exc.value)
    assert exc.value.__cause__ is None and exc.value.__context__ is None


def test_an_error_while_listing_the_tracked_files_fails_with_a_message(tmp_path, monkeypatch):
    monkeypatch.setattr(sys.modules[__name__], "ROOT", tmp_path)  # not a git repository
    with pytest.raises(AssertionError) as exc:
        old_profile_hits(words={FAKE})
    assert "listing the tracked files (CalledProcessError)" in str(exc.value)
