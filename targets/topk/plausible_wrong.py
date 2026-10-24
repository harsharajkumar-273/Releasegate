"""Plausible but wrong fix: breaks ties case-insensitively."""
from collections import Counter


def top_k_frequent(words, k):
    counts = Counter(words)
    return sorted(counts, key=lambda word: (-counts[word], word.lower()))[:k]
