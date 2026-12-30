"""Browser screenshots and one-page integration checks. Run with Playwright + Edge."""
from pathlib import Path
import json
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
out = root / "docs/portfolio"
url = (root / "app/index.html").as_uri()
errors = []
results = {}
with sync_playwright() as w:
    b = w.chromium.launch(channel="msedge")
    p = b.new_page()
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.set_default_timeout(5000)
    for width in (390, 768, 1440, 1920):
        p.set_viewport_size(dict(width=width, height=940))
        p.goto(url)
        p.evaluate("scrollTo(0,0)")
        p.screenshot(path=out / f"after-{width}.png", full_page=True)
        p.screenshot(path=out / f"cover-{width}.png")
        for lang in ("zh","en"):
            assert p.evaluate("document.body.scrollWidth<=innerWidth"), (width,lang)
            for item in p.locator("nav a").all():
                item.click()
                assert p.evaluate("document.getElementById(new URLSearchParams(location.hash.slice(1)).get('section')).getBoundingClientRect().top<150")
            p.locator('[data-claim="C007"]').click()
            assert p.locator("dialog[open] #claim-C007.active").count()
            p.keyboard.press("Escape")
            p.locator("#lang").click()
        results[width] = "anchors, language, overflow, evidence passed"
    p.goto(url+"#view=gap&lang=en&map=class")
    assert p.locator("#access").bounding_box()["y"]<120
    p.locator(".stack").nth(2).click()
    assert p.evaluate("S.area==='yellow_east'")
    p.locator("#lang").click()
    assert p.evaluate("S.area==='yellow_east' && S.map==='class'")
    p.goto(url+"#view=plans&lang=en&budget=low")
    assert p.locator("#policy").bounding_box()["y"]<120
    p.locator('[data-key="extra"]').select_option("B3,P2-M")
    for sc in p.evaluate('ALLOWED.policy'):
        p.locator('[data-key="policy"]').select_option(sc)
        assert p.evaluate("document.querySelector('.group.active .name').textContent.includes(S.policy)")
    p.goto(url+"#view=evidence&lang=en")
    assert p.locator("dialog[open]").count()
    missing = [x for x in p.locator('a[href^="../"]').evaluate_all("a=>a.map(x=>x.getAttribute('href'))") if not (root/'app'/x).exists()]
    assert not missing, missing
    p.keyboard.press("Escape")
    with p.expect_download() as d:
        p.locator("#download").click()
    metrics=json.loads(d.value.path().read_text(encoding="utf8"))
    assert all(x["validation_status"]=="VALIDATED" and (root/x["evidence_path"]).exists() for x in metrics)
    assert p.evaluate("""D.metrics.every(x=>{
        const [type,...parts]=x.metric_id.split('|'), key=parts.join('|');
        switch(type){
          case 'gap': return x.value===x.denominator-G.reached[key];
          case 'reached': return x.value===G.reached[key];
          case 'gain': return x.value===P.gain[key];
          case 'age': return x.value===P.ages[key];
          case 'new_access': return x.value===G.new_access[key];
          case 'efficiency': return x.value===(P.n1[key]??P.gain['base|'+key+'|N1'])/x.denominator;
        }
    })""")
    assert not errors, errors
    results.update(browser=b.version, metrics=len(metrics), errors=errors)
    b.close()
(out / "browser.json").write_text(json.dumps(results,indent=2),encoding="utf8")
print(results)
