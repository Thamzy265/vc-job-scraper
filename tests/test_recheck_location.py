"""M1-14 re-check (tester), the location filter after the review fixes R1 to R4 and R10.

What is attacked here: overlapping included and excluded phrases of every length order, the 10,000
character cut, Unicode and case, dots in odd places, "and" and "or" inside place names and as
joiners, empty locations, the plain-"Remote" fallback, NO_PLACE_WORDS, run time on adversarial input,
and a slow, obvious reference implementation (written here, from the README rules, not copied from
scraper.py) that random include and exclude lists and locations are compared with.

Findings are strict xfails named T14R-n (see the end of the file). Offline, no sockets.
"""
import functools
import random
import re
import sys
import time
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scraper  # noqa: E402

SHIPPED = yaml.safe_load((Path(scraper.ROOT) / "config.yaml").read_text())
CUT = 10_000   # README: "Only the first 10,000 characters of a location are read."


def keeps(location, remote=False, **lists):
    """Does the filter keep a role at this place? Settings: the shipped ones, with `lists` laid over."""
    job = scraper.Job(company="a", title="t", location=location, url="", source="s", remote=remote)
    return scraper.location_ok(job, {**SHIPPED, **lists})


def only(location, inc, exc=(), remote=False, **more):
    """Same, with exactly these two lists (and nothing else from the shipped ones)."""
    return keeps(location, remote, include_locations=list(inc), exclude_locations=list(exc), **more)


# ==========================================================================
# 1. A slow, obvious reference (from the README and the docstring of location_ok)
# ==========================================================================
def _is_word_char(c):
    return c.isalnum() or c == "_"          # what \w means for text


def _is_letter_or_digit(c):
    return c.isalnum()                      # of any alphabet: "uk" is not a word in "łuków" (T14R-1)


_AZ = "abcdefghijklmnopqrstuvwxyz"


def ref_read(location):
    """The first 10,000 characters, cut back to a word boundary when the location is longer."""
    if len(location) <= CUT:
        return location
    k = CUT
    while k > 0 and _is_word_char(location[k]):   # the character after the cut must not be a word char
        k -= 1
    return location[:k]


@functools.lru_cache(maxsize=64)   # the fuzz around the 10,000 character cut asks for the same text often
def ref_plain(text):
    """Lower case, and "u.k." / "U.S.A" read as "uk" / "usa": single letters with dots between them,
    standing alone as a word; the dot after the last letter goes too, unless a word follows it."""
    t = text.lower()
    out, i, n = [], 0, len(t)
    while i < n:
        if t[i] in _AZ and (i == 0 or not _is_word_char(t[i - 1])):
            j = i
            while j + 2 < n and t[j + 1] == "." and t[j + 2] in _AZ:
                j += 2
            took = False
            while j > i:   # the longest run that is followed by a non-word character (or the end)
                if j + 1 >= n or not _is_word_char(t[j + 1]):
                    out.append(t[i:j + 1:2])
                    i = j + 1
                    if i < n and t[i] == "." and (i + 1 >= n or not _is_word_char(t[i + 1])):
                        i += 1
                    took = True
                    break
                j -= 2
            if took:
                continue
        out.append(t[i])
        i += 1
    return "".join(out)


def ref_occurrences(term, text):
    """EVERY place where the whole-word phrase stands in the text (also when two of them overlap)."""
    t = ref_plain(term)
    found = []
    i = text.find(t)
    while i != -1:   # every i where text[i:i + len(t)] == t, in order
        before = text[i - 1] if i else " "
        after = text[i + len(t)] if i + len(t) < len(text) else " "
        if not _is_letter_or_digit(before) and not _is_letter_or_digit(after):
            found.append((i, i + len(t)))
        i = text.find(t, i + 1)
    return found


def ref_self_overlaps(term, text):
    occ = ref_occurrences(term, text)
    return any(b[0] < a[1] for a, b in zip(occ, occ[1:]))


def ref_keep(location, remote, inc, exc, fallback=True):
    loc = ref_plain(ref_read(location))
    hidden_by = [sp for t in exc for sp in ref_occurrences(t, loc)]
    for t in inc:
        for s, e in ref_occurrences(t, loc):
            if not any(s2 < e and s < e2 and e2 - s2 >= e - s for s2, e2 in hidden_by):
                return True
    if remote and fallback and not hidden_by and len(location) <= CUT:
        words = re.findall(r"[^\W_]+", loc)
        return not any(not w.isdigit() and w not in scraper.NO_PLACE_WORDS for w in words)
    return False


# ==========================================================================
# 2. Fuzz against the reference, and independence of list order
# ==========================================================================
_WORDS = ["uk", "us", "new", "york", "wales", "south", "remote", "or", "and", "hybrid", "u.k.", "u.s.", "St.",
          "albans", "ü", "İ", "É", "ß", "a.b.", "1", "ireland", "northern", "K", "u.k.u.s.", "a", "b", "uk uk",
          "Ünited", "ĸ", "anywhere", "the", "world"]
_SEPS = [" ", ", ", " / ", "; ", " | ", " - ", ".", "", "\n", "  ", "\t", "(", ")"]


def _random_location(rnd, words=_WORDS, seps=_SEPS, n=None):
    return "".join(rnd.choice(words) + rnd.choice(seps) for _ in range(rnd.randint(0, 8) if n is None else n))


def _random_term(rnd, words=_WORDS):
    return rnd.choice(words) if rnd.random() < 0.5 else " ".join(rnd.choice(words) for _ in range(rnd.randint(1, 3)))


def _no_self_overlap(location, inc, exc):
    """A phrase that overlaps itself ("a a" in "a a a") is found once at a time by the filter. That is
    T14R-3 below; the fuzz leaves those cases out so that it can pin everything else."""
    loc = ref_plain(ref_read(location))
    return not any(ref_self_overlaps(t, loc) for t in [*inc, *exc])


def test_fuzz_wide_alphabet_matches_the_reference():
    rnd = random.Random(20261218)
    compared = 0
    for _ in range(25000):
        location = _random_location(rnd)
        inc = [_random_term(rnd) for _ in range(rnd.randint(0, 3))]
        exc = [_random_term(rnd) for _ in range(rnd.randint(0, 3))]
        remote, fallback = rnd.random() < 0.5, rnd.random() < 0.8
        if not _no_self_overlap(location, inc, exc):
            continue
        compared += 1
        got = only(location, inc, exc, remote, accept_unspecified_remote=fallback)
        assert got == ref_keep(location, remote, inc, exc, fallback), (location, inc, exc, remote, fallback)
    assert compared > 20000


def test_fuzz_small_alphabet_gives_many_overlaps_and_still_matches_the_reference():
    rnd = random.Random(7)
    words = ["a", "b", "c"]
    compared = 0
    for _ in range(30000):
        location = " ".join(rnd.choice(words) for _ in range(rnd.randint(0, 8)))
        inc = [" ".join(rnd.choice(words) for _ in range(rnd.randint(1, 3))) for _ in range(rnd.randint(0, 3))]
        exc = [" ".join(rnd.choice(words) for _ in range(rnd.randint(1, 3))) for _ in range(rnd.randint(0, 3))]
        if not _no_self_overlap(location, inc, exc):
            continue
        compared += 1
        assert only(location, inc, exc) == ref_keep(location, False, inc, exc), (location, inc, exc)
    assert compared > 3000


def _long_location(rnd):
    """A location of CUT - 10 to CUT + 15 characters: filler that no listed word is in, then fuzz words, so
    that the cut falls in or next to a word, a phrase or an abbreviation with dots."""
    target = rnd.randint(CUT - 10, CUT + 15)
    parts, size = ["zz " * rnd.randint((CUT - 100) // 3, (CUT - 25) // 3)], 0
    size = len(parts[0])
    while size < target:
        piece = rnd.choice(_WORDS) + rnd.choice([" ", ", ", " ", "."])
        parts.append(piece)
        size += len(piece)
    return "".join(parts)[:target + rnd.randint(0, 3)]


def test_fuzz_around_the_10000_character_cut_matches_the_reference():
    rnd = random.Random(99)
    compared = 0
    for _ in range(3000):
        location = _long_location(rnd)
        inc = [_random_term(rnd) for _ in range(rnd.randint(1, 3))]
        exc = [_random_term(rnd) for _ in range(rnd.randint(0, 2))]
        remote = rnd.random() < 0.5
        if not _no_self_overlap(location, inc, exc):
            continue
        compared += 1
        assert only(location, inc, exc, remote) == ref_keep(location, remote, inc, exc), \
            (len(location), location[-40:], inc, exc, remote)
    assert compared > 1500


def test_fuzz_the_answer_does_not_depend_on_the_order_of_either_list_or_on_duplicates():
    rnd = random.Random(31)
    for _ in range(6000):
        location = _random_location(rnd, words=["a", "b", "c", "new", "york", "uk"], seps=[" ", ", ", " or "])
        inc = [_random_term(rnd, ["a", "b", "c", "new", "york", "uk"]) for _ in range(rnd.randint(0, 4))]
        exc = [_random_term(rnd, ["a", "b", "c", "new", "york", "uk"]) for _ in range(rnd.randint(0, 4))]
        remote = rnd.random() < 0.5
        base = only(location, inc, exc, remote)
        for _ in range(3):
            i2, e2 = inc[:], exc[:]
            rnd.shuffle(i2)
            rnd.shuffle(e2)
            assert only(location, i2, e2, remote) == base, (location, inc, exc, i2, e2)
        assert only(location, inc + inc, exc + exc[::-1], remote) == base, (location, inc, exc)


# ==========================================================================
# 3. Overlaps of every length order and geometry (the expected answers are worked out by hand)
# ==========================================================================
ROW = "aa bb cc dd"
#                  0123456789a
OVERLAPS = [
    # (location, include, exclude, kept)               geometry and length order
    (ROW, "bb", "aa bb cc", False),                    # inside a longer excluded phrase
    (ROW, "bb cc", "bb cc", False),                    # the same span, equal length: excluded wins
    (ROW, "aa bb cc", "bb", True),                     # the excluded phrase is shorter and inside
    (ROW, "aa bb", "bb cc dd", False),                 # partial overlap, excluded longer
    (ROW, "aa bb", "bb cc", False),                    # partial overlap, equal length
    (ROW, "aa bb cc", "cc dd", True),                  # partial overlap, excluded shorter
    (ROW, "cc dd", "aa bb cc", False),                 # mirrored: excluded longer, on the left
    (ROW, "cc dd", "bb cc", False),                    # mirrored: equal length
    (ROW, "bb cc dd", "aa bb", True),                  # mirrored: excluded shorter
    (ROW, "aa bb", "cc dd", True),                     # side by side: no overlap
    (ROW, "aa", "bb", True),                           # side by side, one word each
    ("aa bb xx aa bb", "aa bb", "bb xx", True),        # hides the first hit only; the second one counts
    ("aa bb xx aa bb", "aa bb", "xx aa bb", True),     # covers the second hit only; the first one counts
]
OVERLAPS += [
    ("aa bb xx aa bb", "aa bb", "aa bb xx aa bb", False),   # one excluded phrase hides both
    (ROW, "bb", "aa", True),                                 # an unrelated excluded word does not hide it
    (ROW, "dd", "dd", False),                                # same word on both lists, at the end
    ("aa", "aa", "aaa", True),                               # an excluded phrase that is not a whole word
]


@pytest.mark.parametrize("location,inc,exc,expected", OVERLAPS)
def test_overlap_geometry_and_length_order(location, inc, exc, expected):
    assert only(location, [inc], [exc]) is expected
    assert ref_keep(location, False, [inc], [exc]) is expected   # the reference agrees with the hand work


def test_phrases_that_only_touch_do_not_overlap():
    """Two whole-word phrases can touch when one ends, and the next starts, with a sign: ".uk" at 3..6
    meets the excluded "st." at 0..3. Touching is not overlapping, so the excluded one (as long) hides nothing."""
    assert only("st..uk", [".uk"], ["st."]) is True
    assert only("st..uk", [".uk"], ["st..uk"]) is False
    assert ref_keep("st..uk", False, [".uk"], ["st."]) is True


def test_two_excluded_phrases_either_order_and_a_second_included_phrase_that_is_not_hidden():
    assert only(ROW, ["bb"], ["aa", "bb cc"]) is False
    assert only(ROW, ["bb"], ["bb cc", "aa"]) is False
    assert only(ROW, ["bb", "dd"], ["aa bb cc"]) is True       # dd stands outside the excluded phrase
    assert only(ROW, ["dd", "bb"], ["aa bb cc"]) is True
    assert only(ROW, ["bb", "bb cc"], ["bb cc"]) is False      # both included hits are inside it


def test_an_included_phrase_inside_the_longer_included_one_is_not_hidden_by_the_excluded_short_one():
    # "ireland" is excluded, "northern ireland" included: the longer included phrase still counts
    assert only("Belfast, Northern Ireland", ["northern ireland"], ["ireland"]) is True
    assert only("Dublin, Ireland", ["northern ireland"], ["ireland"]) is False


# ==========================================================================
# 4. The 10,000 character cut
# ==========================================================================
@pytest.mark.parametrize("end", range(CUT - 8, CUT + 8))
def test_a_phrase_counts_only_when_it_ends_inside_the_first_10000_characters(end):
    """"uk" occupies the characters end-2 .. end-1. At 10,000 it is read, at 10,001 it is not."""
    location = " " * (end - 2) + "uk" + " tail and more"
    assert keeps(location) is (end <= CUT), end


@pytest.mark.parametrize("end", range(CUT - 8, CUT + 8))
def test_a_phrase_with_a_space_in_it_that_straddles_the_cut_is_not_read(end):
    phrase = "northern ireland"   # 16 characters
    location = " " * (end - len(phrase)) + phrase + " tail"
    assert keeps(location, include_locations=[phrase], exclude_locations=[]) is (end <= CUT), end


def test_a_word_that_runs_through_the_cut_is_dropped_whole_not_read_in_halves():
    # "ukraine" starts at 9,996: "ukr" lies inside the first 10,000 characters, but is not the word "uk"
    assert not keeps(" " * (CUT - 4) + "ukraine here")
    # "uk" followed at once by more letters at the cut is no "uk" either
    assert not keeps(" " * (CUT - 2) + "ukulele")


def test_what_comes_after_the_cut_is_never_read_for_either_list():
    far = " " * CUT
    assert not keeps(far + "London")                                       # an included place past the cut
    assert keeps("London " + far + "New York")                             # an excluded one past it is not seen
    assert keeps("London" + far + "x" * 100)


@pytest.mark.parametrize("pad", [CUT - len("remote"), CUT - len("remote") + 1, CUT + 5, 5 * CUT])
def test_the_plain_remote_fallback_needs_the_whole_location_to_be_read(pad):
    location = "Remote" + " " * pad
    assert keeps(location, remote=True) is (len(location) <= CUT)


def test_a_cut_location_never_gets_the_fallback_even_if_the_rest_is_spaces_or_filler_words():
    assert not keeps("Remote" + " " * (3 * CUT), remote=True)
    assert not keeps(("remote " * (4 * CUT // 10)), remote=True)    # 28,000 characters of a no-place word
    assert keeps(("remote " * (CUT // 7)).strip(), remote=True)     # 9,995 characters: whole, so the fallback applies


def test_the_cut_leaves_a_clean_empty_read_when_there_is_no_boundary_at_all():
    assert not keeps("x" * (5 * CUT))
    assert not keeps("x" * (5 * CUT), remote=True)
    assert not keeps("uk" * (5 * CUT), remote=True)
    assert not keeps("é" * (CUT + 1), remote=True)


def test_new_lines_and_other_whitespace_count_as_boundaries_at_the_cut():
    for gap in ("\n", "\r\n", "\t", " ", " "):
        assert keeps("x" * (CUT - 10) + gap + "uk" + gap + "y" * 50), repr(gap)
        assert not keeps("x" * (CUT - 1) + gap + "uk"), repr(gap)


# ==========================================================================
# 5. Case, Unicode, dots, "and" and "or"
# ==========================================================================
@pytest.mark.parametrize("location", ["LONDON", "london", "LoNdOn", "London, UK", "lOnDoN"])
def test_case_does_not_matter(location):
    assert keeps(location)


def test_case_in_the_settings_does_not_matter_either():
    assert only("London", ["LONDON"]) and only("LONDON", ["London"])
    assert not only("London", ["london"], ["LONDON"])


def test_non_ascii_places_match_in_any_case_when_the_settings_name_them():
    assert only("ZÜRICH, Switzerland", ["zürich"])
    assert only("zürich", ["ZÜRICH"])
    assert only("São Paulo", ["são paulo"], ["brazil"])
    assert not only("São Paulo, Brazil", ["são paulo"], ["são paulo"])


def test_an_ascii_look_alike_is_not_the_listed_place():
    assert not keeps("Kingdom of Elsewhere")      # Kelvin sign + "ingdom": no listed word in it
    assert not keeps("ＵＫ")                           # full-width letters
    assert not keeps("ÜK")


@pytest.mark.parametrize("location,expected", [
    ("U.K.", True), ("U.K", True), ("u.k.", True), ("(U.K.)", True), ("U.K., Remote", True),
    ("Remote, U.K.", True), ("Remote - U.K.", True), ("U.K.Remote", True), ("UK.", True),
    ("London, U.K.", True), ("U.K./U.S.", True),        # uk is read; us stands apart from it
    ("U.S.", False), ("U.S", False), ("U.S.A.", False), ("USA", False), ("Remote, U.S.", False),
    ("U.S.-based", False),
    ("St. Albans", False), ("St. Albans, UK", True),    # a dot after a longer word is left alone
    ("D.C.", False), ("e.g. London", True),
])
def test_dots_in_abbreviations(location, expected):
    assert keeps(location, remote="remote" in location.lower()) is expected


def test_u_k_u_s_run_together_is_one_abbreviation_not_two_places():
    """Regression lock. "u.k.u.s." is a single run of letters with dots: it is read as the one word
    "ukus", which is neither "uk" nor "us". Nothing in the README says more; this pins what it does."""
    assert not keeps("u.k.u.s.")
    assert scraper._plain_location("u.k.u.s.") == "ukus"
    assert scraper._plain_location("U.K.U.S") == "ukus"


@pytest.mark.parametrize("raw,plain", [
    ("U.K.", "uk"), ("U.K", "uk"), ("U.S.A.", "usa"), ("u.k.x1", "uk.x1"), ("A.B.C.D", "abcd"),
    ("1.a", "1.a"), ("a.1", "a.1"), ("a.", "a."), (".a.b", ".ab"), ("xx.a.b.", "xx.ab"), ("e.g.,", "eg,"),
    ("St. Albans", "st. albans"), ("a. b", "a. b"), ("a.b.c.d.e.f", "abcdef"), ("a..b", "a..b"),
])
def test_plain_location_reads_only_letters_with_dots_between_them(raw, plain):
    assert scraper._plain_location(raw) == plain
    assert ref_plain(raw) == plain


def test_the_settings_are_read_the_same_way_as_the_adverts():
    assert only("UK", ["u.k."]) and only("U.K.", ["uk"]) and only("U.K.", ["U.K"])
    assert not only("U.S., UK", ["uk"], ["u.s.", "uk"])
    assert only("Washington, D.C.", ["d.c."]) and only("Washington, DC", ["d.c."]) and only("Washington, D.C", ["dc"])


def test_a_place_with_a_dot_after_a_longer_word_still_matches_as_written():
    assert only("St. Albans, England", ["st. albans"])
    assert not only("St Albans, England", ["st. albans"])


@pytest.mark.parametrize("location,inc,exc,expected", [
    ("London and Paris", ["london"], ["paris"], True),        # one good place is enough, "and" or not
    ("London and Paris", ["paris"], ["london"], True),
    ("London and Paris", ["london"], ["london", "paris"], False),
    ("London and Paris", ["berlin"], [], False),
    ("Paris and Berlin", ["london"], ["paris"], False),
    ("London or Paris", ["london"], ["paris", "or"], True),   # an excluded "or" is not near london
    ("Tyne and Wear", ["tyne and wear"], [], True),           # "and" inside a listed place
    ("Tyne and Wear", ["wear"], ["tyne and wear"], False),
    ("Tyne and Wear", ["wear"], ["wear"], False),
    ("Tyne and Wear; Wear", ["wear"], ["tyne and wear"], True),
    ("Newcastle or Tyne and Wear", ["tyne and wear"], ["newcastle"], True),
    ("Stoke-on-Trent or Leeds", ["stoke-on-trent"], ["leeds"], True),
    ("Cork or Dublin", ["cork"], ["dublin"], True),            # "or" is part of the word "Cork"
    ("Oregon", ["or"], [], False),                             # and "or" is not found inside "Oregon"
    ("Portland, OR", ["or"], [], True),                        # but a separate word "OR" is
    ("Orléans", ["or"], [], False),
    ("Sandwell and Dudley", ["and"], [], True),               # a listed word "and" is just a word
    ("England/Wales", ["wales"], ["england"], True),
    ("England | Wales", ["england"], ["wales"], True),
])
def test_and_or_as_joiners_and_as_part_of_names(location, inc, exc, expected):
    assert only(location, inc, exc) is expected
    assert ref_keep(location, False, inc, exc) is expected


# ==========================================================================
# 6. Empty and blank locations, and the fallback
# ==========================================================================
@pytest.mark.parametrize("location", ["", " ", "   \t\n", " ", "​", "-", "()", "...", "1", "2026"])
def test_a_location_with_no_words_names_no_place(location):
    assert keeps(location, remote=True) is True
    assert keeps(location, remote=False) is False
    assert keeps(location, remote=True, accept_unspecified_remote=False) is False


@pytest.mark.parametrize("location", ["Remote", "REMOTE", "remote ", "Remote - Worldwide", "Hybrid", "Anywhere",
                                      "Remote or Hybrid", "Remote, Multiple Locations", "Fully Remote",
                                      "Work from home", "Remote-friendly", "Anywhere in the World",
                                      "Remote, Any location", "Fully distributed team"])
def test_the_fallback_is_the_only_way_in_for_a_plain_remote_role(location):
    assert keeps(location, remote=True) is True
    assert keeps(location, remote=True, accept_unspecified_remote=False) is False
    assert keeps(location, remote=False) is False          # not a remote role: no fallback


def test_the_fallback_does_not_rescue_a_place_that_is_not_listed():
    for location in ("Remote - Brazil", "Remote or Brazil", "Remote and Tokyo", "Remote - The Hague",
                     "Remote (Leeds)", "Remote - World Trade Centre"):
        assert not keeps(location, remote=True), location


def test_the_fallback_also_needs_the_settings_flag_to_be_true_and_defaults_to_true():
    cfg = {k: v for k, v in SHIPPED.items() if k != "accept_unspecified_remote"}
    job = scraper.Job(company="a", title="t", location="Remote", url="", source="s", remote=True)
    assert scraper.location_ok(job, cfg) is True
    assert scraper.location_ok(job, {**cfg, "accept_unspecified_remote": False}) is False


@pytest.mark.parametrize("exclude", ["remote", "hybrid", "or", "and", "the", "world", "any", "team", "friendly"])
def test_an_excluded_no_place_word_drops_a_remote_role_that_has_that_word(exclude):
    """The excluded phrase is itself one of NO_PLACE_WORDS: it still drops the role (R3)."""
    assert exclude in scraper.NO_PLACE_WORDS
    location = f"Remote {exclude}"
    assert keeps(location, remote=True) is True                                    # kept without the exclusion
    assert keeps(location, remote=True, exclude_locations=[exclude]) is False


def test_an_excluded_word_that_is_in_no_place_words_is_not_near_an_included_place():
    assert only("London or Paris", ["london"], ["or"]) is True           # london is kept: "or" is elsewhere
    assert only("Remote or Hybrid", [], ["or"], remote=True) is False
    assert only("London, Remote", ["london"], ["remote"]) is True        # an included hit stands apart
    assert only("Remote UK", ["remote uk"], ["remote"]) is True          # longer included phrase beats shorter excluded


def test_an_excluded_word_far_from_the_role_cannot_rescue_or_drop_a_listed_place():
    assert only("Remote - London", ["london"], ["hybrid"], remote=True) is True


@pytest.mark.parametrize("word", scraper.NO_PLACE_WORDS)
def test_every_no_place_word_alone_names_no_place_and_a_real_place_beside_it_does(word):
    assert keeps(f"Remote {word}", remote=True) is True, word
    assert keeps(f"{word.upper()}", remote=True) is True, word
    assert keeps(f"Remote {word} Brazil", remote=True) is False, word
    assert keeps(f"Remote {word} Brazil", remote=False) is False, word


def test_the_seven_words_added_for_r4_are_in_the_list():
    for word in ("or", "and", "any", "team", "friendly", "the", "world"):
        assert word in scraper.NO_PLACE_WORDS


def test_no_place_words_are_single_lower_case_words_or_they_could_never_match():
    for word in scraper.NO_PLACE_WORDS:
        assert word == word.lower() and re.fullmatch(r"[^\W_]+", word) and not word.isdigit(), word
    assert len(set(scraper.NO_PLACE_WORDS)) == len(scraper.NO_PLACE_WORDS)


def test_names_a_place_ignores_numbers_and_signs():
    assert not scraper.names_a_place("remote 100% 2 3")
    assert scraper.names_a_place("remote 2nd floor")
    assert not scraper.names_a_place("")
    assert not scraper.names_a_place("_ - __")


def test_the_shipped_acceptance_examples_still_hold():
    for location, remote, expected in [
            ("London or New York", False, True), ("Remote - Brazil", True, False), ("Remote", True, True),
            ("Remote (UK)", True, True), ("Sydney, New South Wales, Australia", False, False),
            ("Remote, Great Britain", True, True), ("Belfast, Northern Ireland", False, True),
            ("Dublin, Ireland", False, False), ("Cardiff, Wales", False, True),
            ("Remote or Hybrid", True, True), ("U.K.", False, True), ("New York, U.S.A.", False, False)]:
        assert keeps(location, remote) is expected, location


# ==========================================================================
# 7. Run time on adversarial input
# ==========================================================================
def _timed(location, remote=True, limit=2.0, **lists):
    start = time.perf_counter()
    keeps(location, remote, **lists)
    spent = time.perf_counter() - start
    assert spent < limit, (spent, location[:30], len(location))


@pytest.mark.parametrize("make", [
    lambda n: " " * n, lambda n: "x" * n, lambda n: "uk " * n, lambda n: "u.k." * n, lambda n: "a." * n,
    lambda n: "a.b." * n, lambda n: ("us " * n), lambda n: "remote " * n, lambda n: "new york " * n,
    lambda n: "\n" * n, lambda n: "é" * n, lambda n: "İ" * n, lambda n: ("x " * 500) + "uk" * n,
    lambda n: "." * n, lambda n: "a.a.a.a.a.a.a.a." * (n // 16) + "1",
])
@pytest.mark.parametrize("size", [999, 1000, CUT - 1, CUT, CUT + 1, CUT + 2, 40_000, 3_000_000])
def test_a_location_of_any_size_is_judged_at_once(make, size):
    _timed(make(size)[:size])


def test_many_overlapping_matches_of_long_lists_are_judged_at_once():
    many = ["uk"] * 60 + [f"uk {i}" for i in range(60)] + ["u.k."] * 20
    _timed("uk " * 330, include_locations=many, exclude_locations=many[::-1], limit=3.0)
    _timed("a " * 500, include_locations=["a"] * 100, exclude_locations=["a a"] * 100, limit=3.0)
    _timed("a a " * 250, include_locations=["a", "a a", "a a a"], exclude_locations=["a a a a"] * 50, limit=3.0)


def test_one_location_with_every_shipped_phrase_many_times_is_judged_at_once():
    words = SHIPPED["include_locations"] + SHIPPED["exclude_locations"]
    _timed(" / ".join(words) * 12, limit=2.0)
    _timed((" or ".join(words) + " ") * 12, False, limit=2.0)


def test_a_huge_location_does_not_make_the_time_depend_on_its_length():
    start = time.perf_counter()
    keeps("London " + " " * 200_000, remote=True)
    small = time.perf_counter() - start
    start = time.perf_counter()
    keeps("London " + " " * 20_000_000, remote=True)
    large = time.perf_counter() - start
    assert large < small + 1.0, (small, large)


# ==========================================================================
# 8. Findings (strict xfails). Every one stands for a case the README promises, or a plain reading of it.
# ==========================================================================
@pytest.mark.parametrize("location", ["Łuków, Poland", "Bydgoszcz-Łuków", "Çuk"])
def test_t14r_1_a_non_ascii_letter_next_to_a_listed_abbreviation_is_part_of_a_longer_word(location):
    assert not keeps(location)


@pytest.mark.parametrize("location,inc,kept", [
    ("Łódź, UK", ["uk"], True),                 # a non-ASCII word next to the place, with a comma between
    ("UK–Łuków", ["uk"], True),                 # a dash between is still a word boundary
    ("uk Łuków", ["uk"], True),            # so is a no-break space
    ("ukß", ["uk"], False), ("ßuk", ["uk"], False), ("ukΑ", ["uk"], False), ("ukя", ["uk"], False),
    ("uk中", ["uk"], False),                     # a letter of any alphabet makes it a longer word
    ("٣uk", ["uk"], False), ("uk٣", ["uk"], False),   # an Arabic-Indic digit too, like 3uk
    ("uk_london", ["uk"], True), ("london_uk", ["uk"], True),    # "_" is not a letter (as in names_a_place)
    ("Zürich, Switzerland", ["zürich"], True),  # a listed place with a non-ASCII letter in it
    ("Zürichsee", ["zürich"], False), ("Großzürich", ["zürich"], False),
    ("München", ["münchen"], True), ("Münchenstein", ["münchen"], False),
])
def test_t14r_1_whole_words_hold_for_letters_and_digits_of_any_alphabet(location, inc, kept):
    assert only(location, inc) is kept
    assert ref_keep(location, False, inc, []) is kept


@pytest.mark.parametrize("location", ["Remote - ON", "Remote (IN)", "Remote, OR"])
def test_t14r_2_a_remote_role_in_a_state_or_province_code_is_not_a_role_that_names_no_place(location):
    assert not keeps(location, remote=True)


@pytest.mark.parametrize("location", [
    "Remote - ON", "Remote – ON", "Remote/ON", "Remote (IN)", "Remote [IN]", "Remote, OR", "Remote, OR.",
    "Remote ON", "Remote OR ", "Remote | IN", "Remote; ON", "Fully Remote - IN", "Remote (OR), Hybrid",
    "Remote - IN, Remote - ON", "Work from home - OR",
])
def test_t14r_2_a_capital_code_that_ends_the_location_or_a_part_of_it_names_a_place(location):
    assert scraper.names_a_place(location), location
    assert keeps(location, remote=True) is False


@pytest.mark.parametrize("location", [
    "Remote in", "Remote on site", "On site", "Remote or Hybrid", "Remote or hybrid", "Work from home",
    "REMOTE OR HYBRID", "Remote OR Hybrid", "REMOTE - ON SITE", "IN", "ON", "OR", " OR ", "(OR)", "Remote - on",
    "Remote, or", "Remote (in)", "Remote - On", "Remote, Or", "remote in the world", "Hybrid in office",
])
def test_t14r_2_the_same_words_are_still_filler_in_normal_wording(location):
    assert not scraper.names_a_place(location), location
    assert keeps(location, remote=True) is True


def test_t14r_2_a_listed_place_beside_a_code_is_still_found_and_a_code_does_not_hide_it():
    assert keeps("London, ON", remote=False) is True         # an included place wins as before
    assert keeps("Remote - UK, OR", remote=True) is True
    assert only("Remote - ON", ["on"], []) is True            # a user who lists "on" still gets a hit


def test_t14r_2_the_code_check_is_linear_on_a_long_location():
    _timed("Remote " + "OR " * 330, limit=0.5)                # every code is followed by another one
    _timed("Remote - " + " " * 980 + "ON", limit=0.5)


@pytest.mark.parametrize("location,inc,exc", [("a a a", ["a"], ["a a"]), ("b b b a b", ["b a"], ["b b"]),
                                              ("uk uk uk", ["uk"], ["uk uk"])])
def test_t14r_3_every_occurrence_of_an_excluded_phrase_counts_also_when_they_overlap(location, inc, exc):
    assert ref_keep(location, False, inc, exc) is False    # what the README rule says
    assert only(location, inc, exc) is False


@pytest.mark.parametrize("location,inc,exc,expected", [
    ("a a a", ["a a"], ["a"], True),            # an included phrase that overlaps itself counts at each place
    ("c a a a", ["a a"], ["c a"], True),       # "c a" hides "a a" at 2-5, not the one at 4-7
    ("b a b a b", ["b a b"], ["x b a"], True),
    ("uk uk uk", ["uk uk"], ["uk uk uk"], False),
    ("x a a a y", ["y"], ["a a"], True),        # an overlap far away hides nothing
])
def test_t14r_3_overlapping_occurrences_also_count_for_included_phrases(location, inc, exc, expected):
    assert ref_keep(location, False, inc, exc) is expected
    assert only(location, inc, exc) is expected


def test_t14r_3_fuzz_small_alphabet_with_the_overlapping_cases_matches_the_reference():
    rnd = random.Random(14_03)
    words = ["a", "b"]
    overlapping = 0
    for _ in range(20000):
        location = " ".join(rnd.choice(words) for _ in range(rnd.randint(0, 9)))
        inc = [" ".join(rnd.choice(words) for _ in range(rnd.randint(1, 3))) for _ in range(rnd.randint(0, 3))]
        exc = [" ".join(rnd.choice(words) for _ in range(rnd.randint(1, 3))) for _ in range(rnd.randint(0, 3))]
        remote = rnd.random() < 0.5
        overlapping += not _no_self_overlap(location, inc, exc)
        assert only(location, inc, exc, remote) == ref_keep(location, remote, inc, exc), (location, inc, exc, remote)
    assert overlapping > 2000


@pytest.mark.parametrize("make", [lambda n: "a " * n, lambda n: "uk " * n, lambda n: "a" * n, lambda n: " " * n])
def test_t14r_3_finding_every_start_is_still_linear(make):
    _timed(make(20_000), limit=1.0, include_locations=["a a a a", "uk uk"], exclude_locations=["a a", "uk uk uk"])
