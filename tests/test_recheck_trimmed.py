"""M1-14 re-check (tester): what the trim of the redirect fuzz (12,000 -> 3,000 addresses, commit 9e8a649)
could have lost, covered again at a lower cost.

The old test drew 12,000 addresses from one seed; the new one keeps the first 3,000 of the same draw.
The other 9,000 (7,435 of them not in the first 3,000) were replayed once by hand and all kept to the
board's own host. Here: every pair of fragments (so every two-piece combination the random draw can
only hit by luck), and 3,000 more random addresses from a new seed, longer than before (up to 10 pieces).
"""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scraper  # noqa: E402,F401
from test_security_review import clean_env  # noqa: E402,F401
from test_security_review_retest import _FRAGMENTS, _assert_only_the_boards_own_host  # noqa: E402


def test_every_pair_of_fragments_is_a_redirect_that_stays_on_the_boards_own_host(clean_env):
    for a in _FRAGMENTS:
        for b in _FRAGMENTS:
            _assert_only_the_boards_own_host(a + b)


def test_longer_random_redirect_addresses_from_a_new_seed_stay_on_the_boards_own_host(clean_env):
    rnd = random.Random(20261218)
    for _ in range(3000):
        _assert_only_the_boards_own_host("".join(rnd.choice(_FRAGMENTS) for _ in range(rnd.randint(3, 10))))
