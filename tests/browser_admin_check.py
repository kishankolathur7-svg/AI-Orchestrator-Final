"""Optional real browser smoke: temporary fixture, no real provider requests."""
import pathlib,tempfile,threading,time,socket,sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from cryptography.fernet import Fernet
from playwright.sync_api import sync_playwright
import uvicorn
from server import Config,create_app
from nexus.accounts import Accounts

def run(output=None):
    with tempfile.TemporaryDirectory() as d:
        root=pathlib.Path(d);key=Fernet.generate_key().decode()
        with socket.socket() as sock:sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
        origin=f"http://127.0.0.1:{port}"
        accounts=Accounts(root,"",key);accounts.create("owner","test-owner-password",admin=True)
        server=uvicorn.Server(uvicorn.Config(create_app(Config(root,"",key,origin,True)),host="127.0.0.1",port=port,log_level="warning"))
        thread=threading.Thread(target=server.run,daemon=True);thread.start()
        try:
            for _ in range(100):
                if server.started:break
                time.sleep(.05)
            assert server.started
            with sync_playwright() as p:
                import shutil
                executable=shutil.which("chromium") or shutil.which("google-chrome")
                browser=p.chromium.launch(headless=True,executable_path=executable,args=["--no-sandbox"])
                page=browser.new_page(viewport={"width":1440,"height":1000});errors=[]
                page.on("pageerror",lambda error:errors.append(str(error)))
                page.goto(origin+"/login")
                page.locator("[name=username]").fill("owner");page.locator("[name=password]").fill("test-owner-password")
                page.get_by_role("button",name="Sign in").click();page.wait_for_url(origin+"/")
                page.locator("#hostedAdmin").wait_for(state="visible");page.locator("#hostedAdmin").click()
                page.get_by_role("heading",name="Platform control").wait_for()
                page.get_by_role("heading",name="owner",exact=True).wait_for()
                page.get_by_role("button",name="Invite user").click()
                page.locator("#createUser [name=username]").fill("guest")
                page.locator("#createUser [name=password]").fill("test-guest-password")
                page.get_by_role("button",name="Create account").click()
                page.get_by_role("heading",name="guest",exact=True).wait_for()
                page.get_by_role("button",name="Edit limits").click()
                page.locator(".edit-form [name=inference]").fill("25")
                page.get_by_role("button",name="Save limits").click()
                page.get_by_text("0 / 25",exact=True).wait_for()
                if output:
                    page.screenshot(path=str(pathlib.Path(output)/"admin-desktop.png"),full_page=True)
                page.set_viewport_size({"width":390,"height":844})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),"Admin mobile page overflow"
                if output:page.screenshot(path=str(pathlib.Path(output)/"admin-mobile.png"),full_page=True)
                page.get_by_role("button",name="Sign out").click();page.wait_for_url(origin+"/login")
                page.locator("[name=username]").fill("guest");page.locator("[name=password]").fill("test-guest-password")
                page.get_by_role("button",name="Sign in").click();page.wait_for_url(origin+"/")
                page.locator("#hostedAccount").wait_for(state="visible")
                assert page.locator("#hostedAdmin").is_hidden()
                page.goto(origin+"/account");page.get_by_text("0 / 25",exact=True).wait_for()
                assert page.locator("#adminLink").is_hidden()
                if output:
                    page.set_viewport_size({"width":1440,"height":1000})
                    page.screenshot(path=str(pathlib.Path(output)/"account-desktop.png"),full_page=True)
                assert not errors,errors
                browser.close()
            print("Browser check passed: login, admin page, user creation, quota editing, mobile overflow, regular user dashboard and role-hidden navigation.")
        finally:server.should_exit=True;thread.join(timeout=5)
if __name__=="__main__":
    import sys
    run(sys.argv[1] if len(sys.argv)>1 else None)
