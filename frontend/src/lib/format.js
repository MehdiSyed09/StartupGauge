import { t } from "./i18n";
// Small formatting helpers (plain JavaScript, used by the TypeScript pages).

/** "2026-10-28T06:10:00" -> "28 Oct 2026, 06:10" */
export function formatDate(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return d.toLocaleString("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

/** "3 minutes ago", "yesterday", "28 Oct" */
export function timeAgo(iso) {
  if (!iso) return "";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return t("just now");
  if (s < 3600) return t("{n} min ago", { n: Math.floor(s / 60) });
  if (s < 86400) return t("{n} h ago", { n: Math.floor(s / 3600) });
  if (s < 172800) return t("yesterday");
  return new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}

/** 0.873 -> "87%"; null -> "Not run yet" */
export function pct(v, empty = "Not run yet") {
  return v === null || v === undefined || Number.isNaN(v) ? empty : `${Math.round(v * 100)}%`;
}

export function plural(n, word) {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}

/** First letters of a name for the avatar circle. */
export function initials(name) {
  return (name || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("");
}
