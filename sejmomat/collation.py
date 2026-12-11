"""Polish alphabetical order: ą right after a, ć after c, ł after l, ń after n, ó after o, ś after s,
ź and ż after z (Python's own sorting puts them all after z). Used wherever names are listed for
readers: the MP list, committees and their members, tags, constituencies, Kompas and the tier list."""

_ALPHABET = "aąbcćdeęfghijklłmnńoóprsśtuvwxyzźż"
_RANK = {ch: i for i, ch in enumerate(_ALPHABET)}


def polish_key(text):
    """Sort key in Polish alphabetical order, ignoring case; characters outside the alphabet
    (digits, spaces, hyphens, q) after its letters, by code point."""
    return [_RANK.get(ch, 100 + ord(ch)) for ch in (text or "").lower()]


def surname_key(full_name):
    """An MP's "First Last" sorted by the last word, then the whole name."""
    name = full_name or ""
    return polish_key(name.split()[-1] if name.split() else ""), polish_key(name)


def sort_pl(items, attribute=None, reverse=False):
    """The Jinja filter `sort_pl`: like `sort`, in Polish order."""
    get = (lambda x: x) if attribute is None else (lambda x: x[attribute] if isinstance(x, dict) else getattr(x, attribute))
    return sorted(items, key=lambda x: polish_key(str(get(x))), reverse=reverse)
