# Digital signatures

`pdfcompose` can apply a PAdES-B digital signature (through [pyHanko](https://github.com/MatthiasValvekens/pyHanko))
to a finished PDF. It needs the `[sign]` extra; see [install](../getting-started.md#1-install). Importing `pdfcompose` works without it;
only signing and certificate generation need it.

## What a signature gives you, and what it does not

A signature seals the whole file. If a single byte changes afterwards, a validator reports the document as modified.

It does **not**, by itself:

- prove who signed. That depends on the certificate. A self-signed certificate says nothing about identity, and PDF
  viewers (Acrobat, for example) show it as *unverified*. Use a certificate from a recognized authority when readers
  need to trust the signer.
- add a trusted timestamp. The signature carries the signing time claimed by the signer (PAdES-B), with no
  timestamp-authority call, so validity after the certificate expires is not covered.
- provide a signing workflow, identity checks or an audit trail. This library produces signed files; collecting
  signatures from people is up to your application.

The signature image you draw with `composer.signature(...)` is only a picture on the page. The cryptographic
signature is a separate, invisible layer applied by `build_signed()` or `sign_pdf()`.

## Create a certificate for development

```python
from pdfcompose import generate_self_signed_cert

pfx = generate_self_signed_cert("Demo signer", passphrase="change-me", path="demo-signer.pfx")
```

The result is PKCS#12 bytes. With `path`, the file is also written readable by its owner only, and an existing file
is never overwritten. `SigningConfig.self_signed()` makes an in-memory certificate for tests.

## Sign a PDF

```python
from pdfcompose import PdfComposer, SigningConfig

config = SigningConfig(
    pfx_path="demo-signer.pfx",       # or pfx_data=<bytes>
    passphrase="change-me",
    field_name="Signature1",
    reason="Approved",
    location="London",
)
signed = PdfComposer().add_pdf("contract.pdf").build_signed(config)
open("signed.pdf", "wb").write(signed)
```

To sign bytes you already have: `from pdfcompose.signing import sign_pdf` and `sign_pdf(pdf_bytes, config)`.

A `SigningConfig` loads its certificate on first use and can be shared between threads. Problems (missing file, wrong
passphrase, corrupt certificate, missing extra) raise `SigningError`.

Do not commit certificates or passphrases. Load them from wherever your application keeps secrets and pass them in.
The library never reads environment variables.

## Checking a signature

Open the file in a PDF viewer, or validate it with pyHanko (`pyhanko.sign.validation`). Expect "signature is intact,
signer not trusted" for a self-signed certificate.
