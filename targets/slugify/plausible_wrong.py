"""Plausible but wrong fix: truncates before collapsing separators."""
import re


def slugify(title, max_len):
    return re.sub(r'[^a-z0-9]+', '-', title.lower()[:max_len]).strip('-')
