"""Idempotent public editorial intake; publication is a separate operation."""

from __future__ import annotations

import fcntl
import hashlib
import ipaddress
import json
import os
import re
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, Protocol
from urllib.parse import urlsplit, urlunsplit


class IntakeConflict(Exception):
    """The caller must reconcile an existing operation rather than create another."""


class IntakeUnavailable(Exception):
    """Do not submit again until storage is readable and consistent."""


class StagingWriter(Protocol):
    base_staging_dir: Path

    def get_staging_dir(self, intel_type: Literal["news", "visa"]) -> Path: ...

    def save_staging_item(
        self, intel_type: Literal["news", "visa"], item_id: str, data: dict[str, Any]
    ) -> Path: ...


def public_source_url(value: str) -> str:
    """Normalize only scheme/host/fragment; never fetch a submitted URL."""
    try:
        parsed = urlsplit(value)
        host = (parsed.hostname or "").encode("idna").decode("ascii").lower()
        if (
            parsed.scheme != "https"
            or parsed.username is not None
            or parsed.password is not None
            or parsed.port not in (None, 443)
            or not host
            or "." not in host
            or host.endswith((".local", ".internal", ".localhost", "."))
            or re.search(r"[\s\\\x00-\x1f]", value)
        ):
            raise ValueError("Public HTTPS source URL required")
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            raise ValueError("Source must use a public DNS name")
        return urlunsplit(("https", host, parsed.path or "/", parsed.query, ""))
    except (UnicodeError, ValueError) as exc:
        raise ValueError("Public HTTPS source URL required") from exc


@contextmanager
def intake_lock(base: Path) -> Iterator[None]:
    """Shared by manual import and scraper intake; never block the event loop."""
    directory = base / ".editorial-intake"
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "intake.lock").open("a+") as handle:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise IntakeConflict("intake_busy") from exc
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _read(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text())
        if not isinstance(data, dict):
            raise ValueError("Expected object")
        return data
    except (OSError, ValueError) as exc:
        raise IntakeUnavailable("intake_storage_unreadable") from exc


def _staged_paths(root: Path) -> list[Path]:
    """Do not use glob: it can hide unreadable directories as empty results."""
    try:
        paths = [p for p in root.iterdir() if p.suffix == ".json"]
        archive = root / "archived"
        if archive.exists():
            for child in archive.iterdir():
                if child.is_dir():
                    paths.extend(p for p in child.iterdir() if p.suffix == ".json")
                elif child.suffix == ".json":
                    paths.append(child)
        return paths
    except OSError as exc:
        raise IntakeUnavailable("intake_storage_unreadable") from exc


def find_imported_source(base: Path, source_url: str) -> dict[str, Any] | None:
    """Under intake_lock, protect imported items from later legacy scraper intake.

    Legacy scraper records retain their existing retention rules. Imported records
    remain identities even when old, archived, or requested with URL fragments.
    """
    try:
        source = public_source_url(source_url)
    except ValueError:
        return None
    matches = []
    for kind in ("news", "visa"):
        root = base / kind
        for path in _staged_paths(root):
            if not path.name.startswith("news_import_"):
                continue
            item = _read(path)
            item_id = item.get("item_id")
            if item_id != path.stem or not re.fullmatch(r"news_import_[a-f0-9]{32}", path.stem):
                raise IntakeUnavailable("invalid_existing_import")
            try:
                existing_source = public_source_url(item["source_url"])
            except (KeyError, TypeError, ValueError) as exc:
                raise IntakeUnavailable("invalid_existing_import") from exc
            if existing_source != source:
                continue
            parts = path.relative_to(root).parts
            status = item.get("status", "pending")
            if parts[0] == "archived":
                status = (
                    parts[1]
                    if len(parts) == 3 and parts[1] in {"approved", "rejected", "published"}
                    else "archived"
                )
            matches.append({"item_id": item_id, "intel_type": kind, "status": status})
    if len(matches) > 1:
        raise IntakeConflict("multiple_source_matches_reconcile_first")
    return matches[0] if matches else None


def _receipt(path: Path, data: dict[str, Any]) -> None:
    """Persist intent before calling the canonical writer; tolerate process crashes."""
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as handle:
            temporary = handle.name
            json.dump(data, handle, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def import_editorial_draft(
    service: StagingWriter, payload: dict[str, Any], request_key: str
) -> dict[str, Any]:
    """Called only after route authentication and typed public-field validation.

    Never overwrites an existing article, imports a cover, publishes, or marks
    fact checks as passed. Old and archived source matches are retained forever.
    """
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", request_key):
        raise ValueError("Invalid request key")
    data = dict(payload)
    data["source_url"] = public_source_url(data["source_url"])
    fingerprint = _digest(json.dumps(data, sort_keys=True, separators=(",", ":")))
    with intake_lock(service.base_staging_dir):
        receipt_path = (
            service.base_staging_dir / ".editorial-intake" / (_digest(request_key) + ".json")
        )
        receipt = _read(receipt_path) if receipt_path.exists() else None
        if receipt is not None and receipt.get("state") not in {"reserved", "completed"}:
            raise IntakeUnavailable("invalid_intake_receipt")
        if receipt is not None and receipt.get("fingerprint") != fingerprint:
            raise IntakeConflict("request_key_payload_conflict")

        matches: list[tuple[str, dict[str, Any], str]] = []
        for kind in ("news", "visa"):
            root = service.get_staging_dir(kind)
            if not root.is_dir():
                raise IntakeUnavailable("intake_storage_unavailable")
            # A corrupt/unreadable record is uncertainty, never proof of absence.
            paths = _staged_paths(root)
            for path in paths:
                item = _read(path)
                source = item.get("source_url") or item.get("url")
                try:
                    same_source = (
                        isinstance(source, str) and public_source_url(source) == data["source_url"]
                    )
                except ValueError:
                    same_source = source == data["source_url"]
                if same_source:
                    parts = path.relative_to(root).parts
                    status = item.get("status", "pending")
                    if parts[0] == "archived":
                        status = (
                            parts[1]
                            if len(parts) == 3 and parts[1] in {"approved", "rejected", "published"}
                            else "archived"
                        )
                    matches.append((kind, item, status))
        if len(matches) > 1:
            raise IntakeConflict("multiple_source_matches_reconcile_first")
        if matches:
            kind, item, status = matches[0]
            if kind != "news":
                raise IntakeConflict("source_destination_conflict")
            item_id = item.get("item_id")
            if not isinstance(item_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", item_id):
                raise IntakeUnavailable("invalid_existing_item")
            if receipt and receipt.get("item_id") != item_id:
                raise IntakeConflict("request_item_conflict")
            duplicate = True
        else:
            if receipt and receipt.get("state") == "completed":
                raise IntakeConflict("completed_item_missing_reconcile_first")
            item_id = "news_import_" + _digest(data["source_url"])[:32]
            if receipt and receipt.get("item_id") != item_id:
                raise IntakeConflict("request_item_conflict")
            if (service.get_staging_dir("news") / (item_id + ".json")).exists():
                raise IntakeConflict("item_identity_conflict")
            _receipt(
                receipt_path, {"fingerprint": fingerprint, "item_id": item_id, "state": "reserved"}
            )
            item = {
                **data,
                "item_id": item_id,
                "intel_type": "news",
                "status": "pending",
                "detection_type": "workspace_editorial_import",
                "detected_at": datetime.now(timezone.utc).isoformat(),
                "relevance_score": 50,
                "enrichment": {},
            }
            service.save_staging_item("news", item_id, item)
            duplicate = False
            status = "pending"
        _receipt(
            receipt_path, {"fingerprint": fingerprint, "item_id": item_id, "state": "completed"}
        )
        # No paths, raw enrichment, provider output, or publication permissions.
        return {
            "success": True,
            "item_id": item_id,
            "duplicate": duplicate,
            "status": status,
        }
