"""Seeded defect: truncation can leave a trailing hyphen."""
import re


def slugify(title, max_len):
    slug = re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')
    return slug[:max_len]
