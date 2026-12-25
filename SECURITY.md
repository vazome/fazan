# Security policy

## Reporting a vulnerability

Report security issues privately through GitHub's [private vulnerability reporting](https://github.com/vazome/fazan/security/advisories/new) page for this repository. Do not open a public issue for an unpatched vulnerability.

Include:
- what happens and which command or file is affected
- steps to reproduce, using invented facts rather than real private cases

## Scope

Security-relevant areas in Fazan include:
- TLS certificate verification and host trust boundaries (`fazan/_http.py`, `fazan/certs/`)
- credential handling (API keys and passwords are read from environment variables only and never printed or saved)
- handling of untrusted fetched documents (HTML, XML, JSON, PDF) and path handling when saving case files
- quotation, date, deadline, and second-reader checks (`fazan/evidence.py`, `fazan/doubts.py`, `fazan/review.py`)
