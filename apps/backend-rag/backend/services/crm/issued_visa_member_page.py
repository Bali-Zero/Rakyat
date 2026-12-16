"""Validate the signed reader's earlier passport page for an already registered family member."""

from datetime import date

from pydantic import BaseModel, ConfigDict, Field


class MemberPage(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    received_on: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
    printed_birth: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
    names_line: str = Field(pattern=r"^P[A-Z<][A-Z]{3}[A-Z<]{39}$")
    numbers_line: str = Field(
        pattern=r"^[A-Z0-9<]{9}[0-9][A-Z<]{3}[0-9]{7}[MFX<][0-9]{7}[A-Z0-9<]{14}[0-9<][0-9]$"
    )


def _digit(value: str, check: str) -> bool:
    alphabet = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    total = sum(
        (0 if c == "<" else alphabet.index(c)) * (7, 3, 1)[i % 3] for i, c in enumerate(value)
    )
    return str(total % 10) == check


def matches_grant(page: MemberPage, grant: dict[str, str]) -> bool:
    line = page.numbers_line
    family, sep, given = page.names_line[5:].partition("<<")
    family = " ".join(family.replace("<", " ").split())
    given = " ".join(given.replace("<", " ").split())
    if not (sep and family and given and grant.get("passport_expiry")):
        return False
    try:
        earlier = date.fromisoformat(page.received_on) < date.fromisoformat(grant["issue_date"])
        born = date.fromisoformat(grant["birth_date"])
        expiry = date.fromisoformat(grant["passport_expiry"])
    except ValueError:
        return False
    return (
        earlier
        and grant["name"] in {family + " " + given, given + " " + family}
        and page.printed_birth == born.isoformat()
        and line[:9].rstrip("<") == grant["passport"]
        and line[13:19] == born.strftime("%y%m%d")
        and line[21:27] == expiry.strftime("%y%m%d")
        and all(_digit(line[a:b], line[c]) for a, b, c in ((0, 9, 9), (13, 19, 19), (21, 27, 27)))
        and _digit(line[:10] + line[13:20] + line[21:43], line[43])
    )
