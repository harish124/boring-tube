import re
from functools import lru_cache

# A query word this short must match exactly; one typo in three letters would match nearly anything.
EXACT_ONLY_MAX_LENGTH = 3
# Up to this length one typo is forgiven; longer words forgive two.
ONE_TYPO_MAX_LENGTH = 7
ONE_TYPO = 1
TWO_TYPOS = 2
HALF = 2
# One search runs this for every title, so the query's words are worked out once and remembered.
SEARCHES_REMEMBERED = 64
# Words that say nothing about a topic; they never count towards a match, so "how to get into google" is about google.
FILLER_WORDS = frozenset("a an and are as at be by do for from get how i in into is it of on or the to what why with you".split())
# A swapped pair is spotted by looking two letters back in each word.
TWO_BACK = 2


def _typos_allowed(word):
    if len(word) <= EXACT_ONLY_MAX_LENGTH:
        return 0
    return ONE_TYPO if len(word) <= ONE_TYPO_MAX_LENGTH else TWO_TYPOS


def edit_distance(first, second):
    """Typos between two words: a wrong, missing or extra letter, or two neighbours swapped, each count 1."""
    before_previous, previous = None, list(range(len(second) + 1))
    for row_number, letter in enumerate(first, start=1):
        current = [row_number]
        for column, other in enumerate(second, start=1):
            cost = min(previous[column] + 1, current[column - 1] + 1, previous[column - 1] + (letter != other))
            swapped = row_number > 1 and column > 1 and letter == second[column - TWO_BACK] and first[row_number - TWO_BACK] == other
            if swapped:
                cost = min(cost, before_previous[column - TWO_BACK] + 1)
            current.append(cost)
        before_previous, previous = previous, current
    return previous[-1]


def _word_matches(word, title_word):
    # A half-typed word is compared with the start of the title word, so "pyhto" finds "python".
    if title_word.startswith(word):
        return True
    allowed = _typos_allowed(word)
    if not allowed:
        return False
    # Two words further apart in length than the allowance cannot be that few typos apart.
    if abs(len(word) - len(title_word)) <= allowed and edit_distance(word, title_word) <= allowed:
        return True
    return len(title_word) > len(word) and edit_distance(word, title_word[:len(word)]) <= allowed


@lru_cache(maxsize=SEARCHES_REMEMBERED)
def significant_words(query):
    """The words of a case-folded query that carry meaning; a query of only filler words keeps them all."""
    words = re.findall(r"\w+", query)
    return tuple(word for word in words if word not in FILLER_WORDS) or tuple(words)


def match_count(query, title):
    """How many significant query words are near some word of the (case-folded) title."""
    title_words = re.findall(r"\w+", title)
    return sum(any(_word_matches(word, title_word) for title_word in title_words) for word in significant_words(query))


def matches_needed(query):
    """A title is a close match when at least half the significant query words are near its words."""
    return max(1, (len(significant_words(query)) + 1) // HALF)
