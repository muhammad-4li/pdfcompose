# Help

Common errors and questions. If yours isn't here,
[open an issue](https://github.com/muhammad-4li/pdfcompose/issues/new/choose).

## Errors

Errors about files, pages and limits are subclasses of `PdfError`, so `except PdfError` catches them together.

| Error | Why it happens | What to do |
|---|---|---|
| `PdfPasswordRequired` | The PDF is protected | Pass `password="..."` |
| `PdfWrongPassword` | The password doesn't open it | Ask for the right one |
| `PdfCorruptError` | The file isn't a readable PDF or image, even after repair | Open it in a viewer to check it |
| `PdfPageSelectionError` | The page doesn't exist, or you placed an element before adding pages | Call `add_pdf()` or `add_image()` first; pages start at 1 |
| `PdfLimitError` | The rendered image would be too large | Lower `dpi`, use `width_px`, or raise `max_pixels` |
| `ComposeError`: *characters this engine cannot render* | The font doesn't have those characters | See [languages](#which-languages-work) |
| `ComposeError`: *digital signature failed* | The certificate is missing, or its passphrase is wrong | Check `pfx_path` and `passphrase` |
| `ComposeTimeoutError` | The job ran longer than `hard_timeout_seconds` | Raise the limit in `ComposeOptions`, or split the job |
| `DisallowedUrlError` | A manifest URL isn't on your allowlist | Add the host to `allowed_asset_hosts` |
| `ValidationError` (Pydantic) | Unknown element type or font family | See `list_elements()` and `list_fonts()` |
| `SigningError`: *requires pyHanko* | The signing extra isn't installed | [Install](getting-started.md#1-install) with `[sign]` |

## Composing

### Something is missing from my PDF

Use `compose()` instead of `build()` and look at `result.skipped`. It lists elements that couldn't be drawn, usually
because of a broken image.

### My text runs over other content

Text wraps to the width of its box but is never cut off or shrunk. Make the box taller or the font smaller.

### My element is in the wrong place

Positions start at the **top-left** corner. `Position.pt` uses points (72 per inch) and `Position.px` uses CSS pixels
(96 per inch). If you are converting from a page shown in a browser, percent is the easiest:
`Position.pct(100 * x / page_width, 100 * y / page_height, ...)`.

### How do I add an email, date or number?

Use `text`. On a finished PDF they are all text; check the value in your own form first.

### Which languages work?

The included fonts cover Latin, Cyrillic and Greek. Text in other scripts is refused instead of being drawn wrongly.
Arabic and Hebrew are not supported.

### Does it create fillable form fields?

No. Elements become part of the page, so the person who receives the PDF can't edit them as form fields.

### Why did my file get bigger?

Each font style you use is stored in the PDF, which adds a few hundred kilobytes per style. Using fewer fonts and styles
keeps files smaller.

## Signing

### The viewer says the signer is not verified

That is expected with a self-signed certificate. The signature still shows whether the file was changed. For a signer
name that viewers trust, use a certificate from a recognized authority. More in [digital signatures](guides/signing.md).

### What is the difference between `signature()` and `build_signed()`?

`signature()` puts a *picture* of a signature on the page. `build_signed()` adds an invisible digital seal to the whole
file. Many documents use both.

### Can I change a signed PDF?

Any change breaks the seal. Place every element first, and sign last.

### Is it legally binding?

That depends on your country, your certificate and how you identify signers. This library makes the file; it doesn't
check who is signing. Ask a lawyer about your case.

## Project

### Can I use it in a closed-source product?

The license is AGPL-3.0. If you distribute your program or offer it over a network with this library inside, you have to
offer its source code under the AGPL. Calling a separate
[pdfcompose-service](https://github.com/muhammad-4li/pdfcompose-service) over HTTP does not put your program under the
AGPL. This is a summary, not legal advice.

### Are my files sent anywhere?

No. Everything runs on your machine. The network is used only for URLs you put in a manifest, and to download the model
the first time you use field detection.

### Can it remove a password I don't know?

No. You need the password.
