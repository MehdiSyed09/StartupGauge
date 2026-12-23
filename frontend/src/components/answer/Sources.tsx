import { forwardRef, type ReactNode } from "react";
import { t } from "../../lib/i18n";
import type { Source } from "../../types";
import { DomainChip, Icon } from "../ui";

type Place = Pick<Source, "doc_id" | "title" | "section" | "page_start" | "page_end" | "file_id">;

export const pages = (s: Place) => (s.page_end !== s.page_start ? `${s.page_start}-${s.page_end}` : `${s.page_start}`);

/** The original document, opened at the cited page. An organization's own file is downloaded. */
export const sourceLink = (s: Place) => (s.file_id ? `/api/workspace/files/${s.file_id}/download` : `/api/documents/${s.doc_id}/file#page=${s.page_start}`);

/** Under the answer: what each number stands for, in one line each. */
export function SourceList({ sources, onOpen }: { sources: Source[]; onOpen: (n: number) => void }) {
  if (!sources.length) return null;
  return (
    <div className="cited" role="list" aria-label="Sources">
      {sources.map((s) => (
        <div key={s.n} role="listitem" className="cited-row">
          <button className="cite" title={`Show source ${s.n}`} onClick={() => onOpen(s.n)}>{s.n}</button>
          <span className="cited-name" data-no-translate dir="auto"><b>{s.title}</b>{s.section && <span className="muted">, {s.section}</span>}</span>
          <a className="cited-page" href={sourceLink(s)} target="_blank" rel="noreferrer" title="Open the document at this page">{t("page {n}", { n: pages(s) })}</a>
        </div>
      ))}
    </div>
  );
}

/** Nothing answers the question: the nearest pages, as a place to start reading. */
export function Closest({ places }: { places: Place[] }) {
  return (
    <div className="ask-more">
      <div className="muted small">{t("Closest pages in the documents. They may not answer your question:")}</div>
      {places.map((s) => (
        <div key={s.doc_id} className="cited-row closest">
          <Icon name="docs" size={14} />
          <span className="cited-name" data-no-translate dir="auto">{s.title}{s.section && <span className="muted">, {s.section}</span>}</span>
          <a className="cited-page" href={sourceLink(s)} target="_blank" rel="noreferrer" title="Open the document at this page">{t("page {n}", { n: pages(s) })}</a>
        </div>
      ))}
    </div>
  );
}

/** One source in full: the passage, with the sentences the answer came from highlighted. */
export const SourceDetail = forwardRef<HTMLDivElement, { s: Source; flash: boolean; tech: boolean }>(({ s, flash, tech }, ref) => (
  <div ref={ref} className={`src ${s.used ? "used" : ""} ${flash ? "flash" : ""}`}>
    <div className="row">
      <span className="cite" style={{ cursor: "default" }}>{s.n}</span>
      <b className="small" data-no-translate>{s.title}</b>
      {s.kind_label && s.kind !== "org" && <span className="chip kind">{t(s.kind_label)}</span>}
      {s.year && <span className="chip kind">{s.year}</span>}
      {tech && <DomainChip domain={s.domain} />}
      <span className="spacer" />
      {s.used && <span className="chip" title="Share of the evidence: how relevant the passage is, times how authoritative the document is">
        {s.weight ? t("weight {n}%", { n: Math.round(s.weight * 100) }) : t("cited")}</span>}
      <a className="btn ghost sm" href={sourceLink(s)} target="_blank" rel="noreferrer"><Icon name="docs" size={14} /> {t("Open page {n}", { n: s.page_start })}</a>
    </div>
    <div className="muted small" style={{ marginTop: 4 }}>
      <span data-no-translate>{s.section && <>{s.section} · </>}{t("page {n}", { n: pages(s) })}</span>
      {s.context_pages && <> · {t("read together with the text around it")}</>}
      {tech && <>{" · "}relevance {s.rerank.toFixed(1)} · meaning rank {s.dense_rank ?? "none"} · keyword rank {s.bm25_rank ?? "none"}</>}
    </div>
    <div className="src-text" dir="auto">{marked(s.text, s.spans)}</div>
  </div>
));
SourceDetail.displayName = "SourceDetail";

function marked(text: string, spans?: number[][]) {
  if (!spans?.length) return text;
  const out: ReactNode[] = [];
  let at = 0;
  for (const [a, b] of spans) {
    if (a < at) continue;
    out.push(text.slice(at, a), <mark key={a}>{text.slice(a, b)}</mark>);
    at = b;
  }
  out.push(text.slice(at));
  return out;
}
