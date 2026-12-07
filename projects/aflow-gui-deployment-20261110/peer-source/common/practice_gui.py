"""A real local browser practice interface, with scoring confined to trusted code."""
from pathlib import Path
import os
import time

HTML = """<!doctype html><html><head><style>
body{margin:0;font:22px Arial;background:#f3f6fc;color:#193354} header{padding:18px}
input{position:absolute;left:40px;top:85px;width:300px;height:42px;font:24px Arial}
#tile{position:absolute;left:450px;top:100px;width:100px;height:70px;background:#55aaff;touch-action:none}
#feedback{position:absolute;left:40px;top:220px;width:700px;background:#fff;min-height:90px}
#sheet{height:1600px} </style></head><body><header>Local GUI practice / offline integration only</header>
<input placeholder="Enter text here"/><div id="tile">Drag me</div><div id="feedback">Ready</div><div id="sheet"></div>
<script>window.audit={input:false,scroll:false,hotkey:false,drag:false,double:false};
const tile=document.querySelector('#tile'), box=document.querySelector('input'), fb=document.querySelector('#feedback');
function update(){fb.textContent=JSON.stringify(window.audit)}
box.addEventListener('input',()=>{audit.input=box.value==='aflow';update()});
addEventListener('wheel',()=>{audit.scroll=true;update()});
addEventListener('keydown',e=>{if(e.ctrlKey&&e.key.toLowerCase()==='a'){audit.hotkey=true;update()}});
tile.addEventListener('dblclick',()=>{audit.double=true;update()});
tile.addEventListener('pointerdown',e=>{tile.setPointerCapture(e.pointerId);tile.dataset.down='1';tile.dataset.startX=e.clientX;tile.dataset.startY=e.clientY;tile.dataset.moved='0'});
tile.addEventListener('pointermove',e=>{if(tile.dataset.down==='1'){if(Math.abs(e.clientX-tile.dataset.startX)+Math.abs(e.clientY-tile.dataset.startY)>30){tile.dataset.moved='1'}tile.style.left=(e.clientX-50)+'px';tile.style.top=(e.clientY-35)+'px'}});
tile.addEventListener('pointerup',()=>{if(tile.dataset.down==='1'){if(tile.dataset.moved==='1'){audit.drag=true}delete tile.dataset.down;update()}});
</script></body></html>"""


class PracticeGUI:
    def __init__(self, task=None):
        self.driver = self.browser = None

    def __enter__(self):
        from playwright.sync_api import sync_playwright
        self.driver = sync_playwright().start()
        candidates = [os.environ.get("AFLOW_BROWSER", ""),
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"]
        executable = next((p for p in candidates if p and Path(p).is_file()), None)
        try:
            self.browser = self.driver.chromium.launch(headless=True, executable_path=executable)
            self.page = self.browser.new_page(viewport={"width": 800, "height": 600}, device_scale_factor=1)
            self.page.set_content(HTML)
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def screenshot(self):
        return self.page.screenshot(type="png", animations="disabled")

    def act(self, action):
        kind = action["type"]
        if kind in ("click", "double_click"):
            self.page.mouse.click(action["x"], action["y"], click_count=2 if kind == "double_click" else 1)
        elif kind == "type":
            self.page.keyboard.insert_text(action["text"])
        elif kind == "hotkey":
            self.page.keyboard.press("+".join(action["keys"]))
        elif kind == "scroll":
            self.page.mouse.wheel(action["dx"], action["dy"])
            self.page.wait_for_timeout(80)
        elif kind == "drag":
            self.page.mouse.move(action["x"], action["y"])
            self.page.mouse.down()
            self.page.mouse.move(action["to_x"], action["to_y"], steps=8)
            self.page.mouse.up()
        elif kind == "wait":
            time.sleep(action["seconds"])

    def score(self):
        # Evaluator-only DOM access; never exposed through candidate capabilities.
        audit = self.page.evaluate("window.audit")
        return sum(bool(v) for v in audit.values()) / len(audit)

    def __exit__(self, *_):
        if self.browser:
            self.browser.close()
        if self.driver:
            self.driver.stop()
