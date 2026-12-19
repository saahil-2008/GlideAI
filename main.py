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
#state
class GlideState(TypedDict, total=False):
    goal: str
    screenshot_path: str
    action: dict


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
                    "Available actions: click (x, y: 0–1000), "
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

    return {"action": json.loads(response.message.content)}




def execute_action(state: GlideState):
    action = state["action"]
    action_type = action["action"] #return the pure action eg: action : click (not the exact coordinates)

    if action_type == "click":
        x, y = action["x"], action["y"]

        if not (0 <= x <= 1000 and 0 <= y <= 1000):
            raise ValueError("Invalid coordinates")

        width, height = pyautogui.size()
        pixel_x = round(x * (width - 1) / 1000)
        pixel_y = round(y * (height - 1) / 1000)

        pyautogui.moveTo(pixel_x, pixel_y, duration=0.5)
        pyautogui.click()

    elif action_type == "type":
        pyautogui.write(action["text"], interval=0.05)

    elif action_type == "press":
        pyautogui.press(action["key"])

    elif action_type == "open_app":
        apps = {
            "calculator": "calc.exe",
            "notepad": "notepad.exe",
            "file explorer": "explorer.exe"
        }
        subprocess.Popen([apps[action["app"].lower()]])

    else:
        raise ValueError("Unsupported desktop action")

    time.sleep(1)
    return {}

#routing nodes
def route_voice(state: GlideState):
    return "capture_screen" if state["goal"] else END


def route_action(state: GlideState):
    if state["action"]["action"] in ("done", "ask"):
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





