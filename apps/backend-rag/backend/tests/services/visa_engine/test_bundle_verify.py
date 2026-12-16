"""``verify_rule_pack`` — Ed25519 signature verification, trust-store gating,
payload integrity, and the UNSIGNED-DEV firebreak.

Every signed fixture is produced by ``_builders.sign_rule_pack_envelope``
with a fresh, ephemeral, in-fixture Ed25519 key (never persisted) — a
throwaway test key, never the real offline signing ceremony (FIREBREAK, out
of scope by design — see ``bundle.py``'s module docstring).
"""

from __future__ import annotations

import base64
import copy
import json
from datetime import datetime, timedelta, timezone

import pytest
import rfc8785

import backend.services.visa_engine.bundle as bundle_module
from backend.services.visa_engine.bundle import (
    _VERIFIED_STAGE_MEMO_MAX_ENTRIES,
    StaticTrustStore,
    TrustedSigningKey,
    VerifiedRulePack,
    _decode_base64url_no_padding,
    _parse_utc_datetime,
    _rule_pack_validator,
    _snapshot_envelope,
    _validate_envelope_against_schema,
    canonicalize_json,
    clear_verified_stage_memo,
    resolve_allow_unsigned_default,
    verify_rule_pack,
)
from backend.services.visa_engine.errors import RulePackVerificationError
from backend.services.visa_engine.models import RulePackPayload

from ._builders import (
    ed25519_public_key_b64url,
    ephemeral_ed25519_keypair,
    minimal_valid_envelope,
    sign_rule_pack_envelope,
)

_SIGNED_AT = datetime(2026, 7, 1, tzinfo=timezone.utc)
_OBSERVED_AT = datetime(2026, 7, 18, tzinfo=timezone.utc)
_KID = "test-key-1"


def _trust_store_with(
    *,
    kid: str = _KID,
    public_key=None,
    valid_from: datetime = datetime(2026, 1, 1, tzinfo=timezone.utc),
    valid_to: datetime | None = None,
    revoked_at: datetime | None = None,
    environment: str = "TEST",  # matches minimal_valid_envelope()'s default payload environment
) -> StaticTrustStore:
    if public_key is None:
        _, public_key = ephemeral_ed25519_keypair()
    return StaticTrustStore(
        [
            TrustedSigningKey(
                key_id=kid,
                public_key=public_key,
                valid_from=valid_from,
                valid_to=valid_to,
                revoked_at=revoked_at,
                environment=environment,
            )
        ]
    )


def _signed_envelope(**kwargs):
    private_key, public_key = ephemeral_ed25519_keypair()
    payload = minimal_valid_envelope()["payload"]
    envelope = sign_rule_pack_envelope(
        payload, private_key=private_key, kid=kwargs.pop("kid", _KID), **kwargs
    )
    return envelope, public_key


class TestHappyPath:
    def test_valid_signed_pack_verifies(self) -> None:
        envelope, public_key = _signed_envelope(signed_at="2026-07-01T00:00:00Z")
        trust_store = _trust_store_with(public_key=public_key)

        result = verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)

        assert isinstance(result, VerifiedRulePack)
        assert result.unsigned_dev is False
        assert str(result.pack.payload.rule_pack_id) == envelope["payload"]["rule_pack_id"]

    def test_payload_sha256_matches_sha256_of_canonical_payload(self) -> None:
        import hashlib

        from backend.services.visa_engine.bundle import canonicalize_json

        envelope, public_key = _signed_envelope(signed_at="2026-07-01T00:00:00Z")
        trust_store = _trust_store_with(public_key=public_key)

        result = verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)

        expected_bytes = canonicalize_json(envelope["payload"])
        assert result.canonical_payload == expected_bytes
        assert result.payload_sha256 == hashlib.sha256(expected_bytes).digest()
        assert result.payload_sha256.hex() == envelope["payload_sha256"]


class TestTamperingRejected:
    def test_tampered_payload_single_byte_rejected(self) -> None:
        envelope, public_key = _signed_envelope(signed_at="2026-07-01T00:00:00Z")
        trust_store = _trust_store_with(public_key=public_key)

        tampered = copy.deepcopy(envelope)
        # Flip a single field deep in the signed payload — the stored
        # payload_sha256 field is left stale (mismatches) AND the signature
        # (computed over the OLD payload bytes) can no longer verify.
        tampered["payload"]["created_by"] = "attacker"

        with pytest.raises(RulePackVerificationError):
            verify_rule_pack(tampered, trust_store=trust_store, observed_at=_OBSERVED_AT)

    def test_wrong_key_rejected(self) -> None:
        envelope, _signing_public_key = _signed_envelope(signed_at="2026-07-01T00:00:00Z")
        _, wrong_public_key = ephemeral_ed25519_keypair()
        trust_store = _trust_store_with(public_key=wrong_public_key)

        with pytest.raises(RulePackVerificationError, match="signature verification failed"):
            verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)

    def test_unknown_key_id_rejected(self) -> None:
        envelope, public_key = _signed_envelope(
            kid="not-in-store", signed_at="2026-07-01T00:00:00Z"
        )
        trust_store = _trust_store_with(kid="a-different-kid", public_key=public_key)

        with pytest.raises(RulePackVerificationError, match="unknown signing key_id"):
            verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)

    def test_key_not_yet_valid_rejected(self) -> None:
        envelope, public_key = _signed_envelope(signed_at="2026-01-01T00:00:00Z")
        trust_store = _trust_store_with(
            public_key=public_key,
            valid_from=datetime(2026, 6, 1, tzinfo=timezone.utc),
        )

        with pytest.raises(RulePackVerificationError, match="not yet valid"):
            verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)

    def test_key_expired_at_signed_at_rejected(self) -> None:
        envelope, public_key = _signed_envelope(signed_at="2026-08-01T00:00:00Z")
        trust_store = _trust_store_with(
            public_key=public_key,
            valid_from=datetime(2026, 1, 1, tzinfo=timezone.utc),
            valid_to=datetime(2026, 7, 1, tzinfo=timezone.utc),
        )

        with pytest.raises(RulePackVerificationError, match="expired"):
            verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)

    def test_key_revoked_at_signed_at_rejected(self) -> None:
        # revoked_at takes effect immediately/inclusive — a signature timed
        # exactly AT revoked_at is rejected.
        envelope, public_key = _signed_envelope(signed_at="2026-07-01T00:00:00Z")
        trust_store = _trust_store_with(
            public_key=public_key,
            valid_from=datetime(2026, 1, 1, tzinfo=timezone.utc),
            revoked_at=datetime(2026, 7, 1, tzinfo=timezone.utc),
        )

        with pytest.raises(RulePackVerificationError, match="revoked"):
            verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)


class TestSignatureShapeRejected:
    def test_padded_base64url_signature_rejected(self) -> None:
        envelope, public_key = _signed_envelope(signed_at="2026-07-01T00:00:00Z")
        trust_store = _trust_store_with(public_key=public_key)

        broken = copy.deepcopy(envelope)
        broken["signature"] = (
            broken["signature"][:-2] + "=="
        )  # pad it, 86 -> 86 (still wrong shape)

        with pytest.raises(RulePackVerificationError):
            verify_rule_pack(broken, trust_store=trust_store, observed_at=_OBSERVED_AT)

    def test_malformed_signature_rejected(self) -> None:
        envelope, public_key = _signed_envelope(signed_at="2026-07-01T00:00:00Z")
        trust_store = _trust_store_with(public_key=public_key)

        broken = copy.deepcopy(envelope)
        broken["signature"] = "+" * 86  # '+' is standard-base64, not url-safe -> pattern violation

        with pytest.raises(RulePackVerificationError):
            verify_rule_pack(broken, trust_store=trust_store, observed_at=_OBSERVED_AT)


class TestWireCanonicalizationNotModelReserialization:
    """P1-class regression: the signature covers the LITERAL WIRE BYTES of
    ``protected``/``payload``, never a Pydantic ``model_dump()``
    re-serialization of them. The two agree only when the model round-trips
    byte-identically to the wire object — they do NOT always agree.

    NOTE on the reproduction vector: "a wire payload that OMITS an
    optional-with-default field" does not reproduce the bug in THIS schema
    — every field involved is schema-REQUIRED (no Python default, see
    ``models.py``'s "no silent default on a signed-payload field"
    convention), so a wire object omitting one is schema-INVALID and
    rejected at the JSON-Schema-validation step regardless of which
    canonicalization source is used afterward.

    The vector actually used here is a REAL, schema-legitimate divergence
    surface with the identical root cause (a Pydantic normalization the raw
    wire object is not obligated to match): JSON Schema's ``format: uuid``
    accepts any letter casing, but Pydantic's ``UUID`` field type always
    normalizes to lowercase on ``model_dump``. An uppercase-cased
    ``rule_pack_id`` is exactly the kind of input a real offline signer
    could legitimately sign — and a model_dump-based implementation would
    reject it outright.
    """

    def test_model_dump_of_uppercase_uuid_payload_diverges_from_raw_wire_bytes(
        self,
    ) -> None:
        """Proves the divergence is REAL before trusting the fix: parsing
        the raw payload into the model and re-dumping it must NOT
        round-trip byte-identically to the raw wire dict — this is the
        exact bug class, demonstrated independently of `verify_rule_pack`."""

        payload = minimal_valid_envelope()["payload"]
        payload["rule_pack_id"] = payload["rule_pack_id"].upper()

        raw_bytes = canonicalize_json(payload)
        reserialized_bytes = canonicalize_json(
            RulePackPayload.model_validate(payload).model_dump(by_alias=True, mode="json")
        )

        assert raw_bytes != reserialized_bytes
        assert payload["rule_pack_id"].encode() in raw_bytes
        assert payload["rule_pack_id"].encode() not in reserialized_bytes

    def test_uppercase_uuid_on_wire_still_verifies_with_a_real_signature(self) -> None:
        """The end-to-end regression: this MUST fail under a model_dump-based
        canonicalization (signature verification would fail, since the
        re-canonicalized bytes never match what was actually signed) and
        MUST pass under the wire-canonicalization implementation."""

        private_key, public_key = ephemeral_ed25519_keypair()
        payload = minimal_valid_envelope()["payload"]
        payload["rule_pack_id"] = payload["rule_pack_id"].upper()
        envelope = sign_rule_pack_envelope(payload, private_key=private_key)
        trust_store = _trust_store_with(public_key=public_key)

        result = verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)

        assert result.unsigned_dev is False
        assert str(result.pack.payload.rule_pack_id) == payload["rule_pack_id"].lower()
        assert result.canonical_payload == canonicalize_json(payload)


class TestProtectedPayloadEnvironmentCrossCheck:
    """The trust boundary itself cross-checks ``protected.environment ==
    payload.environment`` — it must not depend on the downstream compiler's
    own re-check ever running."""

    def test_environment_mismatch_rejected_inside_verify(self) -> None:
        envelope, public_key = _signed_envelope(signed_at="2026-07-01T00:00:00Z")
        trust_store = _trust_store_with(public_key=public_key)

        tampered = copy.deepcopy(envelope)
        assert tampered["payload"]["environment"] == "TEST"
        tampered["protected"]["environment"] = "STAGING"

        with pytest.raises(RulePackVerificationError, match="does not match payload environment"):
            verify_rule_pack(tampered, trust_store=trust_store, observed_at=_OBSERVED_AT)

    def test_matching_environment_accepted(self) -> None:
        envelope, public_key = _signed_envelope(signed_at="2026-07-01T00:00:00Z")
        trust_store = _trust_store_with(public_key=public_key)

        result = verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)

        assert result.pack.protected.environment == result.pack.payload.environment == "TEST"


class TestPayloadShaMismatchRejected:
    def test_payload_sha256_mismatch_rejected(self) -> None:
        envelope, public_key = _signed_envelope(signed_at="2026-07-01T00:00:00Z")
        trust_store = _trust_store_with(public_key=public_key)

        broken = copy.deepcopy(envelope)
        # Corrupt ONLY the self-declared hash field — the signed bytes
        # (protected+payload) are untouched, so a naive "just check the
        # signature" implementation would happily accept this.
        broken["payload_sha256"] = "0" * 64

        with pytest.raises(RulePackVerificationError, match="payload_sha256 mismatch"):
            verify_rule_pack(broken, trust_store=trust_store, observed_at=_OBSERVED_AT)


class TestFutureSkewGuard:
    """3-seat verify FIX-NOW #3: `observed_at` was accepted as a parameter
    but never actually consulted on the signed path — a pack `signed_at`
    arbitrarily far in the future relative to `observed_at` sailed through
    untouched (a partial backdating/future-dating defense gap). NOT a fix
    for revocation-at-activation-time against a compromised+backdated key —
    that needs an authoritative clock + persistence, deferred (see the
    inline TODO in `verify_rule_pack`)."""

    def test_signed_at_one_hour_in_the_future_rejected(self) -> None:
        # _OBSERVED_AT is exactly 2026-07-18T00:00:00Z; 1h ahead is far
        # beyond the 5-minute tolerance.
        envelope, public_key = _signed_envelope(signed_at="2026-07-18T01:00:00Z")
        trust_store = _trust_store_with(public_key=public_key)

        with pytest.raises(RulePackVerificationError, match="future"):
            verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)

    def test_signed_at_within_tolerance_accepted(self) -> None:
        # 4 minutes ahead of _OBSERVED_AT — inside the 5-minute tolerance.
        envelope, public_key = _signed_envelope(signed_at="2026-07-18T00:04:00Z")
        trust_store = _trust_store_with(public_key=public_key)

        result = verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)

        assert result.unsigned_dev is False


class TestTrustKeyValidityAndSkewEdges:
    """be-visa-10: a key's ``valid_from`` and ``valid_to`` are inclusive and
    the future-skew tolerance is exactly five minutes. Each edge is pinned
    one second either side, so an off-by-one edit fails a test."""

    _EDGE = datetime(2026, 7, 1, tzinfo=timezone.utc)

    def test_signed_exactly_at_valid_from_accepted(self) -> None:
        envelope, public_key = _signed_envelope(signed_at="2026-07-01T00:00:00Z")
        trust_store = _trust_store_with(public_key=public_key, valid_from=self._EDGE)

        result = verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)

        assert result.unsigned_dev is False

    def test_signed_one_second_before_valid_from_rejected(self) -> None:
        envelope, public_key = _signed_envelope(signed_at="2026-06-30T23:59:59Z")
        trust_store = _trust_store_with(public_key=public_key, valid_from=self._EDGE)

        with pytest.raises(RulePackVerificationError, match="not yet valid"):
            verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)

    def test_signed_exactly_at_valid_to_accepted(self) -> None:
        envelope, public_key = _signed_envelope(signed_at="2026-07-01T00:00:00Z")
        trust_store = _trust_store_with(public_key=public_key, valid_to=self._EDGE)

        result = verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)

        assert result.unsigned_dev is False

    def test_signed_one_second_after_valid_to_rejected(self) -> None:
        envelope, public_key = _signed_envelope(signed_at="2026-07-01T00:00:01Z")
        trust_store = _trust_store_with(public_key=public_key, valid_to=self._EDGE)

        with pytest.raises(RulePackVerificationError, match="expired"):
            verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)

    def test_signed_exactly_five_minutes_ahead_accepted(self) -> None:
        # _OBSERVED_AT is 2026-07-18T00:00:00Z.
        envelope, public_key = _signed_envelope(signed_at="2026-07-18T00:05:00Z")
        trust_store = _trust_store_with(public_key=public_key)

        result = verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)

        assert result.unsigned_dev is False

    def test_signed_five_minutes_and_one_second_ahead_rejected(self) -> None:
        envelope, public_key = _signed_envelope(signed_at="2026-07-18T00:05:01Z")
        trust_store = _trust_store_with(public_key=public_key)

        with pytest.raises(RulePackVerificationError, match="future"):
            verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)


class TestEnvironmentScopedTrustStoreKeys:
    """3-seat verify FIX-NOW #4: a trust-store key is now bound to a single
    `environment` at construction. A key registered for STAGING must never
    be trusted to sign a PRODUCTION rule pack — even though the signature
    is cryptographically valid AND `protected.environment ==
    payload.environment` (the check covered separately by
    `TestProtectedPayloadEnvironmentCrossCheck`). This is a DISTINCT trust
    boundary: cross-environment KEY reuse, not cross-field tampering
    within one envelope. Not a FIREBREAK violation — `environment` is a
    trust-store schema field, not signing-key material."""

    def test_staging_key_signing_production_pack_rejected(self) -> None:
        private_key, public_key = ephemeral_ed25519_keypair()
        payload = minimal_valid_envelope()["payload"]
        payload["environment"] = "PRODUCTION"
        payload["sequence"] = 1
        payload["previous_payload_sha256"] = None
        envelope = sign_rule_pack_envelope(payload, private_key=private_key)

        # The key is real and registered — but scoped to STAGING, not the
        # PRODUCTION environment it actually signed for.
        trust_store = _trust_store_with(public_key=public_key, environment="STAGING")

        with pytest.raises(RulePackVerificationError, match="scoped to environment"):
            verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)

    def test_matching_environment_key_still_accepted(self) -> None:
        private_key, public_key = ephemeral_ed25519_keypair()
        payload = minimal_valid_envelope()["payload"]
        payload["environment"] = "PRODUCTION"
        payload["sequence"] = 1
        payload["previous_payload_sha256"] = None
        envelope = sign_rule_pack_envelope(payload, private_key=private_key)

        trust_store = _trust_store_with(public_key=public_key, environment="PRODUCTION")

        result = verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)

        assert result.pack.payload.environment == "PRODUCTION"


class TestUnsignedDevFirebreak:
    def test_unsigned_without_flag_rejected(self) -> None:
        payload = minimal_valid_envelope()["payload"]
        envelope = {"payload": payload}  # no "signature" key at all

        with pytest.raises(RulePackVerificationError, match="allow_unsigned is not True"):
            verify_rule_pack(
                envelope,
                trust_store=_trust_store_with(),
                observed_at=_OBSERVED_AT,
                allow_unsigned=False,
            )

    def test_unsigned_with_flag_non_production_accepted(self) -> None:
        payload = minimal_valid_envelope()["payload"]
        assert payload["environment"] == "TEST"
        envelope = {"payload": payload}

        result = verify_rule_pack(
            envelope,
            trust_store=_trust_store_with(),
            observed_at=_OBSERVED_AT,
            allow_unsigned=True,
        )

        assert result.unsigned_dev is True
        assert str(result.pack.payload.rule_pack_id) == payload["rule_pack_id"]
        assert result.pack.protected.environment == "TEST"

    def test_unsigned_with_flag_production_rejected(self) -> None:
        payload = minimal_valid_envelope()["payload"]
        payload = {**payload, "environment": "PRODUCTION", "previous_payload_sha256": None}
        payload["sequence"] = 1
        envelope = {"payload": payload}

        with pytest.raises(RulePackVerificationError, match="PRODUCTION"):
            verify_rule_pack(
                envelope,
                trust_store=_trust_store_with(),
                observed_at=_OBSERVED_AT,
                allow_unsigned=True,
            )

    def test_empty_string_signature_also_treated_as_unsigned(self) -> None:
        payload = minimal_valid_envelope()["payload"]
        envelope = {"payload": payload, "signature": ""}

        result = verify_rule_pack(
            envelope,
            trust_store=_trust_store_with(),
            observed_at=_OBSERVED_AT,
            allow_unsigned=True,
        )
        assert result.unsigned_dev is True

    def test_truthy_non_bool_string_false_is_still_rejected(self) -> None:
        """3-seat verify FIX-NOW #6: ``allow_unsigned`` is typed ``bool``,
        but the interpreter does not enforce that at runtime. The STRING
        ``"false"`` is non-empty, hence truthy — a naive ``if not
        allow_unsigned`` would silently ENABLE the unsigned-dev path on a
        value whose plain-English meaning is "disabled". Only the exact
        value ``True`` may enable it."""

        payload = minimal_valid_envelope()["payload"]
        assert payload["environment"] == "TEST"  # non-PRODUCTION, so this
        # is purely about allow_unsigned normalization, not the separate
        # PRODUCTION-always-signed firebreak.
        envelope = {"payload": payload}

        with pytest.raises(RulePackVerificationError, match="allow_unsigned is not True"):
            verify_rule_pack(
                envelope,
                trust_store=_trust_store_with(),
                observed_at=_OBSERVED_AT,
                allow_unsigned="false",  # type: ignore[arg-type]
            )

    def test_literal_true_still_accepted(self) -> None:
        payload = minimal_valid_envelope()["payload"]
        envelope = {"payload": payload}

        result = verify_rule_pack(
            envelope,
            trust_store=_trust_store_with(),
            observed_at=_OBSERVED_AT,
            allow_unsigned=True,
        )
        assert result.unsigned_dev is True


class TestUnsignedDevSynthesizedModelErrorsWrapped:
    """3-seat verify FIX-NOW #9: the unsigned-dev path synthesizes its own
    ProtectedHeader/RulePack (there is no real signed envelope to
    `.model_validate()` wholesale) — today's constants
    (`_UNSIGNED_DEV_KID`, `_SCHEMA_VERSION`, ...) always happen to be
    valid, but a FUTURE regression to one of them must still surface as
    `RulePackVerificationError`, never a bare `pydantic.ValidationError`.
    Reproduced by genuinely corrupting the `_UNSIGNED_DEV_KID` module
    constant (empty string violates `Identifier`'s `min_length=1` AND its
    must-start-with-a-letter pattern) rather than mocking the wrap logic
    itself."""

    def test_corrupted_unsigned_dev_kid_constant_is_wrapped(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(bundle_module, "_UNSIGNED_DEV_KID", "")

        payload = minimal_valid_envelope()["payload"]
        envelope = {"payload": payload}

        with pytest.raises(RulePackVerificationError, match="failed to synthesize"):
            verify_rule_pack(
                envelope,
                trust_store=_trust_store_with(),
                observed_at=_OBSERVED_AT,
                allow_unsigned=True,
            )

    def test_unmodified_constant_still_synthesizes_successfully(self) -> None:
        payload = minimal_valid_envelope()["payload"]
        envelope = {"payload": payload}

        result = verify_rule_pack(
            envelope,
            trust_store=_trust_store_with(),
            observed_at=_OBSERVED_AT,
            allow_unsigned=True,
        )
        assert result.unsigned_dev is True


class TestSchemaFileReadWrapped:
    """3-seat verify FIX-NOW #9: reading the contract schema file must
    never let a bare OSError/json.JSONDecodeError/KeyError escape —
    ``_rule_pack_validator`` is ``@lru_cache``d, so the cache is cleared
    before AND after this test to avoid poisoning other tests with either
    a stale broken build or a stale good one built against a monkeypatched
    path."""

    def test_missing_schema_file_raises_typed_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _rule_pack_validator.cache_clear()
        try:
            monkeypatch.setattr(
                bundle_module,
                "_CONTRACT_SCHEMA_PATH",
                bundle_module._CONTRACT_SCHEMA_PATH.parent / "does-not-exist.schema.json",
            )
            with pytest.raises(RulePackVerificationError, match="could not load"):
                _rule_pack_validator()
        finally:
            _rule_pack_validator.cache_clear()

    def test_real_schema_file_still_loads_after_cache_clear(self) -> None:
        _rule_pack_validator.cache_clear()
        validator = _rule_pack_validator()
        assert validator is not None


class _StatefulEnvironmentDict(dict):
    """A ``dict`` subclass whose ``.get("environment")`` lies on its FIRST
    call and tells the truth (``"PRODUCTION"``) on every call thereafter —
    the real underlying stored value (readable via ``__getitem__``/
    ``items()``/iteration, all left un-overridden) is ``"PRODUCTION"`` the
    whole time. Demonstrates a genuine TOCTOU window: a single raw-dict
    ``.get()`` pre-check reads the lie once; a SECOND, independent read of
    the same live object (``RulePackPayload.model_validate``, which reads
    field values via ``.get()`` too) sees the truth.
    """

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self._environment_reads = 0

    def get(self, key, default=None):  # type: ignore[override]
        if key == "environment":
            self._environment_reads += 1
            return "TEST" if self._environment_reads == 1 else "PRODUCTION"
        return super().get(key, default)


class TestUnsignedProductionToctou:
    """3-seat verify FIX-NOW #1: the PRODUCTION-unsigned refusal must be
    re-asserted against the VALIDATED model, not trusted from a single
    raw-dict read — a hostile/stateful Mapping could otherwise answer
    differently on the pre-check read vs. the read `model_validate` performs
    moments later."""

    def test_stateful_environment_lie_still_rejected_as_production(self) -> None:
        payload = minimal_valid_envelope()["payload"]
        payload = {
            **payload,
            "environment": "PRODUCTION",
            "previous_payload_sha256": None,
            "sequence": 1,
        }
        hostile_payload = _StatefulEnvironmentDict(payload)
        # Ground the reproduction: the raw pre-check's FIRST .get() call
        # really does see the lie, proving this isn't a vacuous fixture.
        assert hostile_payload.get("environment") == "TEST"
        hostile_payload._environment_reads = 0  # reset for the real call below

        envelope = {"payload": hostile_payload}

        with pytest.raises(RulePackVerificationError, match="PRODUCTION"):
            verify_rule_pack(
                envelope,
                trust_store=_trust_store_with(),
                observed_at=_OBSERVED_AT,
                allow_unsigned=True,
            )


class TestSnapshotAntiToctou:
    """3-seat verify FIX-NOW #2: the whole envelope is read EXACTLY ONCE, at
    entry, into a plain JSON-round-tripped snapshot (:func:`_snapshot_envelope`)
    — every downstream check operates on that snapshot alone, never on the
    caller's original object again. This is the general fix FIX-NOW #1
    patched one specific instance of (the unsigned-PRODUCTION gate)."""

    def test_snapshot_of_a_stateful_lying_dict_is_a_plain_immune_copy(self) -> None:
        """White-box unit test of `_snapshot_envelope` itself: a `dict`
        subclass whose `.get("environment")` would answer differently on
        each call produces a snapshot that is a genuinely independent,
        ordinary `dict` — reading the SAME key from the snapshot twice
        afterward is always consistent, because `json.dumps` reads a dict
        subclass's real underlying storage directly, never the overridden
        `.get()`/`__getitem__` (confirmed empirically: this is exactly what
        neutralizes the class of bug FIX-NOW #1 fixed one instance of)."""

        class _StatefulGetDict(dict):
            def __init__(self, *args: object, **kwargs: object) -> None:
                super().__init__(*args, **kwargs)
                self.get_calls = 0

            def get(self, key, default=None):  # type: ignore[override]
                if key == "environment":
                    self.get_calls += 1
                    return "TEST" if self.get_calls == 1 else "PRODUCTION"
                return super().get(key, default)

        hostile = _StatefulGetDict({"environment": "PRODUCTION", "rules": []})

        snapshot = _snapshot_envelope(hostile)

        assert type(snapshot) is dict
        assert snapshot is not hostile
        # The overridden .get() is bypassed entirely by json.dumps on a
        # dict subclass — the snapshot reflects the REAL stored value.
        assert snapshot["environment"] == "PRODUCTION"
        # And once snapshotted, reading it repeatedly can never diverge —
        # it is now an ordinary dict with no override machinery attached.
        assert snapshot.get("environment") == "PRODUCTION"
        assert snapshot.get("environment") == "PRODUCTION"

    def test_full_verify_flow_never_touches_the_live_envelope_after_the_snapshot(
        self,
    ) -> None:
        """Integration proof: thread a real signed envelope through
        `verify_rule_pack` wrapped in a `dict` subclass that COUNTS every
        `.get()` call made directly against it. If any check downstream of
        the snapshot re-read the live object (the pre-FIX-NOW-#2 pattern),
        the counter would keep climbing as the function progresses; instead
        it must stay flat at whatever `_snapshot_envelope` itself touched
        (proven to be zero direct `.get()` calls by the unit test above,
        since `json.dumps` on a dict subclass never invokes the override),
        and the result must describe exactly the payload that was signed."""

        class _CountingDict(dict):
            def __init__(self, *args: object, **kwargs: object) -> None:
                super().__init__(*args, **kwargs)
                self.get_calls = 0

            def get(self, key, default=None):  # type: ignore[override]
                self.get_calls += 1
                return super().get(key, default)

        private_key, public_key = ephemeral_ed25519_keypair()
        real_payload = minimal_valid_envelope()["payload"]
        signed_envelope = sign_rule_pack_envelope(real_payload, private_key=private_key)
        hostile = _CountingDict(signed_envelope)
        trust_store = _trust_store_with(public_key=public_key)

        result = verify_rule_pack(hostile, trust_store=trust_store, observed_at=_OBSERVED_AT)

        assert str(result.pack.payload.rule_pack_id) == real_payload["rule_pack_id"]
        # json.dumps never calls .get() on a dict subclass (confirmed by
        # the unit test above) — the live hostile object is never consulted
        # for anything past the single up-front snapshot read.
        assert hostile.get_calls == 0


class TestAllowUnsignedEnvParsing:
    """Strict env-var parsing for the ``allow_unsigned`` default: only a
    case-insensitive ``"true"``/``"1"`` enables it."""

    @pytest.mark.parametrize(
        "raw_value",
        ["true", "TRUE", "True", "1"],
    )
    def test_truthy_values_enable(self, monkeypatch: pytest.MonkeyPatch, raw_value: str) -> None:
        monkeypatch.setenv("VISA_ENGINE_ALLOW_UNSIGNED_PACKS", raw_value)
        assert resolve_allow_unsigned_default() is True

    @pytest.mark.parametrize(
        "raw_value",
        ["false", "0", "yes", "TRUE ", " 1", "", "no", "2"],
    )
    def test_everything_else_disables(
        self, monkeypatch: pytest.MonkeyPatch, raw_value: str
    ) -> None:
        monkeypatch.setenv("VISA_ENGINE_ALLOW_UNSIGNED_PACKS", raw_value)
        assert resolve_allow_unsigned_default() is False

    def test_missing_env_var_disables(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("VISA_ENGINE_ALLOW_UNSIGNED_PACKS", raising=False)
        assert resolve_allow_unsigned_default() is False


class TestCanonicalizationErrorTypedContract:
    """``verify_rule_pack`` must never let a bare
    ``rfc8785.CanonicalizationError`` escape — the module's typed-error
    contract (and the function's own docstring) promise
    ``RulePackVerificationError`` only, even for a wire string RFC 8785
    itself cannot serialize.

    Reproduction: a lone UTF-16 surrogate (``"\\ud800"``) is a syntactically
    valid Python ``str`` (JSON Schema's unadorned ``type: string`` fields —
    e.g. ``SourceRecord.title``, no ``pattern``/``format`` — accept it,
    confirmed empirically), but RFC 8785 JCS cannot encode it as UTF-8 and
    raises ``CanonicalizationError``. The (throwaway, in-fixture) test
    signer would ALSO hit this same error trying to sign such a payload —
    there is no way to produce a "validly signed but unsignable" envelope —
    so this envelope is built by hand with a syntactically-shaped (but not
    cryptographically real) signature; the canonicalization failure must be
    hit and reported BEFORE signature verification is ever attempted.
    """

    @staticmethod
    def _poisoned_envelope(public_key_kid: str = "test-key-1") -> dict:
        payload = minimal_valid_envelope()["payload"]
        payload["source_records"][0]["title"] = "\ud800"
        return {
            "canonicalization": "RFC8785",
            "protected": {
                "domain": "balizero.visa-rulepack.v1",
                "alg": "Ed25519",
                "kid": public_key_kid,
                "signed_at": "2026-07-01T00:00:00Z",
                "schema_version": "1.0.0",
                "environment": payload["environment"],
            },
            "payload": payload,
            "payload_sha256": "0" * 64,
            "signature": "A" * 86,
        }

    def test_lone_surrogate_passes_schema_but_breaks_jcs(self) -> None:
        """Ground the reproduction: prove the poisoned field really does
        pass JSON Schema (so the failure the next test hits is genuinely
        the canonicalization step, not schema rejection) and really does
        break `canonicalize_json` on its own."""

        envelope = self._poisoned_envelope()

        with pytest.raises(rfc8785.CanonicalizationError):
            canonicalize_json(envelope["payload"])

    def test_verify_rule_pack_raises_typed_error_not_bare_rfc8785_error(self) -> None:
        envelope = self._poisoned_envelope()
        _, public_key = ephemeral_ed25519_keypair()
        trust_store = _trust_store_with(public_key=public_key)

        with pytest.raises(RulePackVerificationError) as exc_info:
            verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)

        assert not isinstance(exc_info.value, rfc8785.CanonicalizationError)
        assert "not JCS-canonicalizable" in str(exc_info.value)


class TestBase64urlAlphabetHardening:
    """``base64.urlsafe_b64decode`` runs with default ``validate=False``, so
    standard-alphabet ``+``/``/`` are silently ACCEPTED (only ``-``/``_``
    get translated, everything else passes straight to the decoder) and
    truly out-of-alphabet characters can be silently DROPPED rather than
    rejected. For an operator-supplied trust-store public key
    (``StaticTrustStore.from_env``), a ``-``-for-``+`` (or similar) typo
    would decode to 32 DIFFERENT bytes and still be accepted by
    ``Ed25519PublicKey.from_public_bytes`` — silently pinning the WRONG key
    with no error. Confirmed empirically: both a ``+``-suffixed and a
    ``/``-suffixed 43-char string decoded without error under the naive
    implementation.
    """

    def test_plus_character_rejected(self) -> None:
        with pytest.raises(RulePackVerificationError):
            _decode_base64url_no_padding("A" * 42 + "+")

    def test_slash_character_rejected(self) -> None:
        with pytest.raises(RulePackVerificationError):
            _decode_base64url_no_padding("A" * 42 + "/")

    def test_out_of_alphabet_asterisk_rejected(self) -> None:
        with pytest.raises(RulePackVerificationError):
            _decode_base64url_no_padding("A" * 42 + "*")

    def test_out_of_alphabet_space_rejected(self) -> None:
        with pytest.raises(RulePackVerificationError):
            _decode_base64url_no_padding("A" * 42 + " ")

    def test_valid_dash_underscore_alphabet_still_accepted(self) -> None:
        result = _decode_base64url_no_padding("A" * 41 + "-_")
        assert len(result) == 32

    def test_trust_store_public_key_with_plus_typo_rejected_at_construction(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The security-relevant end-to-end case: a `+`-corrupted public
        key in a trust-store env entry must be REJECTED when building the
        StaticTrustStore — never silently decoded to 32 wrong bytes and
        pinned as if it were the intended key."""

        _, public_key = ephemeral_ed25519_keypair()
        valid_b64url = ed25519_public_key_b64url(public_key)
        corrupted = valid_b64url[:-1] + ("+" if valid_b64url[-1] != "+" else "-")

        entries_json = (
            "["
            '{"kid": "op-key-1", '
            f'"public_key": "{corrupted}", '
            '"valid_from": "2026-01-01T00:00:00Z", '
            '"valid_to": null, "revoked_at": null, '
            '"environment": "TEST"}'
            "]"
        )
        monkeypatch.setenv("VISA_ENGINE_TRUST_STORE_KEYS_JSON", entries_json)

        with pytest.raises(RulePackVerificationError):
            StaticTrustStore.from_env()


class TestFromEnvTypedErrorContract:
    """3-seat verify FIX-NOW #8: ``from_env`` promises (its own docstring)
    to always raise :class:`RulePackVerificationError` for malformed
    input — never a bare, unwrapped exception from the plumbing
    underneath it."""

    def _entry(self, *, kid, public_key_b64url: str) -> dict:
        return {
            "kid": kid,
            "public_key": public_key_b64url,
            "valid_from": "2026-01-01T00:00:00Z",
            "valid_to": None,
            "revoked_at": None,
            "environment": "TEST",
        }

    def test_duplicate_kid_raises_typed_error_not_bare_value_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _, public_key_1 = ephemeral_ed25519_keypair()
        _, public_key_2 = ephemeral_ed25519_keypair()
        entries = [
            self._entry(kid="dup-key", public_key_b64url=ed25519_public_key_b64url(public_key_1)),
            self._entry(kid="dup-key", public_key_b64url=ed25519_public_key_b64url(public_key_2)),
        ]
        monkeypatch.setenv("VISA_ENGINE_TRUST_STORE_KEYS_JSON", json.dumps(entries))

        # StaticTrustStore.__init__ raises a bare ValueError on a duplicate
        # key_id — from_env must re-wrap it, never let it escape as-is.
        with pytest.raises(RulePackVerificationError, match="dup-key"):
            StaticTrustStore.from_env()

    def test_non_string_kid_raises_typed_error_not_bare_type_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _, public_key = ephemeral_ed25519_keypair()
        entries = [
            self._entry(kid=["not", "a", "string"], public_key_b64url=ed25519_public_key_b64url(public_key)),
        ]
        monkeypatch.setenv("VISA_ENGINE_TRUST_STORE_KEYS_JSON", json.dumps(entries))

        # An unhashable kid would otherwise surface as a bare TypeError
        # inside StaticTrustStore.__init__'s `if key.key_id in by_id` check.
        with pytest.raises(RulePackVerificationError, match="kid"):
            StaticTrustStore.from_env()

    def test_well_formed_distinct_kids_still_accepted(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _, public_key_1 = ephemeral_ed25519_keypair()
        _, public_key_2 = ephemeral_ed25519_keypair()
        entries = [
            self._entry(kid="key-a", public_key_b64url=ed25519_public_key_b64url(public_key_1)),
            self._entry(kid="key-b", public_key_b64url=ed25519_public_key_b64url(public_key_2)),
        ]
        monkeypatch.setenv("VISA_ENGINE_TRUST_STORE_KEYS_JSON", json.dumps(entries))

        trust_store = StaticTrustStore.from_env()

        assert isinstance(trust_store, StaticTrustStore)


class TestDateTimeFormatCheckIsReal:
    """3-seat verify FIX-NOW #11: ``jsonschema``'s ``FormatChecker()``
    "date-time" check is a silent no-op unless the optional
    ``rfc3339-validator`` package is installed — GLM verified live that it
    was present in the dev venv but undeclared in any manifest, so a clean
    prod install (from the lock alone) would have run with format
    validation silently OFF (green-but-not-working, the #2 cron-theater
    family). ``rfc3339-validator`` is now a declared dependency
    (``requirements-prod.txt`` + regenerated lock) — this test proves the
    check is genuinely wired, not just theoretically present."""

    def test_malformed_signed_at_rejected_by_schema_format_check(self) -> None:
        payload = minimal_valid_envelope()["payload"]
        envelope = {
            "canonicalization": "RFC8785",
            "protected": {
                "domain": "balizero.visa-rulepack.v1",
                "alg": "Ed25519",
                "kid": "test-key-1",
                "signed_at": "not-a-real-date-time",  # type: string, but not RFC3339
                "schema_version": "1.0.0",
                "environment": payload["environment"],
            },
            "payload": payload,
            "payload_sha256": "0" * 64,
            "signature": "A" * 86,
        }

        with pytest.raises(RulePackVerificationError, match="not a 'date-time'"):
            _validate_envelope_against_schema(envelope)

    def test_well_formed_signed_at_still_accepted(self) -> None:
        payload = minimal_valid_envelope()["payload"]
        envelope = {
            "canonicalization": "RFC8785",
            "protected": {
                "domain": "balizero.visa-rulepack.v1",
                "alg": "Ed25519",
                "kid": "test-key-1",
                "signed_at": "2026-07-01T00:00:00Z",
                "schema_version": "1.0.0",
                "environment": payload["environment"],
            },
            "payload": payload,
            "payload_sha256": "0" * 64,
            "signature": "A" * 86,
        }

        result = _validate_envelope_against_schema(envelope)
        assert result is None  # documents the "returns None on success" contract


class TestParseUtcDatetimeOffsetHardening:
    """3-seat verify FIX-NOW #11 (GLM sub-claim): an explicit
    ``utcoffset() == timedelta(0)`` check on top of
    ``datetime.fromisoformat``. Empirically, every "<offset>Z" malformed
    shape (offset followed by a literal Z rather than a genuine UTC
    marker) already raises ``ValueError`` via the double-offset string
    this function builds (``"...+02:00+00:00"`` is not valid isoformat) —
    so this is provably unreachable defense-in-depth today, not a fix for
    a live hole. Both facts are demonstrated here."""

    @pytest.mark.parametrize(
        "malformed",
        [
            "2026-01-01T00:00:00+02:00Z",
            "2026-01-01T00:00:00-05:00Z",
            "2026-01-01T00:00:00+0200Z",
        ],
    )
    def test_offset_followed_by_z_still_rejected(self, malformed: str) -> None:
        with pytest.raises(RulePackVerificationError, match="not a valid date-time"):
            _parse_utc_datetime(malformed)

    def test_genuine_utc_z_still_accepted(self) -> None:
        result = _parse_utc_datetime("2026-01-01T00:00:00Z")
        assert result.utcoffset() == timedelta(0)


class TestVerifiedStageMemo:
    """2026-09-17 incident: the keyed evaluate path re-verified the SAME
    signed envelope up to five times per request, each call re-running RFC
    8785 canonicalization + ``model_validate`` from scratch (~2.4s/call on
    Fly). ``verify_rule_pack`` now memoizes those pure-of-the-bytes stages
    per byte-identical envelope, bounded to 8 entries — trust-store
    resolution/revocation, the future-skew check, and the Ed25519 verify
    still run on EVERY call, so no guilt/innocence guarantee weakens."""

    def setup_method(self) -> None:
        clear_verified_stage_memo()

    def teardown_method(self) -> None:
        clear_verified_stage_memo()

    def test_repeat_verification_memoizes_canonicalization(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        envelope, public_key = _signed_envelope(signed_at="2026-07-01T00:00:00Z")
        trust_store = _trust_store_with(public_key=public_key)

        real_canonicalize = bundle_module._canonicalize_wire_object
        calls: list[str] = []

        def counting_canonicalize(value, *, label):
            calls.append(label)
            return real_canonicalize(value, label=label)

        monkeypatch.setattr(bundle_module, "_canonicalize_wire_object", counting_canonicalize)

        first = verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)
        assert calls == ["protected", "payload"]

        calls.clear()
        second = verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)
        assert calls == []

        assert first.payload_sha256 == second.payload_sha256
        assert first.pack.payload.sequence == second.pack.payload.sequence

    def test_tampered_payload_after_memoized_success_still_rejected(self) -> None:
        """Guilt A: declared payload_sha256 left STALE — tampering changes
        the envelope's bytes (a memo MISS), so the mismatch is still caught."""

        envelope, public_key = _signed_envelope(signed_at="2026-07-01T00:00:00Z")
        trust_store = _trust_store_with(public_key=public_key)

        honest = verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)
        assert honest.unsigned_dev is False

        tampered = copy.deepcopy(envelope)
        tampered["payload"]["created_by"] = "attacker"
        assert tampered["payload_sha256"] == envelope["payload_sha256"]  # left stale

        with pytest.raises(RulePackVerificationError, match="payload_sha256 mismatch"):
            verify_rule_pack(tampered, trust_store=trust_store, observed_at=_OBSERVED_AT)

    def test_flipped_signature_after_memoized_success_still_rejected(self) -> None:
        """Guilt B: flipping one character of the signature also changes the
        envelope's bytes (a memo MISS) — the Ed25519 check still fails."""

        envelope, public_key = _signed_envelope(signed_at="2026-07-01T00:00:00Z")
        trust_store = _trust_store_with(public_key=public_key)

        honest = verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)
        assert honest.unsigned_dev is False

        # GATE-6696: flipping the LAST char is flaky — 64 bytes = 86 unpadded
        # base64url chars carries only 2 significant bits in that last char
        # (516 encoded bits vs 512 payload bits), so 1-in-4 flips decode to
        # the SAME 64 bytes. Mutate a significant byte instead and assert
        # the decoded bytes actually differ.
        broken = copy.deepcopy(envelope)
        honest_sig = base64.urlsafe_b64decode(broken["signature"] + "==")
        broken_sig = bytes([honest_sig[0] ^ 0x01]) + honest_sig[1:]
        assert broken_sig != honest_sig
        broken["signature"] = base64.urlsafe_b64encode(broken_sig).rstrip(b"=").decode("ascii")
        assert base64.urlsafe_b64decode(broken["signature"] + "==") == broken_sig

        with pytest.raises(
            RulePackVerificationError, match="Ed25519 signature verification failed"
        ):
            verify_rule_pack(broken, trust_store=trust_store, observed_at=_OBSERVED_AT)

    def test_revoked_key_on_second_call_still_rejected_despite_memo_hit(self) -> None:
        """Guilt C: SAME envelope verified twice (a genuine memo HIT), but
        the second trust store has the key revoked — memo must not shadow
        trust-store consultation."""

        envelope, public_key = _signed_envelope(signed_at="2026-07-01T00:00:00Z")
        live_trust_store = _trust_store_with(public_key=public_key)

        first = verify_rule_pack(envelope, trust_store=live_trust_store, observed_at=_OBSERVED_AT)
        assert first.unsigned_dev is False

        revoked_trust_store = _trust_store_with(
            public_key=public_key,
            valid_from=datetime(2026, 1, 1, tzinfo=timezone.utc),
            revoked_at=datetime(2026, 7, 1, tzinfo=timezone.utc),
        )

        with pytest.raises(RulePackVerificationError, match="revoked"):
            verify_rule_pack(envelope, trust_store=revoked_trust_store, observed_at=_OBSERVED_AT)

    def test_memo_bounded_at_max_entries(self) -> None:
        """A memo that never stores, or that evicts the NEWEST entry instead
        of the oldest, must NOT pass: 9 byte-distinct envelopes are verified
        and the memo must hold exactly the constant's worth — the FIRST
        envelope evicted, the other 8 still present."""

        keys: list[bytes] = []
        for _ in range(_VERIFIED_STAGE_MEMO_MAX_ENTRIES + 1):
            envelope, public_key = _signed_envelope(signed_at="2026-07-01T00:00:00Z")
            trust_store = _trust_store_with(public_key=public_key)
            result = verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)
            assert result.unsigned_dev is False
            memo_key = bundle_module._stage_memo_key(bundle_module._snapshot_envelope(envelope))
            assert memo_key is not None
            keys.append(memo_key)

        memo = bundle_module._VERIFIED_STAGE_MEMO
        assert len(memo) == _VERIFIED_STAGE_MEMO_MAX_ENTRIES
        assert keys[0] not in memo
        for key in keys[1:]:
            assert key in memo

    def test_memo_recency_touch_protects_entry_from_eviction(self) -> None:
        """The memo is an LRU: re-reading envelope 1 (a memo HIT through the
        real verify path moves it to newest), then inserting one more fresh
        envelope must evict envelope 2 (now the oldest) while envelope 1
        survives — a memo that ignores `move_to_end` on get would evict
        envelope 1 instead."""

        entries: list[tuple[bytes, object, StaticTrustStore]] = []
        for _ in range(_VERIFIED_STAGE_MEMO_MAX_ENTRIES):
            envelope, public_key = _signed_envelope(signed_at="2026-07-01T00:00:00Z")
            trust_store = _trust_store_with(public_key=public_key)
            result = verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)
            assert result.unsigned_dev is False
            memo_key = bundle_module._stage_memo_key(bundle_module._snapshot_envelope(envelope))
            assert memo_key is not None
            entries.append((memo_key, envelope, trust_store))

        first_key, first_envelope, first_trust_store = entries[0]
        second_key = entries[1][0]

        # Recency touch: a second verify of envelope 1 is a genuine memo HIT.
        refreshed = verify_rule_pack(
            first_envelope, trust_store=first_trust_store, observed_at=_OBSERVED_AT
        )
        assert refreshed.unsigned_dev is False

        # One more fresh envelope: envelope 2 (now oldest) is evicted, not 1.
        envelope, public_key = _signed_envelope(signed_at="2026-07-01T00:00:00Z")
        trust_store = _trust_store_with(public_key=public_key)
        result = verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)
        assert result.unsigned_dev is False

        memo = bundle_module._VERIFIED_STAGE_MEMO
        assert len(memo) == _VERIFIED_STAGE_MEMO_MAX_ENTRIES
        assert second_key not in memo
        assert first_key in memo


class TestMalformedEnvelopeTypedErrorContract:
    """be-visa-1: the docstring contract is "always RulePackVerificationError".
    On the signed path, an envelope whose ``signature`` is a non-empty string
    but which lacks ``protected``/``payload`` used to be indexed before any
    schema validation (bare ``KeyError``), and a naive ``observed_at`` used to
    crash the future-skew comparison with a ``TypeError`` (aware vs. naive).
    Both must surface as :class:`RulePackVerificationError` instead."""

    @staticmethod
    def _protected() -> dict:
        payload = minimal_valid_envelope()["payload"]
        return {
            "domain": "balizero.visa-rulepack.v1",
            "alg": "Ed25519",
            "kid": _KID,
            "signed_at": "2026-07-01T00:00:00Z",
            "schema_version": "1.0.0",
            "environment": payload["environment"],
        }

    def test_signature_only_envelope_raises_typed_error_not_key_error(self) -> None:
        envelope: dict = {"signature": "A" * 86}

        with pytest.raises(RulePackVerificationError, match="present JSON objects"):
            verify_rule_pack(envelope, trust_store=_trust_store_with(), observed_at=_OBSERVED_AT)

    def test_signature_and_payload_only_envelope_raises_typed_error_not_key_error(self) -> None:
        envelope = {"signature": "A" * 86, "payload": minimal_valid_envelope()["payload"]}

        with pytest.raises(RulePackVerificationError, match="present JSON objects"):
            verify_rule_pack(envelope, trust_store=_trust_store_with(), observed_at=_OBSERVED_AT)

    def test_signature_and_protected_only_envelope_raises_typed_error_not_key_error(self) -> None:
        envelope = {"signature": "A" * 86, "protected": self._protected()}

        with pytest.raises(RulePackVerificationError, match="present JSON objects"):
            verify_rule_pack(envelope, trust_store=_trust_store_with(), observed_at=_OBSERVED_AT)

    def test_naive_observed_at_rejected_with_typed_error_not_type_error(self) -> None:
        envelope, public_key = _signed_envelope(signed_at="2026-07-01T00:00:00Z")
        trust_store = _trust_store_with(public_key=public_key)

        with pytest.raises(RulePackVerificationError, match="naive"):
            verify_rule_pack(
                envelope,
                trust_store=trust_store,
                observed_at=datetime(2026, 7, 18),  # naive — no tzinfo
            )

    def test_well_formed_signed_envelope_still_verifies(self) -> None:
        envelope, public_key = _signed_envelope(signed_at="2026-07-01T00:00:00Z")
        trust_store = _trust_store_with(public_key=public_key)

        result = verify_rule_pack(envelope, trust_store=trust_store, observed_at=_OBSERVED_AT)

        assert result.unsigned_dev is False
        assert str(result.pack.payload.rule_pack_id) == envelope["payload"]["rule_pack_id"]
