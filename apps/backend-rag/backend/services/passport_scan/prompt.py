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
