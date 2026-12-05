// Form checks in the browser. The server checks everything again; these only give quick feedback.

export function emailProblem(email) {
  if (!email) return "Please enter your email.";
  return /^[^\s@]+@[^\s@]+\.[A-Za-z]{2,}$/.test(email) ? "" : "This does not look like an email address.";
}

// Module 1: new passwords need 10 characters (the server also refuses common ones and ones like your email)
export const PASSWORD_MIN = 10;

export function passwordProblem(pw) {
  if (!pw || pw.length < PASSWORD_MIN) return "Use at least 10 characters.";
  if (!/[A-Za-z]/.test(pw) || !/\d/.test(pw)) return "Use at least one letter and one number.";
  return "";
}

/** 0 to 4, for the strength bar under the password field. */
export function passwordStrength(pw) {
  let s = 0;
  if (pw.length >= 10) s++;
  if (pw.length >= 12) s++;
  if (/[A-Z]/.test(pw) && /[a-z]/.test(pw)) s++;
  if (/\d/.test(pw) && /[^A-Za-z0-9]/.test(pw)) s++;
  return s;
}
