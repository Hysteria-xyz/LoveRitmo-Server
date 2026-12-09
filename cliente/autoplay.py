"""Autoplay nativo, temporal y limitado al ejecutable del laboratorio."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import queue
import threading
import time

from cliente.key_bindings import validate_bindings, runtime_bindings

HOTKEYS = {f"F{number}": 0x6f + number for number in range(6, 12)}
DEFAULTS = {"accuracy": 100, "hotkey": "F6", "start_enabled": False, "key_interval_ms": 60}


def validate_settings(value):
    accuracy = int(value.get("accuracy", 100))
    if not 1 <= accuracy <= 100:
        raise ValueError("La precisión debe estar entre 1 y 100.")
    hotkey = value.get("hotkey", "F6")
    if hotkey not in HOTKEYS:
        raise ValueError("La tecla debe ser F6, F7, F8, F9, F10 o F11.")
    interval = int(value.get("key_interval_ms", 60))
    if not 20 <= interval <= 200:
        raise ValueError("El intervalo entre flechas debe estar entre 20 y 200 ms.")
    return {"accuracy": accuracy, "hotkey": hotkey, "start_enabled": bool(value.get("start_enabled", False)), "key_interval_ms": interval, "key_bindings": validate_bindings(value.get("key_bindings"))}


def load_settings(base):
    try:
        return validate_settings(json.loads((Path(base) / "data/autoplay.json").read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError, AttributeError):
        return validate_settings(DEFAULTS)


def save_settings(base, value):
    settings = validate_settings(value)
    path = Path(base) / "data/autoplay.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    temporary.replace(path)
    return settings


class WindowsClient:
    def __init__(self):
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self.kernel.OpenProcess.restype = wintypes.HANDLE
        self.kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.user.GetForegroundWindow.restype = wintypes.HWND
        self.user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.user.GetAsyncKeyState.argtypes = [ctypes.c_int]
        self.user.GetAsyncKeyState.restype = ctypes.c_short

    def path(self, pid):
        handle = self.kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return None
        try:
            size = wintypes.DWORD(32768)
            text = ctypes.create_unicode_buffer(size.value)
            if self.kernel.QueryFullProcessImageNameW(handle, 0, text, ctypes.byref(size)):
                return os.path.normcase(os.path.abspath(text.value))
        finally:
            self.kernel.CloseHandle(handle)

    def hotkey_down(self, key, client_pid):
        foreground = wintypes.DWORD()
        self.user.GetWindowThreadProcessId(self.user.GetForegroundWindow(), ctypes.byref(foreground))
        return foreground.value == client_pid and bool(self.user.GetAsyncKeyState(HOTKEYS[key]) & 0x8000)


class AutoplayService:
    def __init__(self, base, client):
        self.base, self.client = Path(base), os.path.normcase(os.path.abspath(client))
        self.settings = load_settings(base)
        self.enabled = self.settings["start_enabled"]
        self.events = queue.Queue()
        self.lock = threading.Lock()
        self.quit = threading.Event()
        self.thread = threading.Thread(target=self._run, name="LoveRitmo-autoplay", daemon=True)
        self.thread.start()

    def configure(self, settings, enabled=None):
        validated = validate_settings(settings)
        with self.lock:
            self.settings = validated
            if enabled is not None:
                self.enabled = bool(enabled)

    def stop(self):
        self.quit.set()

    def emit(self, **event):
        self.events.put(event)

    def record(self, event):
        self.emit(**event)
        path = self.base / "evidence/autoplay.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("a", encoding="utf-8") as target:
                target.write(json.dumps({"time": time.strftime("%Y-%m-%d %H:%M:%S"), **event}, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def _run(self):
        try:
            import frida
            windows = WindowsClient()
            device = frida.get_local_device()
            source = (Path(__file__).resolve().parent / "autoplay_sequence.js").read_text(encoding="utf-8") + "\n" + (Path(__file__).resolve().parent / "autoplay_runtime.js").read_text(encoding="utf-8")
        except Exception as error:
            self.emit(error=f"Autoplay no disponible: {error}")
            return
        session = script = None
        pid = None
        scan_at = update_at = 0.0
        key_down = False
        previous = None
        detached = threading.Event()
        def message(value, data):
            if value.get("type") == "send":
                payload = value["payload"]
                self.record(payload)
                if payload.get("event") == "error":
                    with self.lock:
                        self.enabled = False
            elif value.get("type") == "error":
                self.record({"error": value.get("stack", str(value))})
                with self.lock:
                    self.enabled = False
        try:
            while not self.quit.is_set():
                now = time.monotonic()
                if detached.is_set():
                    session = script = None
                    pid = None
                    previous = None
                    detached.clear()
                if session is None and now >= scan_at:
                    scan_at = now + 1.5
                    self.emit(state="Esperando el juego del laboratorio", enabled=self.enabled)
                    try:
                        candidates = [p.pid for p in device.enumerate_processes() if p.name.lower() == "loveritmo.exe" and windows.path(p.pid) == self.client]
                        if len(candidates) == 1:
                            pid = candidates[0]
                            session = device.attach(pid)
                            session.on("detached", lambda *args: detached.set())
                            script = session.create_script(source)
                            script.on("message", message)
                            script.load()
                            # A rejected signature must not be reported as connected.
                            script.exports_sync.status()
                            self.record({"event": "attached", "pid": pid})
                    except Exception as error:
                        self.emit(error=f"No se pudo conectar autoplay: {error}")
                        if session:
                            session.detach()
                        session = script = None
                        scan_at = now + 10
                if script is not None:
                    with self.lock:
                        settings = dict(self.settings)
                    down = windows.hotkey_down(settings["hotkey"], pid)
                    if down and not key_down:
                        with self.lock:
                            self.enabled = not self.enabled
                    key_down = down
                    with self.lock:
                        desired = {"enabled": self.enabled, "accuracy": self.settings["accuracy"], "key_interval_ms": self.settings["key_interval_ms"], "key_bindings": runtime_bindings(self.settings.get("key_bindings"))}
                    try:
                        if desired != previous:
                            result = script.exports_sync.configure(desired)
                            previous = desired
                            self.record({"event": "configured", **desired})
                            update_at = 0
                        if now >= update_at:
                            result = script.exports_sync.status()
                            self.emit(state="Jugando automáticamente" if result["controllers"] and result["enabled"] else "Activado · esperando controlador Classic o Monstruo" if result["enabled"] else "Desactivado", **result)
                            update_at = now + 0.5
                    except Exception as error:
                        self.emit(error=f"Autoplay desconectado: {error}")
                        if session:
                            session.detach()
                        session = script = None
                self.quit.wait(0.04)
        finally:
            if script is not None and not detached.is_set():
                try:
                    result = script.exports_sync.stop()
                    # Leave hooks alive until the game thread has restored all slots.
                    while result["controllers"] and not detached.is_set():
                        time.sleep(0.05)
                        result = script.exports_sync.status()
                    self.record({"event": "stopped", **result})
                except Exception:
                    pass  # Process exit releases its own memory.
            if session is not None:
                try:
                    session.detach()
                except Exception:
                    pass
