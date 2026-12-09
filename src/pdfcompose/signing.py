"""
Applies a real, PDF-spec cryptographic digital signature (PAdES-B, via
pyHanko) to already-composed PDF bytes — the tamper-evidence layer beneath
the visual signature-image elements draw_element() already places on the
page (elements.py's `signature_image` category — a base64 PNG drawn like any
other graphic, not a PDF-spec signature at all). pyHanko's own validator
reports `intact: True` and `coverage: ENTIRE_FILE` on a signed document —
cryptographic proof the file hasn't changed since signing, covering every
byte, not just a page region.

Backed by a self-signed certificate (a document-level seal, not per-recipient
identity); it shows as unverified in PDF viewers. `validate_pdf_signature()`
on a self-signed cert correctly reports the signature itself as intact/valid
while flagging the certificate's trust chain as unverified
(`bottom_line: False`) — that's the expected tradeoff, not a bug. Swapping in
a CA-issued certificate needs only a different PKCS#12 file in
SigningConfig — no code change.

No RFC3161 timestamp authority call (PAdES-B, signing-time-only, not
PAdES-T): that would add an external network dependency for a benefit
(signature validity past cert expiry) not currently needed.
"""
import datetime
import io
import os
import threading
from dataclasses import dataclass, field

# pyHanko is imported lazily (inside the functions below) so that importing
# pdfcompose works without the optional `sign` extra installed.


class SigningError(Exception):
    """Raised when the signing certificate is missing/unreadable, pyHanko is
    not installed, or pyHanko itself fails to apply the signature — the
    composer maps this to a ComposeError."""


@dataclass
class SigningConfig:
    """Everything needed to apply a PAdES signature. No environment variables
    are read: the caller decides where the certificate comes from.

    Give the certificate either as a file path (`pfx_path`) or as raw PKCS#12
    bytes (`pfx_data`). A config can be shared across threads; the
    certificate is loaded once, on first use.
    """

    pfx_path: str | None = None
    pfx_data: bytes | None = None
    passphrase: str | None = None
    field_name: str = "Signature1"
    reason: str | None = "Document signed"
    location: str | None = None
    _signer: object | None = field(default=None, init=False, repr=False, compare=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False, compare=False)

    @classmethod
    def self_signed(
        cls,
        common_name: str = "pdfcompose signer",
        *,
        passphrase: str | None = None,
        **config_options,
    ) -> "SigningConfig":
        """A config backed by a freshly generated self-signed certificate, held
        in memory. Handy for tests and demos; PDF viewers show such
        signatures as unverified. `config_options` are the other fields
        (field_name, reason, location)."""
        pfx = generate_self_signed_cert(common_name, passphrase=passphrase)
        return cls(pfx_data=pfx, passphrase=passphrase, **config_options)

    def load_signer(self):
        """Returns the pyHanko signer, loading the PKCS#12 certificate once."""
        if self._signer is not None:
            return self._signer
        with self._lock:
            if self._signer is not None:
                return self._signer
            try:
                from pyhanko.sign import signers
            except ImportError as exc:
                raise SigningError(
                    "signing requires pyHanko: pip install 'pdfcompose[sign]'"
                ) from exc
            passphrase = self.passphrase.encode() if self.passphrase else None
            try:
                if self.pfx_data is not None:
                    signer = signers.SimpleSigner.load_pkcs12_data(
                        pkcs12_bytes=self.pfx_data, other_certs=[], passphrase=passphrase
                    )
                elif self.pfx_path and os.path.exists(self.pfx_path):
                    signer = signers.SimpleSigner.load_pkcs12(
                        pfx_file=self.pfx_path, passphrase=passphrase
                    )
                else:
                    raise SigningError(f"signing certificate not found (pfx_path={self.pfx_path!r})")
            except SigningError:
                raise
            except Exception as exc:
                raise SigningError(f"could not load signing certificate: {exc}") from exc
            if signer is None:
                # pyHanko logs (rather than raises) on a wrong passphrase or corrupt
                # PKCS#12 data - the loader returns None instead. Left unchecked,
                # that None flows into sign_pdf() and fails later with a confusing
                # AttributeError instead of the clear SigningError this is meant to be.
                raise SigningError(
                    "could not load signing certificate: invalid passphrase or corrupt "
                    "PKCS#12 data"
                )
            self._signer = signer
            return signer


def sign_pdf(pdf_bytes: bytes, config: SigningConfig) -> bytes:
    """Applies an invisible (no appearance widget) signature covering the
    entire document. Invisible by design: the page's own visual signature/
    initial/stamp elements already show who signed what; this signature is
    the tamper-evidence layer underneath, not a second visible mark."""
    signer = config.load_signer()
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.sign import signers

    try:
        # strict=False: PyMuPDF's tobytes(garbage=4, ...) output uses a
        # generation-number convention pyHanko's default strict xref reader
        # rejects outright (PdfStrictReadError:
        # "Illegal generation 65536 for object ID 0" on every
        # composed PDF, not just malformed ones). The PDF
        # itself is well-formed for every other reader (Acrobat, browsers,
        # PyMuPDF itself) - this is pyHanko being stricter than the spec
        # requires, not a real defect in the composed file. Also covers
        # genuinely corrupt input bytes reaching the reader construction
        # itself, not just the sign_pdf() call below.
        writer = IncrementalPdfFileWriter(io.BytesIO(pdf_bytes), strict=False)
        metadata = signers.PdfSignatureMetadata(
            field_name=config.field_name,
            reason=config.reason,
            location=config.location,
        )
        output = signers.sign_pdf(writer, metadata, signer=signer)
    except Exception as exc:
        raise SigningError(f"pyhanko sign_pdf failed: {exc}") from exc
    return output.getvalue()


def generate_self_signed_cert(
    common_name: str = "pdfcompose signer",
    *,
    passphrase: str | None = None,
    days: int = 365,
    key_size: int = 2048,
    organization: str | None = None,
    path: str | os.PathLike | None = None,
) -> bytes:
    """Creates a self-signed signing certificate and returns it as PKCS#12 bytes.

    The certificate is valid for `days` from now, with an RSA key of
    `key_size` bits. Pass `passphrase` to encrypt the private key. With `path`
    the bytes are also written to that file, readable only by the owner (a
    file that already exists is not overwritten).

    A self-signed certificate proves the document is unchanged since signing
    but not who signed it: PDF viewers show it as "unverified". For a signature
    viewers trust, use a certificate from a recognized authority instead.
    Needs the `sign` extra (the cryptography package).
    """
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.hazmat.primitives.serialization import pkcs12
        from cryptography.x509.oid import NameOID
    except ImportError as exc:
        raise SigningError(
            "generating a certificate requires cryptography: pip install 'pdfcompose[sign]'"
        ) from exc
    if days < 1:
        raise ValueError("days must be at least 1")
    if key_size < 2048:
        raise ValueError("key_size must be at least 2048")

    key = rsa.generate_private_key(public_exponent=65537, key_size=key_size)
    attributes = [x509.NameAttribute(NameOID.COMMON_NAME, common_name)]
    if organization:
        attributes.append(x509.NameAttribute(NameOID.ORGANIZATION_NAME, organization))
    name = x509.Name(attributes)
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=days))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True, content_commitment=True, key_encipherment=False,
                data_encipherment=False, key_agreement=False, key_cert_sign=False,
                crl_sign=False, encipher_only=False, decipher_only=False,
            ),
            critical=True,
        )
        .sign(key, hashes.SHA256())
    )
    encryption = (
        serialization.BestAvailableEncryption(passphrase.encode())
        if passphrase
        else serialization.NoEncryption()
    )
    pfx = pkcs12.serialize_key_and_certificates(
        name=common_name.encode()[:60], key=key, cert=cert, cas=None, encryption_algorithm=encryption
    )
    if path is not None:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(pfx)
    return pfx
