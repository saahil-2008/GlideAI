from typing import TypedDict
from langgraph.graph import StateGraph, START, END
from PIL import ImageGrab
import ollama
import pyautogui
import subprocess
import time
import json
import logging
from voice_agent import listen
from PySide6.QtCore import Signal, Qt, QThread
from PySide6.QtWidgets import QApplication
from cursor_overlay import GlideCursor


#state
class GlideState(TypedDict, total=False):
    goal: str
    screenshot_path: str
    action: dict


worker = None


#nodes

def listen_to_user(state: GlideState):
    try:
        goal = listen().strip()

        if not goal:
            return {"goal": ""}

        print(f"You said: {goal}")

        return {"goal": goal}

    except Exception:
        logging.exception("Voice input failed")
        return {"goal": ""}

def capture_screen(state: GlideState):
    screenshot = ImageGrab.grab()
    screenshot.save("screen.png")

    return {"screenshot_path": "screen.png"}

def decide_action(state: GlideState):
    response = ollama.chat(
        model="qwen3-vl:4b",
        format="json",
        messages=[
            {
                "role": "system",
                "content": (
                    "Choose one next desktop action. "
                    "Return JSON using the action key. "
                    "Available actions: click (x, y: 0-1000), "
                    "type (text), press (key), open_app (app), "
                    "done (message), ask (message)."
                )
            },
            {
                "role": "user",
                "content": state["goal"],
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

    return {"action": parsed}




def execute_action(state: GlideState):
    action = state["action"]
    action_type = action["action"] #return the pure action eg: action : click (not the exact coordinates)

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

        if worker is not None:
            worker.begin_move.emit()
        try:
            pyautogui.moveTo(
                pixel_x, pixel_y,
                duration=0.6,
                tween=pyautogui.easeOutQuad
            )
        finally:
            if worker is not None:
                worker.end_move.emit()

        actual_x, actual_y = pyautogui.position()
        if abs(actual_x - pixel_x) > 3 or abs(actual_y - pixel_y) > 3:
            raise RuntimeError("Pointer moved away. Click cancelled.")
        pyautogui.click()

    elif action_type == "type":
        text = action.get("text")
        if not isinstance(text, str):
            raise ValueError(f"Invalid text for 'type' action: {text!r}")
        pyautogui.write(text, interval=0.05)

    elif action_type == "press":
        key = action.get("key")
        if not isinstance(key, str) or not key:
            raise ValueError(f"Invalid key for 'press' action: {key!r}")
        pyautogui.press(key)

    elif action_type == "open_app":
        app_name = action.get("app")
        if not isinstance(app_name, str):
            raise ValueError(f"Invalid app name: {app_name!r}")
        apps = {
            "calculator": "calc.exe",
            "notepad": "notepad.exe",
            "file explorer": "explorer.exe"
        }
        executable = apps.get(app_name.lower())
        if executable is None:
            raise ValueError(f"Unsupported app: {app_name!r}")
        subprocess.Popen([executable])

    else:
        raise ValueError(f"Unsupported desktop action: {action_type!r}")

    time.sleep(1)
    return {}

#routing nodes
def route_voice(state: GlideState):
    return "capture_screen" if state.get("goal") else END


def route_action(state: GlideState):
    if state.get("action", {}).get("action") in ("done", "ask"):
        return END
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
    ["execute_action", END]
)

builder.add_edge("execute_action", "capture_screen")

graph = builder.compile()

class AgentWorker(QThread):
    begin_move = Signal()
    end_move = Signal()

    def run(self):
        try:
            result = graph.invoke(
                {},
                config={"recursion_limit": 30}
            )

            print(
                result.get("action", {}).get(
                    "message", "Session ended."
                )
            )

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
    worker.finished.connect(app.quit)

    worker.start()
    app.exec()
    worker.wait()