"""Translate former catalogue labels without rewriting installed themes or IDs."""

_LABELS = (("罐头卡", "录音卡"), ("中秋听罐头", "中秋听乡音"))


def catalog_text(text):
    for old, current in _LABELS:
        text = text.replace(old, current)
    return text


def catalog_aliases(text):
    """Both old clients and new ones may be filtering an older catalogue."""
    current = catalog_text(text)
    legacy = current
    for old, new in _LABELS:
        legacy = legacy.replace(new, old)
    return {current, legacy}
