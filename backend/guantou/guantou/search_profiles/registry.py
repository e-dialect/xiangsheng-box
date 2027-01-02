"""Resolve profiles by complete path segments, never by station nickname."""

from .base import BaseDialectSearchProfile
from .puxian import PuxianSearchProfile

BASE = BaseDialectSearchProfile()
PROFILES = (PuxianSearchProfile(),)


def get_search_profile(dialect_codes=(), station_root=""):
    if isinstance(dialect_codes, str):
        dialect_codes = [dialect_codes]
    codes = tuple(dialect_codes or ()) or ((station_root,) if station_root else ())
    if not codes:
        return BASE
    return max(
        (
            profile
            for profile in PROFILES
            if all(
                code
                and (
                    code == profile.root_code
                    or code.startswith(profile.root_code + ".")
                )
                for code in codes
            )
        ),
        key=lambda profile: len(profile.root_code),
        default=BASE,
    )
