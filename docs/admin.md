# PrepPilot Admin Module

An admin-only API (`/api/admin/*`) and a separate admin web console (`/admin`) for
platform operators. Completely separate from the interviewee app: its own layout,
its own login page, its own visual theme, enforced independently at the API level.

## Creating the first admin

There is no public way to become an admin — no signup flag, no API endpoint. The
only way in is the interactive script, run from `backend/`:

```powershell
python -m scripts.create_admin
```

It prompts for an email and password (never taken as a command-line argument,
never echoed or printed back). If the email matches an existing user, that
account is promoted to `role: "admin"`, `isActive: true` and its password is
reset to the one you enter. Otherwise a new admin account is created.

Optional, not required: `python -m scripts.backfill_user_defaults` explicitly
writes `role: "user"` / `isActive: true` onto any pre-admin-module user
documents that are missing those fields. Every read path already treats a
missing `role` as `"user"` and a missing `isActive` as `true`, so this is
purely cosmetic/for direct database browsing — nothing breaks if you skip it.

## Signing in

Go to `/admin/login`. It calls the **same** `/api/auth/login` endpoint the
interviewee app uses (there is no separate admin login API), then calls
`GET /api/admin/me` to confirm admin access before entering the console. A
valid login for a non-admin account shows "Not authorized" and clears only
the token that was just verified for this screen — it never touches another
session's token.

## Security model

- **JWTs carry no role.** The token only identifies the user (`{"id": ...}`).
  Every admin request re-reads the user's current `role` and `isActive` from
  MongoDB (`require_admin` → `get_user_from_token`), so a demoted or disabled
  admin loses access on their *very next* request, not just at next login.
- **401 vs 403.** Missing/invalid/expired token, or a disabled account →
  `401 Unauthorized`. Valid, active, non-admin account → `403 Forbidden`.
- **Self-protection.** An admin cannot change their own `role`, cannot
  disable their own account, and cannot delete their own account.
- **Last-admin protection.** The last remaining *active* admin cannot be
  demoted, disabled, or deleted by anyone (including another admin) — the
  mutation is rejected with a clear `409 Conflict` message.
- **Audit log.** Every mutating admin action (user role/status change, user
  delete, question flag/disable) writes one row to `admin_audit_logs`
  (admin id + email, action, target type/id, a sanitized details dict,
  timestamp, requester IP). There is no API to edit or delete these rows.
- **No secrets exposed.** Every user-facing query excludes the password hash
  at the MongoDB projection level (`{"password": 0}`), not by trusting a
  response model to strip it after the fact. `/admin/system` reports whether
  the LLM/STT/TTS keys are *configured* (a boolean) — it never returns the
  key values, and never makes a live call to the external services (so it's
  always fast and never burns a quota).
- **Input sanitization.** Search text is regex-escaped before use in a Mongo
  `$regex` filter; IDs are validated with the same `object_id()` helper the
  rest of the backend uses (an invalid id simply matches nothing, or is
  rejected with `400 Bad Request` where it's a required filter).

## Endpoints

All under `/api/admin`, all require `Authorization: Bearer <token>` for an
active admin account. Page size is capped at 100 on every paginated list.

| Method | Path | Notes |
|---|---|---|
| GET | `/me` | Admin profile — what the frontend guard calls to confirm access. |
| GET | `/overview` | Platform totals, new users/sessions (today/7d/30d), active users (7d), average scores, sessions-per-day (30d), score histogram, evaluator status counts, question-judge fallback/regeneration rate, LLM usage totals and by-day/purpose breakdown. |
| GET | `/users` | `page`, `limit`, `search`, `role`, `status`, `sort`. |
| GET | `/users/{id}` | Profile + session count + last activity + average scores. |
| PATCH | `/users/{id}` | Body: `{role?, isActive?}`. Self/last-admin protected. Audited. |
| DELETE | `/users/{id}` | Soft-delete by default (`isActive: false`). `?hard=true` also deletes the user document and cascades to their sessions/questions/answers. Self/last-admin protected. Audited. |
| GET | `/sessions` | `page`, `limit`, `userId`, `mode`, `dateFrom`, `dateTo`, `minScore`, `maxScore`, `evaluatorStatus`. |
| GET | `/sessions/{id}` | Full question/answer breakdown with per-component scoring and vision/voice metrics — no owner check (this is the admin's read path, see `interview.service.get_session_for_admin`). |
| GET | `/sessions/export.csv` | Same filters as the list; returns `text/csv`. The frontend fetches this through the authenticated axios instance and saves it as a file (a plain link can't carry the Bearer header). |
| GET | `/questions` | `page`, `limit`, `search`. |
| GET | `/questions/{id}` | Includes every logged `question_judgements` row for that question. |
| PATCH | `/questions/{id}` | Body: `{disabled?, flagged?}` — admin-only annotation fields, additive to the existing schema. Audited. |
| GET | `/ai-usage` | `days` (default 30). Totals + by-day/purpose/model breakdown from `llm_usage_logs`. |
| GET | `/ai-usage/failures` | `limit` (default 50, capped at 100). Most recent failed LLM calls. |
| GET | `/scoring-config` | Read-only. Returns the live weights/thresholds from `shared/scoring_constants.py` — never duplicates the numbers, so it can't drift out of sync with the real scoring code. |
| GET | `/system` | DB connectivity (one `ping`) + whether LLM/STT/TTS are configured. No live external calls, no key values. |
| GET | `/audit-logs` | `page`, `limit`, `adminId`, `action`. |

## Screens (`/admin/*`)

Overview · Users (+ detail) · Sessions (+ detail, CSV export) · Questions
(+ detail with judge verdicts) · AI Usage · Scoring Config (read-only) ·
System · Audit Log. Shared pieces: `DataTable` (server-side pagination/
sort/search), `ConfirmDialog`, `KpiCard`, plus the existing `Toast` and
`SkeletonLoader` components reused from the interviewee app.

## Manual test checklist

- [ ] Log in at `/admin/login` with a non-admin account → "Not authorized"; the account's normal `/dashboard` session still works afterwards.
- [ ] Log in with an admin account → lands on `/admin` with KPI cards and charts populated.
- [ ] Visiting any `/admin/*` page while logged out redirects to `/admin/login`.
- [ ] Users: search, filter by role/status, sort by column, open a user's detail page.
- [ ] Users: promote/demote, disable/enable, delete — each asks for confirmation first.
- [ ] Users: try to demote/disable/delete yourself → clear rejection message, no changes made.
- [ ] Users: try to demote/disable/delete the last active admin (as a second admin) → clear rejection message.
- [ ] Sessions: filter by user/mode/date/score/evaluator status, open a session's detail (transcripts + scoring breakdown), export CSV and confirm the file downloads.
- [ ] Questions: search, open a question's judge-verdict history, flag/disable and confirm it's reflected in the list.
- [ ] AI Usage: charts and tables load for 7/30/90-day ranges; recent failures list is populated if any exist.
- [ ] Scoring Config: values match `backend/app/shared/scoring_constants.py`.
- [ ] System: database shows OK; LLM/STT/TTS show configured/not based on your `.env`.
- [ ] Audit Log: every action performed above appears here with the correct admin, action, and target.
- [ ] Resize the browser narrow (<860px) — sidebar collapses behind the menu toggle, no horizontal scroll.
