"""End-to-end interaction checks for the built dashboard (Test Plan, ST-01 to ST-58).

Build and serve first:
    npm run build
    node scripts/serve.mjs dist 4173 /canopypulse-dashboard/
Then:
    python tests/e2e/dashboard_ui_check.py [base_url]
Exits with status 1 if any check fails or the browser console reports an error."""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright
B = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:4173/canopypulse-dashboard/"
S = str(Path(__file__).resolve().parent / "fixtures") + "/"
res=[]
def ok(name, cond): res.append(("PASS" if cond else "FAIL")+"  "+name)
with sync_playwright() as p:
    b=p.chromium.launch(); pg=b.new_page(viewport={"width":1280,"height":900})
    from urllib.parse import urlparse
    hosts=set(); pg.on("request", lambda r: hosts.add(urlparse(r.url).netloc))
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text) if m.type=="error" else None)
    pg.goto(B+"#/"); pg.wait_for_timeout(1500)
    # theme toggle
    pg.click("button[title='Dark theme']"); pg.wait_for_timeout(200)
    ok("dark theme sets data-theme", pg.evaluate("document.documentElement.dataset.theme")=="dark")
    bg=pg.evaluate("getComputedStyle(document.body).backgroundColor"); ok(f"dark body bg {bg}", bg=="rgb(11, 17, 13)")
    pg.reload(); pg.wait_for_timeout(800); ok("theme persists after reload", pg.evaluate("document.documentElement.dataset.theme")=="dark")
    pg.click("button[title='Light theme']"); pg.wait_for_timeout(200)
    ok("light theme", pg.evaluate("getComputedStyle(document.body).backgroundColor")=="rgb(241, 244, 238)")
    # chart hover tooltip
    svg=pg.locator(".chart svg").first; svg.scroll_into_view_if_needed(); pg.wait_for_timeout(700); bb=svg.bounding_box()
    pg.mouse.move(bb["x"]+bb["width"]*0.7, bb["y"]+bb["height"]*0.5); pg.wait_for_timeout(200)
    ok("line tooltip appears", pg.locator(".tooltip").count()>0)
    # table toggle
    pg.locator("button:has-text('Table')").first.click(); pg.wait_for_timeout(200)
    ok("table view renders rows", pg.locator("table.data tbody tr").count()>10)
    # nav
    pg.click("nav.nav a[href='#/indices']"); pg.wait_for_timeout(1200)
    ok("route to indices", "Vegetation indices" in pg.locator("h1").inner_text())
    pg.fill("input[aria-label='Search indices']","NDRE"); pg.wait_for_timeout(200)
    ok("search filters list", pg.locator(".index-item").count()>=1 and pg.locator(".index-item").count()<6)
    pg.locator(".index-item:has-text('NDRE')").first.click(); pg.wait_for_timeout(1200)
    ok("select NDRE updates URL", "k=NDRE" in pg.url); ok("detail shows NDRE", pg.locator(".detail-head h2").inner_text()=="NDRE")
    pg.click("button:has-text('245 + tiles')"); pg.wait_for_timeout(1200)
    ok("tile lines drawn", pg.locator(".chart svg path").count()>60)
    # brush zoom
    svg=pg.locator(".chart svg").first; svg.scroll_into_view_if_needed(); pg.wait_for_timeout(200); bb=svg.bounding_box()
    pg.mouse.move(bb["x"]+bb["width"]*0.5, bb["y"]+bb["height"]*0.5); pg.mouse.down(); pg.mouse.move(bb["x"]+bb["width"]*0.8, bb["y"]+bb["height"]*0.5, steps=8); pg.mouse.up(); pg.wait_for_timeout(300)
    ok("brush zoom shows range text", "double-click to reset" in pg.locator(".chart").first.inner_text())
    pg.click("button:has-text('Unreliable')"); pg.wait_for_timeout(200)
    ok("unreliable filter with search NDRE -> 0 items", pg.locator(".index-item").count()==0)
    pg.fill("input[aria-label='Search indices']",""); pg.wait_for_timeout(200)
    ok(f"unreliable count = {pg.locator('.index-item').count()}", pg.locator(".index-item").count()==9)
    # spatial
    pg.goto(B+"#/spatial"); pg.wait_for_timeout(1500)
    rects=pg.locator(".tilemap svg rect"); ok("tilemap tiles", rects.count()>50)
    rects.nth(20).click(); pg.wait_for_timeout(300)
    ok("tile selected -> series chart", "against the scene" in pg.content())
    pg.click("button[aria-label='Play through the season']"); pg.wait_for_timeout(900)
    d1=pg.locator(".player .date").inner_text(); pg.wait_for_timeout(600); d2=pg.locator(".player .date").inner_text()
    ok(f"player advances {d1}->{d2}", d1!=d2)
    pg.click("button[aria-label='Pause']")
    pg.click("button.tab:has-text('Shared curve')"); pg.wait_for_timeout(1500)
    pg.click(".seg button:has-text('Zones')"); pg.wait_for_timeout(300); ok("zones legend", "Zone 1" in pg.content())
    pg.click("button.tab:has-text('Onset dates')"); pg.wait_for_timeout(500); ok("onset tab table", pg.locator("table.data tbody tr").count() >= 12)
    pg.goto(B+"#/illumination"); pg.wait_for_timeout(1200)
    for t in ["Response curve", "Variance explained", "Noise removed", "Effect on the spring rise"]:
        pg.click(f"button.tab:has-text(\"{t}\")"); pg.wait_for_timeout(400); ok(f"illum tab {t}", pg.locator(".tabpanel svg").count() > 0)
    # spectra cube
    pg.goto(B+"#/spectra"); pg.wait_for_timeout(2000)
    cv=pg.locator(".cube canvas"); bb=cv.bounding_box(); pg.mouse.click(bb["x"]+bb["width"]*0.4, bb["y"]+bb["height"]*0.6); pg.wait_for_timeout(400)
    ok("cube click -> spectrum", "Point 1" in pg.content())
    # index image: coloured pixels, not grey
    px=pg.evaluate("""() => { const c=document.querySelector('#frame-viewer canvas'); const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
        let col=0; for (let i=0;i<d.length;i+=4) if (Math.abs(d[i]-d[i+1])>12 || Math.abs(d[i+1]-d[i+2])>12) col++; return col/(d.length/4); }""")
    ok(f"index image is in colour ({px:.0%} coloured pixels)", px > 0.5)
    bb=pg.locator("#frame-viewer canvas").bounding_box(); pg.mouse.move(bb["x"]+bb["width"]*0.5, bb["y"]+bb["height"]*0.5); pg.wait_for_timeout(300)
    ok("hover reads the index value", "Pixel (" in pg.locator(".index-readout").inner_text())
    pg.click("#frame-viewer button:has-text('Colour composite')"); pg.wait_for_timeout(400)
    ok("colour composite mode", "near-infrared" in pg.locator("#frame-viewer").inner_text())
    pg.click("#frame-viewer button:has-text('Index image')"); pg.wait_for_timeout(300)
    sel=pg.locator("#frame-viewer select").first; sel.select_option(index=0); pg.wait_for_timeout(1500)
    ok("frame switch loads", "45-image" in pg.locator("#frame-viewer .frame-title").inner_text())
    ok("gallery draws 14 trusted indices", pg.locator(".index-gallery canvas").count() == 14)
    pg.locator(".index-tile:has-text('WI_WBI')").click(); pg.wait_for_timeout(800)
    ok("gallery opens the index in the viewer", pg.locator("#frame-viewer select").nth(1).input_value() == "WI_WBI")
    ok("season strip draws every frame of the camera", pg.locator(".season-strip canvas").count() >= 2)
    # models
    pg.goto(B+"#/models"); pg.wait_for_timeout(1500)
    pg.click(".run-card:has-text('Daily means')"); pg.wait_for_timeout(300)
    ok("run switch", pg.locator(".run-card[aria-pressed=true]").inner_text().startswith("Daily means"))
    for t in ["By index", "Does dense input help?", "All models compared"]:
        pg.click(f"button.tab:has-text(\"{t}\")"); pg.wait_for_timeout(500); ok(f"models tab {t}", pg.locator(".tabpanel .card").count() > 0)
    pg.click("button.tab:has-text('By index')"); pg.wait_for_timeout(400)
    pg.click("button:has-text('LSTM - ridge')"); pg.wait_for_timeout(200); ok("diff matrix", "LSTM minus ridge" in pg.content())
    # methods csv upload
    pg.goto(B+"#/methods"); pg.wait_for_timeout(1200)
    pg.set_input_files("input[type=file]", S+"mini.csv"); pg.wait_for_timeout(800)
    ok("csv upload plots", "Your file: mini.csv" in pg.content() and pg.locator(".chart svg").count()>0)
    # evidence
    pg.goto(B+"#/evidence?tab=library"); pg.wait_for_timeout(1000)
    n0=pg.locator("ol.lit li").count(); pg.click("button:has-text('Show all')"); pg.wait_for_timeout(200); n1=pg.locator("ol.lit li").count()
    ok(f"lit show all {n0}->{n1}", n1>n0)
    pg.click("button.tab:has-text('Ground truth')"); pg.wait_for_timeout(400)
    pg.locator(".gt-item summary").first.click(); ok("gt expands", pg.locator(".gt-item[open]").count()==1)
    tabs=[t.strip() for t in pg.locator("button.tab").all_inner_texts()]; ok(f"tabs {tabs}", tabs==["Study library","Ground truth","Methods in the literature"])
    pg.click("button.tab:has-text('Methods in the literature')"); pg.wait_for_timeout(400)
    pg.click(".stage-pill:has-text('Spatial coherence')"); pg.wait_for_timeout(200); ok("stage switch", "72 of 72" in pg.locator(".stage-detail").inner_text())
    # collapsible sidebar
    pg.goto(B+"#/"); pg.wait_for_timeout(800)
    pg.click("button.collapse-btn"); pg.wait_for_timeout(500)
    ok("sidebar collapses", "collapsed" in pg.locator(".shell").get_attribute("class"))
    w=pg.evaluate("document.querySelector('.sidebar').getBoundingClientRect().width"); ok(f"collapsed width {w}", w<80)
    pg.reload(); pg.wait_for_timeout(800); ok("collapse persists", "collapsed" in pg.locator(".shell").get_attribute("class"))
    pg.click("button.collapse-btn"); pg.wait_for_timeout(400); ok("sidebar expands", "collapsed" not in pg.locator(".shell").get_attribute("class"))
    # BIFoR site data pages
    # merged pages: /water and /contrast are old links that must land on the right tab
    for route, title, tab in [("weather", "Weather, soil & water use", "Weather"), ("water", "Weather, soil & water use", "Water use & onset"),
                              ("stress", "Dry-spell stress", None), ("traits", "eCO2 vs aCO2", "Leaf traits"),
                              ("contrast", "eCO2 vs aCO2", "Camera contrast"), ("weather-adjusted", "Weather-adjusted indices", None),
                              ("multimodal", "Multimodal models", None)]:
        pg.goto(B+"#/"+route); pg.wait_for_timeout(1300)
        sel = pg.locator("button.tab[aria-selected='true']").all_inner_texts() if tab else []
        ok(f"{route} page renders charts", title in pg.locator("h1").inner_text() and pg.locator(".chart svg").count() >= 1
           and (tab is None or any(s.strip().startswith(tab) for s in sel)))
    pg.goto(B+"#/stress?index=NDVI"); pg.wait_for_timeout(1300)
    ok("stress map draws tiles", pg.locator(".tilemap svg rect").count() > 50)
    pg.goto(B+"#/weather?tab=soil"); pg.wait_for_timeout(1300)
    ok("soil tab shows six arrays", pg.locator(".legend >> text=/A[1-6] \\(/").count() >= 6)
    # 404 route
    pg.goto(B+"#/nope"); pg.wait_for_timeout(500); ok("not found page", "Page not found" in pg.content())
    # mobile nav
    m=b.new_page(viewport={"width":390,"height":800}); m.goto(B+"#/"); m.wait_for_timeout(1000)
    m.click("button[aria-label='Open navigation']"); m.wait_for_timeout(300)
    ok("mobile drawer opens", "nav-open" in m.locator(".shell").get_attribute("class"))
    m.click("nav.nav a[href='#/data']"); m.wait_for_timeout(800)
    ok("drawer closes on navigate", "nav-open" not in m.locator(".shell").get_attribute("class"))
    ok("no request leaves the site (privacy)", hosts <= {urlparse(B).netloc})
    b.close()
print("\n".join(f"{i + 1:02d} {r}" for i, r in enumerate(res)))
print("console errors:", errs or "none")
fails = [r for r in res if r.startswith("FAIL")]
print(f"{len(res) - len(fails)} of {len(res)} checks passed")
sys.exit(1 if fails or errs else 0)
