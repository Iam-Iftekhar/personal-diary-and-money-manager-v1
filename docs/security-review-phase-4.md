# Security review — phases 3 and 4

Two passes are recorded here: a fresh-eyes review of the Phase 3 identity code
that Phase 4 builds on, and the Phase 4 review of the diary and media surface.

**Result: no open high or critical finding.** Two defects found in the Phase 3
pass were fixed and covered by tests.

## Phase 3, reviewed fresh

| # | Finding | Severity | Status |
| --- | --- | --- | --- |
| 1 | A suspended account could finish a sign-in that began while it was active. `verify_mfa` checked the challenge but not `users.status`, so a valid code issued a session; the session then died at the next request. | Medium | **Fixed.** `verify_mfa` refuses a non-active user with `account_inactive` and audits the attempt. Test: `test_a_suspended_account_cannot_finish_a_challenge`. |
| 2 | Password-reset links stayed usable for the full hour. Requesting a second link, changing the password or completing a reset left earlier unused tokens valid. | Medium | **Fixed.** Requesting a link invalidates prior unused tokens; change and reset do the same, so only the newest link works. Test: `test_requesting_a_new_reset_link_invalidates_the_old_one`. |
| 3 | The failure limiter is in-process, so more than one worker would weaken it. | Medium by deployment scope | Accepted and recorded in the README. The shipped run is single-worker; the interface is ready for a shared store. |
| 4 | `verify_csrf` accepts a mutation with no `Origin` header when cookie and header match. | Low | Accepted. The double-submit token is still required; non-browser clients legitimately omit `Origin`. |
| 5 | An MFA challenge is not bound to the IP that requested it, although `ip_hash` is stored. | Low | Accepted. The token is 256-bit, single-use, five minutes, capped at five attempts and rate limited. |
| 6 | Reset links are delivered by the server log, not mail. | Low (development) | Accepted and documented; delivery is Phase 9. The link is single-use and one hour. |
| 7 | `POST /auth/logout` with an expired session answers 401 and leaves the stale cookie in place. | Low | Accepted. The browser's session state is cleared by the interface and the cookie is inert. |
| 8 | Re-running enrolment while `mfa_state = pending` replaces the pending secret. | Low | Accepted. The account is not yet protected by that factor and a fresh QR is returned; no session or privilege is gained. |

Checked and found sound: Argon2id hashing and the dummy verify on unknown
accounts; opaque 256-bit tokens stored only as SHA-256 digests; TOTP seeds
encrypted with AES-GCM under HKDF(SECRET_KEY); TOTP step monotonicity (no replay
inside a window); recovery codes hashed, single use, replaced as a set;
administrators cannot disable MFA; admin sessions need a presented factor;
step-up expiry; session revocation on password change and reset; suspension
enforced on every request, not just sign-in; CSRF on every mutation; tenant
filters on all account queries.

## Phase 4 — diary and media

| # | Control | Where |
| --- | --- | --- |
| 1 | Server-side document sanitiser mirrors the editor schema. Unknown node types and marks are dropped; headings clamp to 1–3; links must be http, https or mailto; node count, depth and text length are bounded. | `app/services/diary.py` |
| 2 | Image nodes may only reference `media_assets` owned by the caller. The sanitiser receives the owned id set and drops anything else, so a crafted document cannot show another tenant's photograph. | `sanitise_document`, `_owned_assets` |
| 3 | `diary_entry_media` is rewritten from the document inside the same transaction whenever a save changes the document, and the composite FK `(asset_id, user_id)` makes cross-tenant references impossible at the database. | `replace_media_links` |
| 4 | Uploads are identified by magic bytes, not the declared type or file name; JPEG, PNG, WebP and GIF only; 10 MB per file and eight per request; dimensions are read from headers. | `app/services/images.py`, `app/api/v1/media.py` |
| 5 | Reading or deleting an asset filters on the caller's id; a guessed UUID answers 404. Serving uses `private, max-age=31536000, immutable` and an `ETag` of the content hash. | `app/api/v1/media.py` |
| 6 | Deleting an image is refused while any entry references it, both explicitly and by the `ON DELETE RESTRICT` foreign key. | `delete_image` |
| 7 | Optimistic concurrency: a document save must carry the current `version`; a stale version answers 409 rather than overwriting. Version rows are written only when the document changes, no more than once per five minutes, and capped at twenty; a restore always writes one. | `update_entry`, `_snapshot`, `restore_version` |
| 8 | Every entry, version and tag query filters on `user_id`; sessions are checked by `ReadyAuth`, so a suspended or half-enrolled account cannot reach the diary. | `app/api/v1/diary.py` |
| 9 | Search uses the generated `tsv` column with `websearch_to_tsquery`, so a query is never interpolated into SQL. | `list_entries` |
| 10 | Audit rows record entry creation, deletion, restore, metadata changes and media upload/delete, never document text, captions or image bytes. | `app/services/audit.py` call sites |

Tenant isolation is exercised end to end: a second account cannot read, update
or delete another's entry, cannot attach another's tag, cannot render another's
asset, and a document that names a foreign asset is stored without that image.

### Accepted limits for this phase

- Images are stored byte-for-byte; there is no re-encode, EXIF stripping or
  thumbnail derivative yet. The upload whitelist and size cap are the current
  boundary. Stripping metadata is Phase 9 work.
- Removing the last reference to an image leaves the asset on disk until it is
  deleted explicitly; there is no background orphan collector yet.
- Media responses do not support HTTP `Range`; a 10 MB image is sent whole.
- Autosave resolves concurrent tabs by refusing the stale write, not by merging.
- The editor bundle is not code-split yet (Phase 10).

No open high or critical finding.

## Phase 4, follow-up review

A second, non-security pass over the diary and media code. Four changes, each
checked against the suite plus its own regression test.

| # | Finding | Status |
| --- | --- | --- |
| 1 | Every autosave resent `tag_ids`, and `update_entry` treated the field's presence as a change: each keystroke save deleted and reinserted every `diary_entry_tags` row and, when nothing else differed, wrote a `diary.entry.updated` audit row for a no-op. | **Fixed.** The requested set is compared with the stored one; links and the audit row are touched only when it differs. Test: `test_a_save_that_only_resends_tags_writes_nothing`. |
| 2 | One unusable file in an upload batch aborted the request after earlier files were already written, leaving bytes on disk with no row pointing at them. The rows were rolled back, so nothing ever referenced or collected the bytes. | **Fixed.** The batch is read and validated in full before anything is written. Test: `test_a_rejected_file_in_a_batch_writes_neither_bytes_nor_rows`, which puts the usable file first and asserts an empty media root, an unchanged row count, and that a clean batch still uploads. |
| 3 | `is_empty_document` was unreferenced, and the five editable metadata fields repeated the same compare-and-set block five times. | **Removed; folded into one loop over the fields.** |
| 4 | Leaving the editor fired two saves for one version: the editor's blur save, the Done link's save and the unmount keepalive flush all ran, and every request after the first was answered with 409. | **Fixed.** `save()` keeps a single-flight flag; the first request owns the version and the rest return immediately. The `pagehide` flush ignores `event.persisted`, because a bfcache page keeps editing and writing then would strand it on a version the server had already moved past. Checked in the browser: one PATCH with one version across a typed edit and Done. |

Left alone deliberately: the sanitiser's explicit per-node construction (a
table-driven version would be harder to audit than it is shorter), the opaque
cursor encoding, and the single-row tag lookup in `_entry_out`.

The document version counter still advances on each save that changes the body,
including debounced autosaves. That is the designed concurrency check, not
churn: the version a client sends is what makes a stale write detectable. The
history row no longer follows every save.

### Version history policy

One row per autosave filled the twenty-row history with keystrokes: at the
editor's 1.5-second debounce, twenty rows covered about half a minute of
writing, so the history was useless exactly when it was needed.

- `_snapshot` writes a row only when no draft is younger than
  `SNAPSHOT_INTERVAL` (five minutes), and never when the draft it would replace
  is empty. Twenty rows now cover about an hour and a half of writing.
- `restore_version` passes `force=True`. A restore overwrites the current
  document, so the state it replaces must stay recoverable even inside the
  interval; without that, one mistaken restore would be unrecoverable.
- The existing cap still trims the oldest rows beyond twenty.

Tests: `test_autosave_keeps_one_draft_instead_of_one_per_save` (six saves leave
one row, and it holds the pre-edit text), `test_a_new_draft_is_kept_once_the_interval_passes`
(backdated row, so the next save does snapshot), `test_restoring_keeps_the_draft_it_replaces`
(restore inside the interval still stores what it overwrote), and
`test_version_history_is_capped_at_twenty` (interval zeroed, so the cap is
exercised on its own), and `test_an_empty_draft_is_never_kept`.

Accepted trade-off: inside a five-minute window only the first draft of that
window is recoverable; step-by-step reverts are the editor's undo stack.

## Phase 4, second fresh-eyes pass

The snapshot policy and the editor save guard were re-read after the fact. Two
changes to the policy, none to the guard.

| # | Finding | Status |
| --- | --- | --- |
| 5 | The interval check ordered the history and compared a row's `created_at` — stamped by the database — against the application clock, with a separate branch for "no rows yet": two clocks and three cases for one question. | **Simplified.** One `EXISTS` probe for `created_at > now() - interval`. One clock, no ordering, no null branch. |
| 6 | Every new entry opened its history with a blank draft, because the first autosave kept the empty document the editor started from. | **Fixed.** `_snapshot` skips an empty draft unless it is forced. Test: `test_an_empty_draft_is_never_kept`. |
| 7 | The History sheet identified each draft by version number, which the interval makes sparse and which means nothing to a reader. | **Fixed.** Each draft now shows its age ("12 minutes ago", "yesterday", "3 weeks ago") and its clock time. The version number still drives the restore call but is no longer displayed, and the sheet is titled "Earlier drafts". |

### Is five minutes the right interval?

Yes, for this shape of data. The cap is per entry, not global, so the interval
decides how much of one entry stays recoverable: about a hundred minutes end to
end. A typical entry is written in twenty to forty minutes, which yields four to
eight drafts — enough to recover a half-written passage, few enough that the
list still reads as drafts. Fifteen minutes would leave two or three per
sitting and make "the version from ten minutes ago" coarse; one or two minutes
would return to the noise this policy exists to remove. The rule stays
time-based rather than content-based because it needs no diffing or size
accounting and is deterministic to test.

### The save guard, re-read

Left as it is. Dropping an exit save while one is in flight cannot lose text:
the request already on the wire carries a version the server will accept, and a
second request with that version is guaranteed to be refused. Keystrokes that
land after the in-flight request was built stay dirty and are sent by the next
autosave, or left pending in IndexedDB if the page is gone. The one case a drop
could hurt — the in-flight save failing after the page was left — leaves that
pending draft for recovery on the next open.
