# Turning on "Sign in with Google" (about 10 minutes, one time)

Google sign-in works on your own laptop at http://localhost:8000. Google only needs a free Client ID.
No client secret is needed, because the browser gets the sign-in token and our server checks it with
Google's public keys.

## Steps

1. Open https://console.cloud.google.com and sign in with any Google account.
2. Top bar: project picker, **New project**, name it `StartupGauge`, **Create**, then select it.
3. Left menu: **Google Auth Platform** (older screens call it "OAuth consent screen").
   - **Branding**: app name `StartupGauge`, your email as support and developer contact. Save.
   - **Audience**: choose **External**. While the app is in "Testing", add the Gmail addresses that may sign
     in (yours, your group's, Sir Waleed's) under **Test users**.
4. **Clients**, **Create client**:
   - Application type: **Web application**, name `StartupGauge local`.
   - **Authorized JavaScript origins**: add both
     `http://localhost:8000` and `http://localhost`
   - Leave "Authorized redirect URIs" empty. **Create**.
5. Copy the **Client ID** (it ends with `.apps.googleusercontent.com`).
6. In the StartupGauge folder, open `.env` with Notepad and set:
   ```
   GOOGLE_CLIENT_ID=paste-your-client-id-here.apps.googleusercontent.com
   ```
   (If there is no `.env`, copy `.env.example` and rename the copy to `.env`.)
7. Close the StartupGauge window and double-click **Start_StartupGauge.bat** again.
8. The sign-in page now shows **Continue with Google** under the email form.

## If it does not work

| What you see | Fix |
|---|---|
| No Google button | `.env` not saved, or the app was not restarted |
| "The given origin is not allowed for the given client ID" | open the app at http://localhost:8000, not 127.0.0.1; check both origins in step 4; Google can take 5 minutes to apply changes |
| "Access blocked: this app's request is invalid" or "not a test user" | add that Gmail under Audience, Test users |
| Button appears, then "Could not verify the Google sign-in" | the computer clock is wrong, or the Client ID in `.env` has a space or quote in it |

## How it works in the code

- `frontend/src/auth.ts` loads Google Identity Services and draws the button.
- Google returns a signed ID token to the browser, which sends it to `POST /api/auth/google`.
- `backend/app/auth/signin.py` verifies the token's signature, expiry and audience (our Client ID) with the
  `google-auth` library, then signs the user in or creates their account. The first real account
  becomes the admin.
- `main.py` sets `Referrer-Policy: no-referrer-when-downgrade` and
  `Cross-Origin-Opener-Policy: same-origin-allow-popups`, which Google's button needs on http://localhost.

## What we tested without a real Client ID

- With a placeholder Client ID, the sign-in page loads Google's script and draws the "Continue with Google"
  button on http://localhost:8000 (the headers above work). Google then answers "client ID not found",
  which is expected until your real ID is in `.env`.
- A forged sign-in token sent to `POST /api/auth/google` is refused: "Could not verify token signature."
- With your real Client ID, the last step is to click the button and sign in with a test-user Gmail.
