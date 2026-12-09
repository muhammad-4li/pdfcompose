# Security policy

## Supported versions

Security fixes go into the latest released minor version.

## Reporting a vulnerability

Please do not open a public issue for a security problem. Use GitHub's private reporting: on the repository's
**Security** tab choose **Report a vulnerability**. Include:

- the version and Python and PyMuPDF versions,
- a description of the problem and its impact,
- a minimal input or code sample that reproduces it (generate the PDF; do not send real documents).

We aim to acknowledge a report within a week and to tell you what we plan to do about it. When a fix ships, we
credit you in the changelog unless you prefer not to be named.

## In scope

- Bypasses of the protections described in [docs/guides/security.md](docs/guides/security.md): the asset-host
  allowlist, size and time limits, JavaScript and attachment removal.
- A way to make `pdfcompose` write or read files, or send requests, that the caller did not ask for.
- Signatures that validate when they should not, or key material that is leaked or written with loose permissions.
- Crashes or unbounded resource use triggered by a crafted PDF or manifest, when a documented limit should have
  stopped it.

## Out of scope

- Vulnerabilities in PyMuPDF, Pillow, pyHanko or other dependencies. Report those upstream; we will update our
  requirements when a fixed version exists.
- Self-signed certificates showing as unverified. That is expected; see the signing guide.
- Leaving `allowed_asset_hosts` empty and then fetching attacker-supplied URLs. Empty means unrestricted by design.
