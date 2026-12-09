"""Covers the claims pdfcompose/signing.py's docstring makes about sign_pdf() —
intact/ENTIRE_FILE coverage on a valid PFX, and SigningError for every way
the cert can be missing/unreadable or signing can otherwise fail. Uses a
fresh, ephemeral self-signed cert/PKCS12 generated per test run (via
`cryptography`, already a transitive dependency of pyhanko) rather than a
committed fixture file or the dev-only cert scripts/gen_dev_signing_cert.py
writes — keeps this suite fully self-contained.
"""
import datetime
import io
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import _FakeHttpClient, _manifest, _valid_pdf_bytes
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.sign import signers
from pyhanko.sign.validation import validate_pdf_signature

from pdfcompose import composer as pdf_compose_mod
from pdfcompose import signing
from pdfcompose.composer import compose_document
from pdfcompose.signing import SigningConfig

_PASSPHRASE = b"test-only-passphrase"


def _make_pfx(path: str, passphrase: bytes = _PASSPHRASE) -> None:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test Signer")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=365))
        .sign(key, hashes.SHA256())
    )
    pfx_bytes = pkcs12.serialize_key_and_certificates(
        name=b"test-signer",
        key=key,
        cert=cert,
        cas=None,
        encryption_algorithm=serialization.BestAvailableEncryption(passphrase),
    )
    with open(path, "wb") as f:
        f.write(pfx_bytes)


@pytest.fixture
def valid_pfx_path(tmp_path):
    path = str(tmp_path / "signer.pfx")
    _make_pfx(path)
    return path


def _config(path: str, passphrase: str = "", **kwargs) -> SigningConfig:
    return SigningConfig(pfx_path=path, passphrase=passphrase or None, **kwargs)


def test_sign_pdf_produces_an_intact_entire_file_signature(valid_pfx_path):
    config = _config(valid_pfx_path, _PASSPHRASE.decode())

    signed_bytes = signing.sign_pdf(_valid_pdf_bytes(), config)

    # strict=False for the same reason sign_pdf() itself uses it — PyMuPDF's
    # tobytes(garbage=4, ...) output uses a generation-number convention
    # pyhanko's default strict reader rejects.
    reader = PdfFileReader(io.BytesIO(signed_bytes), strict=False)
    assert len(reader.embedded_signatures) == 1
    status = validate_pdf_signature(reader.embedded_signatures[0])
    assert status.intact is True
    assert str(status.coverage) == "SignatureCoverageLevel.ENTIRE_FILE"


def test_default_field_name_and_reason(valid_pfx_path):
    config = _config(valid_pfx_path, _PASSPHRASE.decode())

    signed_bytes = signing.sign_pdf(_valid_pdf_bytes(), config)

    sig = PdfFileReader(io.BytesIO(signed_bytes), strict=False).embedded_signatures[0]
    assert sig.field_name == "Signature1"
    assert str(sig.sig_object["/Reason"]) == "Document signed"


def test_field_name_reason_and_location_are_configurable(valid_pfx_path):
    config = _config(
        valid_pfx_path, _PASSPHRASE.decode(),
        field_name="ApproverSig", reason="Approved", location="London",
    )

    signed_bytes = signing.sign_pdf(_valid_pdf_bytes(), config)

    sig = PdfFileReader(io.BytesIO(signed_bytes), strict=False).embedded_signatures[0]
    assert sig.field_name == "ApproverSig"
    assert str(sig.sig_object["/Reason"]) == "Approved"
    assert str(sig.sig_object["/Location"]) == "London"


def test_certificate_can_be_given_as_bytes(valid_pfx_path):
    with open(valid_pfx_path, "rb") as f:
        config = SigningConfig(pfx_data=f.read(), passphrase=_PASSPHRASE.decode())

    signed_bytes = signing.sign_pdf(_valid_pdf_bytes(), config)

    assert len(PdfFileReader(io.BytesIO(signed_bytes), strict=False).embedded_signatures) == 1


def test_missing_pfx_path_raises_signing_error():
    with pytest.raises(signing.SigningError, match="not found"):
        signing.sign_pdf(_valid_pdf_bytes(), _config("/nonexistent/path/signer.pfx"))


def test_unset_pfx_path_raises_signing_error():
    with pytest.raises(signing.SigningError, match="not found"):
        signing.sign_pdf(_valid_pdf_bytes(), SigningConfig())


def test_wrong_passphrase_raises_signing_error(valid_pfx_path):
    config = _config(valid_pfx_path, "the-wrong-passphrase")

    with pytest.raises(signing.SigningError, match="invalid passphrase|could not load"):
        signing.sign_pdf(_valid_pdf_bytes(), config)


def test_corrupt_pfx_file_raises_signing_error(tmp_path):
    bad_path = tmp_path / "not-a-real-pfx.pfx"
    bad_path.write_bytes(b"this is not PKCS#12 data")

    with pytest.raises(signing.SigningError, match="could not load"):
        signing.sign_pdf(_valid_pdf_bytes(), _config(str(bad_path)))


def test_signing_an_already_corrupt_pdf_raises_signing_error(valid_pfx_path):
    config = _config(valid_pfx_path, _PASSPHRASE.decode())

    with pytest.raises(signing.SigningError):
        signing.sign_pdf(b"not a pdf at all", config)


def test_compose_document_maps_signing_error_to_compose_error(monkeypatch):
    # SigningError raised inside compose_document()
    # (manifest.apply_digital_signature=True) must surface as ComposeError,
    # not leak out as a bare SigningError/exception — callers only need to
    # catch ComposeError.
    monkeypatch.setattr(
        pdf_compose_mod,
        "sign_pdf",
        lambda pdf_bytes, config: (_ for _ in ()).throw(signing.SigningError("boom")),
    )

    manifest = _manifest([], apply_digital_signature=True)
    client = _FakeHttpClient({"pdf://source": _valid_pdf_bytes()})

    with pytest.raises(pdf_compose_mod.ComposeError, match="digital signature failed"):
        compose_document(manifest, client, signing=SigningConfig(pfx_path="unused"))


def test_signature_requested_without_config_is_a_compose_error():
    manifest = _manifest([], apply_digital_signature=True)
    client = _FakeHttpClient({"pdf://source": _valid_pdf_bytes()})

    with pytest.raises(pdf_compose_mod.ComposeError, match="no SigningConfig"):
        compose_document(manifest, client)


def test_compose_document_signs_when_requested(valid_pfx_path):
    config = _config(valid_pfx_path, _PASSPHRASE.decode())

    manifest = _manifest([], apply_digital_signature=True)
    client = _FakeHttpClient({"pdf://source": _valid_pdf_bytes()})

    pdf_bytes, _, _ = compose_document(manifest, client, signing=config)

    reader = PdfFileReader(io.BytesIO(pdf_bytes), strict=False)
    assert len(reader.embedded_signatures) == 1


def test_load_signer_constructs_only_once_under_concurrent_calls(monkeypatch, valid_pfx_path):
    # load_signer() may be raced by several worker threads calling
    # sign_pdf() concurrently. A slow fake load_pkcs12() widens the race window so this test fails
    # reliably if the lock is ever removed, rather than only occasionally.
    config = _config(valid_pfx_path, _PASSPHRASE.decode())
    real_load_pkcs12 = signers.SimpleSigner.load_pkcs12
    construction_count = []

    def _slow_load_pkcs12(pfx_file, passphrase=None, **kwargs):
        time.sleep(0.05)
        signer = real_load_pkcs12(pfx_file=pfx_file, passphrase=passphrase, **kwargs)
        construction_count.append(1)
        return signer

    monkeypatch.setattr(signers.SimpleSigner, "load_pkcs12", _slow_load_pkcs12)
    barrier = threading.Barrier(8)

    def _call(_):
        barrier.wait()
        return config.load_signer()

    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(_call, range(8)))

    assert len(construction_count) == 1
    assert len({id(r) for r in results}) == 1


# ---------- generate_self_signed_cert ----------

def test_generated_certificate_signs_a_pdf_that_validates_as_intact():
    config = SigningConfig.self_signed("Test Org Signer", passphrase="pw")

    signed = signing.sign_pdf(_valid_pdf_bytes(), config)

    sig = PdfFileReader(io.BytesIO(signed), strict=False).embedded_signatures[0]
    status = validate_pdf_signature(sig)
    assert status.intact is True
    assert status.bottom_line is False  # self-signed: trust chain unverified
    assert "Test Org Signer" in sig.signer_cert.subject.human_friendly


def test_generated_certificate_without_a_passphrase_works():
    pfx = signing.generate_self_signed_cert("No Pass")

    signed = signing.sign_pdf(_valid_pdf_bytes(), SigningConfig(pfx_data=pfx))

    assert len(PdfFileReader(io.BytesIO(signed), strict=False).embedded_signatures) == 1


def test_generated_certificate_validity_and_organization():
    from cryptography.hazmat.primitives.serialization import pkcs12

    pfx = signing.generate_self_signed_cert("Org Signer", organization="Example Org", days=30)

    _, cert, _ = pkcs12.load_key_and_certificates(pfx, None)
    days = (cert.not_valid_after_utc - cert.not_valid_before_utc).days
    assert days in (29, 30)
    assert "Example Org" in cert.subject.rfc4514_string()


def test_generated_certificate_can_be_written_with_private_permissions(tmp_path):
    path = tmp_path / "dev.pfx"

    pfx = signing.generate_self_signed_cert("Dev", passphrase="pw", path=path)

    assert path.read_bytes() == pfx
    assert (path.stat().st_mode & 0o777) == 0o600
    signed = signing.sign_pdf(_valid_pdf_bytes(), SigningConfig(pfx_path=str(path), passphrase="pw"))
    assert len(PdfFileReader(io.BytesIO(signed), strict=False).embedded_signatures) == 1


def test_generating_does_not_overwrite_an_existing_file(tmp_path):
    path = tmp_path / "dev.pfx"
    path.write_bytes(b"keep me")

    with pytest.raises(FileExistsError):
        signing.generate_self_signed_cert("Dev", path=path)

    assert path.read_bytes() == b"keep me"


def test_generate_rejects_weak_or_empty_settings():
    with pytest.raises(ValueError, match="key_size"):
        signing.generate_self_signed_cert("X", key_size=1024)
    with pytest.raises(ValueError, match="days"):
        signing.generate_self_signed_cert("X", days=0)
