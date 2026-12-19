import numpy as np
import sounddevice as sd
from threading import Event
from pynput import keyboard
from faster_whisper import WhisperModel

import logging
from functools import lru_cache


@lru_cache(maxsize=1)
def get_whisper():
    print("Loading Whisper small (first run may download the model)...", flush=True)
    try:
        model = WhisperModel("small", device="cuda", compute_type="int8_float16")
        # CUDA libraries may only load on the first actual inference.
        segments, _ = model.transcribe(
            np.zeros(16000, dtype=np.float32), language="en", beam_size=1
        )
        list(segments)
        return model
    except (RuntimeError, OSError) as exc:
        logging.warning("GPU speech recognition unavailable (%s). Using CPU.", exc)
    return WhisperModel("small", device="cpu", compute_type="int8")


def listen():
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
        started.wait()

        if not stopped.is_set():
            with sd.InputStream(
                samplerate=16000,
                channels=1,
                dtype="float32",
                callback=capture_audio
            ):
                print("Listening...")
                stopped.wait()

    if cancelled.is_set() or not audio_chunks:
        return ""

    audio = np.concatenate(audio_chunks)

    segments, _ = whisper.transcribe(audio, vad_filter=True)

    return " ".join(segment.text for segment in segments).strip()