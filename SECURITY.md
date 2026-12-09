# Security Policy

## Scope

This policy covers security vulnerabilities in `med-autoscience` (`gaofeng21cn/med-autoscience` — International SCI medical research & manuscript foundry).

## Supported Versions

Security fixes are applied on the active default branch (`main`) and released forward through the latest tagged version.

## Credential & Data Boundary

- Never commit API keys, OAuth client secrets, cookies, session databases, SSH/TLS private keys, or personal host identifiers to this repository or attach them to public Issues / Pull Requests.
- Runtime credentials and user data must remain in local OS credential stores, gitignored user state directories, or encrypted deployment secret managers.

## Reporting a Vulnerability

Please **do not** open a public GitHub Issue for undisclosed security vulnerabilities.

Instead, report suspected vulnerabilities privately via **GitHub Security Advisories**:

- [https://github.com/gaofeng21cn/med-autoscience/security/advisories/new](https://github.com/gaofeng21cn/med-autoscience/security/advisories/new)

Include affected versions/commits, reproduction steps, and potential impact. Maintainers review private advisories promptly and coordinate remediation before disclosure.
