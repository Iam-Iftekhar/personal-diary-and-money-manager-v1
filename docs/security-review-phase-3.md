# Security review — Phase 3 (auth, MFA, accounts)

Date: 28 November 2026 · Scope: `/api/v1/auth/*`, `/api/v1/me/*`, the guards in
`app/api/deps.py`, and the sign-in / settings screens.

## What was checked

| Area | Check | Result |
| --- | --- | --- |
| Passwords | Argon2id hashes, dummy verification for unknown addresses, rehash on sign-in | pass |
| Session tokens | 32 random bytes, stored only as SHA-256, HttpOnly + SameSite=Lax + Path=/, absolute 14-day expiry | pass |
| Sign-in oracle | Unknown address and wrong password answer identically (`invalid_credentials`) | pass |
| Rate limits | 5 failures / 15 min per address+IP → 429 with `Retry-After`; MFA attempts share the bucket; challenge exhausted after 5 | pass |
| CSRF | Cookie/header pair required on every mutation; foreign `Origin` refused | pass |
| MFA | Challenge single-use, 5-minute expiry, 5 attempts; TOTP replay inside a step refused via `last_totp_step`; ±1 step drift | pass |
| Recovery codes | 10 codes, SHA-256 only, single use, replaced as a set | pass |
| Step-up | `reauthenticated_at` within 5 minutes for MFA disable, recovery-code rotation and account deletion; password change stamps it | pass |
| Suspension | Rejected on every request, not only at sign-in | pass |
| Admin | `require_admin` refuses a session without `second_factor_at`; admins cannot disable MFA | pass |
| Reset tokens | Single use, one hour, all sessions revoked on use; identical answer for unknown addresses | pass |
| Secrets at rest | TOTP seeds encrypted with AES-GCM under HKDF-SHA256(`SECRET_KEY`); a database dump alone cannot mint codes | pass |
| Audit | Sign-in success/failure, challenge, MFA on/off, password change/reset, session revocation, account deletion; no passwords, codes, tokens or cookies in metadata | pass |
| Tenant isolation | Session ids are scoped to the caller (foreign id → 404); starter data is created per account | pass for the identity surface |

Automated coverage: 67 tests, including the auth, MFA and account suites named in
the architecture plan. `ruff` and `mypy --strict` are clean.

## Findings

| # | Severity | Finding | State |
| --- | --- | --- | --- |
| 1 | medium | The failure limiter is in-process, so several workers would each get their own budget | open, documented in the README; shared store when the deployment needs it |
| 2 | medium | Password reset has no delivery channel; the link is logged | open by scope — Phase 9 |
| 3 | low | Settings list session times in the browser locale rather than the account timezone | open, cosmetic |
| 4 | low | `?theme=` names an appearance in a link; it no longer overwrites the stored preference | fixed |
| 5 | low | Centered dialog inherited full-height sizing from the sheet | fixed |
| 6 | low | Hint and error text were not linked to their control (`aria-describedby`) | fixed |

No open high or critical finding. Findings 1 and 2 are scope/deployment facts
with compensating controls (single worker; reset links only reachable from the
server log), not defects in the code as written.
