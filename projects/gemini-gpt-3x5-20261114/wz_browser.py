from pathlib import Path
import base64, json, os, sys
from playwright.sync_api import sync_playwright
ROOT = Path(__file__).resolve().parent
def emit(value):
    print(json.dumps(value), flush=True)
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.environ["WG_CHROME"], args=["--no-sandbox","--disable-dev-shm-usage"])
    context = browser.new_context(viewport={"width":1280,"height":720}, accept_downloads=True)
    context.add_init_script("document.addEventListener('pointermove',e=>window.__wgPointerXY=[e.clientX,e.clientY],true)")
    page = context.new_page()
    tasks = {row["id"]:row for row in json.loads((ROOT/"base53.json").read_text())}
    page.goto("http://127.0.0.1:18353/"+tasks[sys.argv[1]]["path"].replace("/*",""), wait_until="domcontentloaded")
    page.locator("#root").locator(":scope > *").first.wait_for(state="attached")
    def frame():return base64.b64encode(page.screenshot(type="png",timeout=20000)).decode()
    emit({"image":frame()})
    for line in sys.stdin:
        action=json.loads(line)
        kind=action["type"]
        if kind=="close":break
        if kind=="click":page.mouse.click(action["x"],action["y"])
        elif kind=="hover":page.mouse.move(action["x"],action["y"])
        elif kind=="scroll":page.mouse.wheel(0,640 if action["direction"]=="down" else -640)
        elif kind=="press":page.keyboard.press(action["key"])
        elif kind=="type":page.keyboard.insert_text(action["text"])
        elif kind in ("dragTo","rightClick","mouseUp","mouseDown"):
            import wg_pointer;wg_pointer.execute(page,action)
        elif kind!="wait":raise ValueError(kind)
        page.wait_for_timeout(500 if kind!="wait" else 1000)
        emit({"image":frame()})
    context.close()
    browser.close()
