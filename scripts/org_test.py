"""Organizations test: super admin -> organization admin -> team, each organization's own documents,
segregation between organizations, who sees what, and the question-quality monitor.

Run with the server on (Test.bat does this):  python -m scripts.org_test
Exit code 1 if any check fails.
"""
from __future__ import annotations

import io
import secrets
import sys
import time
import zipfile

from scripts import module1_test as T
from scripts.module1_test import check, sql

ON_CALL = ("Northwind Cloud on-call handbook. The on-call rotation changes every Tuesday at 10 am. "
           "The primary engineer answers pages within 15 minutes. Escalation goes to the platform lead, Zara Qureshi, "
           "if the primary engineer does not respond within 30 minutes. A deployment freeze applies every Friday "
           "after 4 pm and during the last three days of each quarter. Every incident needs a written postmortem "
           "within five working days, shared in the reliability channel. Database failover drills run on the first "
           "Monday of every month.")
OTHER = ("Saffron Foods kitchen manual. Ovens are cleaned every night after closing. The head chef, Bilal Ahmed, "
         "approves every new recipe before it goes on the menu. Deliveries are checked against the order sheet.")


def docx_bytes(paragraphs: list[str]) -> bytes:
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document '
           'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>' + body + "</w:body></w:document>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="xml" ContentType="application/xml"/></Types>')
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


def pdf_bytes(text: str) -> bytes:
    """A one-page PDF with one short line of text (no extra libraries)."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offs = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, start=1):
        offs.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    x = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    out += f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF".encode()
    return bytes(out)


def wait_ready(c, fid: str, secs: int = 180) -> dict:
    end = time.time() + secs
    while time.time() < end:
        f = next((x for x in c.get("/api/workspace/files").json()["files"] if x["id"] == fid), None)
        if f and f["status"] in ("ready", "failed"):
            return f
        time.sleep(1)
    return f or {}


def ask(c, q: str, mode: str = "offline") -> dict:
    r = c.post("/api/ask", json={"question": q, "mode": mode, "use_profile": False}, timeout=180)
    return r.json() if r.status_code == 200 else {"error": r.text, "sources": [], "agents": [], "answer": ""}


def org_cited(res: dict) -> bool:
    return any(s["domain"] == "org" and s["used"] for s in res.get("sources", []))


def main() -> int:
    tag = secrets.token_hex(3)
    T.area("Super admin creates an organization and invites its admin")
    sa, sa_email = T.new_account(tag, "Root")
    sql("update users set role='admin' where email=?", (sa_email,))
    adm, adm_email = T.new_account(tag, "Orgadmin")
    t0 = time.time()
    r = sa.post("/api/console/workspaces", json={"name": f"Northwind Cloud {tag}", "plan": "team", "admin_email": adm_email})
    check("super admin creates the organization", r.status_code == 200, r.text)
    ws_a = r.json().get("id")
    check("super admin is not made a member", not sql("select 1 from memberships where workspace_id=?", (ws_a,)))
    tok = T.wait_link(adm_email, "invite", t0)
    check("admin invite email sent", bool(tok))
    r = adm.post(f"/api/invites/{tok}/accept")
    check("invited person joins as the organization's admin", r.status_code == 200 and r.json().get("role") == "admin", r.text)
    r = adm.post("/api/console/workspaces", json={"name": "Sneaky", "plan": "team", "admin_email": "x@example.com"})
    check("an organization admin cannot create organizations", r.status_code == 403, r.status_code)

    T.area("Team and who may add documents")
    mem, mem_email = T.new_account(tag, "Member")
    t0 = time.time()
    r = adm.post("/api/workspace/invites", json={"email": mem_email, "role": "member"})
    check("admin invites a team member", r.status_code == 200, r.text)
    r = mem.post(f"/api/invites/{T.wait_link(mem_email, 'invite', t0)}/accept")
    check("member joins", r.status_code == 200 and r.json().get("role") == "member", r.text)
    files = adm.get("/api/workspace/files").json()
    check("new organization: only admins add documents by default", files["members_can_upload"] is False and files["can_upload"] is True)
    r = mem.post("/api/workspace/files", files={"file": ("notes.txt", b"Some team notes for testing.", "text/plain")})
    check("member cannot add documents while that is off", r.status_code == 403, r.status_code)
    r = mem.put("/api/workspace/settings", json={"members_can_upload": True})
    check("member cannot change the setting", r.status_code == 403, r.status_code)
    check("admin allows members to add documents", adm.put("/api/workspace/settings", json={"members_can_upload": True}).status_code == 200)
    r = mem.post("/api/workspace/files", files={"file": ("notes.txt", b"Some team notes for testing.", "text/plain")})
    check("member can add documents after that", r.status_code == 200, r.text)
    mem.delete(f"/api/workspace/files/{r.json().get('id')}")
    adm.put("/api/workspace/settings", json={"members_can_upload": False})

    T.area("The organization's own knowledge base")
    r = adm.post("/api/workspace/files", files={"file": ("oncall-handbook.txt", ON_CALL.encode(), "text/plain")})
    check("admin uploads the on-call handbook", r.status_code == 200, r.text)
    fid = r.json().get("id")
    f = wait_ready(adm, fid)
    check("file is indexed (ready, with passages)", f.get("status") == "ready" and (f.get("passages") or 0) > 0, f)
    rd = adm.post("/api/workspace/files", files={"file": ("release-checklist.docx", docx_bytes([
        "Release checklist for Northwind Cloud.", "Every release needs two approvals from senior engineers.",
        "Canary deployments run for one hour before a full rollout."]),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document")})
    fd = wait_ready(adm, rd.json().get("id"))
    check("Word file is read and indexed", fd.get("status") == "ready" and (fd.get("passages") or 0) > 0, fd)
    memo = adm.post("/api/workspace/files", files={"file": ("friday-memo.pdf", pdf_bytes("The office closes at 6 pm on Fridays."), "application/pdf")})
    fm = wait_ready(adm, memo.json().get("id"))
    check("a one-line PDF memo is indexed (short pages are kept)", fm.get("status") == "ready", fm)
    bad = adm.post("/api/workspace/files", files={"file": ("empty.pdf", b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF", "application/pdf")})
    fb = wait_ready(adm, bad.json().get("id"))
    check("unreadable PDF fails with a plain reason", fb.get("status") == "failed" and "could not be opened" in (fb.get("error") or ""), fb)
    adm.delete(f"/api/workspace/files/{bad.json().get('id')}")

    res = ask(mem, "Who does escalation go to if the on-call engineer does not respond?")
    check("member's answer comes from the organization's file", org_cited(res), res.get("answer", "")[:160])
    check("...and contains the fact (Zara Qureshi)", "Zara" in res.get("answer", ""), res.get("answer", "")[:200])
    check("...answered by the Organization Documents Agent",
          any(a["key"] == "org" for a in res.get("agents", [])), res.get("agents"))
    res2 = ask(mem, "When does the deployment freeze apply?")
    check("an internal-process question is not declined as off-topic", res2.get("route") == "in_scope" and org_cited(res2),
          f"{res2.get('route')} {res2.get('answer', '')[:120]}")
    check("answers from organization files are never reused for others (cache)",
          sql("select personalised from query_log where request_id=?", (res["request_id"],)) == [(1,)])
    src = next((s for s in res.get("sources", []) if s["domain"] == "org" and s["used"]), {})
    check("an organization source links to its file, and a member can open it",
          bool(src.get("file_id")) and mem.get(f"/api/workspace/files/{src.get('file_id')}/download").status_code == 200, src.get("title"))
    fb = mem.post("/api/feedback", json={"log_id": res["log_id"], "value": 1}).json()
    check("thumbs up on an organization answer keeps it out of the shared test set",
          fb.get("candidate_id") is None and not sql("select 1 from gold_candidates where query_log_id=?", (res["log_id"],)), fb)
    res3 = ask(mem, "How do I register a private limited company?")
    check("the shared startup knowledge base still answers for the organization",
          any(s["domain"] != "org" and s["used"] for s in res3.get("sources", [])), res3.get("answer", "")[:120])
    check("...and even that answer is not cached for other organizations",
          sql("select personalised from query_log where request_id=?", (res3["request_id"],)) == [(1,)])
    check("questions are logged with their organization",
          sql("select workspace_id from query_log where request_id=?", (res["request_id"],)) == [(ws_a,)])

    T.area("Segregation between organizations")
    other, other_email = T.new_account(tag, "Otherorg")
    other.post("/api/workspaces", json={"name": f"Saffron Foods {tag}", "plan": "free"})
    ws_b = other.get("/api/workspace").json().get("id")
    rb = ask(other, "Who does escalation go to if the on-call engineer does not respond?")
    check("another organization never gets the first organization's file", not org_cited(rb)
          and "Zara" not in rb.get("answer", "") and not any(s["domain"] == "org" for s in rb.get("sources", [])),
          rb.get("answer", "")[:160])
    ONCALL = "Who does escalation go to if the on-call engineer does not respond?"
    dm, do = ask(mem, ONCALL, "research_offline"), ask(other, ONCALL, "research_offline")
    check("deep research uses the organization's own file", "Zara" in dm.get("answer", ""), dm.get("answer", "")[:160])
    check("...is never reused for others", sql("select personalised from query_log where request_id=?", (dm.get("request_id"),)) == [(1,)])
    check("...and another organization's research never sees it", "Zara" not in do.get("answer", "")
          and not any(s["domain"] == "org" for s in do.get("sources", [])), do.get("answer", "")[:160])
    ob = other.post("/api/workspace/files", files={"file": ("kitchen.txt", OTHER.encode(), "text/plain")})
    wait_ready(other, ob.json().get("id"))
    ra = ask(mem, "Who approves new recipes before they go on the menu?")
    check("...and the first organization never gets the second one's file", "Bilal" not in ra.get("answer", "")
          and not any(s["title"] == "kitchen.txt" for s in ra.get("sources", [])), ra.get("answer", "")[:160])
    rb2 = ask(other, "Who approves new recipes before they go on the menu?")
    check("the second organization gets its own file", "Bilal" in rb2.get("answer", "") and org_cited(rb2), rb2.get("answer", "")[:160])
    check("a file id from another organization is Not found", other.get(f"/api/workspace/files/{fid}/download").status_code == 404)
    off = ask(other, "What is the price of tomatoes today in the market?")
    check("off-topic question is declined (for the quality monitor)", off.get("route") in ("out_of_scope", "live_data"), off.get("route"))
    off_id = off.get("log_id")

    T.area("Who sees what")
    for path in ("/api/experiments", "/api/eval/runs", "/api/console/summary", "/api/console/org-documents",
                 "/api/settings", "/api/quality/examples", "/api/monitor", "/api/lab?q=hello"):
        check(f"organization admin gets 403 for {path}", adm.get(path).status_code == 403, adm.get(path).status_code)
    check("member gets 403 for the quality page", mem.get("/api/quality").status_code == 403)
    check("member gets 403 for analytics", mem.get("/api/analytics").status_code == 403)
    check("super admin sees experiments and org documents",
          sa.get("/api/experiments").status_code == 200 and sa.get("/api/console/org-documents").status_code == 200)

    T.area("Question quality monitor")
    qa = adm.get("/api/quality", params={"status": "all", "days": 7}).json()
    check("organization admin sees only their organization's questions",
          qa.get("is_super") is False and all(i["workspace_id"] == ws_a for i in qa.get("items", [])), qa.get("scope"))
    check("...and no names or emails", all("user" not in k for i in qa.get("items", []) for k in i))
    qs = sa.get("/api/quality", params={"status": "all", "days": 7}).json()
    item = next((i for i in qs.get("items", []) if i["log_id"] == off_id), None)
    check("super admin sees every organization's problems, typed", item is not None and "declined" in item["kinds"]
          and item["workspace"] and item["workspace"].startswith("Saffron Foods"), item)
    check("super admin summary groups by organization", any(w["workspace_id"] == ws_b for w in qs.get("by_workspace", [])))
    check("organization admin cannot open another organization's question",
          adm.put(f"/api/quality/{off_id}", json={"status": "fixed"}).status_code == 404)
    check("organization admin cannot teach the shared router",
          adm.post(f"/api/quality/{off_id}/teach", json={"route": "in_scope"}).status_code == 403)
    r = sa.post(f"/api/quality/{off_id}/teach", json={"route": "in_scope"})
    check("super admin teaches the router: should be answered", r.status_code == 200, r.text)
    rc = sa.post(f"/api/quality/{off_id}/recheck").json()
    check("re-check with the updated router: no longer declined", rc.get("route") == "in_scope", rc)
    ex = [e for e in sa.get("/api/quality/examples").json() if e["text"].startswith("What is the price of tomatoes")]
    for e in ex:
        sa.delete(f"/api/quality/examples/{e['id']}")
    rc2 = sa.post(f"/api/quality/{off_id}/recheck").json()
    check("removing the example restores the old behaviour (for every organization)",
          rc2.get("route") in ("out_of_scope", "live_data"), rc2)
    r = sa.put(f"/api/quality/{off_id}", json={"status": "ignored", "note": "test"})
    check("super admin marks a problem as ignored", r.status_code == 200 and
          sql("select status from query_issue where log_id=?", (off_id,)) == [("ignored",)])
    csvr = sa.get("/api/quality/csv", params={"days": 7})
    check("quality list downloads as CSV", csvr.status_code == 200 and "question" in csvr.text.splitlines()[0])

    T.area("Chats stay inside the organization they were held in")
    chat = ask(mem, "Who does escalation go to if the on-call engineer does not respond?")
    cid = chat.get("conversation_id")
    mine = mem.post("/api/workspaces", json={"name": f"Own idea {tag}", "plan": "free"}).json()
    mem.post(f"/api/workspaces/{mine.get('id')}/switch")
    check("the chat is not listed in the person's other organization", cid not in [c["id"] for c in mem.get("/api/conversations").json()])
    check("...cannot be opened there", mem.get(f"/api/conversations/{cid}").status_code == 404)
    r = mem.post("/api/ask", json={"question": "Tell me more about that person", "mode": "offline", "conversation_id": cid}, timeout=180)
    check("...and cannot be continued there", r.status_code == 404, r.status_code)
    mem.post(f"/api/workspaces/{ws_a}/switch")
    check("it is there again after switching back", mem.get(f"/api/conversations/{cid}").status_code == 200)
    stolen = other.post("/api/ask", json={"question": "What is the term of a trade mark?", "mode": "offline",
                                          "request_id": chat["request_id"]}, timeout=180).json()
    check("another person's request id is not accepted", stolen.get("request_id") not in (None, chat["request_id"]))
    seen = other.get(f"/api/conversations/{stolen.get('conversation_id')}").text
    check("...and does not open that person's answer", "Zara" not in seen)
    check("a member does not see AI error texts or models", all(set(p) == {"provider", "configured", "status"}
          for p in mem.get("/api/health").json()["providers"]))
    check("the super admin does", "last_error" in sa.get("/api/health").json()["providers"][0])

    T.area("Roll-out to every organization and clean-up")
    r = sa.post("/api/console/org-documents/reindex")
    check("super admin re-indexes every organization's documents", r.status_code == 200 and r.json().get("queued", 0) >= 2, r.text)
    end = time.time() + 300
    while time.time() < end and sa.get("/api/console/org-documents").json()["reindex"]["running"]:
        time.sleep(1)
    f = next((x for x in adm.get("/api/workspace/files").json()["files"] if x["id"] == fid), {})
    check("files are ready again after the re-index", f.get("status") == "ready", f)
    check("admin deletes the handbook", adm.delete(f"/api/workspace/files/{fid}").status_code == 200)
    check("its passages are gone at once", sql("select count(*) from org_chunks where file_id=?", (fid,)) == [(0,)])
    res4 = ask(mem, "Who does escalation go to if the on-call engineer does not respond?")
    check("...and answers no longer use it", "Zara" not in res4.get("answer", ""), res4.get("answer", "")[:120])
    name_a = adm.get("/api/workspace").json()["name"]
    check("admin deletes the organization", adm.request("DELETE", "/api/workspace", json={"confirm_name": name_a}).status_code == 200)
    check("all its passages are removed", sql("select count(*) from org_chunks where workspace_id=?", (ws_a,)) == [(0,)])
    check("its chats and logged answers are removed too", sql("select (select count(*) from conversations where workspace_id=?) + "
          "(select count(*) from query_log where workspace_id=?)", (ws_a, ws_a)) == [(0,)])
    check("a former member's data export holds none of its answers", "Zara" not in mem.get("/api/account/export").text)
    name_b = other.get("/api/workspace").json()["name"]
    other.request("DELETE", "/api/workspace", json={"confirm_name": name_b})
    for c in (sa, adm, mem, other):
        c.request("DELETE", "/api/auth/account", json={"confirm": "DELETE", "password": T.PW})

    failed = [x for x in T.RESULTS if not x[2]]
    print(f"\n{len(T.RESULTS) - len(failed)} passed, {len(failed)} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
