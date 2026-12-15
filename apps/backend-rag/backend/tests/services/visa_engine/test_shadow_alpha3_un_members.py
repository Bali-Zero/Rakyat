"""be-visa-31: every UN member's alpha-3 code reaches the SHADOW engine.

The table missed six UN members, so a Match submission with one of their
alpha-3 codes wrote a SHADOW row with the nationality dropped to
UnknownFact(NOT_PROVIDED): a different fact set from the one v1 /match scored.
"""

from __future__ import annotations

import pytest

from backend.services.visa_engine.shadow import _ALPHA3_TO_ALPHA2, _resolve_nationality_alpha2

# ISO 3166-1 alpha-3 codes of the 193 UN member states.
UN_MEMBERS_ALPHA3 = """
AFG ALB DZA AND AGO ATG ARG ARM AUS AUT AZE BHS BHR BGD BRB BLR BEL BLZ BEN BTN
BOL BIH BWA BRA BRN BGR BFA BDI CPV KHM CMR CAN CAF TCD CHL CHN COL COM COG CRI
CIV HRV CUB CYP CZE PRK COD DNK DJI DMA DOM ECU EGY SLV GNQ ERI EST SWZ ETH FJI
FIN FRA GAB GMB GEO DEU GHA GRC GRD GTM GIN GNB GUY HTI HND HUN ISL IND IDN IRN
IRQ IRL ISR ITA JAM JPN JOR KAZ KEN KIR KWT KGZ LAO LVA LBN LSO LBR LBY LIE LTU
LUX MDG MWI MYS MDV MLI MLT MHL MRT MUS MEX FSM MCO MNG MNE MAR MOZ MMR NAM NRU
NPL NLD NZL NIC NER NGA MKD NOR OMN PAK PLW PAN PNG PRY PER PHL POL PRT QAT KOR
MDA ROU RUS RWA KNA LCA VCT WSM SMR STP SAU SEN SRB SYC SLE SGP SVK SVN SLB SOM
ZAF SSD ESP LKA SDN SUR SWE CHE SYR TJK THA TLS TGO TON TTO TUN TUR TKM TUV UGA
UKR ARE GBR TZA USA URY UZB VUT VEN VNM YEM ZMB ZWE
""".split()


def test_the_list_is_the_193_un_members() -> None:
    assert len(UN_MEMBERS_ALPHA3) == len(set(UN_MEMBERS_ALPHA3)) == 193


@pytest.mark.parametrize("alpha3", UN_MEMBERS_ALPHA3)
def test_every_un_member_alpha3_resolves(alpha3: str) -> None:
    assert alpha3 in _ALPHA3_TO_ALPHA2
    assert _resolve_nationality_alpha2(alpha3) == _ALPHA3_TO_ALPHA2[alpha3]


@pytest.mark.parametrize(
    ("alpha3", "alpha2"),
    [("ATG", "AG"), ("KNA", "KN"), ("LCA", "LC"), ("VCT", "VC"), ("STP", "ST"), ("MKD", "MK")],
)
def test_the_six_missing_members_resolve(alpha3: str, alpha2: str) -> None:
    assert _resolve_nationality_alpha2(alpha3.lower()) == alpha2


def test_alpha2_values_are_unique() -> None:
    assert len(set(_ALPHA3_TO_ALPHA2.values())) == len(_ALPHA3_TO_ALPHA2)
