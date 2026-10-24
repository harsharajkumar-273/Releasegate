"""Seeded defect: ties keep first-seen order instead of alphabetical order."""
from collections import Counter


def top_k_frequent(words, k):
    return [word for word, _ in Counter(words).most_common(k)]
