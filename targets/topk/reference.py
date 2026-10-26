"""Trusted oracle: count, then sort by descending count and ascending word."""


def top_k_frequent(words, k):
    counts = {}
    for word in words:
        counts[word] = counts.get(word, 0) + 1
    return sorted(counts, key=lambda word: (-counts[word], word))[:k]
