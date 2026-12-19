import numpy as np
import sounddevice as sd
from threading import Event
from pynput import keyboard
from faster_whisper import WhisperModel

from functools import lru_cache


@lru_cache(maxsize=1)
def get_whisper():
    """Keep speech recognition on CPU to reserve GPU memory for Qwen."""
    print("Loading Whisper small on CPU...", flush=True)
    model = WhisperModel("small", device="cpu", compute_type="int8")
    print("Whisper running on CPU (INT8).", flush=True)
    return model


def listen(stop=None):
    whisper = get_whisper()
    audio_chunks = []
    started = Event()
    stopped = Event()
    cancelled = Event()

    def on_press(key):
        if key == keyboard.Key.f8:
            started.set()
        elif key == keyboard.Key.esc:
            cancelled.set()
            started.set()
            stopped.set()

    def on_release(key):
        if key == keyboard.Key.f8 and started.is_set():
            stopped.set()

    def capture_audio(indata, frames, time, status):
        audio_chunks.append(indata[:, 0].copy())

    print("Hold F8 to speak.")

    with keyboard.Listener(
        on_press=on_press,
        on_release=on_release
    ):
        while not started.wait(0.1):
            if stop is not None and stop.is_set():
                return ""

        if not stopped.is_set():
            with sd.InputStream(
                samplerate=16000,
                channels=1,
                dtype="float32",
                callback=capture_audio
            ):
                print("Listening...")
                while not stopped.wait(0.1):
                    if stop is not None and stop.is_set():
                        return ""

    if (stop is not None and stop.is_set()) or cancelled.is_set() or not audio_chunks:
        return ""

    audio = np.concatenate(audio_chunks)

    segments, _ = whisper.transcribe(audio, vad_filter=True)

    return " ".join(segment.text for segment in segments).strip()
