"""URL slug generator: lowercase ASCII words joined by single hyphens, truncated to max_len."""
import re


def slugify(title: str, max_len: int) -> str:
    slug = re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')
    return slug[:max_len].rstrip('-')
