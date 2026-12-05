# Account options: research and what we built

Sir Waleed asked for account deletion "and other options". We looked at three things to decide which
options a founder's account should have: the privacy rights in data protection laws, what large services
offer on their account pages, and what fits a small product run on a laptop.

## 1. What the law points to

- **Pakistan.** There is no general data protection law in force yet. PECA 2016 covers some of the same
  ground, and the Personal Data Protection Bill 2023 is still a draft. The draft tells companies to inform
  people of their right to ask for **access** to their data and for **correction** of it.
  Source: DLA Piper, Data Protection in Pakistan (https://www.dlapiperdataprotection.com/?c=PK).
- **European Union (GDPR).** The widely copied standard: right of access (Article 15), correction (16),
  erasure (17), restriction (18), data portability (20), and the right to object (21). Pakistani startups
  that serve clients abroad meet these rules, so designing for them now is sensible.

## 2. What large services offer

Google, Microsoft and most banks give: edit profile, change password, two-step verification, a list of
signed-in devices with remote sign-out, recent security activity, download your data, delete history,
notification and language preferences, and delete account.

## 3. What StartupGauge now has (Account and privacy page)

| Option | Why | Law it matches |
|---|---|---|
| Edit your details (name, occupation, organisation, city) | keep the profile right | correction |
| Edit your startup profile any time | answers stay tailored | correction |
| Change password (signs out other devices) | basic security | |
| Two-step verification with an authenticator app, plus 8 one-time backup codes | a stolen password alone cannot open the account | |
| Devices signed in, with sign out per device | spot a device you do not recognise | |
| Sign out everywhere | lost laptop or shared computer | |
| Account activity (last 30 security events) | see sign-ins and changes | access |
| Answer preferences: language, answer length, update emails | personalisation | |
| Download my data (one JSON file: account, profile, chats, questions) | take your data with you | access, portability |
| Clear chat history | remove old conversations | erasure |
| Delete account (password and the word DELETE) | remove everything at once | erasure |

Admins also get a **Users and roles** page: every account with how it signs in, whether the startup
profile is done, last sign-in, and a role switch (founder or admin). There is always at least one admin, and
a demo account can never become one. This is the role-based access from Sir Waleed's user management module.

## 4. Options we considered and left out (and why)

| Option | Why not now |
|---|---|
| Email verification and "forgot password" by email | needs an email service; a laptop demo has none. Add when the app is put online |
| Pause or deactivate the account | delete plus a fresh sign-up covers it for a free tool |
| Team accounts (invite co-founders into one shared startup) | a good next step for FYP-II |
| Sign in with phone number (OTP by SMS) | paid SMS gateway needed |
