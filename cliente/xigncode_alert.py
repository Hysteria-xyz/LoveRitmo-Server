"""Pulsa OK en la alerta de XIGNCODE de la copia de laboratorio.

Al arrancar, el antitrampas XIGNCODE intenta actualizarse desde los servidores de Softnyx, que ya no
existen, y muestra la ventana "<___SECURITY___ALERT___>" (error 0xE0191009). Tras pulsar OK el juego
sigue con normalidad. Este script espera esa ventana y la acepta, nada mas: no modifica el
ejecutable ni los archivos de XIGNCODE.

Solo actua sobre ventanas de procesos cuyo ejecutable esta dentro de la carpeta del cliente de
laboratorio (LoveRitmo.exe o XIGNCODE\\xm.exe). Termina al aceptar la alerta, cuando el juego se
cierra o al agotar el tiempo.
"""
if __package__ in (None, ""):  # ejecutado como archivo: la raiz del repositorio da acceso a los paquetes
    import sys as _sys, pathlib as _pathlib; _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[1]))
import argparse
import ctypes
import ctypes.wintypes as wintypes
import json
import re
import time
from pathlib import Path

TITLE_WORDS = ("SECURITY", "ALERT")
BUTTON_TEXTS = {"ok", "aceptar", "&ok", "확인"}
BM_CLICK = 0x00F5
WM_CLOSE = 0x0010
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)


def window_text(handle):
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(handle, buffer, 256)
    return buffer.value


def class_name(handle):
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(handle, buffer, 256)
    return buffer.value


def process_path(handle):
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
    process = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not process:
        return None
    try:
        buffer = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(process, 0, buffer, ctypes.byref(size)):
            return Path(buffer.value).resolve()
        return None
    finally:
        kernel32.CloseHandle(process)


def child_texts(handle):
    texts = []

    def visit(child, _):
        text = window_text(child).strip()
        if text:
            texts.append((class_name(child), text))
        return True

    user32.EnumChildWindows(handle, EnumProc(visit), 0)
    return texts


def looks_like_alert(title, texts):
    """La alerta de XIGNCODE: titulo con SECURITY/ALERT/XIGNCODE, o un dialogo que cite XIGNCODE
    o el codigo 0xE0191009 en su texto."""
    upper_title = title.upper()
    collapsed_title = re.sub(r"[^A-Z0-9]+", "", upper_title)
    words = " ".join([title] + [text for _, text in texts]).upper()
    return (all(word in collapsed_title for word in TITLE_WORDS) or "XIGNCODE" in words
            or "E0191009" in words or "XIGN" in collapsed_title)


def find_alerts(client_root, seen, trace):
    found = []

    def visit(handle, _):
        if not user32.IsWindowVisible(handle):
            return True
        path = process_path(handle)
        title = window_text(handle)
        dialog = class_name(handle) == "#32770"
        # Procesos de la copia de laboratorio, o protegidos (XIGNCODE no deja leer su ruta).
        ours = path is None or client_root in path.parents
        if handle not in seen and (ours or dialog):
            seen.add(handle)
            texts = child_texts(handle)
            trace.append({"hwnd": handle, "title": title, "class": class_name(handle),
                          "process": str(path) if path else None, "texts": texts[:8]})
            if ours and looks_like_alert(title, texts):
                found.append(handle)
        return True

    user32.EnumWindows(EnumProc(visit), 0)
    return found


def accept(alert):
    buttons = []

    def visit(handle, _):
        if class_name(handle).lower() == "button" and window_text(handle).strip().lower() in BUTTON_TEXTS:
            buttons.append(handle)
        return True

    user32.EnumChildWindows(alert, EnumProc(visit), 0)
    if buttons:
        user32.SendMessageW(buttons[0], BM_CLICK, 0, 0)
        return "boton_ok"
    # Sin boton reconocible: cerrar la ventana tiene el mismo efecto (el juego continua).
    user32.PostMessageW(alert, WM_CLOSE, 0, 0)
    return "cerrar"


def game_running(pid):
    process = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not process:
        return False
    try:
        code = wintypes.DWORD()
        return bool(kernel32.GetExitCodeProcess(process, ctypes.byref(code))) and code.value == 259
    finally:
        kernel32.CloseHandle(process)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pid", type=int, required=True, help="proceso LoveRitmo.exe de la copia de laboratorio")
    parser.add_argument("--client-root", type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument("--log", type=Path)
    args = parser.parse_args()
    client_root = args.client_root.resolve()
    deadline = time.monotonic() + args.timeout
    result = {"event": "xigncode_alert", "result": "no_aparecio"}
    accepted = []
    seen, trace = set(), []
    while time.monotonic() < deadline and game_running(args.pid):
        for alert in find_alerts(client_root, seen, trace):
            accepted.append(accept(alert))
        time.sleep(0.05)
    if accepted:
        result = {"event": "xigncode_alert", "result": "aceptada", "method": accepted[-1], "count": len(accepted)}
    elif not game_running(args.pid):
        result["result"] = "juego_cerrado"
    result["time"] = time.time()
    # Ventanas vistas mientras tanto (titulo, clase, proceso y textos), para reconocer la alerta.
    result["windows"] = trace[:20]
    if args.log:
        args.log.parent.mkdir(parents=True, exist_ok=True)
        with args.log.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(result) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
