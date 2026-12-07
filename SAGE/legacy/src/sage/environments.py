"""Screenshot observations and GUI actions on Chromium or an existing OSWorld VM."""

from __future__ import annotations

import math
import string
import struct
from contextlib import ExitStack

from .types import Action


_BROWSER_KEYS = {
    "ctrl": "Control", "control": "Control", "alt": "Alt", "option": "Alt",
    "shift": "Shift", "cmd": "Meta", "command": "Meta", "meta": "Meta",
    "win": "Meta", "super": "Meta", "enter": "Enter", "return": "Enter",
    "space": "Space", "esc": "Escape", "escape": "Escape", "tab": "Tab",
    "left": "ArrowLeft", "right": "ArrowRight", "up": "ArrowUp", "down": "ArrowDown",
    "home": "Home", "end": "End", "pgup": "PageUp", "pgdn": "PageDown",
    "pageup": "PageUp", "pagedown": "PageDown", "insert": "Insert",
    "backspace": "Backspace", "delete": "Delete", "del": "Delete",
    "capslock": "CapsLock", "printscreen": "PrintScreen",
}
_BROWSER_KEYS.update({f"f{i}": f"F{i}" for i in range(1, 25)})
_BROWSER_KEYS.update({k.lower(): k for k in _BROWSER_KEYS.values()})
_DESKTOP_KEYS = {
    "Meta": "win", "Control": "ctrl", "Escape": "esc", "ArrowLeft": "left",
    "ArrowRight": "right", "ArrowUp": "up", "ArrowDown": "down",
}


def _key(name: str) -> str:
    if len(name) == 1 and name in string.printable and name not in "\n\r\v\f\t":
        return name
    try:
        return _BROWSER_KEYS[name.lower()]
    except KeyError:
        raise ValueError(f"Unsupported key {name!r}") from None


def _check_positions(action: Action, width: int, height: int) -> None:
    for x_key, y_key in (("x", "y"), ("to_x", "to_y")):
        if x_key in action.args:
            x, y = action.args[x_key], action.args[y_key]
            if not (0 <= x < width and 0 <= y < height):
                raise ValueError(f"Point ({x}, {y}) is outside the {width}x{height} screenshot")


def _wheel_clicks(pixels: int) -> int:
    if pixels == 0:
        return 0
    return int(math.copysign(max(1, round(abs(pixels) / 120)), pixels))


class BrowserEnvironment:
    """Own an isolated Chromium session. Only page content is visible to the agent."""

    def __init__(self, url: str, *, width: int = 1280, height: int = 800,
                 headless: bool = True, executable_path: str | None = None):
        from playwright.sync_api import sync_playwright

        self._width, self._height = width, height
        with ExitStack() as resources:
            driver = resources.enter_context(sync_playwright())
            browser = driver.chromium.launch(headless=headless, executable_path=executable_path)
            resources.callback(browser.close)
            self._context = browser.new_context(
                viewport={"width": width, "height": height}, device_scale_factor=1,
                accept_downloads=False,
            )
            resources.callback(self._context.close)
            page = self._context.new_page()
            page.goto(url, wait_until="domcontentloaded")
            self._resources = resources.pop_all()

    def __enter__(self) -> BrowserEnvironment:
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()

    def close(self) -> None:
        self._resources.close()

    def _active_page(self):
        # A link may create a tab, and a popup may close itself after a selection.
        pages = self._context.pages
        if not pages:
            raise RuntimeError("The browser has no open page")
        return pages[-1]

    def observe(self) -> bytes:
        return self._active_page().screenshot(type="png", scale="css")

    def execute(self, action: Action) -> None:
        _check_positions(action, self._width, self._height)
        page = self._active_page()
        args = action.args
        match action.kind:
            case "click" | "double_click" | "right_click":
                page.mouse.click(args["x"], args["y"],
                                 button="right" if action.kind == "right_click" else "left",
                                 click_count=2 if action.kind == "double_click" else 1)
            case "move":
                page.mouse.move(args["x"], args["y"])
            case "drag":
                page.mouse.move(args["x"], args["y"])
                page.mouse.down()
                try:
                    page.mouse.move(args["to_x"], args["to_y"], steps=12)
                finally:
                    page.mouse.up()
            case "scroll":
                if "x" in args:
                    page.mouse.move(args["x"], args["y"])
                page.mouse.wheel(args["dx"], args["dy"])
            case "type":
                page.keyboard.insert_text(args["text"])
            case "press":
                page.keyboard.press(_key(args["key"]))
            case "hotkey":
                keys = [_key(name) for name in args["keys"]]
                with ExitStack() as held:
                    for modifier in keys[:-1]:
                        page.keyboard.down(modifier)
                        held.callback(page.keyboard.up, modifier)
                    page.keyboard.press(keys[-1])
            case "wait":
                page.wait_for_timeout(1000 * args["seconds"])
            case _:
                raise ValueError(f"The browser cannot execute {action.kind!r}")


class OSWorldEnvironment:
    """Borrow a reset DesktopEnv(action_space="computer_13"). Caller owns VM and grading."""

    def __init__(self, desktop_env, initial_observation: dict):
        if desktop_env.action_space != "computer_13":
            raise ValueError("OSWorldEnvironment requires DesktopEnv(action_space='computer_13')")
        self._desktop = desktop_env
        self._update(initial_observation)

    def _update(self, observation: dict) -> None:
        png = observation["screenshot"]
        if not isinstance(png, bytes) or not png.startswith(b"\x89PNG\r\n\x1a\n") or len(png) < 24:
            raise ValueError("OSWorld returned an invalid PNG observation")
        self._width, self._height = struct.unpack(">II", png[16:24])
        self._png = png
        self._delivered = False

    def observe(self) -> bytes:
        # A post-action observation is already captured by step(). A second
        # observation (e.g. completion review) should sample the guest again.
        if self._delivered:
            self._update({"screenshot": self._desktop.controller.get_screenshot()})
        self._delivered = True
        return self._png

    def _step(self, kind: str, **parameters) -> None:
        observation, _, _, _ = self._desktop.step(
            {"action_type": kind, "parameters": parameters}
        )
        self._update(observation)

    def execute(self, action: Action) -> None:
        _check_positions(action, self._width, self._height)
        args = action.args
        match action.kind:
            case "click" | "double_click" | "right_click":
                self._step(action.kind.upper(), **args)
            case "move":
                self._step("MOVE_TO", **args)
            case "drag":
                self._step("MOVE_TO", x=args["x"], y=args["y"])
                self._step("DRAG_TO", x=args["to_x"], y=args["to_y"])
            case "scroll":
                if "x" in args:
                    self._step("MOVE_TO", x=args["x"], y=args["y"])
                # Native desktop scrolling uses wheel detents. Positive y scrolls up.
                self._step("SCROLL", dx=_wheel_clicks(args["dx"]), dy=-_wheel_clicks(args["dy"]))
            case "type":
                if not args["text"].isascii():
                    raise ValueError("OSWorld computer_13 typing supports ASCII text only")
                self._step("TYPING", text=args["text"])
            case "press" | "hotkey":
                keys = [_key(name) for name in (
                    [args["key"]] if action.kind == "press" else args["keys"]
                )]
                keys = [_DESKTOP_KEYS.get(key, key.lower()) for key in keys]
                if action.kind == "press":
                    self._step("PRESS", key=keys[0])
                else:
                    self._step("HOTKEY", keys=keys)
            case "wait":
                # DesktopEnv.step("WAIT") sleeps twice for its pause argument.
                observation, _, _, _ = self._desktop.step("WAIT", pause=args["seconds"] / 2)
                self._update(observation)
            case _:
                raise ValueError(f"OSWorld cannot execute {action.kind!r}")
