# Module 1 test results

Run on 06 December 2026 00:14 with `python -m scripts.module1_test` (or Test.bat). 105 of 105 passed.

| Area | Test | Result |
|---|---|---|
| Sign up and login | password under 10 characters refused | Pass |
| Sign up and login | password like the email or name refused | Pass |
| Sign up and login | sign up asks to check the inbox | Pass |
| Sign up and login | no session before the email is confirmed | Pass |
| Sign up and login | unverified user cannot log in | Pass |
| Sign up and login | wrong password gets one general message | Pass |
| Sign up and login | resend email works | Pass |
| Sign up and login | verification email arrived (outbox) | Pass |
| Sign up and login | bad verification link refused | Pass |
| Sign up and login | verification link confirms the email | Pass |
| Sign up and login | verified user can log in | Pass |
| Sign up and login | 'Remember me' off gives a browser-session cookie | Pass |
| Sign up and login | first login has no workspace yet (create page next) | Pass |
| Sign up and login | reset link expires | Pass |
| Sign up and login | forgot password answers the same for unknown emails | Pass |
| Sign up and login | reset link sets a new password | Pass |
| Sign up and login | reset link works only once | Pass |
| Sign up and login | old devices signed out after reset | Pass |
| Sign up and login | sign in with the new password | Pass |
| Workspaces and isolation | create workspace, creator is admin | Pass |
| Workspaces and isolation | member of A uploads a PDF | Pass |
| Workspaces and isolation | B gets Not found for A's file | Pass |
| Workspaces and isolation | B cannot delete A's file | Pass |
| Workspaces and isolation | B cannot switch into A's workspace | Pass |
| Workspaces and isolation | B cannot revoke A's invite | Pass |
| Workspaces and isolation | B's member list shows only B | Pass |
| Workspaces and isolation | B does not see A's profile | Pass |
| Invitations | admin invites a teammate | Pass |
| Invitations | second open invite to the same email refused | Pass |
| Invitations | invite page names the workspace | Pass |
| Invitations | wrong email refused | Pass |
| Invitations | sign up through the invite link lands in the workspace | Pass |
| Invitations | joined as Member | Pass |
| Invitations | same link refused a second time | Pass |
| Invitations | expired invite refused | Pass |
| Invitations | revoked invite refused | Pass |
| Invitations | pending list shows status of each invite | Pass |
| Roles | Member gets Permission denied on the members page | Pass |
| Roles | Member cannot invite | Pass |
| Roles | Member cannot change roles | Pass |
| Roles | Member cannot change the plan | Pass |
| Roles | Member cannot see workspace analytics | Pass |
| Roles | Member cannot delete the admin's file | Pass |
| Roles | Member can delete own file | Pass |
| Roles | Member can edit the shared profile | Pass |
| Roles | Member sees the same profile | Pass |
| Last admin | last admin cannot leave | Pass |
| Last admin | last admin cannot be demoted | Pass |
| Last admin | only admin of a shared workspace must hand over before deleting the account | Pass |
| Last admin | admin makes the member an admin | Pass |
| Last admin | then the first admin can be demoted | Pass |
| Plan limits | Free plan blocks the 2nd member | Pass |
| Plan limits | Free plan blocks the 4th upload | Pass |
| Plan limits | file above the plan's size limit refused | Pass |
| Plan limits | dashboard numbers: 30 of 30 questions, 1 of 1 member | Pass |
| Plan limits | Free plan blocks the 31st question | Pass |
| Plan limits | downgrade blocked when there are too many members | Pass |
| Plan limits | choosing a paid plan says no payment is taken | Pass |
| Uploads | renamed .exe refused | Pass |
| Uploads | image renamed to .txt refused | Pass |
| Uploads | file stored under private_media with a random name | Pass |
| Uploads | own workspace can download | Pass |
| Uploads | admin can delete any member's file | Pass |
| Uploads | deleted file is gone from disk | Pass |
| Content filter | English blocked word in a workspace name refused | Pass |
| Content filter | Urdu blocked word in a workspace name refused | Pass |
| Content filter | Roman Urdu blocked word in the startup name refused | Pass |
| Content filter | blocked word in profile free text refused | Pass |
| Content filter | blocked word in chat refused | Pass |
| Content filter | blocked word in a file name refused | Pass |
| Content filter | normal words that contain a blocked word are allowed | Pass |
| Content filter | attempt logged with the term, not the full text | Pass |
| Onboarding | 4 steps and an optional investors step | Pass |
| Onboarding | step 1 saves | Pass |
| Onboarding | validation errors are returned per field | Pass |
| Onboarding | resume works in a new browser at step 3 | Pass |
| Onboarding | step 3 saves | Pass |
| Onboarding | amount must be a number and 'raise by' a future date | Pass |
| Onboarding | step 4 finishes onboarding and builds the profile | Pass |
| Onboarding | new answers feed the rules (UK customers, online payments) | Pass |
| Onboarding | amount and date skipped when not raising money | Pass |
| Onboarding | optional investors step saves | Pass |
| Onboarding | edit the city later: profile shows the change | Pass |
| Onboarding | audit log has the old and new value | Pass |
| Onboarding | profile cards with a completeness percentage | Pass |
| Onboarding | profile_as_text gives one paragraph | Pass |
| Onboarding | questions use the workspace profile | Pass |
| Language | verification email in Urdu for an Urdu sign-up | Pass |
| Language | language switch saves the choice | Pass |
| Language | invite email goes out in the invitee's language | Pass |
| Super admin console and analytics | super admin finds a user by email | Pass |
| Super admin console and analytics | founder cannot open the console | Pass |
| Super admin console and analytics | console totals | Pass |
| Super admin console and analytics | platform analytics show IDs, never emails | Pass |
| Super admin console and analytics | platform CSV download | Pass |
| Super admin console and analytics | workspace admin sees own charts | Pass |
| Super admin console and analytics | workspace CSV download | Pass |
| Super admin console and analytics | deactivated user is signed out and cannot sign in | Pass |
| Super admin console and analytics | revoke all open invites of a workspace | Pass |
| Super admin console and analytics | deactivated workspace cannot be used | Pass |
| Super admin console and analytics | console lists memberships, invitations and uploads | Pass |
| Super admin console and analytics | super admin opens any workspace read only | Pass |
| Super admin console and analytics | audit and usage are read only (no edit endpoint) | Pass |
| Clean up | test accounts and their workspaces deleted | Pass |
| Clean up | deleted workspace files removed from disk | Pass |
