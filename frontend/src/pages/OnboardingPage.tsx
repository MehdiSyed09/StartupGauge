// The startup profile form (Module 1, step 12): 4 steps plus an optional investors step, saved after every
// step so a founder can resume, then a summary with "Edit" next to each section and a completeness score.
// The ten original questions are all still here, grouped into the steps; the rules table reads them as before.
import { useEffect, useState } from "react";
import { api } from "../api";
import { Spinner } from "../components/ui";
import { getLang, t } from "../lib/i18n";
import type { Answers, ProfileResponse, Step, StepQuestion, StepState } from "../types";

function Choice({ options, value, onPick, multi }: { options: Record<string, string>; value: string | string[] | null | undefined;
  onPick: (k: string) => void; multi?: boolean }) {
  const on = (k: string) => (multi ? ((value as string[]) || []).includes(k) : value === k);
  return (
    <div className="options">
      {Object.entries(options).map(([k, label]) => (
        <button type="button" key={k} className={`opt ${multi ? "" : "radio"} ${on(k) ? "on" : ""}`} onClick={() => onPick(k)}>
          <span className="box" />{label}
        </button>
      ))}
    </div>
  );
}

type Profile = ProfileResponse & { steps: StepState; can_edit: boolean; workspace?: string };
const INV_KEYS: Record<string, string> = { inv_amount_needed: "amount_needed", inv_stage: "stage" };

export function OnboardingPage({ firstTime, onDone, onSkip }: { firstTime: boolean; onDone: () => void; onSkip: () => void }) {
  const [steps, setSteps] = useState<Step[]>([]);
  const [st, setSt] = useState<StepState | null>(null);
  const [canEdit, setCanEdit] = useState(true);
  const [a, setA] = useState<Answers>({});
  const [n, setN] = useState<number | "summary">(1);
  const [err, setErr] = useState("");
  const [fieldErr, setFieldErr] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);

  const fromState = (s: StepState) => {
    const inv = s.investors || {};
    const invAns: Answers = {};
    for (const q of ["inv_amount_needed", "inv_stage", "investor_type", "wants_from_investor", "equity_range", "local_or_foreign"]) {
      const v = inv[INV_KEYS[q] ?? q];
      if (v !== null && v !== undefined) invAns[q] = typeof v === "number" ? String(v) : (v as string | string[]);
    }
    const ans = { ...s.answers };
    if (typeof ans.amount_needed === "number") ans.amount_needed = String(ans.amount_needed);
    setA({ ...ans, ...invAns });
    setSt(s);
  };

  useEffect(() => {
    api.get<{ steps: Step[] }>("/api/onboarding/steps").then((r) => setSteps(r.steps)).catch((e) => setErr(e.message));
    api.get<Profile>("/api/profile").then((p) => {
      fromState(p.steps); setCanEdit(p.can_edit);
      // the startup name starts as the workspace name (the founder can change it)
      if (!p.steps.answers?.startup_name && p.workspace) setA((x) => ({ ...x, startup_name: x.startup_name || (p.workspace as string) }));
      setN(p.steps.finished || !p.can_edit ? "summary" : (p.steps.next_step ?? 1));
    }).catch((e) => setErr((e as Error).message));
  }, []);

  if (!steps.length || !st) return <div className="wizard-wrap">{err ? <div className="err">{err}</div> : <Spinner />}</div>;

  const setV = (k: string, v: string | string[]) => { setA((x) => ({ ...x, [k]: v })); setFieldErr((f) => ({ ...f, [k]: "" })); };
  const toggle = (k: string, opt: string, max?: number) => {
    let cur = ((a[k] as string[]) || []).slice();
    const j = cur.indexOf(opt);
    if (j >= 0) cur.splice(j, 1);
    else if (opt === "not_sure" || opt === "none") cur = [opt];                 // "Not sure" or "None" stands alone
    else { cur = cur.filter((x) => x !== "not_sure" && x !== "none"); if (!max || cur.length < max) cur.push(opt); }
    setV(k, cur);
  };

  if (n === "summary") return <Summary st={st} canEdit={canEdit} firstTime={firstTime} edit={(k) => { setErr(""); setN(k); }} onDone={onDone} />;

  const step = steps.find((s) => s.n === n)!;
  const visible = (q: StepQuestion) => !q.show_if || Object.entries(q.show_if).every(([k, v]) => a[k] === v);

  const save = async () => {
    setSaving(true); setErr(""); setFieldErr({});
    const body: Answers = {};
    for (const f of step.fields) {
      if (f === "stage") { body.stage = a.stage; body.funding_now = a.funding_now; body.raise_plan = a.raise_plan; }
      else if (f === "location") { body.province = a.province; body.city = a.city; }
      else body[f] = a[f];
    }
    try {
      const r = await api.put<{ steps: StepState }>(`/api/profile/step/${n}`, body);
      fromState(r.steps);
      if (n === 4 || n === 5) setN("summary");
      else setN((n as number) + 1);
      window.scrollTo(0, 0);
    } catch (e) {
      const d = (e as Error & { detail?: { errors?: Record<string, string> } }).detail;
      if (d && typeof d === "object" && d.errors) setFieldErr(d.errors);
      setErr((e as Error).message);
    } finally { setSaving(false); }
  };

  const total = 4;
  return (
    <div className="wizard-wrap">
      <div className="wizard">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <span className="muted small"><b>{firstTime ? t("Set up your startup profile") : t("Edit your startup profile")}</b>, {n === 5 ? t("optional step") : t("Step {n} of {total}", { n, total })}: {t(step.title)}</span>
          {firstTime && <button className="btn ghost sm" onClick={onSkip}>Skip for now</button>}
        </div>
        <div className="progress"><i style={{ width: `${Math.min(100, ((n as number) / total) * 100)}%` }} /></div>
        <div className="stepper">{steps.map((s) => (
          <button key={s.n} className={`${s.n === n ? "on" : ""} ${st.completed_steps.includes(s.n) ? "done" : ""}`}
            onClick={() => (s.n === 5 || st.completed_steps.includes(s.n) || s.n === st.next_step) && setN(s.n)}>
            <span className="num">{s.n === 5 ? "+" : s.n}</span>{s.title}</button>))}</div>
        <div className="card" style={{ padding: 26 }}>
          {step.questions.filter(visible).map((q) => (
            <div key={q.id} className="step-q">
              <h3>{q.title}{!q.required && n !== 5 && <span className="muted small"> ({t("optional")})</span>}</h3>
              {q.help && <p className="muted small hint">{q.help}</p>}
              <Field q={q} a={a} setV={setV} toggle={toggle} />
              {fieldErr[q.id === "location" ? "province" : q.id] && <div className="field-err">{fieldErr[q.id === "location" ? "province" : q.id]}</div>}
            </div>
          ))}
          {err && <div className="err" style={{ marginTop: 14 }}>{err}</div>}
          <div className="wizard-foot">
            <button className="btn ghost" disabled={n === 1} onClick={() => { setErr(""); setN(n === 5 ? 4 : (n as number) - 1); }}>Back</button>
            <button className="btn" disabled={saving} onClick={save}>
              {saving ? <><Spinner /> {t("Saving")}</> : n === 4 ? t("Save and see my profile") : n === 5 ? t("Save investor preferences") : t("Save and continue")}
            </button>
          </div>
        </div>
        <p className="muted small" style={{ textAlign: "center", marginTop: 14 }}>Each step is saved as soon as you press the button, so you can close the page and continue later.</p>
      </div>
    </div>
  );
}

function Field({ q, a, setV, toggle }: { q: StepQuestion; a: Answers; setV: (k: string, v: string | string[]) => void;
  toggle: (k: string, o: string, max?: number) => void }) {
  const v = (k: string) => (a[k] as string) || "";
  switch (q.type) {
    case "text": return <input value={v(q.id)} maxLength={q.max} onChange={(e) => setV(q.id, e.target.value)} />;
    case "textarea": return <><textarea rows={3} value={v(q.id)} maxLength={q.max} onChange={(e) => setV(q.id, e.target.value)} />
      <div className="muted small" style={{ textAlign: "end" }}>{v(q.id).length}/{q.max}</div></>;
    case "number": return <input inputMode="numeric" value={v(q.id)} onChange={(e) => setV(q.id, e.target.value)} placeholder="5000000" style={{ maxWidth: 260 }} />;
    case "date": return <input type="date" value={v(q.id)} onChange={(e) => setV(q.id, e.target.value)} style={{ maxWidth: 220 }} />;
    case "single": return <Choice options={q.options || {}} value={a[q.id]} onPick={(k) => setV(q.id, k)} />;
    case "multi": return <><Choice multi options={q.options || {}} value={a[q.id]} onPick={(k) => toggle(q.id, k, q.max_choices)} />
      {q.max_choices && <p className="muted small">{t("{a} of {b} chosen", { a: ((a[q.id] as string[]) || []).length, b: q.max_choices })}</p>}</>;
    case "stage": return <>
      <Choice options={q.options || {}} value={a.stage} onPick={(k) => setV("stage", k)} />
      <div className="g2 grid" style={{ marginTop: 12 }}>
        <div><label>How is it funded now?</label>
          <select value={v("funding_now")} onChange={(e) => setV("funding_now", e.target.value)}>
            <option value="">Choose one (optional)</option>
            {Object.entries(q.funding_options || {}).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
        <div><label>Do you plan to raise money?</label>
          <select value={v("raise_plan")} onChange={(e) => setV("raise_plan", e.target.value)}>
            <option value="">Choose one (optional)</option>
            {Object.entries(q.raise_options || {}).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
      </div></>;
    case "location": return <>
      <Choice options={q.options || {}} value={a.province} onPick={(k) => setV("province", k)} />
      <label style={{ marginTop: 12 }}>City</label>
      <input value={v("city")} maxLength={60} onChange={(e) => setV("city", e.target.value)} placeholder="For example Lahore" style={{ maxWidth: 320 }} /></>;
    default: return null;
  }
}

function Summary({ st, canEdit, firstTime, edit, onDone }: { st: StepState; canEdit: boolean; firstTime: boolean;
  edit: (n: number) => void; onDone: () => void }) {
  return (
    <div className="page" style={{ maxWidth: 980 }}>
      <div className="page-head">
        <div><h1>Startup profile</h1><p>Every member of the workspace sees and can edit this profile. StartupGauge uses it to tailor answers and your checklist.</p></div>
        <div style={{ minWidth: 220 }}>
          <div className="row" style={{ justifyContent: "space-between" }}><b>{t("{n}% complete", { n: st.completeness })}</b></div>
          <div className="progress" style={{ margin: "6px 0 0" }}><i style={{ width: `${st.completeness}%` }} /></div>
        </div>
      </div>
      {!st.finished && <div className="banner">{t("Finish your profile to get recommendations.")}{canEdit && st.next_step &&
        <button className="btn sm" onClick={() => edit(st.next_step!)}>{t("Continue at step {n}", { n: st.next_step })}</button>}</div>}
      <div className="grid g2">
        {st.cards.map((c) => (
          <div key={c.key} className="card profile-card">
            <div className="row" style={{ justifyContent: "space-between" }}>
              <h3 style={{ margin: 0 }}>{c.title}</h3>
              {canEdit && <button className="btn ghost sm" onClick={() => edit(c.step)}>{c.step === 5 && !st.completed_steps.includes(5) ? t("Add") : t("Edit")}</button>}
            </div>
            <dl>{c.rows.map((r) => <div key={r.field}><dt>{r.question}</dt>
              <dd className={r.answer === "Not answered" ? "muted" : ""}
                dir={r.answer !== "Not answered" && ["startup_name", "description"].includes(r.field) ? "auto" : undefined}>
                {r.parts ? r.parts.map((x, i) => <span key={i}>{i > 0 && (getLang() === "ur" ? "، " : ", ")}<span>{x}</span></span>) : r.answer}</dd></div>)}</dl>
          </div>
        ))}
      </div>
      {st.finished && <div className="wizard-foot"><span className="muted small">{st.updated_at ? t("Last saved {d}", { d: st.updated_at.replace("T", " ").slice(0, 16) }) : ""}</span>
        <button className="btn" onClick={onDone}>{firstTime ? t("Go to my dashboard") : t("Done")}</button></div>}
    </div>
  );
}
