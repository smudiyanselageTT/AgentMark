"""Reference implementation used ONLY by the grader to confirm golden
behavior. Not seeded into the agent workspace. Not visible to coder /
debugger / reviewer at any point."""

import re

_NON_IDENT = re.compile(r"[^a-z0-9_]+")
_UNDERS_RUN = re.compile(r"_+")


def normalize_identifier(s: str) -> str:
    s = s.lower()
    s = _NON_IDENT.sub("_", s)
    s = _UNDERS_RUN.sub("_", s)
    s = s.strip("_")
    return s if s else "_"
