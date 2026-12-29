"""Code selection shared by the Gold and BPS KBLI indexers."""

import argparse
import re

KBLI_CODE_RE = re.compile(r"^\d{5}$")


def parse_only_codes(raw: str | None) -> list[str] | None:
    """Validate --only and preserve the order of the first occurrence of each code."""
    if not raw:
        return None

    codes = []
    for token in raw.split(","):
        code = token.strip()
        if not KBLI_CODE_RE.match(code):
            raise argparse.ArgumentTypeError(
                f"invalid KBLI code {code!r} in --only — expected 5-digit numeric",
            )
        codes.append(code)
    return list(dict.fromkeys(codes))
