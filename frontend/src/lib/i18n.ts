// English and Urdu for the whole app (Module 1, step 10).
//
// How it works: English is written in the pages as normal. When Urdu is chosen,
//   1. the page switches to right to left (dir="rtl") and the Noto Nastaliq Urdu font, and
//   2. every piece of page text that has a translation in lib/ur.ts is shown in Urdu. A small watcher
//      (MutationObserver) translates text as React draws it, so existing pages did not need rewriting.
//      Chat questions, answers and anything typed by people are never translated.
//   3. t("... {name} ...", { name }) is used for sentences with values in them.
// The choice is saved on the account (PUT /api/account/language), so emails use it too.
import { useEffect, useState } from "react";
import { UR } from "./ur";

export type Lang = "en" | "ur";
let lang: Lang = readSaved();
const listeners = new Set<() => void>();
const original = new WeakMap<Node, { orig: string; shown: string }>();
const attrOrig = new WeakMap<Element, Record<string, string>>();
const SKIP = "textarea, input, pre, code, .md, .answer-body, .q-bubble, [dir='auto'], [data-no-translate], script, style";
let observer: MutationObserver | null = null;

function readSaved(): Lang {
  try { return localStorage.getItem("sg_lang") === "ur" ? "ur" : "en"; } catch { return "en"; }
}

const norm = (s: string) => s.replace(/\s+/g, " ").trim();

export function t(s: string, vals?: Record<string, string | number>): string {
  let out = lang === "ur" ? (UR[s] ?? s) : s;
  if (vals) for (const [k, v] of Object.entries(vals)) out = out.split(`{${k}}`).join(String(v));
  return out;
}

export function getLang(): Lang { return lang; }

export function setLang(l: Lang): void {
  lang = l;
  try { localStorage.setItem("sg_lang", l); } catch { /* storage blocked */ }
  applyLang();
  listeners.forEach((f) => f());
}

/** Components that call this re-render when the language changes. */
export function useLang(): Lang {
  const [, force] = useState(0);
  useEffect(() => {
    const f = () => force((x) => x + 1);
    listeners.add(f);
    return () => { listeners.delete(f); };
  }, []);
  return lang;
}

function translateText(node: Text) {
  const parent = node.parentElement;
  if (!parent || parent.closest(SKIP)) return;
  const rec = original.get(node);
  const current = node.nodeValue ?? "";
  // still showing what we set (or the untouched original): keep the English we saved; otherwise React wrote new text
  const orig = rec && current === rec.shown ? rec.orig : current;
  const key = norm(orig);
  if (!key) return;
  const ur = lang === "ur" ? UR[key] : undefined;
  const shown = ur ? `${orig.match(/^\s*/)![0]}${ur}${orig.match(/\s*$/)![0]}` : orig;
  original.set(node, { orig, shown });
  if (shown !== current) node.nodeValue = shown;
}

function translateAttrs(el: Element) {
  if (el.closest("[data-no-translate]")) return;
  for (const a of ["placeholder", "title", "aria-label"]) {
    if (!el.hasAttribute(a)) continue;
    const saved = attrOrig.get(el) ?? {};
    const cur = el.getAttribute(a) ?? "";
    if (!(a in saved) || (cur !== saved[a] && cur !== UR[norm(saved[a])])) saved[a] = cur;   // React set a new value
    attrOrig.set(el, saved);
    const want = lang === "ur" ? (UR[norm(saved[a])] ?? saved[a]) : saved[a];
    if (cur !== want) el.setAttribute(a, want);
  }
}

function walk(root: Node) {
  if (root.nodeType === Node.TEXT_NODE) { translateText(root as Text); return; }
  if (root.nodeType !== Node.ELEMENT_NODE) return;
  const el = root as Element;
  translateAttrs(el);
  const tw = document.createTreeWalker(el, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
  for (let n = tw.nextNode(); n; n = tw.nextNode()) {
    if (n.nodeType === Node.TEXT_NODE) translateText(n as Text);
    else translateAttrs(n as Element);
  }
}

function restore(root: Element) {
  const tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
  for (let n = tw.nextNode(); n; n = tw.nextNode()) {
    if (n.nodeType === Node.TEXT_NODE) {
      const rec = original.get(n);
      if (rec && n.nodeValue === rec.shown) { n.nodeValue = rec.orig; original.set(n, { orig: rec.orig, shown: rec.orig }); }
    } else {
      const saved = attrOrig.get(n as Element);
      if (saved) for (const [a, v] of Object.entries(saved)) (n as Element).setAttribute(a, v);
    }
  }
}

export function applyLang(): void {
  const html = document.documentElement;
  html.lang = lang;
  html.dir = lang === "ur" ? "rtl" : "ltr";
  html.classList.toggle("lang-ur", lang === "ur");
  if (lang === "ur") walk(document.body);
  else restore(document.body);
  if (!observer) {
    observer = new MutationObserver((records) => {
      if (lang !== "ur") return;
      for (const r of records) {
        if (r.type === "characterData") translateText(r.target as Text);
        else if (r.type === "attributes") translateAttrs(r.target as Element);
        else r.addedNodes.forEach((n) => walk(n));
      }
    });
    observer.observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true,
      attributeFilter: ["placeholder", "title", "aria-label"] });
  }
}
