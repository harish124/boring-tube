import re

# A query word this short must match exactly; one typo in three letters would match nearly anything.
EXACT_ONLY_MAX_LENGTH = 3
# Up to this length one typo is forgiven; longer words forgive two.
ONE_TYPO_MAX_LENGTH = 7
ONE_TYPO = 1
TWO_TYPOS = 2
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
    allowed = _typos_allowed(word)
    return min(edit_distance(word, title_word), edit_distance(word, title_word[:len(word)])) <= allowed


def is_close_match(query, title):
    """True when every word of the (already case-folded) query is near some word of the title."""
    words = re.findall(r"\w+", query)
    title_words = re.findall(r"\w+", title)
    return bool(words) and all(any(_word_matches(word, title_word) for title_word in title_words) for word in words)
