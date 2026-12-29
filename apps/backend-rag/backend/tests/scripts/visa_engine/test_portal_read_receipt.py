"""portal_read_receipt.py — the mechanical half of "write the ledger during the reading".

No external network: ``fetch`` is monkeypatched except in the local TLS tests. What is tested
is the receipt's shape and the three judgements the tool makes on its own (visible text,
key phrase, fingerprint), each with a guilt twin.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import random
import re
import ssl
import threading
import urllib.error
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from backend.scripts.visa_engine import portal_read_receipt as prr
from backend.tests.cpu_time import assert_linear

E31B = {
    "source_record_id": "570f2bc4-5120-561f-90ba-58fcd9507514",
    "source_key": "imigrasi.go.id.e31b.daftar-visa-indonesia",
    "canonical_url": "https://www.imigrasi.go.id/wna/daftar-visa-indonesia/E31B",
    "authority_type": "OFFICIAL_PORTAL",
    "title": "Visa Keluarga Suami/Istri Pemegang ITAS/ITAP (E31B) — Direktorat Jenderal Imigrasi",
}
VOA_LIST = {
    "source_record_id": "38a6cb08-041f-51e4-86e4-9e73243acd3a",
    "source_key": "imigrasi-voa-country-list",
    "canonical_url": "https://www.imigrasi.go.id/wna/x",
    "authority_type": "OFFICIAL_PORTAL",
    "title": "Daftar Negara Subjek Visa on Arrival (VoA) — Direktorat Jenderal Imigrasi",
}
CSRF = "a" * 20 + "B" * 20
PAGE = (
    "<html><head><title>WNA</title><meta name='csrf-token' content='" + CSRF + "'>"
    "<script>var t='" + CSRF + "';</script><style>.x{}</style></head><body>"
    "<h1>E31B Visa Keluarga Suami/Istri Pemegang ITAS/ITAP</h1>"
    "<p>Anda dapat memilih untuk tinggal di Indonesia selama 1 tahun atau 2 tahun.</p>"
    "<h2>Jenis visa</h2><h2>Masa tinggal</h2><h2>Ketentuan lain</h2>"
    "<!-- comment --><div>" + CSRF + "</div></body></html>"
)


def _read_both_ways(page: str) -> None:
    prr.visible_text(page)
    prr.flight_unreadable(page)


def _assert_linear(page_of: Callable[[int], str], *sizes: int) -> None:
    assert_linear(_read_both_ways, page_of, *sizes)


class TestTLS:
    def test_context_does_not_change_default_tls_state(self) -> None:
        before = ssl.create_default_context()
        default_factory = ssl._create_default_https_context
        context = prr.tls_context()
        after = ssl.create_default_context()
        assert context is not before
        assert after.verify_flags == before.verify_flags
        assert after.get_ca_certs(binary_form=True) == before.get_ca_certs(binary_form=True)
        assert ssl._create_default_https_context is default_factory
        assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
        assert not context.verify_flags & getattr(ssl, "VERIFY_X509_PARTIAL_CHAIN", 0)

    def test_embedded_intermediate(self) -> None:
        assert len(prr.MISSING_INTERMEDIATES_PEM) == 1
        cert = x509.load_pem_x509_certificate(prr.MISSING_INTERMEDIATES_PEM[0].encode())
        assert (
            cert.fingerprint(hashes.SHA256()).hex()
            == (
                "c6270a150691fbe190d831f5139bdfeecf7b298b4fa0ca17306a69d7e91e7ba2"  # pragma: allowlist secret - fingerprint of a public certificate
            )
        )
        assert cert.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
        assert cert.not_valid_after_utc > datetime.now(timezone.utc)

    @pytest.mark.parametrize(
        ("trust_root", "wrong_host", "expired", "verify_code"),
        [
            (True, False, False, None),
            (False, False, False, 2),
            (True, True, False, 64),
            (True, False, True, 10),
        ],
    )
    def test_fetch_with_incomplete_chain(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        trust_root: bool,
        wrong_host: bool,
        expired: bool,
        verify_code: int | None,
    ) -> None:
        now = datetime.now(timezone.utc)

        def issue(
            name: str,
            issuer: x509.Certificate | None,
            issuer_key: ec.EllipticCurvePrivateKey,
            key: ec.EllipticCurvePrivateKey,
            ca: bool,
        ) -> x509.Certificate:
            subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
            builder = (
                x509.CertificateBuilder()
                .subject_name(subject)
                .issuer_name(issuer.subject if issuer else subject)
                .public_key(key.public_key())
                .serial_number(x509.random_serial_number())
                .not_valid_before(now - timedelta(days=2))
                .not_valid_after(
                    now - timedelta(days=1) if expired and not ca else now + timedelta(days=30)
                )
                .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
                .add_extension(
                    x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False
                )
                .add_extension(
                    x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key.public_key()),
                    critical=False,
                )
            )
            if ca:
                builder = builder.add_extension(
                    x509.KeyUsage(
                        digital_signature=True,
                        content_commitment=False,
                        key_encipherment=False,
                        data_encipherment=False,
                        key_agreement=False,
                        key_cert_sign=True,
                        crl_sign=True,
                        encipher_only=False,
                        decipher_only=False,
                    ),
                    critical=True,
                )
            else:
                address = "127.0.0.2" if wrong_host else "127.0.0.1"
                builder = builder.add_extension(
                    x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(address))]),
                    critical=False,
                )
            return builder.sign(issuer_key, hashes.SHA256())

        root_key = ec.generate_private_key(ec.SECP256R1())
        root = issue("Test root", None, root_key, root_key, True)
        intermediate_key = ec.generate_private_key(ec.SECP256R1())
        intermediate = issue("Test intermediate", root, root_key, intermediate_key, True)
        leaf_key = ec.generate_private_key(ec.SECP256R1())
        leaf = issue("Test leaf", intermediate, intermediate_key, leaf_key, False)
        cert_path = tmp_path / "leaf.pem"
        key_path = tmp_path / "key.pem"
        cert_path.write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
        key_path.write_bytes(
            leaf_key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"local TLS")

            def log_message(self, format: str, *args: object) -> None:
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        server_context.load_cert_chain(cert_path, key_path)
        server.socket = server_context.wrap_socket(server.socket, server_side=True)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        try:

            def isolated_context() -> ssl.SSLContext:
                context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                if trust_root:
                    context.load_verify_locations(
                        cadata=root.public_bytes(serialization.Encoding.PEM).decode()
                    )
                context.verify_flags |= getattr(ssl, "VERIFY_X509_PARTIAL_CHAIN", 0)
                return context

            monkeypatch.setattr(prr.ssl, "create_default_context", isolated_context)
            monkeypatch.setattr(
                prr,
                "MISSING_INTERMEDIATES_PEM",
                (intermediate.public_bytes(serialization.Encoding.PEM).decode(),),
            )
            monkeypatch.setenv("no_proxy", "127.0.0.1")
            url = f"https://127.0.0.1:{server.server_port}/"
            if verify_code is None:
                assert prr.fetch(url) == (200, b"local TLS", url)
            else:
                with pytest.raises(urllib.error.URLError) as exc:
                    prr.fetch(url)
                assert isinstance(exc.value.reason, ssl.SSLCertVerificationError)
                assert exc.value.reason.verify_code == verify_code
        finally:
            server.shutdown()
            thread.join()
            server.server_close()


class TestVisibleText:
    def test_strips_markup_scripts_styles_and_comments(self) -> None:
        text = prr.visible_text(PAGE)
        assert "E31B Visa Keluarga Suami/Istri Pemegang ITAS/ITAP" in text
        assert "selama 1 tahun atau 2 tahun" in text
        assert "var t=" not in text
        assert ".x{}" not in text
        assert "comment" not in text
        assert "<" not in text

    def test_guilt_raw_html_is_not_visible_text(self) -> None:
        assert prr.visible_text(PAGE) != PAGE


class TestKeyPhrase:
    def test_visa_pages_key_on_their_code(self) -> None:
        assert prr.key_phrase(E31B) == "E31B"

    def test_pinned_pages_key_on_the_served_heading_not_the_catalogue_title(self) -> None:
        assert prr.key_phrase(VOA_LIST) == "Daftar Subjek Visa on Arrival"

    def test_guilt_an_unpinned_label_page_falls_back_to_its_title_name(self) -> None:
        record = {**VOA_LIST, "source_key": "something-else"}
        assert prr.key_phrase(record) == "Daftar Negara Subjek Visa on Arrival (VoA)"

    def test_every_pinned_key_names_a_real_source_key_shape(self) -> None:
        for source_key, phrase in prr.KEY_PHRASE_BY_SOURCE_KEY.items():
            assert source_key.startswith("imigrasi")
            assert len(phrase) >= 12


class TestFingerprint:
    def test_the_csrf_token_does_not_move_the_fingerprint(self) -> None:
        with_token = prr.visible_text(PAGE)
        without_token = with_token.replace(CSRF, "")
        assert prr.fingerprint(with_token) == prr.fingerprint(without_token)

    def test_guilt_content_moves_the_fingerprint(self) -> None:
        text = prr.visible_text(PAGE)
        assert prr.fingerprint(text) != prr.fingerprint(text.replace("2 tahun", "3 tahun"))


class TestReadOne:
    def test_a_200_with_the_phrase_writes_text_and_a_complete_receipt(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(prr, "fetch", lambda url: (200, PAGE.encode(), url))
        receipt = prr.read_one(E31B, reader="reader-x", text_dir=tmp_path)
        assert receipt["http_status"] == 200
        assert receipt["key_phrase"] == "E31B"
        assert receipt["key_phrase_found"] is True
        assert receipt["reader"] == "reader-x"
        assert receipt["fetched_at"].endswith("Z")
        saved = Path(receipt["text_file"])
        assert (
            saved
            == tmp_path / f"570f2bc4-{receipt['fetched_at'].replace('-', '').replace(':', '')}.txt"
        )
        assert "selama 1 tahun atau 2 tahun" in saved.read_text(encoding="utf-8")
        assert receipt["visible_text_sha256"] == prr.fingerprint(
            saved.read_text(encoding="utf-8").rstrip("\n")
        )
        assert "E31B" in receipt["key_phrase_context"]
        json.dumps(receipt)

    def test_two_fetches_of_one_record_keep_two_texts_pointing_at_different_files(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        pages = iter([PAGE, PAGE.replace("1 tahun atau 2 tahun", "1 tahun saja")])
        monkeypatch.setattr(prr, "fetch", lambda url: (200, next(pages).encode(), url))
        monkeypatch.setattr(prr, "_utc_now", lambda: "2026-10-08T01:02:03Z")
        first = prr.read_one(E31B, reader="reader-x", text_dir=tmp_path)
        second = prr.read_one(E31B, reader="reader-x", text_dir=tmp_path)
        assert first["text_file"] != second["text_file"]
        assert len(list(tmp_path.glob("570f2bc4-*.txt"))) == 2
        assert "atau 2 tahun" in Path(first["text_file"]).read_text(encoding="utf-8")
        assert "saja" in Path(second["text_file"]).read_text(encoding="utf-8")

    def test_guilt_a_page_without_the_phrase_is_a_check_not_a_pass(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            prr,
            "fetch",
            lambda url: (200, b"<html><body>Halaman tidak ditemukan</body></html>", url),
        )
        receipt = prr.read_one(E31B, reader="reader-x", text_dir=tmp_path)
        assert receipt["http_status"] == 200
        assert receipt["key_phrase_found"] is False
        assert receipt["key_phrase_context"] is None

    def test_guilt_a_404_is_recorded_as_a_404(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(prr, "fetch", lambda url: (404, b"", url))
        receipt = prr.read_one(E31B, reader="reader-x", text_dir=tmp_path)
        assert receipt["http_status"] == 404
        assert receipt["key_phrase_found"] is False

    def test_guilt_a_transport_error_is_recorded_not_raised(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def boom(_url: str) -> tuple[int, bytes, str]:
            raise OSError("connection reset")

        monkeypatch.setattr(prr, "fetch", boom)
        receipt = prr.read_one(E31B, reader="reader-x", text_dir=tmp_path)
        assert receipt["http_status"] is None
        assert "connection reset" in receipt["error"]


class TestMain:
    def test_failed_read_prints_its_error_on_the_check_line(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        pack = tmp_path / "pack.json"
        pack.write_text(json.dumps({"source_records": [E31B]}), encoding="utf-8")

        def boom(_url: str) -> tuple[int, bytes, str]:
            raise OSError("connection reset")

        monkeypatch.setattr(prr, "fetch", boom)
        assert (
            prr.main(
                ["--pack", str(pack), "--out-dir", str(tmp_path / "out"), "--reader", "r", "--all"]
            )
            == 1
        )
        line = capsys.readouterr().out.splitlines()[0]
        assert "CHECK error: OSError: connection reset" in line

    def test_main_appends_one_receipt_per_record_and_exits_nonzero_on_a_check(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        pack = {
            "payload": {
                "source_records": [
                    E31B,
                    VOA_LIST,
                    {**E31B, "source_record_id": "0" * 36, "authority_type": "REGULATION"},
                ]
            }
        }
        pack_path = tmp_path / "pack.json"
        pack_path.write_text(json.dumps(pack), encoding="utf-8")
        monkeypatch.setattr(prr, "fetch", lambda url: (200, PAGE.encode(), url))
        out = tmp_path / "ledger"
        rc = prr.main(
            ["--pack", str(pack_path), "--out-dir", str(out), "--reader", "reader-x", "--all"]
        )
        lines = (out / "reader-x-receipts.jsonl").read_text(encoding="utf-8").splitlines()
        assert len(lines) == 2, "REGULATION records are not portal reads"
        assert rc == 1, "the VoA list page served the E31B page: a CHECK, exit 1"
        assert "CHECK" in capsys.readouterr().out

    def test_guilt_a_prefix_matching_two_records_is_refused(self, tmp_path: Path) -> None:
        pack = {
            "payload": {
                "source_records": [
                    E31B,
                    {**E31B, "source_record_id": "570f2bc4-ffff-5120-561f-90ba58fcd750"},
                ]
            }
        }
        pack_path = tmp_path / "pack.json"
        pack_path.write_text(json.dumps(pack), encoding="utf-8")
        with pytest.raises(SystemExit, match="matches 2"):
            prr.main(
                [
                    "--pack",
                    str(pack_path),
                    "--out-dir",
                    str(tmp_path / "l"),
                    "--reader",
                    "r",
                    "--ids",
                    "570f2bc4",
                ]
            )


# --------------------------------------------------------------------------------------
# The new immigration site (Next.js): body inside flight data, body check on the receipt.
# --------------------------------------------------------------------------------------

PAGES = Path(__file__).parent / "portal_pages"
REPO = Path(__file__).resolve().parents[6]
E29_URL = "https://www.imigrasi.go.id/id/detail-visa/e29-visa-kerja-peneliti"
E29 = {
    "source_record_id": "e2900000-0000-5000-8000-000000000000",
    "source_key": "imigrasi.go.id.e29.daftar-visa-indonesia",
    "canonical_url": E29_URL,
    "authority_type": "OFFICIAL_PORTAL",
    "title": "Visa Kerja Peneliti (E29) — Ditjen Imigrasi",
}
D12 = {
    **E29,
    "source_record_id": "d1200000-0000-5000-8000-000000000000",
    "source_key": "imigrasi.go.id.d12.daftar-visa-indonesia",
    "canonical_url": "https://www.imigrasi.go.id/wna/daftar-visa-indonesia/D12",
    "title": "Visa Kunjungan Pra-Investasi (D12) — Ditjen Imigrasi",
}
HEADINGS = ("Jenis visa", "Masa tinggal", "Ketentuan lain")
CSS_ROW = (
    "@font-face{font-family:Hanken Grotesk;src:url(/_next/static/media/x.woff2)}\n.btn{color:red}"
)


def _holes(page: str) -> int:
    """``flight_unreadable`` of a page that is closed: a snippet gets its ``</html>``.

    A page of flight data without its closing tag is a hole by itself (TestCutPages); the
    other tests are about the pushes and rows, so their small pages are closed first.
    """
    return prr.flight_unreadable(page + "</html>")


def _text_row(row_id: str, payload: str) -> str:
    return f"{row_id}:T{len(payload.encode('utf-8')):x},{payload}"


def _flight_scripts(rows: list[str], *, split_at: int = 700) -> str:
    """Flight rows as Next.js ships them: one stream, cut into pushes at arbitrary points."""
    stream = "\n".join(rows) + "\n"
    pieces = [stream[i : i + split_at] for i in range(0, len(stream), split_at)]
    return "".join(
        f"<script>self.__next_f.push([1,{json.dumps(piece)}])</script>" for piece in pieces
    )


def _next_page(menu_file: str, *rows: str, extra_html: str = "") -> str:
    menu = (PAGES / menu_file).read_text(encoding="utf-8")
    module_rows = ['11:"/_next/static/chunks/30a02cmyus87i.js"', '13:I[98215,["$11"],"default",1]']
    stream = [*module_rows, _text_row("2", CSS_ROW), *rows, '0:{"P":null,"c":["","id"]}']
    return menu.replace("</body>", extra_html + _flight_scripts(stream) + "</body>")


def _body_row(name: str, row_id: str = "3f") -> str:
    return _text_row(row_id, (PAGES / name).read_text(encoding="utf-8"))


def _read(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    record: dict[str, str],
    page: str,
    **kwargs: object,
) -> dict[str, object]:
    monkeypatch.setattr(prr, "fetch", lambda url: (200, page.encode("utf-8"), url))
    return prr.read_one(record, reader="reader-x", text_dir=tmp_path, **kwargs)  # type: ignore[arg-type]


MAIN_SSR_SHA = (
    "fb73cbfe5b2ca8d52e9272b9f4ba73f18b6437e853b6a168d4145e2df52c9380"  # pragma: allowlist secret
)


class TestNextFlightText:
    def test_the_body_rows_of_the_flight_data_join_the_visible_text(self) -> None:
        text = prr.visible_text(_next_page("e29_menu_only.html", _body_row("e29_body_row.html")))
        for heading in HEADINGS:
            assert heading in text
        assert text.startswith("Visa Kerja Peneliti - Direktorat Jenderal Imigrasi")
        assert "Rp. 6.000.000" in text

    def test_guilt_css_module_and_json_rows_stay_out(self) -> None:
        text = prr.visible_text(_next_page("e29_menu_only.html", _body_row("e29_body_row.html")))
        for noise in (
            "@font-face",
            "font-family",
            ".btn",
            "_next/static",
            "I[98215",
            '"P":null',
            "woff2",
        ):
            assert noise not in text

    def test_guilt_flight_data_without_a_body_adds_nothing_to_the_menu(self) -> None:
        plain = (PAGES / "e29_menu_only.html").read_text(encoding="utf-8")
        text = prr.visible_text(_next_page("e29_menu_only.html"))
        assert text.split("\n")[1:] == prr.visible_text(plain).split("\n")[1:]  # not the title
        assert "Jenis visa" not in text

    def test_a_row_with_newlines_and_multibyte_text_keeps_the_rows_after_it_aligned(self) -> None:
        first = "<p>Café \u00e9t\u00e9</p>\n<p>second line of the first row</p>".replace(
            "\\u00e9", "é"
        )
        text = prr.visible_text(
            _next_page(
                "e29_menu_only.html",
                _text_row("40", first),
                _text_row("41", "<h2>Masa tinggal</h2>"),
            )
        )
        assert "Café été" in text
        assert "second line of the first row" in text
        assert text.endswith("Masa tinggal")

    def test_a_non_text_row_that_starts_with_a_tag_is_still_a_markup_row(self) -> None:
        text = prr.visible_text(_next_page("e29_menu_only.html", "50:<h2>Ketentuan lain</h2>"))
        assert text.endswith("Ketentuan lain")

    def test_innocence_a_server_rendered_page_keeps_its_text_and_hash(self) -> None:
        text = prr.visible_text(PAGE)
        assert text.startswith("WNA E31B Visa Keluarga")
        assert prr.fingerprint(text) == MAIN_SSR_SHA

    def test_innocence_a_page_with_other_scripts_is_untouched_by_the_flight_reader(self) -> None:
        page = PAGE.replace(
            "</body>", '<script>window.__x=[1,"<h2>Not shown</h2>"]</script></body>'
        )
        assert prr.visible_text(page) == prr.visible_text(PAGE)

    def test_the_server_rendered_body_is_not_appended_a_second_time(self) -> None:
        ssr_body = "<h2>Jenis visa</h2><p>Visa Tinggal Terbatas.</p><h2>Masa tinggal</h2><h2>Ketentuan lain</h2>"
        page = _next_page(
            "e29_menu_only.html",
            _text_row("3f", ssr_body),
            extra_html=ssr_body,
        )
        text = prr.visible_text(page)
        assert text.count("Jenis visa") == 1
        assert text.count("Visa Tinggal Terbatas.") == 1
        assert text.count("Ketentuan lain") == 1

    def test_guilt_a_flight_row_with_a_line_the_page_lacks_is_kept(self) -> None:
        ssr_body = "<h2>Jenis visa</h2>"
        row = "<h2>Jenis visa</h2><h2>Masa tinggal</h2>"
        text = prr.visible_text(
            _next_page("e29_menu_only.html", _text_row("3f", row), extra_html=ssr_body)
        )
        assert "Masa tinggal" in text

    @pytest.mark.parametrize(
        "cut",
        [
            lambda scripts: scripts[:1500],  # truncated mid-script, mid-row
            lambda scripts: scripts.replace("[1,", "[1;"),  # invalid JSON
            lambda scripts: scripts.replace("[1,", "[2,"),  # not a data chunk
        ],
        ids=["truncated", "invalid-json", "not-a-data-chunk"],
    )
    def test_guilt_a_malformed_flight_chunk_raises_nothing_and_leaves_no_body(
        self, cut: object, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        full = _next_page("e29_menu_only.html", _body_row("e29_body_row.html"))
        head, _, tail = full.partition("<script>self.__next_f.push")
        page = head + cut("<script>self.__next_f.push" + tail)  # type: ignore[operator]
        text = prr.visible_text(page)
        assert "Jenis visa" not in text
        receipt = _read(monkeypatch, tmp_path, E29, page)
        assert receipt["key_phrase_found"] is False
        assert str(receipt["error"]).startswith("body missing")

    def test_guilt_a_chunk_that_is_a_json_bomb_or_junk_raises_nothing(self) -> None:
        bomb = "<script>self.__next_f.push(" + "[" * 200000 + ")</script>"
        junk = '<script>self.__next_f.push([1,"' + "x" * 5_000_000
        for page in (bomb, junk, "<script>self.__next_f.push(" * 100000):
            assert isinstance(prr.visible_text("<p>menu</p>" + page), str)

    def test_guilt_a_row_whose_declared_length_runs_past_the_stream_is_dropped(self) -> None:
        body = "<h2>Jenis visa</h2>"
        cut_row = f"3f:T{len(body) + 40:x},{body}"
        assert "Jenis visa" not in prr.visible_text(_next_page("e29_menu_only.html", cut_row))

    def test_a_deeply_nested_chunk_does_not_hide_the_valid_chunks_after_it(self) -> None:
        bomb = "<script>self.__next_f.push(" + "[" * 100000 + ")</script>"
        good = _flight_scripts([_text_row("3f", "<h2>Masa tinggal</h2>")])
        page = (
            (PAGES / "e29_menu_only.html")
            .read_text(encoding="utf-8")
            .replace("</body>", bomb + good + "</body>")
        )
        assert prr.visible_text(page).endswith("Masa tinggal")

    def test_an_800kb_page_gives_its_body(self) -> None:
        css = _text_row("3", "@layer properties{" + "a{b:c}" * 35000 + "}")
        page = _next_page("e29_menu_only.html", css, _body_row("e29_body_row.html"))
        page += "<style>" + "z{y:x}" * 100000 + "</style>"
        assert len(page) > 800_000
        assert "Ketentuan lain" in prr.visible_text(page)

    def test_innocence_every_saved_text_of_the_repository_recomputes_to_itself(self) -> None:
        saved = sorted((REPO / "research" / "visa").glob("**/text/*.txt"))
        assert len(saved) > 50
        for path in saved:
            body = path.read_text(encoding="utf-8")
            assert prr.visible_text(body) == body.rstrip("\n"), path.name


class TestBodyCheck:
    def test_guilt_the_menu_only_e29_is_not_a_read_of_the_page(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        page = _next_page("e29_menu_only.html")
        receipt = _read(monkeypatch, tmp_path, E29, page)
        assert receipt["http_status"] == 200
        assert receipt["key_phrase_context"] is not None, (
            "the title DOES carry E29: that is the trap"
        )
        assert receipt["key_phrase_found"] is False
        assert str(receipt["error"]).startswith("body missing")
        assert receipt["body_missing"] and "Jenis visa" in str(receipt["body_missing"])

    def test_guilt_data_belum_tersedia_in_place_of_the_body_is_refused(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        page = _next_page("e29_menu_only.html", _text_row("3f", "<h2>Data Belum Tersedia</h2>"))
        receipt = _read(monkeypatch, tmp_path, E29, page)
        assert receipt["key_phrase_found"] is False
        assert "Data Belum Tersedia" in str(receipt["body_missing"])

    def test_the_failure_is_a_body_matter_not_a_key_phrase_matter(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        wrong_page = _read(
            monkeypatch, tmp_path, E29, "<html><body>Halaman tidak ditemukan</body></html>"
        )
        menu_only = _read(monkeypatch, tmp_path, E29, _next_page("e29_menu_only.html"))
        assert wrong_page["key_phrase_context"] is None
        assert menu_only["key_phrase_context"] is not None
        assert menu_only["body_missing"] is not None

    @pytest.mark.parametrize(
        "record", [E29, D12], ids=["e29-detail-visa-url", "d12-daftar-visa-url"]
    )
    def test_innocence_a_full_new_page_passes(
        self, record: dict[str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        name = "e29" if record is E29 else "d12"
        page = _next_page(f"{name}_menu_only.html", _body_row(f"{name}_body_row.html"))
        receipt = _read(monkeypatch, tmp_path, record, page)
        assert receipt["key_phrase_found"] is True
        assert receipt["body_missing"] is None
        assert "error" not in receipt
        assert receipt["body_markers"] == list(HEADINGS)

    def test_headings_match_case_insensitively_with_collapsed_whitespace(self) -> None:
        text = "JENIS   VISA\nmasa\ttinggal\nKetentuan  Lain"
        assert prr.body_check(text, prr.VISA_BODY_HEADINGS) is None

    def test_guilt_one_missing_heading_is_named(self) -> None:
        reason = prr.body_check("Jenis visa\nMasa tinggal", prr.VISA_BODY_HEADINGS)
        assert reason is not None and "Ketentuan lain" in reason and "Jenis visa" not in reason

    def test_guilt_an_unknown_page_without_a_marker_is_refused_with_a_message(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        record = {
            **E29,
            "source_key": "elsewhere",
            "canonical_url": "https://portal.example.test/x",
        }
        receipt = _read(monkeypatch, tmp_path, record, "<h1>E29</h1>")
        assert receipt["key_phrase_found"] is False
        assert "pass extra_body_markers" in str(receipt["body_missing"])

    def test_innocence_a_caller_marker_opens_an_unknown_page(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        record = {
            **E29,
            "source_key": "elsewhere",
            "canonical_url": "https://portal.example.test/x",
        }
        page = "<h1>E29</h1><p>the body</p>"
        assert _read(monkeypatch, tmp_path, record, page, extra_body_markers=("the body",))[
            "key_phrase_found"
        ]
        assert not _read(
            monkeypatch, tmp_path, record, "<h1>E29</h1>", extra_body_markers=("the body",)
        )["key_phrase_found"]

    def test_a_redirect_keeps_its_own_error_and_still_records_the_body_state(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            prr, "fetch", lambda url: (200, _next_page("e29_menu_only.html").encode(), url + "/x")
        )
        receipt = prr.read_one(E29, reader="reader-x", text_dir=tmp_path)
        assert receipt["error"] == "redirected away from canonical_url"
        assert receipt["body_missing"] is not None
        assert receipt["key_phrase_found"] is False

    def test_main_takes_body_marker_for_an_unknown_page_and_prints_the_reason(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        record = {
            **E29,
            "source_key": "elsewhere",
            "canonical_url": "https://portal.example.test/x",
        }
        pack_path = tmp_path / "pack.json"
        pack_path.write_text(
            json.dumps({"payload": {"source_records": [record]}}), encoding="utf-8"
        )
        monkeypatch.setattr(prr, "fetch", lambda url: (200, b"<h1>E29</h1><p>the body</p>", url))
        argv = [
            "--pack",
            str(pack_path),
            "--out-dir",
            str(tmp_path / "l"),
            "--reader",
            "r",
            "--all",
        ]
        assert prr.main(argv) == 1
        assert capsys.readouterr().out.count("no body marker is known") == 1
        elsewhere = "https://portal.example.test/login"
        with monkeypatch.context() as m:
            m.setattr(prr, "fetch", lambda url: (200, b"<h1>E29</h1><p>the body</p>", elsewhere))
            assert prr.main(argv) == 1
        out = capsys.readouterr().out
        assert out.count("redirected away") == out.count("no body marker is known") == 1
        assert prr.main([*argv, "--body-marker", "the body"]) == 0


SEQ27 = REPO / "research" / "visa" / "2026-10-08-organ-reattest-seq27" / "text"
PACK38_PAGES = Path(__file__).resolve().parents[2] / "services/visa_engine/fixtures/pack38_pages"
OTHER_PAGES = {
    "bc309fa9-20261008T132122Z.txt": "imigrasi-calling-visa-country-list",
    "38a6cb08-20261008T132133Z.txt": "imigrasi-voa-country-list",
    "3da72c7b-20261008T132123Z.txt": "imigrasi-press-2024-04-24-izin-tinggal-peralihan",
}
#: The change-of-status page moved (2026-12): its pins now follow the page of the new site.
ITK_PAGE = ("saat-berada-di-indonesia.txt", "imigrasi-alih-status-itk-itas-service-page")


class TestTheFourOtherPages:
    @pytest.mark.parametrize("name", sorted(OTHER_PAGES))
    def test_innocence_the_saved_page_passes_with_its_own_marker(
        self, name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        record = {
            **VOA_LIST,
            "source_key": OTHER_PAGES[name],
            "canonical_url": "https://www.imigrasi.go.id/wna/x",
        }
        text = (SEQ27 / name).read_text(encoding="utf-8")
        receipt = _read(monkeypatch, tmp_path, record, "<pre>" + text + "</pre>")
        assert receipt["key_phrase_found"] is True, receipt.get("body_missing")

    @pytest.mark.parametrize("name", sorted(OTHER_PAGES))
    def test_guilt_the_menu_of_the_page_alone_is_refused(
        self, name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        record = {
            **VOA_LIST,
            "source_key": OTHER_PAGES[name],
            "canonical_url": "https://www.imigrasi.go.id/wna/x",
        }
        text = (SEQ27 / name).read_text(encoding="utf-8")
        menu = (
            "\n".join(text.splitlines()[:50])
            + "\n"
            + prr.KEY_PHRASE_BY_SOURCE_KEY[OTHER_PAGES[name]]
        )
        receipt = _read(monkeypatch, tmp_path, record, "<pre>" + menu + "</pre>")
        assert receipt["key_phrase_found"] is False
        assert str(receipt["error"]).startswith("body missing")

    def test_innocence_the_moved_change_of_status_page_passes_with_its_new_pins(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        name, key = ITK_PAGE
        record = {**VOA_LIST, "source_key": key, "canonical_url": "https://www.imigrasi.go.id/id/x"}
        text = (PACK38_PAGES / name).read_text(encoding="utf-8")
        receipt = _read(monkeypatch, tmp_path, record, "<pre>" + text + "</pre>")
        assert receipt["key_phrase"] == "Alih Status ITK ke ITAS"
        assert receipt["key_phrase_found"] is True, receipt.get("body_missing")

    def test_guilt_the_menu_of_the_moved_change_of_status_page_is_refused(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        name, key = ITK_PAGE
        record = {**VOA_LIST, "source_key": key, "canonical_url": "https://www.imigrasi.go.id/id/x"}
        text = (PACK38_PAGES / name).read_text(encoding="utf-8")
        menu = "\n".join(text.splitlines()[:50]) + "\n" + prr.KEY_PHRASE_BY_SOURCE_KEY[key]
        receipt = _read(monkeypatch, tmp_path, record, "<pre>" + menu + "</pre>")
        assert receipt["key_phrase_found"] is False
        assert str(receipt["error"]).startswith("body missing")

    def test_the_three_markers_of_the_change_of_status_page_are_in_the_saved_page_once(
        self,
    ) -> None:
        name, key = ITK_PAGE
        lines = (PACK38_PAGES / name).read_text(encoding="utf-8").splitlines()
        markers = prr.BODY_MARKER_BY_SOURCE_KEY[key]
        assert len(markers) == 3
        for marker in markers:
            assert sum(marker in line for line in lines) == 1, marker
        # the last marker sits in the last section, after every other marker
        assert max(
            i for i, line in enumerate(lines) if markers[0] in line or markers[1] in line
        ) < next(i for i, line in enumerate(lines) if markers[2] in line)
        assert lines[-1].startswith(markers[2]) and lines[-2].startswith(
            "Perpanjangan ITAS 2 tahun"
        )

    @pytest.mark.parametrize(
        "cut_before",
        ["Waktu Penyelesaian", "Perpanjangan ITK dan ITAS s.d. 1 tahun", "Kekurangan berkas wajib"],
    )
    def test_guilt_the_change_of_status_page_cut_before_its_last_section_is_refused(
        self, cut_before: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        name, key = ITK_PAGE
        record = {**VOA_LIST, "source_key": key, "canonical_url": "https://www.imigrasi.go.id/id/x"}
        text = (PACK38_PAGES / name).read_text(encoding="utf-8")
        cut = text[: text.index(cut_before)]
        assert "Pengecualian: ITK yang berasal dari" in cut and "Alih Status ITK ke ITAS" in cut
        receipt = _read(monkeypatch, tmp_path, record, "<pre>" + cut + "</pre>")
        assert receipt["key_phrase_found"] is False
        assert "Kekurangan berkas wajib" in str(receipt["error"])

    def test_guilt_the_page_of_the_old_site_no_longer_passes_the_new_pins(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _name, key = ITK_PAGE
        record = {**VOA_LIST, "source_key": key, "canonical_url": "https://www.imigrasi.go.id/id/x"}
        old = (SEQ27 / "dcf08e19-20261008T132123Z.txt").read_text(encoding="utf-8")
        receipt = _read(monkeypatch, tmp_path, record, "<pre>" + old + "</pre>")
        assert receipt["key_phrase_found"] is False

    def test_every_other_page_of_the_repository_has_a_marker_and_every_marker_is_pinned(
        self,
    ) -> None:
        assert set(prr.BODY_MARKER_BY_SOURCE_KEY) == set(prr.KEY_PHRASE_BY_SOURCE_KEY)


def _push_scripts(pieces: list[str]) -> str:
    return "".join(f"<script>self.__next_f.push([1,{json.dumps(p)}])</script>" for p in pieces)


HOLE_VARIANTS = {
    # name -> how the push that carries a piece of the body is replaced (text in {chunk})
    "invalid-json": "<script>self.__next_f.push([1;{chunk}])</script>",
    "type-3": '<script>self.__next_f.push([3,"QUJD"])</script>',
    "unknown-type": "<script>self.__next_f.push([9,{chunk}])</script>",
    "window-name": "<script>window.__next_f.push([1,{chunk}])</script>",
    "comment-before-push": "<script>/* x */self.__next_f.push([1,{chunk}])</script>",
    "html-commented-opener": "<!--<script>--><script>self.__next_f.push([1,{chunk}])</script>",
    "two-pushes-one-type-3": (
        '<script>self.__next_f.push([1,{chunk}]);self.__next_f.push([3,"QUJD"])</script>'
    ),
}


class TestHolesInTheFlightData:
    """The real E29 body row in 800-character pushes, with a fake page tail of 3000+ characters.

    The tail matters: a body row whose declared length runs past the stream is dropped, so a
    short tail made the OLD reader refuse these pages for a reason that is not the hole. With
    the tail, the old reader (5a732f31b) reads a row made of the bytes after the lost piece
    and returns key_phrase_found True with part of the body gone.
    """

    TAIL = "\n".join(f'{0x100 + i:x}:["$","$L{i}",null,{{"k":"{"v" * 90}"}}]' for i in range(40))

    def _stream_pieces(self) -> list[str]:
        stream = (
            "\n".join([_text_row("2", CSS_ROW), _body_row("e29_body_row.html"), self.TAIL]) + "\n"
        )
        assert len(self.TAIL) >= 3000
        return [stream[i : i + 800] for i in range(0, len(stream), 800)]

    def _page(self, hole_index: int | None = None, variant: str = "invalid-json") -> str:
        pieces = self._stream_pieces()
        scripts = [
            f"<script>self.__next_f.push([1,{json.dumps(piece)}])</script>" for piece in pieces
        ]
        if hole_index is not None:
            scripts[hole_index] = HOLE_VARIANTS[variant].format(
                chunk=json.dumps(pieces[hole_index])
            )
        menu = (PAGES / "e29_menu_only.html").read_text(encoding="utf-8")
        return menu.replace("</body>", "".join(scripts) + "</body>")

    def test_innocence_the_same_pushes_unbroken_pass(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        page = self._page()
        assert _holes(page) == 0
        assert _read(monkeypatch, tmp_path, E29, page)["key_phrase_found"] is True

    @pytest.mark.parametrize("variant", sorted(HOLE_VARIANTS))
    @pytest.mark.parametrize("hole", [2, 4, 7])
    def test_guilt_a_piece_of_the_body_the_reader_cannot_place_is_never_a_whole_page(
        self, hole: int, variant: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        page = self._page(hole, variant)
        receipt = _read(monkeypatch, tmp_path, E29, page)
        assert receipt["key_phrase_found"] is False
        text = prr.visible_text(page)
        assert '"$"' not in text and "$L1" not in text, "no JSON reaches the text"
        assert "unreadable flight data" in str(receipt["body_missing"])
        assert str(receipt["error"]).startswith("body missing")

    @pytest.mark.parametrize("variant", sorted(HOLE_VARIANTS))
    def test_a_hole_at_the_start_of_the_body_row_is_refused(
        self, variant: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Push 0 holds the start of the body row, headings included. Most variants were
        refused by the earlier readers too, because the row lost its headings; a script with
        two pushes and a type 3 (``two-pushes-one-type-3``) was accepted by main and by
        5a732f31b, which lost its second push. A regression test for all of them."""
        receipt = _read(monkeypatch, tmp_path, E29, self._page(0, variant))
        assert receipt["key_phrase_found"] is False

    @pytest.mark.parametrize("variant", sorted(HOLE_VARIANTS))
    def test_guilt_a_hole_in_the_tail_after_a_whole_body_is_refused_too(
        self, variant: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        page = self._page(len(self._stream_pieces()) - 1, variant)
        assert _read(monkeypatch, tmp_path, E29, page)["key_phrase_found"] is False

    @pytest.mark.parametrize(
        "body",
        ['[1,""]', "[]", "[0]", "[2,null]", '[2,["$","x"]]'],
    )
    def test_innocence_pushes_that_carry_no_page_text_are_not_holes(self, body: str) -> None:
        page = _push_scripts(["1:<p>a</p>\n"]) + f"<script>self.__next_f.push({body})</script>"
        assert _holes(page) == 0

    @pytest.mark.parametrize(
        "body",
        [
            '[3,"QUJD"]',
            "[4]",
            "[-1]",
            "[1,null]",
            "[1]",
            "[1,5]",
            '[1,"a","b"]',
            '["1","a"]',
            '[true,"a"]',
            "[false]",
            "5",
        ],
    )
    def test_guilt_a_push_of_another_type_or_shape_is_a_hole(self, body: str) -> None:
        assert _holes(f"<script>self.__next_f.push({body})</script>") == 1

    @pytest.mark.parametrize(
        "script",
        [
            '<script nonce="abc123">self.__next_f.push([0])</script>',
            "<script>self.__next_f.push([0]) // after the push</script>",
            "<script>self.__next_f.push([0]);/* after */</script>",
            "<script>(self.__next_f=self.__next_f||[]).push([0])</script>",
            '<script>self.__next_f.push([0]);self.__next_f.push([1,"a\\n"])</script>',
            '<script src="/_next/static/chunks/__next_f-helper.js" async></script>',
            "<script>var unrelated = 1</script>",
        ],
    )
    def test_innocence_recognised_scripts_and_scripts_without_the_name_are_not_holes(
        self, script: str
    ) -> None:
        assert _holes("<p>m</p>" + script) == 0

    def test_two_pushes_in_one_script_are_both_read(self) -> None:
        page = '<script>self.__next_f.push([1,"1:<p>a</p>\\n"]);self.__next_f.push([1,"2:<p>b</p>\\n"])</script>'
        assert prr._flight_chunks(page) == ["1:<p>a</p>\n", "2:<p>b</p>\n"]

    @pytest.mark.parametrize(
        "script",
        [
            "<script>/* c */self.__next_f.push([0])</script>",
            "<script>window.__next_f.push([0])</script>",
            '<script>var s = "self.__next_f.push(x)";</script>',
            "<!--<script>--><script>self.__next_f.push([0])</script>",
            "<script>self.__next_f.push([0]); self.__next_f.push([3,'x'])</script>",
        ],
    )
    def test_guilt_a_script_that_mentions_the_name_and_is_not_a_push_is_a_hole(
        self, script: str
    ) -> None:
        assert _holes("<p>m</p>" + script) == 1

    def test_guilt_a_push_without_its_closing_parenthesis_is_a_hole(self) -> None:
        page = '<script>self.__next_f.push([1,"a"] oops</script>'
        assert prr._flight_chunks(page) == [None]

    def test_guilt_a_push_that_is_not_a_list_is_a_hole(self) -> None:
        assert prr._flight_chunks("<script>self.__next_f.push(5)</script>") == [None]

    def test_guilt_a_cut_off_script_that_mentions_the_name_is_a_hole(self) -> None:
        assert _holes('<p>m</p><script>window.__next_f.push([1,"a') == 1

    def test_guilt_a_push_cut_off_before_its_closer_is_a_hole(self) -> None:
        page = (
            "<p>menu</p>"
            + _push_scripts(["1:<p>a</p>\n"])
            + '<script>self.__next_f.push([1,"2:<p>b'
        )
        assert _holes(page) == 1

    def test_a_look_alike_script_opener_is_not_a_flight_push(self) -> None:
        page = (
            "<p>m</p><script>self.__next_f.push([0])</script>"
            "<\u017fcript>self.__next_f.push([1;</script>"
        )
        assert _holes(page) == 0

    def test_a_row_never_takes_bytes_from_beyond_a_hole(self) -> None:
        rows = prr._flight_texts(
            ["3f:T20,<h2>Jenis visa</h2>", None, "<p>tail</p>\n41:<p>x</p>\n"]
        )[0]
        assert rows == ["<p>x</p>"]
        joined = prr._flight_texts(["3f:T20,<h2>Jenis visa</h2>", "<p>tail</p>\n41:<p>x</p>\n"])[0]
        assert joined != rows, "without the hole the same bytes WOULD be one row"


class TestCallerMarkersAdd:
    @pytest.mark.parametrize("marker", ["Beranda", "E29"])
    def test_guilt_a_caller_marker_does_not_replace_the_visa_headings(
        self, marker: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        receipt = _read(
            monkeypatch,
            tmp_path,
            E29,
            _next_page("e29_menu_only.html"),
            extra_body_markers=(marker,),
        )
        assert receipt["key_phrase_found"] is False
        assert receipt["body_markers"] == [*HEADINGS, marker]

    @pytest.mark.parametrize("marker", ["", " ", "\n\t"])
    def test_guilt_a_blank_marker_is_refused_before_any_fetch(
        self, marker: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def no_fetch(url: str) -> tuple[int, bytes, str]:
            raise AssertionError("fetched")

        monkeypatch.setattr(prr, "fetch", no_fetch)
        with pytest.raises(ValueError, match="empty or blank"):
            prr.read_one(E29, reader="r", text_dir=tmp_path, extra_body_markers=(marker,))

    def test_guilt_main_refuses_a_blank_body_marker(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        pack_path = tmp_path / "pack.json"
        pack_path.write_text(json.dumps({"payload": {"source_records": [E29]}}), encoding="utf-8")
        argv = [
            "--pack",
            str(pack_path),
            "--out-dir",
            str(tmp_path / "l"),
            "--reader",
            "r",
            "--all",
        ]
        with pytest.raises(SystemExit, match="--body-marker"):
            prr.main([*argv, "--body-marker", " "])

    def test_innocence_an_added_marker_the_page_has_still_passes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        page = _next_page("e29_menu_only.html", _body_row("e29_body_row.html"))
        receipt = _read(monkeypatch, tmp_path, E29, page, extra_body_markers=("Penjamin",))
        assert receipt["key_phrase_found"] is True

    def test_a_pinned_page_keeps_its_marker_when_the_caller_adds_one(self) -> None:
        record = {**VOA_LIST, "canonical_url": "https://x.test/y"}
        assert prr.body_markers(record, ("Zzz",)) == ("Amerika Serikat", "Zzz")


class TestAsciiTagNames:
    @pytest.mark.parametrize(
        ("name", "swap", "letter"),
        [
            ("script", "s", "\u017f"),
            ("style", "s", "\u017f"),
            ("noscript", "s", "\u017f"),
            ("script", "i", "\u0131"),
            ("script", "i", "\u0130"),
            ("noscript", "i", "\u0131"),
        ],
    )
    def test_guilt_look_alike_letters_raise_nothing_and_are_not_blocks(
        self, name: str, swap: str, letter: str
    ) -> None:
        odd = name.replace(swap, letter, 1)
        text = prr.visible_text(f"a<{odd}>b</{odd}>c <p>visible</p>")
        assert "visible" in text
        assert "b" in text.split(), "HTML does not read this as a script: its content stays"

    def test_guilt_a_look_alike_closer_does_not_close_an_ascii_block(self) -> None:
        assert prr.visible_text("a<script>b</\u017fcript>c</script>d") == "a d"

    def test_innocence_ascii_names_in_any_case_are_still_blocks(self) -> None:
        assert prr.visible_text("a<SCRIPT>b</Script>c<Style>d</STYLE>e") == "a c e"

    def test_innocence_a_name_followed_by_a_unicode_letter_is_not_a_block(self) -> None:
        assert "b" in prr.visible_text("a<script\u00e9>b</script\u00e9>c").split()


class TestLinearScans:
    @pytest.mark.parametrize(
        ("before", "sizes"), [("", (1_000, 20_000)), ("self.__next_f.push(", (5_000,))]
    )
    def test_script_openers_with_one_final_gt_are_linear(
        self, before: str, sizes: tuple[int, ...]
    ) -> None:
        _assert_linear(lambda n: before + "<script " * n + ">", *sizes)

    def test_pushes_that_never_close_are_linear(self) -> None:
        _assert_linear(lambda n: "<p>menu</p>" + "<script>self.__next_f.push(" * n, 1_000)

    @pytest.mark.parametrize(
        ("page_of", "size"),
        [
            (lambda n: "<script>self.__next_f.push(" + "[" * n + ")</script>", 5_000),
            (
                lambda n: _next_page(
                    "e29_menu_only.html", _text_row("3", "@layer properties{" + "a{b:c}" * n + "}")
                ),
                2_000,
            ),
            (
                lambda n: _next_page("e29_menu_only.html") + "<style>" + "z{y:x}" * n + "</style>",
                2_000,
            ),
        ],
        ids=["brackets_in_a_push", "css_row", "style_block"],
    )
    def test_brackets_and_styles_are_linear(self, page_of: Callable[[int], str], size: int) -> None:
        _assert_linear(page_of, size)


# --------------------------------------------------------------------------------------
# Short text blocks (x-portal-short-block): the new site keeps the long blocks of a page in
# text rows and the short ones inside the JSON map ``contentBlocks``.
# --------------------------------------------------------------------------------------

BLOCKS = json.loads((PAGES / "voa_content_blocks.json").read_text(encoding="utf-8"))
NOTICE = "Mulai 1 Januari 2027 visa ini tidak diterbitkan lagi"
# the sha of the text of the E29 and D12 fixture pages WITHOUT their first line (the title), as
# the reader of #2560 (f9e960fa1) gave it
E29_REST_SHA = (
    "ea35cc6a25f9595d344ca725d2a3b680d78f5dbbf0662d06f9efc866ecaf392a"  # pragma: allowlist secret
)
D12_REST_SHA = (
    "78a3f9052ff1e72e40413ea063157b424c0585f837d1a73521ba007a13cae48c"  # pragma: allowlist secret
)


def _json_row(row_id: str, value: object) -> str:
    return f"{row_id}:{json.dumps(value, ensure_ascii=False)}"


def _blocks_row(blocks: object, row_id: str = "27") -> str:
    return _json_row(row_id, ["$", "$L3f", None, {"news": [], "contentBlocks": blocks}])


def _e29_with(*rows: str) -> str:
    return _next_page("e29_menu_only.html", _body_row("e29_body_row.html"), *rows)


def _text_lines(value: str) -> list[str]:
    return [line for line in prr._plain_text(value).split("\n") if line]


class TestShortBlocks:
    def _voa_page(self) -> str:
        rows = [_text_row(i, t) for i, t in BLOCKS["text_rows"].items()]
        return _next_page("e29_menu_only.html", *rows, _blocks_row(BLOCKS["contentBlocks"]))

    def test_the_real_short_blocks_and_the_referenced_rows_are_in_the_text_in_map_order(
        self,
    ) -> None:
        page = self._voa_page()
        text = prr.visible_text(page)
        blocks = BLOCKS["contentBlocks"]
        assert len(blocks) == 5
        assert sum(not v.startswith("$") for v in blocks.values()) == 2
        at = -1
        for key, value in blocks.items():
            body = BLOCKS["text_rows"][value[1:]] if value.startswith("$") else value
            lines = _text_lines(body)
            assert lines and all(line in text for line in lines), key
            assert text.index(lines[0]) > at, "map order"
            at = text.index(lines[0])
        assert _holes(page) == 0

    def test_guilt_a_second_block_in_the_map_of_the_real_e29_reaches_text_and_fingerprint(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        plain = _e29_with(_blocks_row({}))
        noticed = _e29_with(_blocks_row({"notice": f"<p>{NOTICE}</p>"}))
        assert NOTICE not in prr.visible_text(plain)
        assert NOTICE in prr.visible_text(noticed)
        first = _read(monkeypatch, tmp_path, E29, plain)
        second = _read(monkeypatch, tmp_path, E29, noticed)
        assert first["key_phrase_found"] is True and second["key_phrase_found"] is True
        assert first["visible_text_sha256"] != second["visible_text_sha256"]

    def test_a_plain_string_value_is_text_as_it_is(self) -> None:
        text = prr.visible_text(_e29_with(_blocks_row({"notice": NOTICE, "price": "$$5 per day"})))
        assert NOTICE in text and "\n$5 per day" in text and "$$5" not in text

    def test_a_value_given_twice_by_reference_is_in_the_text_once(self) -> None:
        row = _text_row("41", "<p>Syarat satu</p>")
        text = prr.visible_text(
            _next_page("e29_menu_only.html", row, _blocks_row({"a": "$41", "b": "$41", "c": "$41"}))
        )
        assert text.count("Syarat satu") == 1

    @pytest.mark.parametrize(
        "blocks",
        [
            {"a": "$41"},  # row 41 does not exist
            {"a": "$11"},  # row 11 is a JSON row, not a text row
            {"a": None},
            {"a": 5},
            {"a": {"x": "<p>y</p>"}},
            {"a": ["<p>y</p>"]},
            {"a": "$undefined"},
            {"a": "$L3f"},
            {"a": "$"},
            {"a": "<p>fine</p>", "b": "$99"},
            [],
            "<p>a string, not a map</p>",
        ],
        ids=lambda b: json.dumps(b)[:30],
    )
    def test_guilt_a_value_that_cannot_be_read_is_a_hole_and_the_page_is_refused(
        self, blocks: object, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        page = _e29_with(_blocks_row(blocks))
        assert _holes(page) >= 1
        receipt = _read(monkeypatch, tmp_path, E29, page)
        assert receipt["key_phrase_found"] is False
        assert "unreadable flight data" in str(receipt["body_missing"])

    def test_guilt_a_reference_to_a_row_two_rows_claim_differently_is_a_hole(self) -> None:
        page = _e29_with(
            _text_row("41", "<p>one</p>"), _text_row("41", "<p>two</p>"), _blocks_row({"a": "$41"})
        )
        assert _holes(page) == 1

    def test_innocence_a_row_two_segments_carry_identically_is_not_ambiguous(self) -> None:
        row = _text_row("41", "<p>same</p>")
        page = _e29_with(row, row, _blocks_row({"a": "$41"}))
        assert _holes(page) == 0
        assert prr.visible_text(page).count("same") == 1

    def test_a_reference_may_point_at_a_css_row_and_then_it_is_read(self) -> None:
        text = prr.visible_text(
            _next_page(
                "e29_menu_only.html", _text_row("41", "@layer x{a{b:c}}"), _blocks_row({"a": "$41"})
            )
        )
        assert "@layer x" in text

    @pytest.mark.parametrize(
        "row",
        [
            '27:["$","x",null,{"contentBlocks":{"a":"<p>cut</p>"',  # cut inside the JSON
            '27:{"contentBlocks":{"a":"<p>x</p>"}} trailing',
            '27:I["contentBlocks",1',
            "27:" + "[" * 5000 + '"contentBlocks"',  # too deep to parse
            "27:" + "[" * 5000,  # too deep, and nothing else said
            '27:{"description":"<div>cut',  # a body tag and not JSON
        ],
        ids=["cut", "trailing", "module-row", "deep-with-word", "deep", "tag-cut"],
    )
    def test_guilt_a_json_row_that_does_not_parse_and_may_hold_body_is_a_hole(
        self, row: str
    ) -> None:
        assert _holes(_e29_with(row)) == 1

    @pytest.mark.parametrize("row", ["27:X", "27:[1;2]", '27:I[98215,["$11"],"default",1]'])
    def test_innocence_a_row_that_does_not_parse_and_holds_no_body_is_not_a_hole(
        self, row: str
    ) -> None:
        assert _holes(_e29_with(row)) == 0

    def test_a_tag_of_body_text_in_another_json_string_is_added_once(self) -> None:
        row = _json_row(
            "27",
            {"a": {"description": f"<div><p>{NOTICE}</p></div>"}, "b": ["<ul><li>x1</li></ul>"]},
        )
        text = prr.visible_text(_e29_with(row))
        assert NOTICE in text and "x1" in text

    @pytest.mark.parametrize("tag", ["script", "style", "noscript"])
    def test_guilt_the_strings_of_scripts_and_styles_are_not_text(self, tag: str) -> None:
        row = _json_row(
            "27", ["$", tag, None, {"children": "<p>Not shown 1</p>", "x": "<div>y</div>"}]
        )
        page = _e29_with(row)
        assert "Not shown" not in prr.visible_text(page)
        assert _holes(page) == 0

    def test_plain_children_strings_are_a_declared_limit_not_a_hole(self) -> None:
        row = _json_row(
            "27", ["$", "div", None, {"children": "A plain string of the page that stays out"}]
        )
        page = _e29_with(row)
        assert "stays out" not in prr.visible_text(page)
        assert _holes(page) == 0

    def test_innocence_no_other_tag_than_those_of_body_text_is_read(self) -> None:
        row = _json_row("27", {"a": "<span>one</span>", "b": "<pre>two</pre>", "c": "<param x>"})
        assert prr.visible_text(_e29_with(row)) == prr.visible_text(_e29_with())

    def test_the_tag_name_is_ascii(self) -> None:
        row = _json_row(
            "27", {"a": "<d\u0131v>x1</d\u0131v>", "b": "<l\u0130>y1", "c": "<p\u00e9>z1"}
        )
        assert prr.visible_text(_e29_with(row)) == prr.visible_text(_e29_with())

    def test_the_text_follows_the_order_of_the_map_not_of_the_stream(self) -> None:
        rows = [
            _text_row("41", "<p>Second in stream</p>"),
            _text_row("40", "<p>First in stream</p>"),
        ]
        text = prr.visible_text(
            _next_page("e29_menu_only.html", *rows, _blocks_row({"a": "$40", "b": "$41"}))
        )
        assert text.index("First in stream") < text.index("Second in stream")

    def test_a_number_of_many_digits_is_not_converted(self) -> None:
        assert prr._parse_int("9" * 19) == float("inf")
        assert prr._parse_int("9" * 18) == 10**18 - 1
        assert prr._JSON.decode("[1" + "0" * 5000 + "]") == [float("inf")]


class TestTextRowsThatAreNotMarkup:
    def test_guilt_a_text_row_that_starts_with_text_is_in_the_text(self) -> None:
        text = prr.visible_text(
            _next_page("e29_menu_only.html", _text_row("41", "Pengumuman: layanan dihentikan"))
        )
        assert text.endswith("Pengumuman: layanan dihentikan")

    @pytest.mark.parametrize(
        "row", ["&nbsp;Pengumuman", "<!-- c -->Pengumuman", "  \nPengumuman", "Pengumuman {a}"]
    )
    def test_guilt_other_shapes_of_a_row_without_a_leading_tag_are_in_the_text(
        self, row: str
    ) -> None:
        assert "Pengumuman" in prr.visible_text(
            _next_page("e29_menu_only.html", _text_row("41", row))
        )

    @pytest.mark.parametrize(
        "css",
        [
            "@font-face{font-family:A;src:url(x)}",
            "@layer properties{a{b:c}}",
            "  @media (x){a{b:c}}",
            ".btn{color:red}",
            "a:hover,b>c{color:red;x:y}",
            "@font-face{x:y}\n.btn{color:red}",
        ],
    )
    def test_innocence_css_rows_stay_out(self, css: str) -> None:
        page = _next_page("e29_menu_only.html", _text_row("41", css))
        assert prr.visible_text(page) == prr.visible_text(_next_page("e29_menu_only.html"))

    def test_an_empty_text_row_adds_nothing(self) -> None:
        page = _next_page("e29_menu_only.html", "41:T0,")
        assert prr.visible_text(page) == prr.visible_text(_next_page("e29_menu_only.html"))
        assert _holes(page) == 0


class TestTheFlowEndsInsideATextRow:
    def test_guilt_a_flow_cut_inside_a_text_row_is_a_hole_and_the_page_refused(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        full = _flight_scripts([_text_row("3f", (PAGES / "e29_body_row.html").read_text("utf-8"))])
        page = (
            (PAGES / "e29_menu_only.html").read_text("utf-8").replace("</body>", full + "</body>")
        )
        marker_row = _text_row(
            "50", "<h2>Jenis visa</h2><h2>Masa tinggal</h2><h2>Ketentuan lain</h2>"
        )
        cut = page.replace(
            "</body>", _flight_scripts([marker_row, "51:T400,<p>half a row"]) + "</body>"
        )
        assert _holes(cut) == 1
        receipt = _read(monkeypatch, tmp_path, E29, cut)
        assert receipt["key_phrase_found"] is False
        assert "unreadable flight data" in str(receipt["body_missing"])

    def test_innocence_the_same_flow_whole_has_no_hole(self) -> None:
        row = _text_row("51", "<p>whole row</p>")
        assert _holes(_next_page("e29_menu_only.html", row)) == 0

    def test_a_cut_row_before_a_hole_is_not_counted_again(self) -> None:
        assert prr._flight_texts(["3f:T20,<h2>x</h2>", None, "4:[1]\n"]) == ([], 0)


class TestFlightPageDecision:
    START = "<script>(self.__next_f=self.__next_f||[]).push([1,{chunk}])</script>"

    def _start_form(self, text: str) -> str:
        return (
            (PAGES / "e29_menu_only.html")
            .read_text("utf-8")
            .replace("</body>", self.START.format(chunk=json.dumps(text)) + "</body>")
        )

    def test_guilt_pushes_that_all_use_the_start_form_are_read_not_accepted_as_empty(self) -> None:
        page = self._start_form(
            _text_row("3f", (PAGES / "e29_body_row.html").read_text("utf-8")) + "\n"
        )
        text = prr.visible_text(page)
        assert all(h in text for h in HEADINGS)
        assert _holes(page) == 0

    def test_guilt_a_start_form_push_the_reader_cannot_place_is_refused(self) -> None:
        page = self._start_form("x").replace('[1,"x"]', '[3,"QUJD"]')
        assert _holes(page) == 1

    def test_text_and_holes_agree_on_what_a_flight_page_is(self) -> None:
        for page in (PAGE, "<p>x</p>", self._start_form("1:[1]\n")):
            assert (prr._FLIGHT_NAME in page) == prr._is_flight_page(page)


class TestShortBlocksInnocence:
    def test_the_text_of_the_e29_and_d12_pages_is_what_main_gave_but_for_the_title(self) -> None:
        for name, sha in (("e29", E29_REST_SHA), ("d12", D12_REST_SHA)):
            page = _next_page(f"{name}_menu_only.html", _body_row(f"{name}_body_row.html"))
            first, _, rest = prr.visible_text(page).partition("\n")
            assert first.endswith(" - Direktorat Jenderal Imigrasi"), name
            assert prr.fingerprint(rest) == sha, name
            assert _holes(page) == 0

    def test_an_empty_map_and_a_page_without_flight_data_change_nothing(self) -> None:
        assert prr.visible_text(_e29_with(_blocks_row({}))) == prr.visible_text(_e29_with())
        assert prr.fingerprint(prr.visible_text(PAGE)) == MAIN_SSR_SHA


class TestHostilePages:
    """Pages built to cost quadratic time or a crash: what each shape costs, then pages of about 4 MB, all read."""

    def _read(self, rows: list[str]) -> tuple[str, int]:
        page = _next_page("e29_menu_only.html", *rows)
        return prr.visible_text(page), _holes(page)

    @pytest.mark.parametrize(
        ("rows_of", "sizes"),
        [
            (lambda n: ["27:" + '{"contentBlocks":{},' * n + '"x":1}'], (3_000,)),
            (lambda n: [_json_row("27", [{"contentBlocks": {"a": "<p>w</p>"}}] * n)], (5_000,)),
            (
                lambda n: [
                    _text_row("41", "<p>" + "x" * 10 * n + "</p>"),
                    _blocks_row({f"k{i}": "$41" for i in range(n)}),
                ],
                (1_000, 5_000),
            ),
            (lambda n: ["27:" + "[" * n + "]" * n], (5_000,)),
            (lambda n: ["27:" + "[" * 900 + "]" * 900] * n, (50,)),
            (lambda n: ['27:{"contentBlocks":{"a":"' + "x" * n], (5_000,)),
            (lambda n: ["27:[" + "9" * n + "]"], (20_000,)),
            (lambda n: [_text_row("41", " " * n + "a{" + ":" * n)], (5_000,)),
            (lambda n: ["41:T1,a"] * n, (5_000, 20_000)),
        ],
        ids=("words maps references nesting nested_rows endless digits colons tiny_rows").split(),
    )
    def test_the_cost_grows_with_the_page(
        self, rows_of: Callable[[int], list[str]], sizes: tuple[int, ...]
    ) -> None:
        _assert_linear(lambda n: _next_page("e29_menu_only.html", *rows_of(n)), *sizes)

    def test_a_row_made_of_contentblocks_words(self) -> None:
        _, holes = self._read(["27:" + '{"contentBlocks":{},' * 200_000 + '"x":1}'])
        assert holes == 1  # not JSON: it names contentBlocks and does not parse

    def test_many_maps_in_one_row(self) -> None:
        row = _json_row("27", [{"contentBlocks": {"a": "<p>w</p>"}} for _ in range(100_000)])
        text, holes = self._read([row])
        assert holes == 0 and text.count("w") >= 1

    def test_one_reference_a_hundred_thousand_times_to_a_big_row(self) -> None:
        big = _text_row("41", "<p>" + "x" * 1_000_000 + "</p>")
        refs = {f"k{i}": "$41" for i in range(100_000)}
        text, holes = self._read([big, _blocks_row(refs)])
        assert holes == 0 and text.count("x" * 1_000_000) == 1

    @pytest.mark.parametrize("depth", [1000, 100_000, 2_000_000])
    def test_deep_nesting_is_a_hole_not_a_crash(self, depth: int) -> None:
        _, holes = self._read(["27:" + "[" * depth + "]" * depth])
        assert holes <= 1

    def test_deep_nesting_in_a_string_of_rows(self) -> None:
        rows = ["27:" + "[" * 900 + "]" * 900 for _ in range(2000)]
        _, holes = self._read(rows)
        assert holes >= 0

    def test_a_json_row_that_never_ends(self) -> None:
        _, holes = self._read(['27:{"contentBlocks":{"a":"' + "x" * 3_900_000])
        assert holes == 1

    def test_a_number_of_a_million_digits(self) -> None:
        _, holes = self._read(["27:[" + "9" * 1_000_000 + "]"])
        assert holes == 0

    def test_a_text_row_of_whitespace_and_colons(self) -> None:
        text, holes = self._read([_text_row("41", " " * 2_000_000 + "a{" + ":" * 1_900_000)])
        assert holes == 0 and text is not None

    def test_a_million_tiny_rows(self) -> None:
        _, holes = self._read(["41:T1,a"] * 300_000)
        assert holes == 0


# --------------------------------------------------------------------------------------
# x-portal-script-row: a script row is not page text, a cut page is never complete.
# --------------------------------------------------------------------------------------

JS = "(function(w,d){w.dataLayer=w.dataLayer||[];w.dataLayer.push({event:'gtm.js'})})(window,document)"
OLD_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
OLD_TAG = re.compile(r"<[^>]+>")


def _element(tag: str, props: dict[str, object]) -> list[object]:
    return ["$", tag, None, props]


class TestAScriptRowIsNotPageText:
    @pytest.mark.parametrize("tag", ["script", "style", "noscript"])
    @pytest.mark.parametrize(
        "props",
        [
            {"children": "$41"},
            {"children": ["$41"]},
            {"dangerouslySetInnerHTML": {"__html": "$41"}},
            {"id": "x", "children": [["$41"]]},
        ],
        ids=["child", "children", "inner-html", "nested"],
    )
    def test_guilt_a_row_only_a_script_names_is_not_text_and_not_a_hole(
        self, tag: str, props: dict[str, object]
    ) -> None:
        plain = _e29_with()
        page = _e29_with(_text_row("41", JS), _json_row("27", _element(tag, props)))
        assert JS not in prr.visible_text(page)
        assert prr.visible_text(page) == prr.visible_text(plain)
        assert prr.fingerprint(prr.visible_text(page)) == prr.fingerprint(prr.visible_text(plain))
        assert _holes(page) == 0

    def test_innocence_a_row_nobody_names_stays_as_it_was(self) -> None:
        assert JS in prr.visible_text(_e29_with(_text_row("41", JS)))

    @pytest.mark.parametrize(
        "named_by",
        [
            _blocks_row({"a": "$41"}, "28"),
            _json_row("28", _element("div", {"children": "$41"})),
            _json_row("28", _element("p", {"children": ["x", "$41"]})),
        ],
        ids=["content-blocks", "div", "p"],
    )
    def test_innocence_a_row_a_script_and_another_element_both_name_is_text(
        self, named_by: str
    ) -> None:
        page = _e29_with(
            _text_row("41", JS), _json_row("27", _element("script", {"children": "$41"})), named_by
        )
        assert JS in prr.visible_text(page)
        assert _holes(page) == 0

    def test_a_script_row_that_is_not_a_reference_does_not_hide_another_row(self) -> None:
        page = _e29_with(
            _text_row("41", JS),
            _text_row("42", "<p>Pengumuman 42</p>"),
            _json_row("27", _element("script", {"children": "$41", "x": "$42x"})),
        )
        text = prr.visible_text(page)
        assert JS not in text and "Pengumuman 42" in text

    def test_an_element_name_that_is_not_a_string_raises_nothing(self) -> None:
        events, holes = prr._json_events(json.dumps(["$", ["x"], None, {"children": "<p>a1</p>"}]))
        assert holes == 0 and ("text", "<p>a1</p>") in events


class TestLinearTagStripping:
    ALPHABET = ["<", ">", "!", "-", "a", " ", "\n", "<!--", "-->", "<>", "<!", "--", "x>", "<a"]

    def test_the_new_functions_equal_the_old_regexes_on_a_fuzz(self) -> None:
        rng = random.Random(20261216)
        for _ in range(20_000):
            text = "".join(rng.choice(self.ALPHABET) for _ in range(rng.randint(0, 40)))
            assert prr._strip_comments(text) == OLD_COMMENT.sub(" ", text), repr(text)
            assert prr._strip_tags(text) == OLD_TAG.sub(" ", text), repr(text)

    @pytest.mark.parametrize(
        "text",
        [
            "<!---->",
            "<!-->",
            "<!--->x-->",
            "a<!--b-->c<!--d",
            "<>",
            "<><a>",
            "a<b",
            "<<>>",
            "<a\n>",
        ],
    )
    def test_the_edges_equal_the_old_regexes(self, text: str) -> None:
        assert prr._strip_comments(text) == OLD_COMMENT.sub(" ", text)
        assert prr._strip_tags(text) == OLD_TAG.sub(" ", text)

    @pytest.mark.parametrize("piece", ["<!--", "<", "<!-- <", "<a "])
    def test_guilt_an_opener_never_closed_is_linear(self, piece: str) -> None:
        def page_of(size: int) -> str:
            block = piece * (size // len(piece))
            return _next_page(
                "e29_menu_only.html",
                _text_row("41", f"<p>{block}</p>"),
                _blocks_row({"a": f"<p>{block}</p>", "b": block}),
            )

        _assert_linear(page_of, 5_000)

    def test_innocence_the_text_of_a_page_with_comments_and_tags_is_unchanged(self) -> None:
        assert "comment" not in prr.visible_text(PAGE)
        assert prr.fingerprint(prr.visible_text(PAGE)) == MAIN_SSR_SHA


class TestARowWithoutAValidId:
    @pytest.mark.parametrize(
        "line",
        [
            '{"contentBlocks":{"a":"<p>x1</p>"}}',  # no id at all
            "zz:<p>Pengumuman</p>",  # not a hex id
            "123456789:<div>nine digits</div>",  # id too long
            'contentBlocks:{"a":1}',
            ":<ul><li>x</li></ul>",
        ],
        ids=["no-id", "not-hex", "too-long", "name", "empty-id"],
    )
    def test_guilt_a_line_with_no_valid_id_that_may_carry_body_is_a_hole(self, line: str) -> None:
        assert _holes(_e29_with(line)) == 1

    def test_guilt_a_text_row_of_the_wrong_length_leaves_a_line_that_is_a_hole(self) -> None:
        body = "<p>First paragraph</p><p>Second paragraph</p>"
        short = f"41:T{len('<p>First paragraph</p>'):x},{body}"
        page = _e29_with(short)
        assert _holes(page) == 1

    @pytest.mark.parametrize(
        "line", ["zz:plain words", "just words", "123456789:[1,2]", "X", '{"a":"<span>x</span>"}']
    )
    def test_innocence_other_lines_with_no_valid_id_stay_as_they_were(self, line: str) -> None:
        assert _holes(_e29_with(line)) == 0

    def test_a_last_line_with_no_id_and_no_newline_is_read_too(self) -> None:
        stream = "0:[1]\n<p>cut tail</p>"
        page = f"<html><script>self.__next_f.push([1,{json.dumps(stream)}])</script></html>"
        assert prr.flight_unreadable(page) == 1


class TestACutPageIsNeverComplete:
    def _flow_page(self, stream: str) -> str:
        return f"<html><script>self.__next_f.push([1,{json.dumps(stream)}])</script></html>"

    @pytest.mark.parametrize(
        "last", ['9:["$","x",null,{}]', '9:{"a":1}', "9:<h2>Masa tinggal</h2>"], ids=["a", "b", "c"]
    )
    def test_guilt_a_last_row_without_its_final_newline_is_a_hole(self, last: str) -> None:
        page = self._flow_page("0:[1]\n" + last)
        assert prr.flight_unreadable(page) == 1
        assert prr.flight_unreadable(self._flow_page("0:[1]\n" + last + "\n")) == 0

    def test_innocence_a_text_row_that_ends_the_flow_exactly_needs_no_newline(self) -> None:
        assert prr.flight_unreadable(self._flow_page("0:[1]\n" + _text_row("41", "<p>x</p>"))) == 0

    def test_a_row_without_a_newline_before_a_hole_is_counted_once(self) -> None:
        pieces = ["0:[1]\n9:[2]", None, "1:[3]\n"]
        assert prr._flight_texts(pieces) == ([], 0)

    def test_guilt_a_page_with_flight_data_that_does_not_end_with_html_is_a_hole(self) -> None:
        page = _e29_with(_text_row("41", "<p>x</p>"))
        assert prr.flight_unreadable(page) == 0
        cut = page[: page.rindex("</html>")]
        assert prr.flight_unreadable(cut) == 1
        assert prr.flight_unreadable(page[: len(page) - 20]) >= 1

    def test_guilt_the_cut_page_is_refused_by_the_receipt(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        page = _e29_with()
        assert _read(monkeypatch, tmp_path, E29, page)["key_phrase_found"] is True
        cut = _read(monkeypatch, tmp_path, E29, page[: page.rindex("</html>")])
        assert cut["key_phrase_found"] is False
        assert "unreadable flight data" in str(cut["body_missing"])

    @pytest.mark.parametrize("tail", ["</html>", "</html>\n", "</HTML>  \n\n", "</html >"])
    def test_innocence_the_closing_tag_in_any_case_with_whitespace_after_it(
        self, tail: str
    ) -> None:
        page = self._flow_page("0:[1]\n")[: -len("</html>")] + tail
        assert prr.flight_unreadable(page) == 0

    def test_innocence_a_page_without_flight_data_needs_no_closing_tag(self) -> None:
        assert prr.flight_unreadable("<p>plain page, no tag") == 0


class TestNoMapIsNotAHole:
    @pytest.mark.parametrize("blocks", [None, "$undefined"], ids=["null", "undefined"])
    def test_innocence_a_map_that_is_null_or_undefined_is_no_map(self, blocks: object) -> None:
        page = _e29_with(_blocks_row(blocks))
        assert prr.flight_unreadable(page) == 0
        assert prr.visible_text(page) == prr.visible_text(_e29_with())

    @pytest.mark.parametrize("blocks", ["$undefine", "undefined", "$u", 0, False, "$$undefined"])
    def test_guilt_any_other_value_that_is_not_a_map_is_still_a_hole(self, blocks: object) -> None:
        assert prr.flight_unreadable(_e29_with(_blocks_row(blocks))) >= 1


class TestTheGuards:
    def test_a_page_that_breaks_the_reader_is_not_proven_whole(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        page = _e29_with()
        assert prr.flight_unreadable(page) == 0

        def boom(*args: object) -> None:
            raise RuntimeError("reader bug")

        monkeypatch.setattr(prr, "_flight_texts", boom)
        assert prr.flight_unreadable(page) == 1

    def test_a_chunk_reader_that_breaks_is_one_hole_too(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def boom(*args: object) -> None:
            raise RuntimeError("reader bug")

        monkeypatch.setattr(prr, "_flight_chunks", boom)
        assert prr.flight_unreadable(_e29_with()) == 1

    def test_a_text_reader_that_breaks_leaves_the_server_text_and_raises_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def boom(*args: object) -> None:
            raise RuntimeError("reader bug")

        monkeypatch.setattr(prr, "_flight_texts", boom)
        assert "Jenis visa" not in prr.visible_text(_e29_with())


# --------------------------------------------------------------------------------------
# x-portal-rich-text + x-portal-title-fingerprint: every body block, one title per page.
# --------------------------------------------------------------------------------------


def _rich_row(*contents: object, row_id: str = "27") -> str:
    """The shape of the real pages: translation.content.content = [RichTextSection, ...]."""
    sections = [{"type": "RichTextSection", "props": {"content": c}} for c in contents]
    page = {"translation": {"content": {"root": {"props": {}}, "content": sections}}}
    return _json_row(row_id, ["$", "$L3e", None, {"pageContext": {"item": page}}])


def _meta(**props: object) -> list[object]:
    return _element("meta", props)


class TestRichTextIsABlock:
    @pytest.mark.parametrize(
        "block",
        [
            NOTICE,
            f"<strong>{NOTICE}</strong>",
            f"<blockquote>{NOTICE}</blockquote>",
            f"<a>{NOTICE}</a>",
        ],
        ids=["plain", "strong", "blockquote", "anchor"],
    )
    def test_guilt_a_second_section_with_no_body_tag_reaches_text_and_fingerprint(
        self, block: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        plain = _e29_with(_rich_row("$3f"))
        noticed = _e29_with(_rich_row("$3f", block))
        assert NOTICE not in prr.visible_text(plain)
        assert NOTICE in prr.visible_text(noticed)
        assert _holes(noticed) == 0
        first = _read(monkeypatch, tmp_path, E29, plain)
        second = _read(monkeypatch, tmp_path, E29, noticed)
        assert second["key_phrase_found"] is True
        assert first["visible_text_sha256"] != second["visible_text_sha256"]

    def test_the_real_shape_reads_the_body_row_once_in_its_place(self) -> None:
        text = prr.visible_text(_e29_with(_rich_row("$3f")))
        assert text.count("Jenis visa") == 1

    @pytest.mark.parametrize(
        "content", ["$99", "$undefinedx", "$L3f", 5, True, False, 1.5], ids=lambda c: repr(c)
    )
    def test_guilt_a_content_that_cannot_be_placed_is_a_hole(self, content: object) -> None:
        assert _holes(_e29_with(_rich_row(content))) >= 1

    def test_guilt_a_content_that_names_a_json_row_is_a_hole(self) -> None:
        assert _holes(_e29_with('44:["x"]', _rich_row("$44"))) == 1

    @pytest.mark.parametrize("content", [None, "$undefined"], ids=["null", "undefined"])
    def test_innocence_null_and_undefined_are_no_block(self, content: object) -> None:
        page = _e29_with(_rich_row(content))
        assert _holes(page) == 0
        assert prr.visible_text(page) == prr.visible_text(_e29_with())

    def test_innocence_a_content_that_is_a_list_or_a_map_is_structure_not_a_hole(self) -> None:
        page = _e29_with(
            _rich_row("$3f"), _json_row("28", ["$", "x", None, {"content": {"a": []}}])
        )
        assert _holes(page) == 0

    def test_a_content_list_of_plain_strings_is_structure_and_stays_a_declared_limit(self) -> None:
        page = _e29_with(_rich_row(["Plain words in a list"]))
        assert "Plain words in a list" not in prr.visible_text(page)
        assert _holes(page) == 0

    def test_a_dollar_dollar_content_is_the_string_with_one_dollar(self) -> None:
        assert "\n$5 per day" in prr.visible_text(_e29_with(_rich_row("$$5 per day")))

    def test_the_props_of_any_element_have_a_content_block(self) -> None:
        row = _json_row("27", ["$", "$L3e", None, {"content": NOTICE}])
        assert NOTICE in prr.visible_text(_e29_with(row))

    @pytest.mark.parametrize(
        "row",
        [
            _json_row("27", _meta(name="description", content=NOTICE)),
            _json_row("27", _meta(property="og:modified_time", content=NOTICE)),
            _json_row("27", {"metadata": [{"name": "description", "content": NOTICE}]}),
            _json_row("27", {"og": {"property": "og:title", "content": NOTICE}}),
        ],
        ids=["meta-name", "meta-property", "plain-dict-name", "plain-dict-property"],
    )
    def test_innocence_the_content_of_a_meta_is_not_a_block(self, row: str) -> None:
        page = _e29_with(row)
        assert NOTICE not in prr.visible_text(page)
        assert _holes(page) == 0

    def test_innocence_a_meta_with_a_number_is_not_a_hole(self) -> None:
        assert _holes(_e29_with(_json_row("27", _meta(name="x", content=5)))) == 0


class TestEveryReferenceResolves:
    @pytest.mark.parametrize(
        "row",
        [
            _json_row("27", ["$", "div", None, {"children": "$99"}]),
            _json_row("27", ["$", "div", None, {"children": ["x", "$99"]}]),
            _json_row("27", ["$", "script", None, {"children": "$99"}]),
            _json_row("27", ["$", "script", None, {"dangerouslySetInnerHTML": {"__html": "$99"}}]),
            _json_row("27", ["$", "div", None, {"dangerouslySetInnerHTML": {"__html": "$99"}}]),
            _json_row("27", {"site": "$99:props:context:tenant"}),
            _json_row("27", ["$", "script", None, {"children": "$99:props:x"}]),
        ],
        ids=["child", "children", "script-child", "script-html", "html", "path", "script-path"],
    )
    def test_guilt_a_reference_to_a_row_that_is_not_in_the_flow_is_a_hole(self, row: str) -> None:
        assert _holes(_e29_with(row)) == 1

    @pytest.mark.parametrize(
        "row",
        [
            _json_row("27", ["$", "div", None, {"children": "$44"}]),
            _json_row("27", ["$", "script", None, {"children": "$44"}]),
            _json_row("27", {"site": "$44:props:x"}),
            _json_row(
                "27", {"v": "$99", "error": "$98"}
            ),  # other keys: not a use that must resolve
        ],
        ids=["child", "script", "path", "other-keys"],
    )
    def test_innocence_references_that_resolve_or_are_not_content_are_no_hole(
        self, row: str
    ) -> None:
        assert _holes(_e29_with('44:["x"]', row)) == 0

    def test_guilt_a_path_reference_is_a_use_so_the_row_is_not_script_only(self) -> None:
        page = _e29_with(
            _text_row("41", JS),
            _json_row("27", _element("script", {"children": "$41"})),
            _json_row("28", {"site": "$41:props:x"}),
        )
        assert JS in prr.visible_text(page)

    def test_innocence_without_the_path_reference_the_script_row_stays_out(self) -> None:
        page = _e29_with(
            _text_row("41", JS), _json_row("27", _element("script", {"children": "$41"}))
        )
        assert JS not in prr.visible_text(page)


class TestAStrategyElementIsAScript:
    def test_guilt_an_element_with_a_strategy_prop_is_a_script(self) -> None:
        props = {"id": "ga-gtag-init", "strategy": "afterInteractive", "children": "$41"}
        page = _e29_with(_text_row("41", JS), _json_row("27", ["$", "$L24", "ga", props]))
        assert JS not in prr.visible_text(page)
        assert prr.visible_text(page) == prr.visible_text(_e29_with())
        assert _holes(page) == 0

    def test_guilt_the_inner_html_of_a_strategy_element_is_not_text(self) -> None:
        props = {
            "strategy": "lazyOnload",
            "dangerouslySetInnerHTML": {"__html": "<p>Not shown 2</p>"},
        }
        assert "Not shown 2" not in prr.visible_text(
            _e29_with(_json_row("27", ["$", "$L24", "a", props]))
        )

    def test_innocence_an_element_without_a_strategy_names_its_row_as_text(self) -> None:
        page = _e29_with(
            _text_row("41", JS), _json_row("27", ["$", "$L24", None, {"children": "$41"}])
        )
        assert JS in prr.visible_text(page)


class TestOneTitlePerPage:
    TITLE = "Visa Kerja Peneliti"

    def _with_title(self, title: str) -> str:
        page = _e29_with()
        old = re.search(r"<title[^>]*>.*?</title>", page, re.S)
        assert old is not None
        return page.replace(old.group(0), f"<title>{title}</title>", 1)

    def test_guilt_the_two_builds_give_one_text_and_one_fingerprint(self) -> None:
        front = prr.visible_text(self._with_title(f"Direktorat Jenderal Imigrasi - {self.TITLE}"))
        back = prr.visible_text(self._with_title(f"{self.TITLE} - Direktorat Jenderal Imigrasi"))
        assert front == back
        assert front.startswith(f"{self.TITLE} - Direktorat Jenderal Imigrasi\n")
        assert prr.fingerprint(front) == prr.fingerprint(back)

    def test_guilt_a_changed_x_still_changes_the_fingerprint(self) -> None:
        one = prr.visible_text(self._with_title(f"Direktorat Jenderal Imigrasi - {self.TITLE}"))
        two = prr.visible_text(self._with_title("Direktorat Jenderal Imigrasi - Visa Lain"))
        assert prr.fingerprint(one) != prr.fingerprint(two)

    @pytest.mark.parametrize(
        "title",
        [
            "Other site - Visa Kerja Peneliti",
            "Direktorat Jenderal Imigrasi",
            "Direktorat Jenderal Imigrasi - ",
            "Direktorat Jenderal Imigrasi -x",
            "direktorat jenderal imigrasi - Visa Kerja Peneliti",
            "Direktorat Jenderal Imigrasi  -  Visa Kerja Peneliti",
            "Visa Kerja Peneliti",
        ],
    )
    def test_innocence_any_other_title_stays_as_it_is(self, title: str) -> None:
        first = prr.visible_text(self._with_title(title)).split("\n")[0]
        assert first == " ".join(title.split())

    def test_the_title_keeps_its_entities_and_inner_spaces(self) -> None:
        text = prr.visible_text(
            self._with_title("Direktorat Jenderal Imigrasi - Izin &amp; Visa  Baru")
        )
        assert text.split("\n")[0] == "Izin & Visa Baru - Direktorat Jenderal Imigrasi"

    def test_innocence_a_page_of_the_old_site_is_untouched(self) -> None:
        page = "<html><title>Direktorat Jenderal Imigrasi - Old</title><p>x</p></html>"
        assert prr.visible_text(page).startswith("Direktorat Jenderal Imigrasi - Old")

    def test_innocence_the_saved_texts_and_the_fingerprint_function_do_not_change(self) -> None:
        saved = sorted((REPO / "research" / "visa").glob("**/text/*.txt"))
        assert len(saved) > 50
        for path in saved[:20]:
            body = path.read_text(encoding="utf-8")
            assert prr.visible_text(body) == body.rstrip("\n"), path.name
        assert prr.fingerprint("a") == hashlib.sha256(b"a").hexdigest()

    def test_a_title_that_never_closes_is_left_alone(self) -> None:
        page = _e29_with().replace("</title>", "", 1)
        assert isinstance(prr.visible_text(page), str)


class TestAmbiguousIdsAndACutId:
    def test_guilt_a_row_id_two_rows_claim_and_a_script_names_is_not_script_only(self) -> None:
        page = _e29_with(
            _text_row("41", "<p>First claim</p>"),
            _text_row("41", "<p>Second claim</p>"),
            _json_row("27", _element("script", {"children": "$41"})),
        )
        text = prr.visible_text(page)
        assert "First claim" in text and "Second claim" in text

    def test_innocence_one_row_a_script_names_stays_out(self) -> None:
        page = _e29_with(
            _text_row("41", "<p>Only claim</p>"),
            _json_row("27", _element("script", {"children": "$41"})),
        )
        assert "Only claim" not in prr.visible_text(page)

    @pytest.mark.parametrize("tail", ["2", "2a", "ab12cd", "  x"])
    def test_guilt_a_cut_inside_the_id_of_the_last_row_is_a_hole(self, tail: str) -> None:
        page = f"<html><script>self.__next_f.push([1,{json.dumps('0:[1]' + chr(10) + tail)}])</script></html>"
        assert prr.flight_unreadable(page) == 1

    @pytest.mark.parametrize("tail", ["", "\n", "  \n", "\n\n"])
    def test_innocence_a_flow_that_ends_after_its_newline_is_whole(self, tail: str) -> None:
        page = f"<html><script>self.__next_f.push([1,{json.dumps('0:[1]' + chr(10) + tail)}])</script></html>"
        assert prr.flight_unreadable(page) == 0


class TestTheEndOfThePage:
    def _page(self, tail: str) -> str:
        stream = "0:[1]\n"
        return f"<html><script>self.__next_f.push([1,{json.dumps(stream)}])</script>{tail}"

    def test_guilt_html_must_be_at_the_end_not_anywhere(self) -> None:
        assert prr.flight_unreadable(self._page("</html><p>and then the page goes on")) == 1
        assert prr.flight_unreadable(self._page("</html>")) == 0

    @pytest.mark.parametrize(
        "after",
        ["<!-- tail -->", "<script>x=1</script>", "<p>more</p>", "x"],
        ids=["comment", "script", "markup", "text"],
    )
    def test_the_choice_anything_after_closing_html_is_refused(self, after: str) -> None:
        assert prr.flight_unreadable(self._page("</html>" + after)) == 1
        assert prr.flight_unreadable(self._page("</html>  \n")) == 0

    def test_guilt_a_content_blocks_key_inside_a_script_is_not_text(self) -> None:
        for tag_props in (
            ("script", {"contentBlocks": {"a": "<p>Zzz block</p>"}}),
            ("$L24", {"strategy": "x", "contentBlocks": {"a": "<p>Zzz block</p>"}}),
        ):
            page = _e29_with(_json_row("27", _element(*tag_props)))
            assert "Zzz block" not in prr.visible_text(page)
            assert _holes(page) == 0

    def test_innocence_a_content_blocks_key_in_a_page_element_is_text(self) -> None:
        page = _e29_with(
            _json_row("27", _element("div", {"contentBlocks": {"a": "<p>Zzz block</p>"}}))
        )
        assert "Zzz block" in prr.visible_text(page)


class TestTheMessage:
    def test_a_refused_page_says_pieces_not_pushes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        receipt = _read(monkeypatch, tmp_path, E29, _e29_with(_rich_row("$99")))
        assert receipt["body_missing"] == "unreadable flight data: 1 piece(s) could not be read"
        assert "push(es)" not in json.dumps(receipt)
        assert str(receipt["error"]).startswith("body missing: unreadable flight data")


class TestTheWalkStaysLinear:
    @pytest.mark.parametrize(
        "element",
        [
            _meta(name="d", content="x"),
            ["$", "x", None, {"content": "<p>w</p>"}],
            {"site": "$27:props:x"},
            ["$", "x", None, {"children": "$27"}],
            ["$", "$L24", None, {"strategy": "s", "children": "$27"}],
        ],
        ids=["meta", "content", "paths", "children", "strategy"],
    )
    def test_many_of_each_shape(self, element: object) -> None:
        def page_of(n: int) -> str:
            return _next_page("e29_menu_only.html", _json_row("27", [element] * n))

        _assert_linear(page_of, 2_000)
        assert prr.flight_unreadable(page_of(100_000)) == 0

    def test_a_title_of_spaces(self) -> None:
        page = _e29_with()
        _assert_linear(lambda n: page.replace("<title>", "<title>" + " " * n + "X", 1), 5_000)
