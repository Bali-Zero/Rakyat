"""portal_read_receipt.py — write the re-verification ledger WHILE reading.

The seq-17 attestation (``research/visa/2026-08-30-freshness-restamp-seq17-
attestation.md``) names the defect of every earlier re-stamp: the fold asserted a
``verified_at`` constant and nothing on disk proved anyone had looked. Its rule:
*write the ledger during the reading, not after it — one line per record at the
moment it is read: URL, HTTP status, the sentence checked, the clock.*

This script is the mechanical half of that rule. For every ``OFFICIAL_PORTAL``
source record it is pointed at, it

1. reads the wall clock BEFORE the request (``fetched_at``),
2. fetches ``canonical_url`` over HTTPS,
3. extracts the page's visible text (scripts, styles, tags and the per-request
   CSRF token stripped — Ditjen pages embed one, which is why two fetches of an
   unchanged page never share a raw-HTML hash and why ``content_sha256`` is a
   quotation fingerprint, never a fetch hash),
4. looks for the record's own key phrase in that text, and checks the page BODY is there
   (a Next.js page serves menu, title and footer even when its body did not load, so the
   key phrase alone is not proof: ``body_missing`` names what is absent, and the receipt
   is then not a success), and
5. appends ONE JSON line to the receipts file and writes the visible text to a
   per-fetch file (``text/<8id>-<fetched_at>.txt``, never overwritten) so a
   reader can quote from what was actually served.

The judgement — *does the page still say what the rules assume?* — is NOT made
here. A reader makes it, from the text file, and records it in a separate
judgement line that names the sentence it checked. Receipt and judgement are two
files on purpose: the receipt is reproducible by anyone with ``curl``; the
judgement is a human/LLM claim and is labelled as one.

Stdlib only, so it runs under any ``python3`` without the serving stack.

Usage::

    python3 portal_read_receipt.py \\
        --pack backend/services/visa_engine/contracts/packs/rulepack-prod-024.signed.json \\
        --out-dir research/visa/2026-10-07-freshness-restamp-seq25 \\
        --reader reader-a --ids 570f2bc4,950a9f63

``--ids`` takes source_record_id prefixes (8 hex chars are enough); ``--all``
selects every OFFICIAL_PORTAL record. Never writes anywhere but ``--out-dir``.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PORTAL_AUTHORITY = "OFFICIAL_PORTAL"
USER_AGENT = "Mozilla/5.0 (Macintosh) BaliZero-source-verifier/1.0 (+https://balizero.com)"
TIMEOUT_SECONDS = 45
MAX_BODY_BYTES = 4 * 1024 * 1024

_SCRIPT_STYLE = re.compile(r"<(script|style|noscript)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"[ \t\r\f\v]+")
_BLANK_LINES = re.compile(r"\n\s*\n+")
# A bare 40-char Laravel CSRF token can survive outside a tag in odd markup;
# strip it from the fingerprint so the receipt hash describes content only.
_CSRF_TOKEN = re.compile(r"\b[A-Za-z0-9]{40}\b")


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


_JSON = json.JSONDecoder()
# Tag names are matched in ASCII only, as HTML does: ``(?ai:...)`` scopes the flags to the
# name, so U+017F, U+0131, U+0130 and U+212A are not "s", "i" or "k". What follows the name
# keeps the Unicode ``\w`` of the original regex.
_SCRIPT_OPEN = re.compile(r"<(?ai:script)(?!\w)")
_SCRIPT_CLOSE = re.compile(r"</(?ai:script)(?!\w)")
_FLIGHT_PUSH = "self.__next_f.push("
#: A flight row that carries page markup starts with an HTML tag. CSS (``@font-face``,
#: ``@layer``), module lists and JSON rows never do.
_MARKUP_ROW = re.compile(r"\s*<[A-Za-z]")
_ROW_ID = re.compile(rb"[0-9a-f]{1,8}:")
_TEXT_ROW = re.compile(rb"T([0-9a-f]{1,10}),")


_FLIGHT_NAME = "__next_f"
#: ``self.__next_f.push(`` and the bootstrap ``(self.__next_f=self.__next_f||[]).push(``.
_PUSH_HEAD = re.compile(
    r"\s*(?:\(\s*self\.__next_f\s*=\s*self\.__next_f\s*\|\|\s*\[\]\s*\)|self\.__next_f)"
    r"\s*\.\s*push\s*\("
)
_AFTER_PUSH = re.compile(r"\s*\)[\s;]*")


def _script_pushes(body: str) -> list[str | None]:
    """What one inline script that mentions ``__next_f`` contributes: chunks and holes.

    Every push in the script is read in turn (a script may hold several). A push is
    ``[1, "<text>"]`` (a chunk), ``[0]`` or ``[2, ...]`` (the bootstrap and a form-state
    push: no page text, not holes), or an empty list. Anything else is a HOLE (``None``):
    ``[3, "<base64>"]`` (bytes of the stream that this reader does not decode), an unknown
    type, a ``[1, <not a string>]``, invalid JSON, and any text that mentions ``__next_f``
    but is not a push (``window.__next_f``, a comment before the push, a mention inside a
    string): the page cannot be proven whole, so it is refused, never read shorter.
    """
    out: list[str | None] = []
    i = 0
    while True:
        head = _PUSH_HEAD.match(body, i)
        if head is None:
            break
        try:
            value, end = _JSON.raw_decode(body, head.end())
        except (ValueError, RecursionError):
            out.append(None)
            return out
        close = _AFTER_PUSH.match(body, end)
        if close is None:
            out.append(None)
            return out
        i = close.end()
        if not isinstance(value, list):
            out.append(None)
        elif not value:
            continue
        elif type(value[0]) is int and value[0] in (0, 2):
            continue
        elif (
            value[0] == 1
            and type(value[0]) is int
            and len(value) == 2
            and isinstance(value[1], str)
        ):
            out.append(value[1])
        else:
            out.append(None)
    if _FLIGHT_NAME in body[i:]:
        out.append(None)
    return out


def _flight_chunks(raw_html: str) -> list[str | None]:
    """The string payloads of every flight push of the page, decoded as JSON, and its holes.

    A piece of flight data this reader cannot place is a HOLE: ``None`` in the list (see
    ``_script_pushes``; a script cut before its closer is one too). The rows around a hole
    are read apart (see ``_flight_markup_rows``) and ``flight_unreadable`` counts the holes.
    An external script (``src=``) or any script that does not mention ``__next_f`` is not
    looked at: the four saved pages and Next.js's own output carry the name only in the
    bootstrap and in the pushes.
    """
    chunks: list[str | None] = []
    next_gt = _NextGt(raw_html)
    pos = 0
    while True:
        opener = _SCRIPT_OPEN.search(raw_html, pos)
        if opener is None:
            break
        tag_end = next_gt(opener.end())
        closer = _SCRIPT_CLOSE.search(raw_html, tag_end + 1) if tag_end >= 0 else None
        if closer is None:
            if tag_end >= 0 and raw_html.find(_FLIGHT_NAME, tag_end + 1) >= 0:
                chunks.append(None)  # a push cut off before its closer
            break
        body = raw_html[tag_end + 1 : closer.start()]
        pos = closer.end()
        if _FLIGHT_NAME in body:
            chunks.extend(_script_pushes(body))
    return chunks


def flight_unreadable(raw_html: str) -> int:
    """How many pieces of flight data of the page could not be read (0 for a plain page)."""
    if _FLIGHT_NAME not in raw_html:
        return 0
    try:
        return _flight_chunks(raw_html).count(None)
    except Exception:  # a page that breaks the reader is not proven whole
        return 1


def _flight_markup_rows(chunks: list[str | None]) -> list[str]:
    """The rows of the flight stream that carry page markup.

    A hole (``None``) splits the stream into segments read apart: a row never takes bytes from
    beyond a hole, and a text row the hole cut is dropped. Within a segment a row is
    ``<hex id>:<payload>`` ending at a newline, except a text row
    ``<id>:T<hex byte length>,<payload>``, whose payload is exactly that many UTF-8 bytes and
    may itself contain newlines. Anything that does not parse is skipped to the next newline.
    A row lost whole inside a hole cannot be seen from here: ``read_one`` refuses a page with
    any hole for that reason.
    """
    rows: list[str] = []
    segment: list[str] = []
    for chunk in [*chunks, None]:
        if chunk is not None:
            segment.append(chunk)
            continue
        rows.extend(_segment_rows("".join(segment).encode("utf-8", errors="replace")))
        segment = []
    return rows


def _segment_rows(data: bytes) -> list[str]:
    rows: list[str] = []
    i, n = 0, len(data)
    while i < n:
        head = _ROW_ID.match(data, i)
        if head is None:
            newline = data.find(b"\n", i)
            if newline < 0:
                break
            i = newline + 1
            continue
        i = head.end()
        text_row = _TEXT_ROW.match(data, i)
        if text_row is not None:
            end = text_row.end() + int(text_row.group(1), 16)
            if end > n:  # the segment ends inside this row: half a body is not a body
                break
            payload = data[text_row.end() : end]
            i = end
        else:
            newline = data.find(b"\n", i)
            end = n if newline < 0 else newline
            payload = data[i:end]
            i = end + 1
        row = payload.decode("utf-8", errors="replace")
        if _MARKUP_ROW.match(row):
            rows.append(row)
    return rows


_OPEN_BLOCK = re.compile(r"<((?ai:script|style|noscript))(?!\w)")
_CLOSERS = {n: re.compile(f"</(?ai:{n})>") for n in ("script", "style", "noscript")}


class _NextGt:
    """``text.find(">", start)`` for non-decreasing ``start``, never rescanning.

    The first ``>`` at or after an earlier ``start`` is also the first at or after any later
    ``start`` that does not pass it (and none at all stays none), so a page of ``<script ``
    repeated with one ``>`` at the end costs one scan, not one per opener.
    """

    def __init__(self, text: str) -> None:
        self._text = text
        self._at: int | None = None

    def __call__(self, start: int) -> int:
        if self._at is None or (self._at != -1 and self._at < start):
            self._at = self._text.find(">", start)
        return self._at


def _strip_blocks(raw_html: str, *, drop_unclosed_script: bool = False) -> str:
    """``_SCRIPT_STYLE.sub(" ", raw_html)``, in linear time.

    The regex rescans to the end of the page from every opener that never closes, which a
    page of unclosed ``<script`` turns into minutes. An opener whose closer is missing is
    skipped, and so is every later opener of that name; the ``>`` that ends an opener is
    looked for once, not once per opener.

    Equal to the old regex's output on every input except where a tag NAME is spelled with a
    look-alike letter (U+017F, U+0131, U+0130, U+212A): the regex, being Unicode and
    case-insensitive, read ``<\u017fcript>...</\u017fcript>`` as a script and dropped it; this
    reads names in ASCII only, as HTML does, so such a "tag" is ordinary markup and its
    content stays visible. Nothing else differs (fuzzed against the old regex).

    ``drop_unclosed_script`` (flight pages only) ends the text at a ``<script`` that never
    closes: a page cut inside a flight chunk must not leak that chunk's half as visible text.
    """
    out: list[str] = []
    next_gt = _NextGt(raw_html)
    pos = copied = 0
    no_closer: set[str] = set()
    while True:
        opener = _OPEN_BLOCK.search(raw_html, pos)
        if opener is None:
            break
        name = opener.group(1).lower()
        tag_end = next_gt(opener.end())
        if tag_end < 0:
            break
        if name in no_closer:
            pos = opener.start() + 1
            continue
        closer = _CLOSERS[name].search(raw_html, tag_end + 1)
        if closer is None:
            if drop_unclosed_script and name == "script":
                out.append(raw_html[copied : opener.start()])
                return "".join(out)
            no_closer.add(name)
            pos = opener.start() + 1
            continue
        out.append(raw_html[copied : opener.start()])
        out.append(" ")
        pos = copied = closer.end()
    out.append(raw_html[copied:])
    return "".join(out)


def _plain_text(raw_html: str, *, flight: bool = False) -> str:
    text = _strip_blocks(raw_html, drop_unclosed_script=flight)
    text = _COMMENT.sub(" ", text)
    text = re.sub(r"<br\s*/?>|</p>|</div>|</li>|</h[1-6]>|</tr>", "\n", text, flags=re.IGNORECASE)
    text = _TAG.sub(" ", text)
    text = html.unescape(text)
    text = _WS.sub(" ", text)
    lines = [line.strip() for line in text.split("\n")]
    text = "\n".join(line for line in lines if line)
    return _BLANK_LINES.sub("\n", text).strip()


def visible_text(raw_html: str) -> str:
    """The page's visible text; for a Next.js page also the markup rows of its flight data.

    A page with no ``self.__next_f.push`` script gives exactly what it always gave. When a
    page carries both a server-rendered body and flight data, a flight row whose lines are
    all already in the server-rendered text is not appended a second time.
    """
    if _FLIGHT_PUSH not in raw_html:
        return _plain_text(raw_html)
    text = _plain_text(raw_html, flight=True)
    try:
        rows = _flight_markup_rows(_flight_chunks(raw_html))
    except Exception:  # a malformed stream is a missing body, never a crash
        return text
    seen = set(text.split("\n"))
    extra: list[str] = []
    for row in rows:
        lines = _plain_text(row).split("\n")
        lines = [line for line in lines if line]
        if not lines or all(line in seen for line in lines):
            continue
        extra.append("\n".join(lines))
        seen.update(lines)
    return "\n".join([text, *extra]).strip() if extra else text


#: The four portal records whose pack ``title`` is a catalogue label rather
#: than the page's own heading — pinned by ``source_key`` to the heading the
#: page actually carries (read 2026-10-07; a page that drops its heading is a
#: CHECK, which is the point).
KEY_PHRASE_BY_SOURCE_KEY = {
    "imigrasi-voa-country-list": "Daftar Subjek Visa on Arrival",
    "imigrasi-calling-visa-country-list": "Daftar Subjek Calling Visa",
    "imigrasi-press-2024-04-24-izin-tinggal-peralihan": "Izin Tinggal Peralihan",
    "imigrasi-alih-status-itk-itas-service-page": "Alih Status ITK - ITAS",
}


def key_phrase(record: dict[str, Any]) -> str:
    """The phrase whose presence shows the page is still the record's page.

    ``title`` is ``"<name> (<CODE>) — <publisher>"`` for the fifteen visa
    pages — the code is the sharpest key. The other four carry a catalogue
    label as ``title``; their key is the page heading pinned above.
    """
    pinned = KEY_PHRASE_BY_SOURCE_KEY.get(record["source_key"])
    if pinned:
        return pinned
    title = record["title"]
    code = re.search(r"\(([A-Z]\d{1,2}[A-Z]?)\)", title)
    if code:
        return code.group(1)
    return title.split(" — ")[0].strip()


#: The headings a visa page carries in its body. The new immigration site serves menu, title
#: and footer on every page, so a read of a page whose body did not load still names the
#: visa code: the headings are what tell a body from a menu.
VISA_BODY_HEADINGS = ("Jenis visa", "Masa tinggal", "Ketentuan lain")
_VISA_URL = re.compile(
    r"^https?://[^/]+/(?:wna/daftar-visa-indonesia/[A-Za-z0-9]+|id/detail-visa/[a-z0-9][a-z0-9-]*)/?$"
)
#: The four other pages the repository reads: one sentence of each page's body, taken from
#: its saved text and absent from the menu, so a menu-only read cannot carry it.
BODY_MARKER_BY_SOURCE_KEY = {
    "imigrasi-voa-country-list": ("Amerika Serikat",),
    "imigrasi-calling-visa-country-list": ("Korea Utara",),
    "imigrasi-press-2024-04-24-izin-tinggal-peralihan": (
        "Pelaksanaan Izin Tinggal Peralihan diatur dalam Peraturan Menteri",
    ),
    "imigrasi-alih-status-itk-itas-service-page": ("Persyaratan Khusus",),
}
NO_BODY_PLACEHOLDER = "Data Belum Tersedia"


def _squash(text: str) -> str:
    return " ".join(text.split()).lower()


def clean_markers(extra: tuple[str, ...] | list[str] | None) -> tuple[str, ...]:
    """The caller's own markers, or ``()``; a blank one is refused (it matches any page)."""
    if not extra:
        return ()
    for marker in extra:
        if not isinstance(marker, str) or not marker.strip():
            raise ValueError("a body marker must not be empty or blank: it would match any page")
    return tuple(extra)


def body_markers(record: dict[str, Any], extra: tuple[str, ...] | None = None) -> tuple[str, ...]:
    """What a page must show beyond its menu for the read to count; ``()`` when unknown.

    The page's known markers (the pinned one, or the three visa headings) always apply. The
    caller's ``extra`` markers ADD to them; they stand alone only for a page with no known
    marker.
    """
    added = clean_markers(extra)
    pinned = BODY_MARKER_BY_SOURCE_KEY.get(record["source_key"])
    if pinned:
        known = pinned
    elif _VISA_URL.match(record["canonical_url"]):
        known = VISA_BODY_HEADINGS
    else:
        known = ()
    return (*known, *(m for m in added if m not in known))


def body_check(text: str, markers: tuple[str, ...]) -> str | None:
    """None when the body is there, else the reason it is missing (never a key phrase matter)."""
    if not markers:
        return "no body marker is known for this page: pass extra_body_markers (--body-marker)"
    squashed = _squash(text)
    absent = [m for m in markers if _squash(m) not in squashed]
    if not absent:
        return None
    if _squash(NO_BODY_PLACEHOLDER) in squashed:
        return f"the page says {NO_BODY_PLACEHOLDER!r} in place of its body"
    return "the page text has no body, absent: " + ", ".join(repr(m) for m in absent)


def fingerprint(text: str) -> str:
    return hashlib.sha256(_CSRF_TOKEN.sub("", text).encode("utf-8")).hexdigest()


def fetch(url: str) -> tuple[int, bytes, str]:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            body = response.read(MAX_BODY_BYTES + 1)
            return response.status, body[:MAX_BODY_BYTES], response.geturl()
    except urllib.error.HTTPError as exc:
        body = exc.read(MAX_BODY_BYTES) if exc.fp else b""
        return exc.code, body, url


def portal_records(pack: dict[str, Any]) -> list[dict[str, Any]]:
    payload = pack.get("payload", pack)
    return [r for r in payload["source_records"] if r.get("authority_type") == PORTAL_AUTHORITY]


def select(records: list[dict[str, Any]], prefixes: list[str] | None) -> list[dict[str, Any]]:
    if prefixes is None:
        return records
    chosen: list[dict[str, Any]] = []
    for prefix in prefixes:
        hits = [r for r in records if r["source_record_id"].startswith(prefix)]
        if len(hits) != 1:
            sys.exit(
                f"--ids {prefix!r} matches {len(hits)} OFFICIAL_PORTAL records, need exactly 1"
            )
        chosen.append(hits[0])
    return chosen


def _new_text_path(text_dir: Path, short_id: str, fetched_at: str) -> Path:
    """``<8id>-<fetched_at>.txt``: one saved text per fetch, never overwritten."""
    stamp = re.sub(r"[-:]", "", fetched_at)
    path = text_dir / f"{short_id}-{stamp}.txt"
    counter = 1
    while path.exists():
        counter += 1
        path = text_dir / f"{short_id}-{stamp}-{counter}.txt"
    return path


def read_one(
    record: dict[str, Any],
    *,
    reader: str,
    text_dir: Path,
    extra_body_markers: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    clean_markers(extra_body_markers)  # a blank marker is a caller bug: refuse before any fetch
    fetched_at = _utc_now()
    phrase = key_phrase(record)
    receipt: dict[str, Any] = {
        "source_record_id": record["source_record_id"],
        "source_key": record["source_key"],
        "canonical_url": record["canonical_url"],
        "reader": reader,
        "fetched_at": fetched_at,
        "key_phrase": phrase,
    }
    try:
        status, body, final_url = fetch(record["canonical_url"])
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        receipt.update({"http_status": None, "error": f"{type(exc).__name__}: {exc}"})
        return receipt
    page = body.decode("utf-8", errors="replace")
    text = visible_text(page)
    holes = flight_unreadable(page)
    found_at = text.lower().find(phrase.lower())
    short_id = record["source_record_id"][:8]
    text_path = _new_text_path(text_dir, short_id, fetched_at)
    text_path.write_text(text + "\n", encoding="utf-8")
    redirected = final_url != record["canonical_url"]
    markers = body_markers(record, extra_body_markers)
    body_missing = body_check(text, markers)
    if holes:  # half a page cannot be proven whole, whatever its text says
        body_missing = f"unreadable flight data: {holes} push(es) could not be read"
    receipt.update(
        {
            "http_status": status,
            "final_url": final_url,
            "body_bytes": len(body),
            "visible_text_chars": len(text),
            "visible_text_sha256": fingerprint(text),
            "body_markers": list(markers),
            "body_missing": body_missing,
            "key_phrase_found": found_at >= 0 and not redirected and body_missing is None,
            "key_phrase_context": text[max(0, found_at - 80) : found_at + 160].replace("\n", " ")
            if found_at >= 0
            else None,
            "text_file": str(text_path),
        }
    )
    if redirected:
        receipt["error"] = "redirected away from canonical_url"
    elif body_missing is not None:
        receipt["error"] = f"body missing: {body_missing}"
    return receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Fetch OFFICIAL_PORTAL sources and write read receipts."
    )
    parser.add_argument("--pack", required=True, type=Path, help="signed or source RulePack JSON")
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument(
        "--reader", required=True, help="who is reading (receipt + file name label)"
    )
    parser.add_argument(
        "--body-marker",
        action="append",
        default=None,
        help="text the page body must also show (repeatable); added to the page's known markers, "
        "and alone only for a page this tool has no marker for",
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--ids", help="comma-separated source_record_id prefixes")
    group.add_argument("--all", action="store_true", help="every OFFICIAL_PORTAL record")
    args = parser.parse_args(argv)

    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", args.reader):
        sys.exit("--reader must be a short lowercase slug")
    try:
        clean_markers(args.body_marker)
    except ValueError as exc:
        sys.exit(f"--body-marker: {exc}")
    pack = json.loads(args.pack.read_text(encoding="utf-8"))
    records = select(portal_records(pack), None if args.all else args.ids.split(","))

    text_dir = args.out_dir / "text"
    text_dir.mkdir(parents=True, exist_ok=True)
    receipts_path = args.out_dir / f"{args.reader}-receipts.jsonl"

    failures = 0
    with receipts_path.open("a", encoding="utf-8") as receipts:
        for record in records:
            receipt = read_one(
                record,
                reader=args.reader,
                text_dir=text_dir,
                extra_body_markers=tuple(args.body_marker) if args.body_marker else None,
            )
            receipts.write(json.dumps(receipt, ensure_ascii=False) + "\n")
            receipts.flush()
            ok = receipt.get("http_status") == 200 and receipt.get("key_phrase_found") is True
            failures += 0 if ok else 1
            print(
                f"{receipt['source_record_id'][:8]} http={receipt.get('http_status')} "
                f"phrase={receipt.get('key_phrase_found')} at={receipt['fetched_at']} "
                f"{'OK' if ok else 'CHECK'}"
                + (
                    f" body-missing: {receipt['body_missing']}"
                    if receipt.get("body_missing")
                    else ""
                )
            )
    print(f"receipts: {receipts_path} ({len(records)} read, {failures} to check)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
