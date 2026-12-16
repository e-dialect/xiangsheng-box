"""Resolve physical dialect paths and explicit, unambiguous historical aliases."""

from .models import Dialect


def _walk(parts, parent=None):
    for code in parts:
        parent = Dialect.objects.filter(parent=parent, code=code).first()
        if parent is None:
            break
    return parent


def resolve_dialect(qualified_code):
    if not qualified_code:
        return None
    parts = qualified_code.split(".")
    current = _walk(parts)
    if current is not None:
        return current

    # JSON containment is not supported by all database engines. The alias
    # lookup path is only used after a physical path misses.
    rows = list(Dialect.objects.exclude(aliases=[]).only("code", "parent", "aliases"))
    for size in range(len(parts), 0, -1):
        prefix = ".".join(parts[:size])
        matches = [row for row in rows if prefix in row.aliases]
        if matches:
            return _walk(parts[size:], matches[0]) if len(matches) == 1 else None
    return None


def canonical_qualified_code(code: str) -> str:
    """Return the current physical path, or an empty string for a missing path."""
    node = resolve_dialect(code)
    return node.qualified_code if node is not None else ""
