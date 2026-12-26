# Security policy

Security fixes target the latest release and the main branch. Applications
that bundle older copies may need a separate update.

## Reporting a vulnerability

[Send a private vulnerability report](https://github.com/dzerik/salute-mapper/security/advisories/new).
Include the affected release, Python and dependency versions, operating system,
impact and a minimal reproduction with synthetic data. If the private form is
unavailable, request a private contact channel from the maintainer without
disclosing details. Coordinate disclosure after the fix has been verified.

Remove tokens, PINs, QR codes, cookies, authorization headers, private device
addresses and signed URLs from reports. Revoke exposed credentials at the
issuer even if you have already removed the file or message.

## Checks

The project uses CodeQL, Dependabot and dependency audits. These checks cover
the library and its build and test dependencies. For vulnerabilities in a
third-party service or device, contact its vendor directly.
