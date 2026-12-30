"""Both KBLI entry points must keep their published wording and field order."""

import pytest

from scripts import kbli_enrichment_pipeline as pipeline
from scripts import kbli_silver_parallel as silver


@pytest.mark.parametrize(("builder", "dash"), [(pipeline, "–"), (silver, "-")])
def test_requirements_keep_ranges_and_first_matching_translation(builder, dash):
    scale = {
        "skala_usaha": ["Kecil", "Besar"],
        "kategori_risiko": "Rendah",
        "kewajiban": ["Label higiene sani- tasi pangan.", "label higiene sanitasi pangan"],
    }
    text = builder.build_what_you_need({"per_skala": [scale, scale]})
    assert f"~2{dash}4 weeks" in text
    assert f"1{dash}3 days" in text
    assert text.count("Obtain Food Hygiene & Sanitation label (HSP)") == 1
    assert "**Authority:** OSS / BKPM" in text


@pytest.mark.parametrize("builder", [pipeline, silver])
def test_related_codes_exclude_the_current_code_before_taking_five(builder):
    entry = builder.build_full_entry(
        {
            "sektor_id": "I.J-P",
            "kode_kbli_2025": "55101",
            "status_mapping": "CODICE_RINUMERATO",
            "pp28_sources": ["a", "b", "c", "d"],
        },
        {"whatItMeans": "Example"},
    )
    assert entry["whatItMeans"] == "Example"
    assert entry["whatChanged"].endswith("Previous code(s): a, b, c.")
    assert entry["youllAlsoNeed"].splitlines()[1:6] == [
        "- **55201**",
        "- **55203**",
        "- **56101**",
        "- **56301**",
        "- **79110**",
    ]
    assert "93199" not in entry["youllAlsoNeed"]


@pytest.mark.parametrize("builder", [pipeline, silver])
def test_unknown_sector_and_no_licensing_data(builder):
    entry = builder.build_full_entry({}, {})
    assert entry["youllAlsoNeed"].startswith("Review related codes in the same sector")
    assert entry["whatYouNeed"].endswith("Register NIB via OSS and monitor for updates.")
