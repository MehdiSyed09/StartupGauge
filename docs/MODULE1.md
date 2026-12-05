# Module 1: sign up, accounts, workspaces and the startup profile

What the Module 1 build guide asked for, how to use it, and where it is. Differences from the guide (FastAPI + React
instead of Django) are in [decisions.md](decisions.md). Diagrams are in [diagrams/](diagrams/).

## The founder's journey (all working)

1. **Sign up** (Create account): full name, email, password twice, "I agree to the terms and privacy notice", and the line
   "StartupGauge gives guidance, not legal advice". The page then says **Check your inbox**, with **Resend email**.
   Signing in before clicking the link is refused. The link works for 3 days.
2. **Sign in**: email, password, **Remember me**, **Forgot password?** (a reset link valid for 1 hour, usable once).
   Wrong details always show the same message. Five wrong passwords lock the account for 15 minutes.
3. **Create your workspace** (first login only): startup name and plan (Free by default). The creator is its Admin.
4. **Onboarding**: 4 steps (Business, Registration, Customers and data, Goals) and an optional Investors step. Progress bar,
   Back and Next, a hint under hard questions (NTN, PSEB, SECP), "Not sure" in every list, amount and date only when
   raising money. Each step is saved at once, so closing the browser and coming back resumes at the same step. After
   step 4: a summary with **Edit** on each card and a completeness percentage. Until it is finished, every page shows
   "Finish your profile to get recommendations."
5. **Team** (Admin): invite by email as Admin or Member (link works once, 7 days, at most 20 a day), Resend and Revoke,
   change roles, remove members. The last admin cannot leave or be demoted. Members get "Permission denied" here.
6. **Files**: drag and drop PDF, Word (.docx) or text files. The real type is checked from the content (a renamed .exe
   is refused). Only members of the workspace can download; members delete their own files, admins any.
7. **Plans and usage**: four plans; choosing a paid plan says "Demo mode: no payment taken". The dashboard (My startup)
   shows questions and members used against the plan. A Free workspace is blocked at its 31st question of the month,
   its 2nd member and its 4th file. A downgrade is refused while there are too many members.
8. **Language**: the button next to your picture switches every page between English and Urdu (right to left, Nastaliq
   font). The choice is saved on the account, and emails go out in that language.
9. **Analytics** (Admin): questions per day for 30 days, usage against limits, sign-ins per member, uploads by status,
   each with **Download CSV**.
10. **Console** (super admin, under Admin): totals, find users by email, deactivate users and workspaces, revoke all invites
    of a workspace, edit plan limits and prices, blocked words, read-only audit log and usage events, platform analytics
    (workspace IDs only), search lists of memberships, invitations and uploads, "Open (read only)" for any workspace,
    Knowledge base and Run test set. The first account is the super admin and needs a password of at least 14 characters.

## Emails on your laptop

Without email settings, each email is saved in `data\outbox\` (open it with Notepad) and printed in the Start window.
For real emails, put a Gmail address and a Gmail **app password** in `.env`:

```
EMAIL_HOST_USER=yourname@gmail.com
EMAIL_HOST_PASSWORD=the 16-letter app password
```

(Google Account, Security, 2-Step Verification, App passwords.) Then restart with `Start_StartupGauge.bat`.

## Permission table (as built)

| Action | Member | Admin | Super admin |
|---|---|---|---|
| Use chat, view profile and recommendations | Yes | Yes | Yes, any workspace, read only |
| Edit startup profile | Yes | Yes | No |
| Upload files | Yes | Yes | No |
| Delete any upload | Own only | Yes | Yes |
| Invite or remove members, change roles | No | Yes | Yes |
| Change plan, rename or delete workspace | No | Yes | Yes |
| See workspace analytics | No | Yes | Yes (all workspaces) |
| Manage blocked words, plans, users, audit log | No | No | Yes |

## "Done when" checks

| Step | Done when (from the guide) | Status |
|---|---|---|
| 1 | Repository and shared secrets | Team task (GitHub organisation, Neon account). `.env` is git-ignored |
| 2 | Start.bat opens the site | Yes (`Start_StartupGauge.bat`) |
| 3 | Skeleton with top bar | Yes: workspace switcher, language switch, profile menu, sign out |
| 4 | 11 tables and 4 plans | Yes, created automatically on start (`store/db.py`) |
| 5 | Sign up, verify, cannot log in before verifying, reset, log out | Yes, tested |
| 6 | Two workspaces cannot see each other's data; Member gets "Permission denied" | Yes, tested |
| 7 | Invite lands as Member, same link refused twice | Yes, tested |
| 8 | Free blocked at 31st question, 2nd member, 4th upload; bar shows the numbers | Yes, tested |
| 9 | Other workspace gets "Not found", renamed .exe refused, deleted file gone from disk | Yes, tested |
| 10 | Blocked word in a startup name refused; Urdu shows pages, buttons and emails right to left | Yes, tested (a native speaker should still proofread `lib/ur.ts`) |
| 11 | Super admin finds and deactivates a user, platform charts; admin sees own charts and CSV | Yes, tested |
| 12 | 4 steps, resume, edit city shows in profile and audit log | Yes, tested |
| 13 | Test.bat passes | Yes: 21 pipeline checks + 105 Module 1 checks + 16 pages in English and Urdu in a browser + 37 account checks, run on a fresh copy of the final zip |

Report deliverables: ER diagram (`diagrams/er_module1.png`), data dictionary (below), use case diagram
(`diagrams/use_cases.png`), sequence diagrams (`diagrams/seq_signup_verification.png`, `diagrams/seq_invite_acceptance.png`),
test results table (`module1_test_results.md`, rewritten on every test run), screenshots of every page in English and
Urdu (`screenshots/`, 32 images; `python -m scripts.ui_test --screenshots` makes them again).

## Data dictionary (the 11 Module 1 tables)

### users

| Field | Type | Key |
|---|---|---|
| id | text | PK |
| email | text | unique |
| name | text |  |
| picture | text |  |
| provider | text |  |
| provider_sub | text | index |
| password_hash | text |  |
| occupation | text |  |
| organisation | text |  |
| city | text |  |
| phone | text |  |
| settings | json |  |
| role | text |  |
| created_at | text |  |
| last_login | text |  |
| failed_logins | integer |  |
| locked_until | text |  |
| totp_secret | text |  |
| totp_enabled | boolean |  |
| backup_codes | json |  |
| email_verified | boolean |  |
| language | text |  |
| is_active | boolean |  |

### plans

| Field | Type | Key |
|---|---|---|
| key | text | PK |
| name | text |  |
| price_pkr | integer |  |
| max_members | integer |  |
| max_questions_per_month | integer |  |
| max_uploads | integer |  |
| max_upload_mb | integer |  |
| sort | integer |  |
| note | text |  |

### workspaces

| Field | Type | Key |
|---|---|---|
| id | text | PK |
| name | text |  |
| slug | text | index |
| plan | text |  |
| created_by | text |  |
| created_at | text |  |
| is_active | boolean |  |

### memberships

| Field | Type | Key |
|---|---|---|
| id | integer | PK |
| workspace_id | text | index |
| user_id | text | index |
| role | text |  |
| invited_by | text |  |
| joined_at | text |  |

### invitations

| Field | Type | Key |
|---|---|---|
| id | integer | PK |
| workspace_id | text | index |
| email | text | index |
| role | text |  |
| token | text | unique |
| invited_by | text |  |
| created_at | text |  |
| expires_at | text |  |
| accepted_at | text |  |
| accepted_by | text |  |
| revoked | boolean |  |

### startup_profile

| Field | Type | Key |
|---|---|---|
| workspace_id | text | PK |
| startup_name | text |  |
| one_line_idea | text |  |
| sector | text |  |
| stage | text |  |
| city | text |  |
| province | text |  |
| team_size | text |  |
| legal_form | text |  |
| secp_incorporated | text |  |
| has_ntn | text |  |
| pseb_registered | text |  |
| sells_abroad | text |  |
| customer_type | text |  |
| customer_locations | json |  |
| data_collected | json |  |
| data_storage | text |  |
| online_payments | text |  |
| has_privacy_policy | text |  |
| has_terms | text |  |
| top_needs | json |  |
| raising_money | text |  |
| amount_needed | float |  |
| raise_by | text |  |
| marketing_budget_band | text |  |
| answers | json |  |
| completed_steps | json |  |
| updated_at | text |  |

### investor_preferences

| Field | Type | Key |
|---|---|---|
| workspace_id | text | PK |
| amount_needed | float |  |
| stage | text |  |
| investor_type | json |  |
| wants_from_investor | json |  |
| equity_range | text |  |
| local_or_foreign | text |  |
| updated_at | text |  |

### uploaded_file

| Field | Type | Key |
|---|---|---|
| id | text | PK |
| workspace_id | text | index |
| uploaded_by | text |  |
| original_name | text |  |
| stored_path | text |  |
| file_type | text |  |
| size_bytes | integer |  |
| status | text |  |
| created_at | text |  |

### blocked_term

| Field | Type | Key |
|---|---|---|
| id | integer | PK |
| term | text | unique |
| language | text |  |
| is_active | boolean |  |
| added_by | text |  |
| created_at | text |  |

### audit_log

| Field | Type | Key |
|---|---|---|
| id | integer | PK |
| at | text | index |
| user_id | text |  |
| action | text |  |
| detail | text |  |
| target_type | text |  |
| target_id | text |  |
| workspace_id | text |  |
| details | json |  |

### usage_event

| Field | Type | Key |
|---|---|---|
| id | integer | PK |
| workspace_id | text | index |
| event_type | text | index |
| tokens | integer |  |
| cost_pkr | float |  |
| seconds | float |  |
| created_at | text | index |