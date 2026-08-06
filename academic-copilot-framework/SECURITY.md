# Security Policy

## Supported Versions

Only the latest release candidate line is supported for security fixes.

| Version | Supported |
|---------|-----------|
| v1.0.0-rc1 (latest) | Supported |
| v0.7.x and earlier | Not supported |

## Reporting a Vulnerability

Please **do not** open a public issue for security problems.

1. Email the maintainers at
   `security@example.invalid` (replace with the real address before
   release) with the subject `[ADE-SEC] <summary>`.
2. Include:
   - affected version
   - component (compiler / knowledge / rule / decision / audit /
     matcher / api)
   - a minimal reproduction (input data + expected vs actual)
   - impact assessment
3. You will receive an acknowledgement within 72 hours, and a fix
   plan / timeline within 5 business days.
4. We ask for 90 days of coordinated disclosure before public release.

## Security Model

- **No PII storage**: student profiles store only deterministic hashes
  of student ids; raw ids are rejected (ADR-0027).
- **Deterministic runtime**: no untrusted input reaches the decision
  path without schema validation; decisions are pure functions over
  repository domain objects (ADR-0026).
- **Repository boundary**: only knowledge/ and rule/ may access data;
  domain layers consume domain objects (see
  `docs/audit/repository-boundary-audit.md`).

## Reporting Channels

- Private email (see above)
- GitHub Security Advisories (after enabling)

## Disclosure Policy

Vulnerabilities are disclosed after a fix is available, with a CVE
assigned when applicable.
