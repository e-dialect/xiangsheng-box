"""Shared point matching for the guide endpoint and its availability flag."""

from guantou.dialect_codes import resolve_dialect


def shared_pinyin_code(dialect, coverage, owner_id, scope):
    if not isinstance(coverage, list) or (scope is not None and owner_id not in scope):
        return None
    code = dialect.qualified_code
    if code in coverage:
        return code
    # Only accept a registered alias still resolving to this exact point.
    # A physical path takes precedence, and competing aliases are ambiguous.
    for alias in coverage:
        if (
            isinstance(alias, str)
            and alias in dialect.aliases
            and resolve_dialect(alias) == dialect
        ):
            return alias
    return None
