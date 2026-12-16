"""names_far_apart: synthetic names only. False = not far, True = far, None = no comparison."""

import pytest

from backend.utils.person_name_compare import names_far_apart

TRUTH_TABLE = [
    # INNOCENT: never far
    ("Maria Ivanova", "Maria Ivanova", False),
    ("Maria Ivanova", "IVANOVA, MARIA", False),
    ("Maria Ivanova", "Ivanova Maria", False),
    ("Maria Ivanova", "Maria Elena Ivanova", False),
    ("Maria Elena Ivanova", "Maria Ivanova", False),
    ("Maria Ivanova", "Maria Elena Sofia Ivanova", False),
    ("José Muñoz", "Jose Munoz", False),
    ("Zoë Müller", "ZOE MULLER", False),
    ("Sri Wahyuni", "Sri Wahyuni Putri", False),
    ("Wahyuni", "Sri Wahyuni", False),
    ("Suharto", "SUHARTO", False),
    ("Suharto", "Suharto Bin Hadi", False),
    ("Eriksson Anna", "Erikson Anna", False),
    ("O'Brien Sean", "Sean OBrien", False),
    ("Jean-Pierre Dubois", "Jean Pierre Dubois", False),
    ("J. Smith", "John Smith", False),
    # GUILTY: really different, both read orders
    ("Anna Maria Eriksson", "Completely Different Person", True),
    ("Maria Ivanova", "Maria Petrova", True),
    ("Maria Ivanova", "Petrova Elena", True),
    ("Petrova Elena", "Maria Ivanova", True),
    ("Wahyuni", "Suharto", True),
    ("Anna Eriksson", "Anna Nilsson", True),
    ("Maria Ivanova", "Mario Rossi", True),
    # one edit on a 5-letter token is deliberately not tolerated: a different first name
    ("Maria Ivanova", "Mario Ivanova", True),
    # no comparison possible
    ("Maria Ivanova", "", None),
    ("", "Maria", None),
    (None, "x", None),
    ("---", "Maria", None),
]


@pytest.mark.parametrize(("a", "b", "expected"), TRUTH_TABLE)
def test_truth_table(a: str | None, b: str | None, expected: bool | None) -> None:
    assert names_far_apart(a, b) is expected


@pytest.mark.parametrize(("a", "b", "expected"), TRUTH_TABLE)
def test_result_is_symmetric(a: str | None, b: str | None, expected: bool | None) -> None:
    assert names_far_apart(b, a) is names_far_apart(a, b)


@pytest.mark.parametrize(
    "name",
    ["Maria Ivanova", "José Muñoz", "Zoë Müller", "O'Brien Sean", "Jean-Pierre Dubois", "Suharto"],
)
def test_names_identical_after_folding_are_never_far(name: str) -> None:
    variants = [
        name,
        name.upper(),
        name.lower(),
        f"  {name}  ",
        name.replace(" ", ", "),
        " ".join(reversed(name.split())),
    ]
    for left in variants:
        for right in variants:
            assert names_far_apart(left, right) is False


def test_words_are_matched_one_to_one() -> None:
    """A repeated word of the shorter name cannot be matched twice by one word of the longer."""
    assert names_far_apart("Anna Anna", "Anna Rossi Bianchi") is True
    assert names_far_apart("Anna Rossi Bianchi", "Anna Anna") is True
    # the same word twice on both sides is still the same name
    assert names_far_apart("Anna Anna", "Anna Rossi Anna") is False


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        # 13 letters: two edits tolerated, three are not
        ("Maria Abdulrahmanov", "Maria Abdulrahmenev", False),
        ("Maria Abdulrahmanov", "Maria Abdulrahmenex", True),
        # 10 letters: the same two edits are NOT tolerated (one edit only from 6 letters)
        ("Maria Abdulrahma", "Maria Abdulrehme", True),
        ("Maria Abdulrahma", "Maria Abdulrahme", False),
    ],
)
def test_two_edits_are_allowed_only_from_eleven_letters(a: str, b: str, expected: bool) -> None:
    assert names_far_apart(a, b) is expected


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("M Maria", "Maria Markova"),  # the initial must leave "Maria" to its equal
        ("Marina Martina", "Martina Marina Rossi"),  # near spellings of each other
    ],
)
def test_equal_words_are_paired_before_initials_and_near_spellings(a: str, b: str) -> None:
    for left in (a, " ".join(reversed(a.split()))):
        for right in (b, " ".join(reversed(b.split()))):
            assert names_far_apart(left, right) is False
            assert names_far_apart(right, left) is False
