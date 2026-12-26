"""Assertions on whole printed amount rows across pypdf cell layouts."""


def assert_amount_rows(text: str, *rows: str) -> None:
    """Require consecutive rows, preserving signs, currency, digits and order."""
    # The old extractor started the amount cell on a new line. Nothing
    # except the boundary immediately before a money cell is interchangeable.
    joined = text.replace("\n IDR ", " IDR ").replace("\n − IDR ", " − IDR ")
    expected = "\n".join(rows)
    assert f"\n{expected}\n" in f"\n{joined}\n", expected
