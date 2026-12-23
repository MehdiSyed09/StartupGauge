"""Layout check: every page at 1440, 1024, 768 and 390 px wide, light and dark.

Fails if a page scrolls sideways, an element spills off the screen, a button has no label, or text is
smaller than 11 px. Needs the app running (Test.bat starts it).   python -m scripts.layout_test
"""
from playwright.sync_api import sync_playwright
import sys, secrets, sqlite3
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import module1_test as T
a,email=T.new_account(secrets.token_hex(3),"Audit"); a.post("/api/workspaces", json={"name": "NovaCanvas by Manahil", "plan": "team"})
con=sqlite3.connect(T.DB); con.execute("update users set role='admin' where email=?",(email,)); con.commit(); con.close()
PAGES=["ask","startup","files","guides","team","plans","account","analytics","quality","lab","health","docs","users","console","system","experiments","eval"]
CHECK="""() => {
 const W=document.documentElement.clientWidth, out=[];
 if (document.documentElement.scrollWidth>W+1) out.push('PAGE_HSCROLL '+document.documentElement.scrollWidth+'>'+W);
 const seen=new Set();
 for (const el of document.querySelectorAll('body *')) {
   const r=el.getBoundingClientRect(); if(!r.width||!r.height) continue;
   const cs=getComputedStyle(el); if(cs.visibility==='hidden'||cs.display==='none') continue;
   if (r.right>W+2 && !el.closest('.table-wrap,.tbl-wrap,[style*="overflow"]')) {
     let p=el.parentElement, clipped=false; while(p){const o=getComputedStyle(p).overflowX; if(o==='auto'||o==='scroll'||o==='hidden'){clipped=true;break;} p=p.parentElement;}
     if(!clipped){const k='OVERFLOW '+el.tagName+'.'+(el.className&&el.className.baseVal===undefined?el.className:'').toString().slice(0,40); if(!seen.has(k)){seen.add(k);out.push(k+' right='+Math.round(r.right));}}
   }
   if ((el.tagName==='BUTTON'||el.tagName==='A') && !el.textContent.trim() && !el.getAttribute('aria-label') && !el.getAttribute('title')) { const k='NOLABEL '+el.tagName+'.'+String(el.className).slice(0,30); if(!seen.has(k)){seen.add(k);out.push(k);} }
   if (el.childNodes.length && [...el.childNodes].some(n=>n.nodeType===3&&n.textContent.trim()) && parseFloat(cs.fontSize)<11) { const k='TINY '+el.tagName+'.'+String(el.className).slice(0,30)+' '+cs.fontSize; if(!seen.has(k)){seen.add(k);out.push(k);} }
   if (el.scrollWidth>el.clientWidth+2 && (cs.overflowX==='hidden') && el.textContent.trim() && el.children.length===0 && cs.textOverflow!=='ellipsis') { const k='CLIPPED '+el.tagName+'.'+String(el.className).slice(0,30); if(!seen.has(k)){seen.add(k);out.push(k);} }
 }
 return out.slice(0,12);
}"""
res={}
with sync_playwright() as p:
  b=p.chromium.launch()
  for w,h in ((1440,900),(1024,768),(768,1024),(390,844)):
    for theme in ("light","dark"):
      pg=b.new_page(viewport={"width":w,"height":h},color_scheme=theme)
      pg.goto(T.URL); pg.wait_for_selector(".auth-card"); pg.wait_for_timeout(400)
      res[f"{w} {theme} login"]=pg.evaluate(CHECK); None
      pg.fill("input[type=email]",email); pg.fill("input[type=password]",T.PW); pg.click("form.auth-card button.btn.block"); pg.wait_for_selector(".topbar")
      pg.evaluate("sessionStorage.setItem('sg_skip_onboarding','1')")
      for n in PAGES:
        pg.goto(T.URL+"/#/"+n); pg.reload(); pg.wait_for_load_state("networkidle"); pg.wait_for_timeout(700)
        r=pg.evaluate(CHECK)
        if r: res[f"{w} {theme} {n}"]=r
      pg.close()
  b.close()
con=sqlite3.connect(T.DB); con.execute("delete from users where email=?",(email,)); con.commit(); con.close()
bad={k:v for k,v in res.items() if v}
for k,v in bad.items(): print("FAIL", k, v)
print(f"{'0 failed' if not bad else str(len(bad))+' failed'}  (18 pages x 4 widths x 2 themes)")
sys.exit(1 if bad else 0)
