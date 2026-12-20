"""Translate former catalogue labels without rewriting installed themes or IDs."""

import json

from django.db.models import TextField, Value
from django.db.models.functions import Replace

_LABELS = (("罐头卡", "录音卡"), ("中秋听罐头", "中秋听乡音"))


def catalog_text(text):
    for old, current in _LABELS:
        text = text.replace(old, current)
    return text


def displayed_catalog_field(field, *, json_text=False):
    """Match substrings of displayed labels before filtering and pagination."""
    for old, current in _LABELS:
        pairs = [(old, current)]
        if json_text:
            # SQLite can store non-ASCII JSON as escape sequences.
            pairs.append((json.dumps(old)[1:-1], json.dumps(current)[1:-1]))
        for source, target in pairs:
            field = Replace(
                field, Value(source), Value(target), output_field=TextField()
            )
    return field
