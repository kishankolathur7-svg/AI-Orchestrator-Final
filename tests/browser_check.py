"""Optional real Chromium UI check. Uses temporary data, no actual API calls."""
import pathlib,tempfile,threading,os
from playwright.sync_api import sync_playwright,expect
from app import make_server

def main():
    with tempfile.TemporaryDirectory() as tmp:
        server=make_server(tmp,0)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            with sync_playwright() as p:
                path=os.getenv("CHROMIUM_PATH")
                kwargs={"headless":True}
                if path:kwargs["executable_path"]=path
                if os.getenv("CHROMIUM_NO_SANDBOX")=="1":kwargs["args"]=["--no-sandbox"]
                browser=p.chromium.launch(**kwargs)
                ctx=browser.new_context(viewport={"width":1440,"height":900})
                page=ctx.new_page();errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(f"http://127.0.0.1:{server.server_port}")
                expect(page.get_by_role("heading",name="Your projects")).to_be_visible()
                assert page.locator(".metric-tile").count()==4
                page.get_by_role("button",name="AI infrastructure").click()
                expect(page.get_by_role("heading",name="AI infrastructure")).to_be_visible()
                assert page.locator(".provider-card").count()==6
                assert page.get_by_role("button",name="Test this provider").count()==6
                expect(page.get_by_role("button",name="Test this provider").first).to_be_disabled()
                page.get_by_role("button",name="Configure models").click()
                page.locator("#provider").select_option("hybrid")
                expect(page.locator("#hybridFields")).to_be_visible()
                page.locator("#cloud_daily_limit").fill("15")
                page.get_by_role("button",name="Save preferences").click()
                expect(page.locator("#modelLabel")).to_have_text("Hybrid routing")
                assert page.locator("#theme").input_value()=="light"
                assert page.locator("#cloud_daily_limit").input_value()=="15"
                assert not page.locator('input[name="cloud_consent"]').is_checked()
                page.get_by_role("button",name="Governance").click()
                expect(page.get_by_role("heading",name="Governance & operations")).to_be_visible()
                expect(page.get_by_text("Free storage",exact=True)).to_be_visible()
                page.get_by_role("button",name="Overview").click()
                page.get_by_role("button",name="New project").click()
                page.locator('[name="name"]').fill("Browser check")
                page.locator('[name="brief"]').fill("A small example project.")
                page.get_by_role("button",name="Create project").click()
                expect(page.get_by_role("heading",name="Browser check")).to_be_visible()
                page.get_by_role("button",name="Engineering studio").click()
                expect(page.get_by_role("heading",name="Engineering studio")).to_be_visible()
                page.get_by_role("button",name="New run").click()
                page.locator('[name="goal"]').fill("Build a test utility")
                page.locator('[name="manual"]').check()
                page.get_by_role("button",name="Create run").click()
                expect(page.get_by_role("heading",name="Build a test utility")).to_be_visible()
                page.get_by_role("button",name="Edit plan").click()
                expect(page.get_by_role("button",name="Validate and save")).to_be_visible()
                page.get_by_role("button",name="Validate and save").click()
                expect(page.get_by_text("Plan edited and validated.",exact=False)).to_be_visible()
                page.get_by_role("button",name="Overview").click()
                if os.getenv("NEXUS_SCREENSHOT_DIR"):
                    out=pathlib.Path(os.environ["NEXUS_SCREENSHOT_DIR"]);out.mkdir(parents=True,exist_ok=True)
                    page.screenshot(path=str(out/"overview.png"),full_page=True)
                    page.get_by_role("button",name="AI infrastructure").click()
                    page.screenshot(path=str(out/"providers.png"),full_page=True)
                page.set_viewport_size({"width":390,"height":844})
                page.locator("#mobileMenu").click()
                page.get_by_role("button",name="Overview").click()
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"),"mobile horizontal overflow"
                assert not errors,errors
                browser.close()
                print("Real Chromium: overview, infrastructure, settings, project creation, manual planning and mobile passed.")
        finally:server.shutdown();server.server_close()
if __name__=="__main__":main()
