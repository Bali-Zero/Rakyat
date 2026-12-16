"""The NotebookLM backup job checks what it puts into a Drive request.

No network: `urllib.request.urlopen` and the module's own Drive helpers are
replaced.
"""

from __future__ import annotations

import json

import pytest

from backend.services.backup import backup_roots_bootstrap as bootstrap
from backend.services.backup import nlm_drive_backup as mod

PARENT_ID = "Parent_Folder-0001"
FILE_ID = "File_000000000001-A"

_NOT_A_DRIVE_ID = [
    "../about",
    "file000001A/permissions",
    "file000001A?alt=media",
    "file000001A%2F",
    "file000001A\n",
    "file.00001A",
    "short",
    "a" * 9,
    "a" * 129,
    "",
    None,
    1234567890123,
]


class _Answer:
    def __init__(self, body):
        self._body = json.dumps(body).encode()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self._body


def _no_request(*args, **kwargs):
    raise AssertionError("no request for a malformed id")


def _listing(file_id):
    return lambda *args, **kwargs: {"files": [{"id": file_id, "name": "n.json"}]}


@pytest.mark.parametrize("bad", _NOT_A_DRIVE_ID)
def test_upload_refuses_a_listed_file_id_that_is_not_a_bare_drive_id(monkeypatch, bad):
    """The id of the file to replace is Drive's answer to a listing and goes
    into the upload URL: it is checked like an id of ours."""
    monkeypatch.setattr(mod, "_drive_get", _listing(bad))
    monkeypatch.setattr(mod.urllib.request, "urlopen", _no_request)
    with pytest.raises(mod.BackupError, match="malformed file id"):
        mod._drive_upload_json("tok", PARENT_ID, "n.json", {"a": 1})


@pytest.mark.parametrize("good", [FILE_ID, "a" * 10, "a" * 128])
def test_upload_replaces_the_listed_file_at_its_own_url(monkeypatch, good):
    asked = []

    def urlopen(req, timeout=None):
        asked.append((req.get_method(), req.full_url))
        return _Answer({"id": good})

    monkeypatch.setattr(mod, "_drive_get", _listing(good))
    monkeypatch.setattr(mod.urllib.request, "urlopen", urlopen)

    assert mod._drive_upload_json("tok", PARENT_ID, "n.json", {"a": 1}) == good
    assert asked == [
        ("PATCH", f"https://www.googleapis.com/upload/drive/v3/files/{good}?uploadType=media")
    ]


@pytest.mark.parametrize(
    ("pattern", "good"),
    [
        (mod.DRIVE_ID_RE, PARENT_ID),
        (mod.FOLDER_NAME_RE, "2026-12-05"),
        (mod.NB_ID_RE, "01234567-89ab-cdef-0123-456789abcdef"),
        (mod.SOURCE_ID_RE, "01234567-89ab-cdef-0123-456789abcdef"),
        (bootstrap.FOLDER_NAME_RE, "nuzantara-nb-backup-daily"),
    ],
    ids=["drive-id", "folder-name", "notebook-id", "source-id", "bootstrap-folder-name"],
)
def test_a_final_newline_is_not_part_of_an_accepted_value(pattern, good):
    """`$` also matches just before a final newline. These patterns guard a
    URL path, a Drive search string and a subprocess argument."""
    assert pattern.match(good)
    assert pattern.match(good + "\n") is None


_FOLDER_ID_CALLS = {
    "verify_root_folder": lambda bad: mod._verify_root_folder("tok", bad),
    "find_or_create_folder": lambda bad: mod._drive_find_or_create_folder("tok", bad, "2026-12-05"),
    "upload_json": lambda bad: mod._drive_upload_json("tok", bad, "n.json", {"a": 1}),
}


@pytest.mark.parametrize("call", list(_FOLDER_ID_CALLS), ids=list(_FOLDER_ID_CALLS))
@pytest.mark.parametrize("bad", [PARENT_ID + "\n", "../about", "Parent'Folder-0001", "short"])
def test_a_folder_id_is_refused_before_any_request(monkeypatch, call, bad):
    monkeypatch.setattr(mod, "_drive_get", _no_request)
    monkeypatch.setattr(mod, "_drive_post_json", _no_request)
    monkeypatch.setattr(mod.urllib.request, "urlopen", _no_request)
    with pytest.raises(mod.BackupError):
        _FOLDER_ID_CALLS[call](bad)


_NOT_A_FOLDER_NAME = [
    "2026.12.05",
    "2026 12 05",
    "2026/12/05",
    "2026-12-05'",
    "2026-12-05" + chr(92),
    "2026-12-05\n",
    "",
    "a" * 129,
]


@pytest.mark.parametrize("bad", _NOT_A_FOLDER_NAME)
def test_a_folder_name_outside_the_rule_is_refused_before_any_request(monkeypatch, bad):
    monkeypatch.setattr(mod, "_drive_get", _no_request)
    monkeypatch.setattr(mod, "_drive_post_json", _no_request)
    with pytest.raises(mod.BackupError, match="Invalid folder name"):
        mod._drive_find_or_create_folder("tok", PARENT_ID, bad)


@pytest.mark.parametrize("name", ["2026-12-05", "2029-09-19", "Day_1", "AZaz09_-", "a", "a" * 128])
def test_a_folder_name_inside_the_rule_is_searched_under_its_parent(monkeypatch, name):
    asked = []

    def drive_get(token, path, query=None):
        asked.append((path, query["q"]))
        return {"files": [{"id": FILE_ID}]}

    monkeypatch.setattr(mod, "_drive_get", drive_get)
    monkeypatch.setattr(mod, "_drive_post_json", _no_request)

    assert mod._drive_find_or_create_folder("tok", PARENT_ID, name) == FILE_ID
    assert asked == [
        (
            "/files",
            f"name = '{name}' and '{PARENT_ID}' in parents and "
            "mimeType = 'application/vnd.google-apps.folder' and trashed = false",
        )
    ]


@pytest.mark.parametrize("bad", _NOT_A_FOLDER_NAME)
def test_the_bootstrap_refuses_a_folder_name_outside_the_rule(bad):
    with pytest.raises(bootstrap.DriveSetupError, match="Invalid folder name"):
        bootstrap._validate_folder_names((bad,))


def test_the_bootstrap_accepts_its_own_folder_names_the_shortest_and_the_longest():
    bootstrap._validate_folder_names(
        (*bootstrap.FOLDER_NAMES, "2029-09-19", "Day_1", "AZaz09_-", "a", "a" * 128)
    )


NB_ID = "01234567-89ab-cdef-0123-456789abcdef"


def _resized(group, longer):
    parts = NB_ID.split("-")
    parts[group] = parts[group] + "0" if longer else parts[group][:-1]
    return "-".join(parts)


def _starting(group, char):
    parts = NB_ID.split("-")
    parts[group] = char + parts[group][1:]
    return "-".join(parts)


_DASHES = [i for i, char in enumerate(NB_ID) if char == "-"]

_NOT_A_NOTEBOOK_ID = [
    *(_resized(group, longer) for group in range(5) for longer in (True, False)),
    *(_starting(group, "g") for group in range(5)),
    *(_starting(group, "A") for group in range(5)),
    *(_starting(group, "-") for group in range(5)),
    *(NB_ID[:i] + NB_ID[i + 1 :] for i in _DASHES),
    *(NB_ID[:i] + "_" + NB_ID[i + 1 :] for i in _DASHES),
    NB_ID.upper(),
    NB_ID.replace("-", ""),
    "../" + NB_ID,
    "../34567-89ab-cdef-0123-456789abcdef",
    "01234567/89ab-cdef-0123-456789abcdef",
    *(_starting(group, char) for group in range(5) for char in "/. "),
    *(NB_ID[:i] + char + NB_ID[i + 1 :] for i in _DASHES for char in "/. "),
    "",
]


def _no_subprocess(*args, **kwargs):
    raise AssertionError("no subprocess for a malformed id")


@pytest.mark.parametrize("bad", _NOT_A_NOTEBOOK_ID)
def test_a_notebook_id_that_is_not_a_lowercase_uuid_starts_no_subprocess(monkeypatch, bad):
    monkeypatch.setattr(mod, "_nlm_call", _no_subprocess)
    with pytest.raises(mod.BackupError, match="NB_ID_RE"):
        mod._nlm_get_source_content(bad, NB_ID)


@pytest.mark.parametrize(
    "good", ["0123abcd", "a" * 64, "ABCDEF01-23", "9fF0aA-9", "f9999999", "F9999999", NB_ID]
)
def test_a_source_id_inside_the_rule_is_the_one_id_the_cli_gets(monkeypatch, good):
    asked = []

    def nlm_call(args, *rest, **kwargs):
        asked.append(args)
        return '{"content": "x"}'

    monkeypatch.setattr(mod, "_nlm_call", nlm_call)

    assert mod._nlm_get_source_content(NB_ID, good) == {"content": "x"}
    assert asked == [["source", "content", good, "--json"]]


@pytest.mark.parametrize(
    "bad",
    [
        "0123abc",
        "a" * 65,
        "-0123abcd",
        "--help",
        "g123abcd",
        "G123abcd",
        "0123abcG",
        "_123abcd",
        " 123abcd",
        "0123abcg",
        "0123abc/",
        "0123abc.",
        "0123abc_",
        "0123 abcd",
        "0123abcd/..",
        "",
    ],
)
def test_a_source_id_outside_the_rule_starts_no_subprocess(monkeypatch, bad):
    """The source id is an argument of the CLI: eight to sixty-four characters,
    hex and dashes, and never a dash first."""
    monkeypatch.setattr(mod, "_nlm_call", _no_subprocess)
    with pytest.raises(mod.BackupError, match="SOURCE_ID_RE"):
        mod._nlm_get_source_content(NB_ID, bad)


_NOTEBOOK_IDS = [NB_ID, *("-".join(char * n for n in (8, 4, 4, 4, 12)) for char in "09af")]


@pytest.mark.parametrize("bad", _NOT_A_NOTEBOOK_ID)
def test_a_notebook_listed_with_a_malformed_id_is_reported_and_starts_no_subprocess(
    monkeypatch, bad
):
    """The notebook id is an argument of `nlm notebook describe` and of
    `nlm source list`: this is the check in front of both."""
    monkeypatch.setattr(mod, "_nlm_call", _no_subprocess)

    result = mod.backup_one_notebook({"id": bad, "title": "t"}, "tok", PARENT_ID, apply=False)

    assert result["upload_status"] == "error"
    assert result["error"] == "invalid nb_id format"


@pytest.mark.parametrize("good", _NOTEBOOK_IDS)
def test_a_wellformed_notebook_id_is_the_id_both_cli_calls_get(monkeypatch, good):
    asked = []

    def nlm_call(args, *rest, **kwargs):
        asked.append(args)
        return "[]" if args[:2] == ["source", "list"] else "{}"

    monkeypatch.setattr(mod, "_nlm_call", nlm_call)
    monkeypatch.setattr(mod, "_drive_upload_json", _no_request)

    result = mod.backup_one_notebook({"id": good, "title": "t"}, "tok", PARENT_ID, apply=False)

    assert asked == [["notebook", "describe", good, "--json"], ["source", "list", good, "--json"]]
    assert result["upload_status"] == "skipped-dry-run"
    assert result["error"] is None


def test_a_source_listed_with_a_malformed_id_is_recorded_and_not_asked_for(monkeypatch):
    asked = []
    uploaded = []

    def nlm_call(args, *rest, **kwargs):
        asked.append(args)
        if args[:2] == ["source", "list"]:
            return json.dumps([{"id": "--help"}, {"id": "0123abcd"}])
        return '{"content": "x"}'

    def upload(token, folder_id, name, payload):
        uploaded.append((folder_id, name, payload["sources"]))
        return FILE_ID

    monkeypatch.setattr(mod, "_nlm_call", nlm_call)
    monkeypatch.setattr(mod, "_drive_upload_json", upload)
    monkeypatch.setattr(mod, "PER_SOURCE_SLEEP_S", 0)

    result = mod.backup_one_notebook({"id": NB_ID, "title": "t"}, "tok", PARENT_ID, apply=True)

    assert asked == [
        ["notebook", "describe", NB_ID, "--json"],
        ["source", "list", NB_ID, "--json"],
        ["source", "content", "0123abcd", "--json"],
    ]
    assert uploaded == [
        (
            PARENT_ID,
            f"{NB_ID}.json",
            [
                {"meta": {"id": "--help"}, "content": {"_error": "invalid source id '--help'"}},
                {"meta": {"id": "0123abcd"}, "content": {"content": "x"}},
            ],
        )
    ]
    assert result["upload_status"] == "applied"
    assert result["source_count"] == 2
