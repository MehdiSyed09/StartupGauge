import { api } from "./api";
import type { User } from "./types";

export type { User };
export interface AuthConfig { google_client_id: string | null; require_login: boolean; demo_login: boolean; email_login: boolean }

export async function fetchMe(): Promise<User | null> {
  try { return await api.get<User>("/api/auth/me"); } catch { return null; }
}

declare global {
  interface Window {
    google?: {
      accounts: {
        id: {
          initialize: (o: { client_id: string; callback: (r: { credential: string }) => void; ux_mode?: string }) => void;
          renderButton: (el: HTMLElement, o: Record<string, unknown>) => void;
          disableAutoSelect: () => void;
          revoke: (hint: string, done?: () => void) => void;
        };
      };
    };
  }
}

/** Loads Google Identity Services once and renders the "Sign in with Google" button. */
export function renderGoogleButton(el: HTMLElement, clientId: string, onCredential: (c: string) => void): Promise<void> {
  const draw = () => {
    window.google!.accounts.id.initialize({ client_id: clientId, callback: (r) => onCredential(r.credential) });
    window.google!.accounts.id.renderButton(el, { theme: "outline", size: "large", shape: "pill", text: "continue_with", width: 320 });
  };
  if (window.google?.accounts) { draw(); return Promise.resolve(); }
  return new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = "https://accounts.google.com/gsi/client";
    s.async = true;
    s.onload = () => { draw(); resolve(); };
    s.onerror = () => reject(new Error("Could not load Google sign-in (check the internet connection)"));
    document.head.appendChild(s);
  });
}

/** After signing out: Google must not sign the person straight back in. */
export function googleSignOut(): void {
  try { window.google?.accounts.id.disableAutoSelect(); } catch { /* Google script not loaded */ }
}

/** After deleting a Google account: Google forgets that this person allowed StartupGauge, so the
 *  "Continue as <name>" button stops showing their name. */
export function googleForget(email: string): void {
  try { window.google?.accounts.id.disableAutoSelect(); window.google?.accounts.id.revoke(email); } catch { /* not loaded */ }
}
