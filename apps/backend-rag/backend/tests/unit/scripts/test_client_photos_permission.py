"""Photos of clients lose the public permission, and only them (PP 33/2026)."""

from __future__ import annotations

import urllib.error
from unittest.mock import MagicMock

import pytest

from scripts import client_photos_permission as job

KEYS = ["client-avatar/1/aaaaaaaa.jpg", "client-avatar/2/bbbbbbbb.png"]


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """A storage that answers a stranger as its permissions say."""
    permission = dict.fromkeys(KEYS, "public-read")
    s3 = MagicMock(permission=permission)
    s3.get_paginator.return_value.paginate.return_value = [
        {"Contents": [{"Key": key}]} for key in KEYS
    ] + [{}]
    s3.put_object_acl.side_effect = lambda Bucket, Key, ACL: permission.update({Key: ACL})

    def as_a_stranger(asked, timeout):
        key = asked.full_url.removeprefix(f"https://{job._tigris.PUBLIC_HOST}/")
        if permission[key] == "private":
            raise urllib.error.HTTPError(asked.full_url, 403, "Forbidden", None, None)
        return MagicMock()

    monkeypatch.setattr(job._tigris, "get_s3_client", lambda: s3)
    monkeypatch.setattr(job.urllib.request, "urlopen", as_a_stranger)
    return s3


def test_it_only_looks_until_it_is_told_to_change(store, capsys):
    assert job.main([]) == 0
    store.put_object_acl.assert_not_called()
    assert "only looked: {'public': 2}" in capsys.readouterr().out
    assert store.get_paginator.return_value.paginate.call_args.kwargs["Prefix"] == "client-avatar/"


def test_every_photo_becomes_private_and_the_way_back_works(store, capsys):
    assert job.main(["--apply"]) == 0
    assert set(store.permission.values()) == {"private"}
    out = capsys.readouterr().out
    assert "{'private': 2}" in out
    assert "aaaaaaaa" not in out

    assert job.main(["--apply", "--acl", "public-read"]) == 0
    assert set(store.permission.values()) == {"public-read"}


def test_one_photo_can_be_tried_first(store):
    assert job.main(["--apply", "--limit", "1"]) == 0
    assert list(store.permission.values()) == ["private", "public-read"]


def test_a_photo_still_seen_by_strangers_is_an_error(store):
    store.put_object_acl.side_effect = None  # Accepted, and nothing changed.
    assert job.main(["--apply"]) == 1


def test_a_refusal_of_the_storage_is_an_error_and_the_others_go_on(store, capsys):
    change = store.put_object_acl.side_effect

    def refuse_the_first(Bucket, Key, ACL):
        if Key == KEYS[0]:
            raise RuntimeError(Key)
        change(Bucket, Key, ACL)

    store.put_object_acl.side_effect = refuse_the_first
    assert job.main(["--apply"]) == 1
    assert store.permission[KEYS[1]] == "private"
    out = capsys.readouterr().out
    assert "failed: RuntimeError" in out
    assert "aaaaaaaa" not in out
