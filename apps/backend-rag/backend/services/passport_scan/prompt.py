"""Prompt shared by the kita passport scan (router fallback and the Pro OCR service)."""

PASSPORT_OCR_PROMPT = """Extract passport data. Return ONLY this JSON:

{
  "passport_number": "XX123456",
  "expiry_date": "YYYY-MM-DD",
  "full_name": "GIVEN_NAMES SURNAME",
  "surname": "SURNAME",
  "given_names": "GIVEN NAMES",
  "gender": "M or F",
  "date_of_birth": "YYYY-MM-DD",
  "birthplace": "city, country",
  "nationality": "country code",
  "confidence": 0.95
}

The "surname" field MUST contain ONLY the family name (Surname/Apellidos/Nom),
and "given_names" MUST contain ONLY the first/middle names (Given names/Prenoms/Nombres).
"full_name" MUST be given names FIRST, then surname (Western reading order).

Use null for unclear fields. Return ONLY JSON."""

PASSPORT_BIRTHPLACE_PROMPT = """Read ONLY the place of birth from this passport data page.

It is printed next to a label such as Place of birth, Lieu de naissance, Lugar de
nacimiento, Luogo di nascita, Geburtsort or Tempat lahir. Copy it exactly as printed.
Use null when the place of birth is absent or unclear. Return ONLY this JSON:

{"birthplace": "..."}"""
