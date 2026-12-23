"""Medien-Capture: Mikrofon, Webcam, Screen-Recording als animiertes GIF."""
from __future__ import annotations

import tempfile
import time
from pathlib import Path


# ---------- Mikrofon ----------
def mikrofon_aufnehmen(sek: float = 5.0, geraet: int | str | None = None, samplerate: int = 44100) -> Path:
    import numpy as np  # noqa: F401 - sounddevice bringt es mit
    import sounddevice as sd
    import soundfile as sf

    sek = max(0.5, min(60.0, float(sek)))
    aufnahme = sd.rec(
        int(sek * samplerate),
        samplerate=samplerate,
        channels=1,
        dtype="int16",
        device=geraet,
    )
    sd.wait()
    ziel = Path(tempfile.gettempdir()) / f"moonstream_mic_{int(time.time())}.wav"
    sf.write(str(ziel), aufnahme, samplerate, subtype="PCM_16")
    return ziel


def mikrofon_liste() -> list[dict]:
    import sounddevice as sd

    try:
        devs = sd.query_devices()
    except Exception:
        return []
    out = []
    for i, d in enumerate(devs):
        if d.get("max_input_channels", 0) > 0:
            out.append({"id": i, "name": d.get("name", "?"), "channels": d.get("max_input_channels", 0)})
    return out


# ---------- Webcam ----------
def webcam_foto(kamera: int = 0) -> Path:
    import cv2  # type: ignore[import-untyped]

    cap = cv2.VideoCapture(kamera, cv2.CAP_DSHOW)
    try:
        if not cap.isOpened():
            raise RuntimeError(f"Kamera {kamera} konnte nicht geoeffnet werden.")
        # Ein paar Dummy-Frames weg (Auto-Exposure braucht Zeit)
        for _ in range(5):
            cap.read()
        ok, frame = cap.read()
        if not ok or frame is None:
            raise RuntimeError("Kein Bild erhalten.")
        ziel = Path(tempfile.gettempdir()) / f"moonstream_cam_{int(time.time())}.jpg"
        cv2.imwrite(str(ziel), frame, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
        return ziel
    finally:
        cap.release()


# ---------- Screen-Record als GIF ----------
def screen_gif(sek: float = 5.0, fps: int = 5, monitor: int | None = None, max_breite: int = 960) -> Path:
    """Nimmt den Bildschirm fuer `sek` Sekunden als animiertes GIF auf."""
    from PIL import Image
    import mss
    import mss.tools  # noqa: F401

    sek = max(1.0, min(30.0, float(sek)))
    fps = max(1, min(15, int(fps)))
    frames_n = int(sek * fps)
    delay = 1.0 / fps

    frames: list[Image.Image] = []
    with mss.mss() as sct:
        monitore = sct.monitors
        idx = monitor if monitor and 1 <= monitor < len(monitore) else 0
        bbox = monitore[idx]
        t0 = time.monotonic()
        for i in range(frames_n):
            raw = sct.grab(bbox)
            img = Image.frombytes("RGB", raw.size, raw.rgb)
            if img.width > max_breite:
                neues_h = int(img.height * max_breite / img.width)
                img = img.resize((max_breite, neues_h), Image.LANCZOS)
            # 256-Farben-Palette + FLOYDSTEINBERG dithering fuer kleine GIFs
            img = img.convert("P", palette=Image.ADAPTIVE, colors=128)
            frames.append(img)
            naechstes = t0 + (i + 1) * delay
            schlafen = naechstes - time.monotonic()
            if schlafen > 0:
                time.sleep(schlafen)

    ziel = Path(tempfile.gettempdir()) / f"moonstream_screen_{int(time.time())}.gif"
    if frames:
        frames[0].save(
            str(ziel),
            save_all=True,
            append_images=frames[1:],
            duration=int(1000 / fps),
            loop=0,
            optimize=True,
            disposal=2,
        )
    return ziel


def screen_png(monitor: int | None = None) -> Path:
    """Einzelner Screenshot - spezifischer Monitor oder alle zusammen."""
    import mss

    ziel = Path(tempfile.gettempdir()) / f"moonstream_shot_{int(time.time())}.png"
    with mss.mss() as sct:
        monitore = sct.monitors
        idx = monitor if monitor and 1 <= monitor < len(monitore) else 0
        raw = sct.grab(monitore[idx])
        from PIL import Image

        img = Image.frombytes("RGB", raw.size, raw.rgb)
        img.save(str(ziel), "PNG", optimize=True)
    return ziel


def monitor_anzahl() -> int:
    import mss

    with mss.mss() as sct:
        return max(0, len(sct.monitors) - 1)  # monitors[0] = alle, danach einzelne
