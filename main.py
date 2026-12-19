from typing import TypedDict
from langgraph.graph import StateGraph, START, END
from PIL import ImageGrab, Image
import ollama
import pyautogui
import visual_launch as search
import time
import json
import logging
import signal
from threading import Event
from pathlib import Path
from tempfile import NamedTemporaryFile
from itertools import count
from pynput import keyboard
from PySide6.QtCore import QTimer
import re
import ctypes as ct
from ctypes import wintypes as win
from voice_agent import listen
from PySide6.QtCore import Signal, Qt, QThread
from PySide6.QtWidgets import QApplication
from cursor_overlay import GlideCursor


#state
class GlideState(TypedDict, total=False):
    goal: str
    screenshot_path: str
    action: dict
    history: list[dict]
    blocked: int
    pending_search: dict | None
    search_frame: Image.Image | None


worker = None
stop_requested = Event()


def check_stop():
    if stop_requested.is_set():
        raise InterruptedError("Glide stopped by user")


def point_at(x, y):
    check_stop()
    if worker is None or not hasattr(worker, "target"):
        return
    arrived = Event()
    worker.target.emit(x, y, arrived)
    if not arrived.wait(3):
        raise RuntimeError("Cursor timed out. Action cancelled.")
    check_stop()


def point_at_editor(tracking=False):
    info = GuiInfo()
    info.size = ct.sizeof(info)
    user = ct.windll.user32
    if not user.GetGUIThreadInfo(0, ct.byref(info)) or not info.focus:
        return
    caret = info.other[3]
    pt = win.POINT(info.caret.left, info.caret.bottom)
    if not caret or not user.ClientToScreen(win.HWND(caret), ct.byref(pt)):
        rect = win.RECT()
        if not user.GetWindowRect(win.HWND(info.focus), ct.byref(rect)):
            return
        pt = win.POINT(rect.left + 20, rect.top + 20)
    width, height = pyautogui.size()
    if 0 <= pt.x < width and 0 <= pt.y < height:
        x, y = pt.x / (width - 1), pt.y / (height - 1)
        if not tracking:
            point_at(x, y)
        elif worker is not None:
            worker.caret_position.emit(x, y)



#nodes

def listen_to_user(state: GlideState):
    try:
        goal = listen(stop_requested).strip()

        if not goal:
            return {"goal": ""}

        print(f"You said: {goal}")

        return {"goal": goal}

    except Exception:
        logging.exception("Voice input failed")
        return {"goal": ""}

SCREEN_PATH = Path(__file__).with_name("screen.png")
capture_numbers = count(1)


def save_latest(frame):
    # Publish a complete PNG so a live preview never sees a half-written image.
    with NamedTemporaryFile(dir=SCREEN_PATH.parent, prefix=".glide-", suffix=".tmp",
                            delete=False) as tmp:
        path = Path(tmp.name)
    try:
        frame.save(path, format="PNG", compress_level=2)
        for attempt in range(4):
            try:
                path.replace(SCREEN_PATH)
                break
            except PermissionError:
                if attempt == 3:
                    raise
                time.sleep(0.05)
    finally:
        path.unlink(missing_ok=True)
    print(f"Capture {next(capture_numbers)} updated {SCREEN_PATH.name}", flush=True)


def grab_screen():
    check_stop()
    if worker is not None:
        worker.end_move.emit()
    try:
        screenshot = ImageGrab.grab()
    finally:
        if worker is not None:
            worker.begin_move.emit()
    save_latest(screenshot)
    return screenshot


def capture_screen(state: GlideState):
    screenshot = grab_screen()
    return {
        "screenshot_path": str(SCREEN_PATH),
        "search_frame": screenshot if state.get("pending_search") else None,
    }


# Only verify simple Notepad goals against the foreground editor.
class GuiInfo(ct.Structure):
    _fields_ = [("size", win.DWORD), ("flags", win.DWORD),
                ("active", win.HWND), ("focus", win.HWND),
                ("other", win.HWND * 4), ("caret", win.RECT)]


def notepad_editor():
    user = ct.windll.user32
    info = GuiInfo()
    info.size = ct.sizeof(info)
    if not user.GetGUIThreadInfo(0, ct.byref(info)):
        return None

    def window_class(handle):
        name = ct.create_unicode_buffer(128)
        user.GetClassNameW(win.HWND(handle), name, len(name))
        return name.value.lower()

    if window_class(info.active) != "notepad":
        return None
    if window_class(info.focus) not in {"edit", "richeditd2dpt", "richedit50w"}:
        return None
    return info.focus


def editor_text(handle):
    buffer = ct.create_unicode_buffer(8192)
    count = ct.c_size_t()
    ok = ct.windll.user32.SendMessageTimeoutW(
        win.HWND(handle), 0x000D, len(buffer), buffer, 2, 300, ct.byref(count)
    )
    return buffer.value if ok else None


def stop(message, kind="ask"):
    return {"action": {"action": kind, "message": message}}


def decide_action(state: GlideState):
    history = state.get("history", [])
    check_stop()
    pending = state.get("pending_search")
    if pending:
        if pending["phase"] == "opened":
            return {"action": {"action": "type_query", "text": pending["name"]}}
        if pending["phase"] != "typed" or state.get("search_frame") is None:
            return stop("Missing search screenshot. Enter cancelled.")
        selection = search.review_search(pending, state["search_frame"], check_stop)
        if selection:
            return {"action": {"action": "confirm_search", "key": "enter",
                               "selection_text": selection}}
        if not state.get("blocked"):
            print("Selection unclear. Taking one fresh screenshot.", flush=True)
            return {"action": {"action": "observe"}, "blocked": 1}
        return stop("Could not visually confirm the selected app. Enter was not pressed.")
    goal = state["goal"]
    match = re.fullmatch(
        r"(?:please\s+)?open\s+notepad[.,]?\s+(?:and\s+)?(?:then\s+)?"
        r"(?:write|type)\s+(.+)", goal.strip(), re.I
    )
    target = match[1].strip().rstrip(".").strip("\"'“”") if match else ""
    if re.search(r"\b(?:then|and (?:save|close|open|click|press|send))\b", target, re.I):
        target = ""
    editor = notepad_editor() if target else None
    content = editor_text(editor) if editor else None
    if editor and content is not None and target.casefold() in content.casefold():
        return stop("Verified the requested text in Notepad.", "done")
    if len(history) >= 8:
        return stop("Stopped after eight actions without verified completion.")
    if target and editor:
        if content != "":
            return stop("The editor is not empty or cannot be read. Check Notepad.")
        if any(a.get("action") == "type" for a in history):
            return stop("Could not verify the text. Check Notepad before retrying.")
        if target.isascii() and target.isprintable():
            return {"action": {"action": "type", "text": target, "editor": editor}}
    if target and history and not editor:
        return stop("Cannot verify the active Notepad editor. Check focus and retry.")

    if target and not history:
        return {"action": {"action": "open_app", "app": "notepad"}}
    check_stop()
    response = ollama.chat(
        model="qwen3-vl:4b",
        format="json",
        options=search.QWEN_OPTIONS.copy(),
        messages=[
            {
                "role": "system",
                "content": (
                    "Choose one next desktop action. Check the screen for progress. "
                    "History lists attempted actions. Never repeat a launch or text entry. "
                    "If the goal is satisfied return done. If uncertain return ask. "
                    "Return JSON using the action key. "
                    "Available actions: click (x, y: 0-1000), "
                    "type (text), press (key), open_app (app), "
                    "done (message), ask (message)."
                )
            },
            {
                "role": "user",
                "content": json.dumps({"goal": goal, "history": history,
                                      "duplicate_blocked": bool(state.get("blocked"))}),
                "images": [state["screenshot_path"]]
            }
        ]
    )

    try:
        parsed = json.loads(response.message.content)
    except json.JSONDecodeError as exc:
        logging.warning("Invalid JSON from model: %s", exc)
        return {"action": {"action": "ask", "message": "Model returned invalid JSON."}}

    if not isinstance(parsed, dict) or not isinstance(parsed.get("action"), str):
        return {"action": {"action": "ask", "message": "Model response missing 'action' key."}}

    kind = parsed["action"]
    if kind not in {"click", "type", "press", "open_app", "ask", "done"}:
        return stop("Unsupported model action.")
    parsed.pop("editor", None)
    if target and (kind != "open_app" or str(parsed.get("app")).lower() != "notepad"):
        return stop("Notepad is not focused. Cannot verify the editor.")
    repeated = bool(history and parsed == history[-1])
    if kind in ("open_app", "type"):
        field = "app" if kind == "open_app" else "text"
        repeated = any(a.get("action") == kind and
                       str(a.get(field)).strip().casefold() ==
                       str(parsed.get(field)).strip().casefold() for a in history)
    if repeated:
        if state.get("blocked"):
            return stop("Repeated action blocked. Check the current screen.")
        return {"action": {"action": "observe"}, "blocked": 1}
    return {"action": parsed}




def execute_action(state: GlideState):
    check_stop()
    action = state["action"]
    action_type = action["action"]
    pending = state.get("pending_search")

    if action_type == "click":
        x, y = action.get("x"), action.get("y")
        if (
            isinstance(x, bool)
            or isinstance(y, bool)
            or not isinstance(x, (int, float))
            or not isinstance(y, (int, float))
            or not (0 <= x <= 1000 and 0 <= y <= 1000)
        ):
            raise ValueError(f"Invalid coordinates: x={x!r}, y={y!r}")

        width, height = pyautogui.size()
        pixel_x = round(x * (width - 1) / 1000)
        pixel_y = round(y * (height - 1) / 1000)

        point_at(x / 1000, y / 1000)
        pyautogui.moveTo(pixel_x, pixel_y)
        actual_x, actual_y = pyautogui.position()
        if abs(actual_x - pixel_x) > 3 or abs(actual_y - pixel_y) > 3:
            raise RuntimeError("Pointer moved away. Click cancelled.")
        check_stop()
        pyautogui.click()

    elif action_type == "type":
        text = action.get("text")
        if not isinstance(text, str):
            raise ValueError(f"Invalid text for 'type' action: {text!r}")
        point_at_editor()
        check_stop()
        if "editor" in action and (
            action["editor"] != notepad_editor() or editor_text(action["editor"]) != ""
        ):
            raise RuntimeError("Notepad focus changed. Typing cancelled.")
        for char in text:
            check_stop()
            if "editor" in action and notepad_editor() != action["editor"]:
                raise RuntimeError("Notepad lost focus. Stopped typing.")
            pyautogui.write(char, interval=0.065, _pause=False)
            point_at_editor(tracking=True)

    elif action_type == "press":
        key = action.get("key")
        if not isinstance(key, str) or not key:
            raise ValueError(f"Invalid key for 'press' action: {key!r}")
        pyautogui.press(key)

    elif action_type == "open_app":
        app_name = action.get("app")
        if not isinstance(app_name, str):
            raise ValueError(f"Invalid app name: {app_name!r}")
        pending = search.open_search(app_name, point_at, check_stop)

    elif action_type == "type_query":
        pending = search.type_query(pending, point_at, check_stop)
        time.sleep(0.45)

    elif action_type == "confirm_search":
        search.press_enter(pending, action["selection_text"], grab_screen, check_stop)
        app_name = pending["name"]
        pending = None
        if app_name.casefold() == "notepad":
            deadline = time.monotonic() + 6
            while not notepad_editor():
                check_stop()
                if time.monotonic() >= deadline:
                    raise RuntimeError("Notepad editor did not gain focus. No text entered.")
                time.sleep(0.1)

    else:
        raise ValueError(f"Unsupported desktop action: {action_type!r}")

    time.sleep(0.3)
    record = {k: v for k, v in action.items() if k != "editor"}
    return {"history": [*state.get("history", []), record], "blocked": 0,
            "pending_search": pending, "search_frame": None}

#routing nodes
def route_voice(state: GlideState):
    return "capture_screen" if state.get("goal") else END


def route_action(state: GlideState):
    if state.get("action", {}).get("action") in ("done", "ask"):
        return END
    if state["action"]["action"] == "observe":
        return "capture_screen"
    return "execute_action"

builder = StateGraph(GlideState)

# Register nodes
builder.add_node("listen_to_user", listen_to_user)
builder.add_node("capture_screen", capture_screen)
builder.add_node("decide_action", decide_action)
builder.add_node("execute_action", execute_action)

# Connect nodes
builder.add_edge(START, "listen_to_user")

builder.add_conditional_edges(
    "listen_to_user",
    route_voice,
    ["capture_screen", END]
)

builder.add_edge("capture_screen", "decide_action")

builder.add_conditional_edges(
    "decide_action",
    route_action,
    ["execute_action", "capture_screen", END]
)

builder.add_edge("execute_action", "capture_screen")

graph = builder.compile()

class AgentWorker(QThread):
    caret_position = Signal(float, float)
    target = Signal(float, float, object)
    begin_move = Signal()
    end_move = Signal()

    def run(self):
        try:
            result = graph.invoke(
                {},
                config={"recursion_limit": 48}
            )

            print(
                result.get("action", {}).get(
                    "message", "Session ended."
                )
            )

        except InterruptedError:
            print("Glide stopped by user.")
        except Exception:
            logging.exception("Glide stopped")





if __name__ == "__main__":
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)

    cursor = GlideCursor()
    worker = AgentWorker()

    sync = Qt.ConnectionType.BlockingQueuedConnection
    worker.begin_move.connect(cursor.begin_move, sync)
    worker.end_move.connect(cursor.end_move, sync)
    worker.target.connect(cursor.animate_to)
    worker.caret_position.connect(cursor.track_caret)
    worker.finished.connect(app.quit)
    signal.signal(signal.SIGINT, lambda *_: stop_requested.set())
    heartbeat = QTimer()
    heartbeat.timeout.connect(lambda: None)
    heartbeat.start(100)
    hotkey = keyboard.Listener(
        on_press=lambda key: stop_requested.set() if key == keyboard.Key.f10 else None
    )
    hotkey.start()
    print("F10 to stop Glide. Ctrl+C also works in the terminal.", flush=True)

    cursor.begin_move()
    worker.start()
    app.exec()
    hotkey.stop()
    worker.wait()
