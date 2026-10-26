"""Trusted oracle, written as a character loop so it shares no code shape with the implementation."""


def slugify(title, max_len):
    out = []
    pending = False
    for ch in title.lower():
        if ch.isascii() and ch.isalnum():
            if pending and out:
                out.append('-')
            pending = False
            out.append(ch)
        else:
            pending = True
    return ''.join(out)[:max_len].rstrip('-')
