"""Step A: platform normalisation and role keys (document 11 §3, decision MS).

Excel's SUMIFS matches text case-insensitively, so in the workbook "Mulesoft" is MuleSoft
(Calc!E37 `SUMIFS(Scope_Hours,Scope_Platform,B37,Scope_Role,C37)`). The engine does the same,
explicitly, and goes one step further for platforms: the rule set's aliases (abbreviations and
the MuleSoft spellings a worksheet import has carried). Roles are matched by the same key with
no aliases (refinement 1 §5); `snap_role` and `gsim.role` are never rewritten.
"""
import re

_SPACES = re.compile(r"\s+")


def key(text: str) -> str:
    """lower(collapse_spaces(trim(text)))."""
    return _SPACES.sub(" ", (text or "").strip()).lower()


role_key = key


def canon(platform: str, params: dict) -> str:
    """The canonical platform name: the alias for `key(platform)`, else the canonical name whose
    key matches, else the platform as written (trimmed) — an unknown platform is kept, and
    UNKNOWN_PLATFORM says so (document 11 §3)."""
    k = key(platform)
    aliases = params["platforms"]["aliases"]
    if k in aliases:
        return aliases[k]
    for name in params["platforms"]["canonical"]:
        if key(name) == k:
            return name
    return (platform or "").strip()
