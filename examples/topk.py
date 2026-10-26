"""Most frequent words, ties broken alphabetically."""
from collections import Counter


def top_k_frequent(words: list, k: int) -> list:
    counts = Counter(words)
    return [word for word, _ in sorted(counts.items(), key=lambda item: (-item[1], item[0]))][:k]
