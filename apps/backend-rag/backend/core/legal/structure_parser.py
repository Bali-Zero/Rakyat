"""
Legal Structure Parser - Stage 3: The Architect
Recognizes hierarchical structure of Indonesian legal documents
"""

import logging
import re
from bisect import bisect_left
from typing import Any

from backend.core.legal.constants import (
    AYAT_PATTERN,
    BAB_PATTERN,
    BAGIAN_PATTERN,
    KONSIDERANS_MARKERS,
    PARAGRAF_PATTERN,
    PASAL_PATTERN,
    PENJELASAN_PATTERN,
)

logger = logging.getLogger(__name__)


class LegalStructureParser:
    """
    Parses the hierarchical structure of Indonesian legal documents.
    Recognizes: Konsiderans, BAB, Bagian, Paragraf, Pasal, Ayat, Penjelasan.
    """

    def __init__(self) -> None:
        """Initialize the structure parser"""
        logger.info("LegalStructureParser initialized")

    def parse(self, text: str) -> dict[str, Any]:
        """
        Parse legal document structure.

        Args:
            text: Cleaned legal document text

        Returns:
            Dictionary with parsed structure:
            {
                "konsiderans": str,      # Considerations section
                "batang_tubuh": list,    # List of BAB (chapters)
                "penjelasan": str,        # Elucidation section
                "pasal_list": list,      # List of all Pasal with their structure
            }
        """
        if not text or not text.strip():
            logger.warning("Empty text provided to structure parser")
            return {}

        structure = {
            "konsiderans": None,
            "batang_tubuh": [],
            "penjelasan": None,
            "pasal_list": [],
            # The elucidation's OWN article-by-article entries, kept apart from
            # the operative articles. Before 2026-08-25 the boundary was not
            # found, so these were parsed as if they were the law itself and
            # their chunk ids destroyed the real articles.
            "penjelasan_pasal_list": [],
            "penjelasan_umum": None,
        }

        # Step 1: Extract Konsiderans
        structure["konsiderans"], body_start_index = self._extract_konsiderans_with_index(text)

        # Step 2: Split document into sections
        penjelasan_match = PENJELASAN_PATTERN.search(text)
        penjelasan_start = penjelasan_match.start() if penjelasan_match else len(text)

        # Batang Tubuh starts after Konsiderans (or at 0 if no Konsiderans)
        start_index = body_start_index if body_start_index is not None else 0
        batang_tubuh_text = text[start_index:penjelasan_start]

        penjelasan_text = text[penjelasan_start:] if penjelasan_match else ""

        # Step 3: Parse Batang Tubuh (Body)
        structure["batang_tubuh"] = self._parse_batang_tubuh(batang_tubuh_text)

        # Step 4: Extract all Pasal
        structure["pasal_list"] = self._extract_pasal_list(batang_tubuh_text)

        # Step 5: Extract Penjelasan, and parse its contents rather than
        # storing an opaque blob. An elucidation is the official interpretation
        # of the law; dropping it would lose real legal content, and merging it
        # into the body is what destroyed articles until 2026-08-25.
        if penjelasan_text:
            structure["penjelasan"] = penjelasan_text.strip()
            structure["penjelasan_pasal_list"] = self._extract_pasal_list(penjelasan_text)
            # The narrative part ("PENJELASAN UMUM") is whatever precedes the
            # first per-article entry. Sliced from the PATTERN, not from the
            # parsed list -- _extract_pasal_list does not carry offsets, and
            # falling back to the whole text would store the entire commentary
            # twice.
            first_entry = PASAL_PATTERN.search(penjelasan_text)
            general = (
                penjelasan_text[: first_entry.start()] if first_entry else penjelasan_text
            ).strip()
            structure["penjelasan_umum"] = general or None

        logger.info(
            f"Parsed structure: {len(structure['batang_tubuh'])} BAB, "
            f"{len(structure['pasal_list'])} Pasal, "
            f"{len(structure['penjelasan_pasal_list'])} Penjelasan Pasal",
        )

        return structure

    def _extract_konsiderans_with_index(self, text: str) -> tuple[str | None, int | None]:
        """
        Extract Konsiderans and return its text and end index.

        Args:
            text: Document text

        Returns:
            Tuple (konsiderans_text, end_index)
        """
        konsiderans_start = None
        konsiderans_end = None

        # Find start of Konsiderans
        for marker in KONSIDERANS_MARKERS:
            match = re.search(rf"^{marker}", text, re.IGNORECASE | re.MULTILINE)
            if match:
                konsiderans_start = match.start()
                break

        if konsiderans_start is None:
            return None, None

        # Find end of Konsiderans (start of Batang Tubuh)
        # Usually marked by "MEMUTUSKAN:" or first "BAB" or first "Pasal"
        end_markers = [
            r"^[^\S\n]*MEMUTUSKAN:",
            r"^[^\S\n]*BAB\s+",
            r"^[^\S\n]*Pasal\s+\d+",
        ]

        for marker in end_markers:
            match = re.search(marker, text[konsiderans_start:], re.IGNORECASE | re.MULTILINE)
            if match:
                konsiderans_end = konsiderans_start + match.start()
                # If marker is MEMUTUSKAN, we want to include it in Konsiderans or skip it?
                # Usually MEMUTUSKAN: Menetapkan: ... is the bridge.
                # The actual body starts after "Menetapkan: ...".
                # But for simplicity, let's say body starts at the marker match if it's BAB or Pasal,
                # or after MEMUTUSKAN block if it's MEMUTUSKAN.

                # If marker is MEMUTUSKAN, let's try to find "Menetapkan:" and go after that.
                if "MEMUTUSKAN" in marker.upper() or "MEMUTUSKAN" in match.group(0).upper():
                    # Look for "Menetapkan" after this
                    menetapkan_match = re.search(
                        r"Menetapkan\s*:",
                        text[konsiderans_start + match.start() :],
                        re.IGNORECASE,
                    )
                    if menetapkan_match:
                        # The body usually starts after the title of the law in Menetapkan.
                        # E.g. Menetapkan: UNDANG-UNDANG TENTANG ...
                        # Then BAB I.
                        # So we might want to look for the first BAB or Pasal after this.
                        pass
                break

        if konsiderans_end is None:
            # No end marker: the body starts at the first article after the
            # preamble start, or at the start of the text when there is none,
            # so that no article is skipped.
            pasal_match = PASAL_PATTERN.search(text[konsiderans_start:])
            konsiderans_end = (konsiderans_start + pasal_match.start()) if pasal_match else 0

        konsiderans_text = text[konsiderans_start:konsiderans_end].strip()
        return konsiderans_text, konsiderans_end

    def _extract_konsiderans(self, text: str) -> str | None:
        """Wrapper for backward compatibility if needed"""
        content, _ = self._extract_konsiderans_with_index(text)
        return content

    @staticmethod
    def _sections(text: str, pattern: re.Pattern[str]) -> list[dict[str, Any]]:
        """Keep the original body between each heading and the next heading at its level."""
        headings = list(pattern.finditer(text))
        sections = []
        for i, heading in enumerate(headings):
            end = headings[i + 1].start() if i + 1 < len(headings) else len(text)
            sections.append(
                {
                    "number": heading.group(1),
                    "title": heading.group(2).strip(),
                    "text": text[heading.end() : end],
                }
            )
        return sections

    def _parse_batang_tubuh(self, text: str) -> list[dict[str, Any]]:
        chapters = self._sections(text, BAB_PATTERN)
        for chapter in chapters:
            chapter["bagian"] = self._parse_bagian(chapter["text"])
            chapter["pasal"] = self._parse_pasal_in_section(chapter["text"])
        return chapters

    def _parse_bagian(self, text: str) -> list[dict[str, Any]]:
        parts = self._sections(text, BAGIAN_PATTERN)
        for part in parts:
            part["paragraf"] = self._parse_paragraf(part["text"])
        return parts

    def _parse_paragraf(self, text: str) -> list[dict[str, Any]]:
        return self._sections(text, PARAGRAF_PATTERN)

    def _pasal(self, match: re.Match[str]) -> dict[str, Any]:
        text = match.group(2).strip()
        return {"number": match.group(1), "text": text, "ayat": self._parse_ayat(text)}

    def _parse_pasal_in_section(self, text: str) -> list[dict[str, Any]]:
        return [self._pasal(match) for match in PASAL_PATTERN.finditer(text)]

    def _parse_ayat(self, text: str) -> list[dict[str, Any]]:
        return [
            {"number": match.group(1), "text": match.group(2).strip()}
            for match in AYAT_PATTERN.finditer(text)
        ]

    def _extract_pasal_list(self, text: str) -> list[dict[str, Any]]:
        """Index chapters once, including articles before the first chapter in the flat list."""
        bab_starts, bab_labels = self._bab_index(text)
        articles = []
        for match in PASAL_PATTERN.finditer(text):
            article = self._pasal(match)
            article["bab_context"] = self._bab_context_at(bab_starts, bab_labels, match.start())
            articles.append(article)
        return articles

    def _find_bab_context(self, text: str, position: int) -> str | None:
        """
        Find which BAB a position belongs to.

        Args:
            text: Document text
            position: Character position

        Returns:
            BAB number/title or None
        """
        bab_starts, bab_labels = self._bab_index(text)
        return self._bab_context_at(bab_starts, bab_labels, position)

    @staticmethod
    def _bab_index(text: str) -> tuple[list[int], list[str]]:
        """Where each BAB heading starts, in document order, and its label."""
        bab_matches = list(BAB_PATTERN.finditer(text))
        return (
            [bab_match.start() for bab_match in bab_matches],
            [
                f"BAB {bab_match.group(1)} - {bab_match.group(2).strip()}"
                for bab_match in bab_matches
            ],
        )

    @staticmethod
    def _bab_context_at(bab_starts: list[int], bab_labels: list[str], position: int) -> str | None:
        """The last BAB that starts strictly before ``position``, or None."""
        before = bisect_left(bab_starts, position)
        return bab_labels[before - 1] if before else None
