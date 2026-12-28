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
import ssl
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
_WS = re.compile(r"[ \t\r\f\v]+")
_BLANK_LINES = re.compile(r"\n\s*\n+")
# A bare 40-char Laravel CSRF token can survive outside a tag in odd markup;
# strip it from the fingerprint so the receipt hash describes content only.
_CSRF_TOKEN = re.compile(r"\b[A-Za-z0-9]{40}\b")


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_int(digits: str) -> int | float:
    """``int(digits)``, except that a number of 19 digits or more is not read.

    Python 3.9 turns a digit string into an int in quadratic time: one number of a million
    digits would stall the weekly job. The float stands for "a number no page uses", so
    every check that wants an int refuses it.
    """
    return int(digits) if len(digits) <= 18 else float("inf")


_JSON = json.JSONDecoder(parse_int=_parse_int)
# Tag names are matched in ASCII only, as HTML does: ``(?ai:...)`` scopes the flags to the
# name, so U+017F, U+0131, U+0130 and U+212A are not "s", "i" or "k". What follows the name
# keeps the Unicode ``\w`` of the original regex.
_SCRIPT_OPEN = re.compile(r"<(?ai:script)(?!\w)")
_SCRIPT_CLOSE = re.compile(r"</(?ai:script)(?!\w)")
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
    are read apart (see ``_flight_texts``) and ``flight_unreadable`` counts the holes.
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


def _is_flight_page(raw_html: str) -> bool:
    """One decision, for the text and for the holes: a page that names ``__next_f`` is read as one.

    ``self.__next_f.push(`` is not the test: the bootstrap form
    ``(self.__next_f=self.__next_f||[]).push(`` carries data too, and a page whose pushes all
    use it must be read, or refused, never accepted as empty.
    """
    return _FLIGHT_NAME in raw_html


def flight_unreadable(raw_html: str) -> int:
    """How many pieces of flight data of the page could not be read (0 for a plain page).

    A push that is not a chunk, a text row the flow ends inside, a ``contentBlocks`` value or
    reference that cannot be placed, a JSON row that cannot be parsed and may hold body, a row
    with no valid id that may hold body, a flow whose last row has no final newline, and a page
    that does not end with ``</html>`` (a page cut short: every page of the site carries it).
    """
    if not _is_flight_page(raw_html):
        return 0
    try:
        chunks = _flight_chunks(raw_html)
        cut = 0 if _CLOSED_DOCUMENT.search(raw_html) else 1
        return chunks.count(None) + _flight_texts(chunks)[1] + cut
    except Exception:  # a page that breaks the reader is not proven whole
        return 1


_CLOSED_DOCUMENT = re.compile(r"</html\s*>\s*\Z", re.IGNORECASE)
_BODY_TAG = re.compile(r"<(?ai:p|h[1-6]|ul|ol|li|table|div)(?=[\s/>])")
_BLOCKS_KEY = "contentBlocks"
_REF = re.compile(r"\$([0-9a-f]{1,8})\Z")
_NOT_TEXT_ELEMENTS = frozenset({"script", "style", "noscript"})
_NOT_TEXT = None  # a row id that names a row which is not a text row
_AMBIGUOUS = object()  # a row id that two different rows carry
_MISSING = object()
_UNDEFINED = "$undefined"
_PATH_REF = re.compile(r"\$([0-9a-f]{1,8}):")


def _is_css(row: str) -> bool:
    """CSS rows (``@font-face``, ``@layer``, ``.a{b:c}``): the only text rows that are not page text."""
    head = row.lstrip()
    if head.startswith("@"):
        return True
    brace = head.find("{", 0, 201)
    if brace < 0 or re.search(r"[}<\n]", head[:brace]):
        return False
    end = head.find("}", brace)
    inner = head[brace + 1 : end] if end >= 0 else ""
    return ":" in inner and "{" not in inner


def _block_value(value: Any) -> tuple[list[tuple[str, str]], int]:
    """What one block value contributes: a string as it is, a ``$<id>`` reference, or a hole."""
    if not isinstance(value, str):
        return [], 1
    if value.startswith("$$"):
        return [("text", value[1:])], 0  # "$$x" is the string "$x"
    if value.startswith("$"):
        ref = _REF.match(value)
        return ([("ref", ref.group(1))], 0) if ref is not None else ([], 1)
    return [("text", value)], 0


def _block_events(blocks: Any) -> tuple[list[tuple[str, str]], int]:
    """What the ``contentBlocks`` map of a JSON row contributes, in the order of the map.

    ``null`` and ``"$undefined"`` (React's spelling of an absent prop) mean there is no map:
    nothing is missing, so no hole. Any other value that is not a map is a hole.
    """
    if blocks is None or blocks == _UNDEFINED:
        return [], 0
    if not isinstance(blocks, dict):
        return [], 1
    events: list[tuple[str, str]] = []
    holes = 0
    for value in blocks.values():
        found, lost = _block_value(value)
        events.extend(found)
        holes += lost
    return events, holes


def _is_script_element(node: list[Any]) -> bool:
    """``["$", tag, key, props]`` for a ``script``, ``style`` or ``noscript``, or any element
    with a ``strategy`` prop (``next/script``: the site's analytics script is one)."""
    if len(node) < 4 or node[0] != "$":
        return False
    props = node[3]
    if isinstance(node[1], str) and node[1] in _NOT_TEXT_ELEMENTS:
        return True
    return isinstance(props, dict) and "strategy" in props


def _json_events(payload: str) -> tuple[list[tuple[str, str]], int]:
    """The page text of one JSON flight row, and how many pieces of it cannot be placed.

    Every ``contentBlocks`` value counts, and so does the ``content`` of the props of an
    element (the ``RichTextSection`` of the site, ``{"type": ..., "props": {"content": ...}}``)
    when it is a string or a reference; a ``content`` that is a list or a map is structure and is
    walked, ``null`` and ``"$undefined"`` are no block, and the ``content`` of a ``meta`` element
    (name or property + content) is metadata, not a block. Any other string that holds a tag of
    body text (``p``, ``h1``-``h6``, ``ul``, ``ol``, ``li``, ``table``, ``div``) counts too,
    except the strings of a ``script``, ``style``, ``noscript`` or ``strategy`` element. A text
    row that only such an element names (``("sref", id)``, as children or as ``__html``) is
    not page text, while a row any other element names (``("eref", id)``), or a path
    reference ``$id:props:...`` (``("uref", id)``), keeps it as text. A reference used as a
    block value, as ``children`` or as ``__html`` must find its row (``flight_unreadable``).
    A row that does not parse
    but names ``contentBlocks`` or holds such a tag is a hole, and so is a row too deep to
    parse. The plain ``children`` strings of the row are not read (a declared limit).
    """
    try:
        value = _JSON.decode(payload)
    except RecursionError:
        return [], 1
    except ValueError:
        return [], int(_BLOCKS_KEY in payload or _BODY_TAG.search(payload) is not None)
    events: list[tuple[str, str]] = []
    holes = 0
    stack: list[tuple[str, Any]] = [("page", value)]
    while stack:
        mode, node = stack.pop()
        if mode == "blocks":
            found, lost = _block_events(node)
            events.extend(found)
            holes += lost
            continue
        if mode == "content" and not isinstance(node, (list, dict)):
            if node is not None and node != _UNDEFINED:
                found, lost = _block_value(node)
                events.extend(found)
                holes += lost
            continue
        if mode in ("content", "props") and not isinstance(node, dict):
            mode = "page"
        if isinstance(node, str):
            path = _PATH_REF.match(node)
            if path is not None:
                events.append(("uref", path.group(1)))
            ref = _REF.match(node)
            if mode == "script":
                if ref is not None:
                    events.append(("sref", ref.group(1)))
            else:
                if ref is not None:
                    events.append(("uref" if mode == "child" else "eref", ref.group(1)))
                if _BODY_TAG.search(node):
                    events.append(("text", node))
        elif isinstance(node, list):
            if mode != "script" and len(node) > 3 and node[0] == "$":  # an element
                if _is_script_element(node):
                    stack.extend(("script", child) for child in reversed(node))
                    continue
                props = node[3]
                stack.extend(("page", child) for child in reversed(node[4:]))
                is_meta = isinstance(node[1], str) and node[1] == "meta"
                stack.append(
                    ("props" if isinstance(props, dict) and not is_meta else "page", props)
                )
                stack.extend(("page", child) for child in reversed(node[:3]))
                continue
            stack.extend((mode, child) for child in reversed(node))
        elif isinstance(node, dict):
            items = reversed(list(node.items()))
            if mode == "script":
                stack.extend(("script", child) for _, child in items)
            else:
                stack.extend((_member_mode(mode, key), child) for key, child in items)
    return events, holes


def _member_mode(mode: str, key: str) -> str:
    """The mode of the value of ``key`` in a map read in ``mode`` (``page``, ``props``, ...)."""
    if key == _BLOCKS_KEY:
        return "blocks"
    if key == "content" and mode == "props":
        return "content"
    if key in ("children", "__html"):
        return "child"
    return "props" if key == "props" else "page"


def _register(table: dict[str, Any], row_id: str, text: str | None) -> None:
    known = table.get(row_id, _MISSING)
    table[row_id] = text if known is _MISSING or known == text else _AMBIGUOUS


def _read_segment(
    data: bytes, ends_flow: bool, table: dict[str, Any], items: list[tuple[Any, ...]]
) -> int:
    """Read the rows of one segment of the stream into ``items``; return its holes.

    A row is ``<hex id>:<payload>`` ending at a newline, except a text row
    ``<id>:T<hex byte length>,<payload>``, whose payload is exactly that many UTF-8 bytes and
    may itself contain newlines. Anything that does not parse is skipped to the next newline.
    A text row the segment ends inside is dropped; at the end of the whole flow it is a hole
    (half a body is not a body), and before a hole it is one already. So is a last row of
    the flow that has no final newline. A line that starts with no valid row id is skipped,
    except that it is a hole when it names ``contentBlocks`` or holds a body tag.
    """
    holes = 0
    i, n = 0, len(data)
    while i < n:
        head = _ROW_ID.match(data, i)
        if head is None:
            newline = data.find(b"\n", i)
            line = data[i : n if newline < 0 else newline].decode("utf-8", errors="replace")
            cut_id = newline < 0 and ends_flow and bool(line.strip())  # the flow ends in an id
            if cut_id or _BLOCKS_KEY in line or _BODY_TAG.search(line):
                holes += 1  # a row with no valid id that may carry body: it cannot be placed
            if newline < 0:
                break
            i = newline + 1
            continue
        row_id = data[i : head.end() - 1].decode("ascii")
        i = head.end()
        text_row = _TEXT_ROW.match(data, i)
        if text_row is not None:
            end = text_row.end() + int(text_row.group(1), 16)
            if end > n:
                holes += int(ends_flow)
                break
            text = data[text_row.end() : end].decode("utf-8", errors="replace")
            i = end
            _register(table, row_id, text)
            items.append(("text", row_id, text))
            continue
        newline = data.find(b"\n", i)
        end = n if newline < 0 else newline
        if newline < 0 and ends_flow:
            holes += 1  # the last row of the flow has no final newline: the flow may be cut
        payload = data[i:end].decode("utf-8", errors="replace")
        i = end + 1
        _register(table, row_id, _NOT_TEXT)
        if _MARKUP_ROW.match(payload):
            items.append(("markup", payload))
        else:
            events, lost = _json_events(payload)
            holes += lost
            items.append(("json", events))
    return holes


def _flight_texts(chunks: list[str | None]) -> tuple[list[str], int]:
    """The page text carried by the flight stream, in order, and the holes this found.

    A hole (``None`` in ``chunks``) splits the stream into segments read apart: a row never
    takes bytes from beyond it. The text is, in the order of the stream: each text row that is
    markup or is not CSS; each markup row that is not JSON; and what a JSON row says
    (``_json_events``), where a ``contentBlocks`` reference ``$<id>`` takes the text row of
    that id at the place of the reference (a CSS row too). A reference to a row that is
    missing, ambiguous or not a text row is a hole, as is a flow that ends inside a text row.
    A text row only a ``script``, ``style`` or ``noscript`` element names is not text.
    ``flight_unreadable`` adds the holes of ``chunks`` itself.
    """
    holes = 0
    table: dict[str, Any] = {}
    items: list[tuple[Any, ...]] = []
    segment: list[str] = []
    pieces = [*chunks, None]
    for index, chunk in enumerate(pieces):
        if chunk is not None:
            segment.append(chunk)
            continue
        data = "".join(segment).encode("utf-8", errors="replace")
        holes += _read_segment(data, index == len(pieces) - 1, table, items)
        segment = []
    events = [e for item in items if item[0] == "json" for e in item[1]]
    referenced = {e[1] for e in events if e[0] == "ref"}
    named = {e[1] for e in events if e[0] in ("eref", "uref")} | referenced
    script_only = {
        e[1] for e in events if e[0] == "sref" and table.get(e[1]) is not _AMBIGUOUS
    } - named
    holes += sum(e[0] in ("sref", "uref") and e[1] not in table for e in events)
    out: list[str] = []
    emitted: set[str] = set()
    for item in items:
        if item[0] == "text":
            _, row_id, text = item
            if row_id in referenced or row_id in script_only:
                continue
            if _MARKUP_ROW.match(text) or not _is_css(text):
                out.append(text)
        elif item[0] == "markup":
            out.append(item[1])
        else:
            for kind, value in item[1]:
                if kind == "text":
                    out.append(value)
                    continue
                if kind != "ref":
                    continue
                text = table.get(value, _MISSING)
                if not isinstance(text, str):
                    holes += 1
                elif value not in emitted:
                    emitted.add(value)
                    out.append(text)
    return out, holes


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


def _strip_comments(text: str) -> str:
    """``re.sub(r"<!--.*?-->", " ", text, flags=re.DOTALL)``, in linear time.

    The regex rescans to the end of the text from every ``<!--`` that never closes. When the
    first opener has no closer none after it has either, so the scan stops there.
    """
    out: list[str] = []
    pos = 0
    while True:
        opener = text.find("<!--", pos)
        if opener < 0:
            break
        closer = text.find("-->", opener + 4)
        if closer < 0:
            break
        out.append(text[pos:opener])
        out.append(" ")
        pos = closer + 3
    out.append(text[pos:])
    return "".join(out)


def _strip_tags(text: str) -> str:
    """``re.sub(r"<[^>]+>", " ", text)``, in linear time (a ``<`` never closed costs one scan)."""
    out: list[str] = []
    pos = start = 0
    while True:
        opener = text.find("<", start)
        if opener < 0:
            break
        closer = text.find(">", opener + 1)
        if closer < 0:
            break
        if closer == opener + 1:  # "<>" is not a tag: the regex needs one character inside
            start = opener + 1
            continue
        out.append(text[pos:opener])
        out.append(" ")
        pos = start = closer + 1
    out.append(text[pos:])
    return "".join(out)


SITE_NAME = "Direktorat Jenderal Imigrasi"
_TITLE_OPEN = re.compile(r"<(?ai:title)(?!\w)")
_TITLE_CLOSE = re.compile(r"</(?ai:title)(?!\w)")


def _one_title(text: str) -> str:
    """``<title>Direktorat Jenderal Imigrasi - X</title>`` becomes ``X - Direktorat Jenderal Imigrasi``.

    The site serves two builds at once and they put the site name on different sides of the
    page title, so one page gave two fingerprints. Only the first ``<title>`` is looked at and
    only that exact shape is turned round; any other title, and a changed X, stay as they are.
    """
    opener = _TITLE_OPEN.search(text)
    if opener is None:
        return text
    tag_end = text.find(">", opener.end())
    closer = _TITLE_CLOSE.search(text, tag_end + 1) if tag_end >= 0 else None
    if closer is None:
        return text
    inner = text[tag_end + 1 : closer.start()].strip()
    prefix = SITE_NAME + " - "
    title = inner[len(prefix) :].strip() if inner.startswith(prefix) else ""
    if not title:
        return text
    return f"{text[: tag_end + 1]}{title} - {SITE_NAME}{text[closer.start() :]}"


def _plain_text(raw_html: str, *, flight: bool = False) -> str:
    text = _strip_blocks(raw_html, drop_unclosed_script=flight)
    if flight:
        text = _one_title(text)
    text = _strip_comments(text)
    text = re.sub(r"<br\s*/?>|</p>|</div>|</li>|</h[1-6]>|</tr>", "\n", text, flags=re.IGNORECASE)
    text = _strip_tags(text)
    text = html.unescape(text)
    text = _WS.sub(" ", text)
    lines = [line.strip() for line in text.split("\n")]
    text = "\n".join(line for line in lines if line)
    return _BLANK_LINES.sub("\n", text).strip()


def visible_text(raw_html: str) -> str:
    """The page's visible text; for a Next.js page also the text of its flight data.

    A page that does not name ``__next_f`` gives exactly what it always gave. When a
    page carries both a server-rendered body and flight data, a flight row whose lines are
    all already in the server-rendered text is not appended a second time.
    """
    if not _is_flight_page(raw_html):
        return _plain_text(raw_html)
    text = _plain_text(raw_html, flight=True)
    try:
        rows = _flight_texts(_flight_chunks(raw_html))[0]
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
    "imigrasi-alih-status-itk-itas-service-page": "Alih Status ITK ke ITAS",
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
    "imigrasi-alih-status-itk-itas-service-page": (
        "Pengecualian: ITK yang berasal dari Visa on Arrival (VoA), Bebas Visa Kunjungan (BVK), "
        "dan ITK awak alat angkut TIDAK DAPAT dialihstatuskan secara langsung",
        "Izin Tinggal Peralihan (Bridging Visa)",
        # LAST section of the body ("Waktu Penyelesaian"): a page cut anywhere before it fails.
        "Kekurangan berkas wajib dilengkapi paling lama 2 (dua) hari sejak pemberitahuan",
    ),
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


# www.imigrasi.go.id sends its leaf certificate without the DigiCert intermediate (since
# 2026-12-16), so Python cannot complete the chain. This is that public intermediate, from
# the leaf's own AIA URL (SHA-256 of DER:
# c6270a150691fbe190d831f5139bdfeecf7b298b4fa0ca17306a69d7e91e7ba2, valid to 2031-04-13).
# It fills the gap: the chain must still end at a root the host trusts, and host name and dates
# are checked.
MISSING_INTERMEDIATES_PEM = (
    """\
-----BEGIN CERTIFICATE-----
MIIGuzCCBKOgAwIBAgIQDmRY51TsnMe6yDIx1flNWDANBgkqhkiG9w0BAQwFADBN
MQswCQYDVQQGEwJVUzEXMBUGA1UEChMORGlnaUNlcnQsIEluYy4xJTAjBgNVBAMT
HERpZ2lDZXJ0IFRMUyBSU0E0MDk2IFJvb3QgRzUwHhcNMjEwNDE0MDAwMDAwWhcN
MzEwNDEzMjM1OTU5WjBYMQswCQYDVQQGEwJVUzEXMBUGA1UEChMORGlnaUNlcnQs
IEluYy4xMDAuBgNVBAMTJ0RpZ2lDZXJ0IEc1IFRMUyBSU0E0MDk2IFNIQTM4NCAy
MDIxIENBMTCCAiIwDQYJKoZIhvcNAQEBBQADggIPADCCAgoCggIBAMnB9AAUezLy
ZIJWqclXdCRODlmfOnlRYNvE3OR/WaHipH5TnngNfRz4nT97RDaZx9Mc5Sdo9c/R
7N7juzv/5XSQIRYp488dRYQOuej2QkdfDKHDBunwqa7shUpm+2NXouQbQqNi3Tkf
NURyVFntX+tL014KdjNr0w5KZXAzCsHTie0ZPb9JMn4MQfzKcfHcLDtytiHxCE5M
OjEpm6O4YDQgEoPvBXTvjD/SQu4JM+f4jRhPWFzdssuTEcyGy9po/0h2xoCP/exh
e8EabVWhqSgz5UWAG1Wn1gLsFzQwR3fYy882OiRJ+uqisbi+QIsD5Dhgmxfo4Voo
vUcvairFFdDwQp7nTwPL1p5iZ6u2OuZS/HI0d1Yj5p9aYpi6nZR+S+iJD0hBqtSw
EHmmAFzGgTwDBJqHKzanwvsyiUeGP7lmd323M8ZcRKGvRBjH8Caa4vZpkcYaKGAV
K/gDUr5vEUAfs30r0NC8cQpPLaLfkA/+tJOvSpRPiPkHk/I7xMq1bJ4zcdlqZ6CC
5hw76litkmt2mFFCg0/JtApRQavIfoaEvwrqxwTxg29ZjvE2tWo8YhwPRf4mogjQ
XsbgXLksXThVv5oVjhzKrrydwU1KNbzmmZNRWesFGYhq/aUCEmpROkhvcHqj7233
6gjU8xeBTxbB1KZM3oT9R9JoH3CGYZmrAgMBAAGjggGKMIIBhjASBgNVHRMBAf8E
CDAGAQH/AgEAMB0GA1UdDgQWBBSuupQzuu83TQvXGO9K5KENvAe2czAfBgNVHSME
GDAWgBRRMxztNkCvF9MlzWlo8q9OIz6zQTAOBgNVHQ8BAf8EBAMCAYYwHQYDVR0l
BBYwFAYIKwYBBQUHAwEGCCsGAQUFBwMCMHoGCCsGAQUFBwEBBG4wbDAkBggrBgEF
BQcwAYYYaHR0cDovL29jc3AuZGlnaWNlcnQuY29tMEQGCCsGAQUFBzAChjhodHRw
Oi8vY2FjZXJ0cy5kaWdpY2VydC5jb20vRGlnaUNlcnRUTFNSU0E0MDk2Um9vdEc1
LmNydDBGBgNVHR8EPzA9MDugOaA3hjVodHRwOi8vY3JsMy5kaWdpY2VydC5jb20v
RGlnaUNlcnRUTFNSU0E0MDk2Um9vdEc1LmNybDA9BgNVHSAENjA0MAsGCWCGSAGG
/WwCATAHBgVngQwBATAIBgZngQwBAgEwCAYGZ4EMAQICMAgGBmeBDAECAzANBgkq
hkiG9w0BAQwFAAOCAgEAm5n6ds96TsvAgH4+P/HASmAPv4gJGTkgXjflouTbHJqx
FAOsExKNfs0G7BlrdqcFnIOcNR20t0hDvikyZvLT9yBAJYB3uAoYZP/7HIkdkjQB
1EfX2A9VLzEhAitWYnv4A1vwIVgI7nKaSTz2wGd0Be6cAu+4xxjKieCYAQduI14t
ebbHEapLulqRuvemZc/dAIeAVVrC01GKhPkGrb2iAXCRmZzo9IYh59l4u8K9LoHb
7Hf4Ff2uDUgIa1Zabg4wXjwYvoAhxPhRa/5lSn/tGCRg/JSpi3dF0Hry1EIueLL3
q3QfX4kjs6qTqWSHGL98sLjWDowRQWDAbgjylkGAVZBG4aqvlgEhKCLNtgzdN250
4XWLJbcCj1F1Bi+WoXSGlpm3x+1otDJgkSnCjXs0uRxrHsB8kWzMR+WpTROqsDVQ
/9+NAbtkLNFc6RdRHPBnvNrah8Z8tfKcGJrzjncmyBae1BdFhZ09keXQ+Zj5Fu/o
P8gHuJhmwIPsIE5tEs33q1BUXaP6vQU+v/lmvb6Vy2xj3U091m9cYSYt1xObnOLS
HeL48nhq1fIhJQfXWX2neiOmZxeVi+g0nZ9Ws7MpARDSTBsR8NBsWBBVcmTUKJhv
g/cqkTWFeprxB41VkxJc79K3VL8yo01JYIUfAiTwNecb6/mvBAV/yOzGCYSqff0=
-----END CERTIFICATE-----
""",
)


def tls_context() -> ssl.SSLContext:
    context = ssl.create_default_context()
    # An intermediate must never become a trust anchor (Python 3.13 sets this flag by default).
    context.verify_flags &= ~getattr(ssl, "VERIFY_X509_PARTIAL_CHAIN", 0)
    for pem in MISSING_INTERMEDIATES_PEM:
        context.load_verify_locations(cadata=pem)
    return context


def fetch(url: str) -> tuple[int, bytes, str]:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(
            request, timeout=TIMEOUT_SECONDS, context=tls_context()
        ) as response:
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
        body_missing = f"unreadable flight data: {holes} piece(s) could not be read"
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
                + (f" error: {receipt['error']}" if receipt.get("error") else "")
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
