"""Monitor externo de la copia local; no inyecta codigo en el juego."""
if __package__ in (None, ""):  # ejecutado como archivo: la raiz del repositorio da acceso a los paquetes
    import sys as _sys, pathlib as _pathlib; _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[1]))
import argparse
import ctypes
from ctypes import wintypes
from collections import deque
import json
from pathlib import Path
import shutil
import time
import traceback

HERE = Path(__file__).resolve().parents[1]
MAX_LOG = 8 * 1024 * 1024


def client_files(root):
    # No seguir MediaPath ni otras junctions de recursos.
    for folder in (root, root / "Report", root / "Log", root / "Logs"):
        if folder.is_dir():
            for path in folder.iterdir():
                if path.is_file() and path.suffix.lower() in {".log", ".txt", ".dmp", ".mdmp"}:
                    yield path


def signatures(root):
    result = {}
    for path in client_files(root):
        try:
            stat = path.stat()
            result[path] = (stat.st_mtime_ns, stat.st_size)
        except OSError:
            pass
    return result


def collect_changed(root, baseline, destination, emit):
    for path, signature in signatures(root).items():
        if baseline.get(path) == signature:
            continue
        target = destination / "client-files" / path.relative_to(root)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            limit = 128 * 1024 * 1024 if path.suffix.lower() in {".dmp", ".mdmp"} else MAX_LOG
            if signature[1] > limit and path.suffix.lower() in {".dmp", ".mdmp"}:
                emit("file_skipped", path=str(path), bytes=signature[1], reason="dump exceeds 128 MiB")
            else:
                with path.open("rb") as source, target.open("wb") as output:
                    if signature[1] > limit:
                        source.seek(-limit, 2)
                    shutil.copyfileobj(source, output, length=65536)
                emit("client_file", path=str(path), saved=str(target.relative_to(destination)), truncated=signature[1] > limit)
                baseline[path] = signature
        except OSError as error:
            emit("file_error", path=str(path), detail=str(error))


class WindowsClient:
    def __init__(self, process_id):
        self.pid = process_id
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        self.user.EnumWindows.argtypes = [self.callback, wintypes.LPARAM]
        self.user.EnumChildWindows.argtypes = [wintypes.HWND, self.callback, wintypes.LPARAM]
        self.user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.user.IsWindowVisible.argtypes = [wintypes.HWND]
        self.user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM, wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
        self.user.SendMessageTimeoutW.restype = ctypes.c_ssize_t
        self.kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self.kernel.OpenProcess.restype = wintypes.HANDLE
        self.kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        self.kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.handle = self.kernel.OpenProcess(0x100000 | 0x1000, False, process_id)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())

    def alive(self):
        return self.kernel.WaitForSingleObject(self.handle, 0) == 258

    def exit_code(self):
        code = wintypes.DWORD()
        if not self.kernel.GetExitCodeProcess(self.handle, ctypes.byref(code)):
            raise ctypes.WinError(ctypes.get_last_error())
        return code.value

    def text(self, hwnd):
        buffer = ctypes.create_unicode_buffer(4096)
        result = ctypes.c_size_t()
        # SMTO_ABORTIFHUNG, 50 ms: una ventana bloqueada no detiene el monitor.
        self.user.SendMessageTimeoutW(hwnd, 13, len(buffer), ctypes.addressof(buffer), 2, 50, ctypes.byref(result))
        return buffer.value

    def windows(self):
        windows = []

        @self.callback
        def visit(hwnd, unused):
            owner = wintypes.DWORD()
            self.user.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            if owner.value != self.pid or not self.user.IsWindowVisible(hwnd):
                return True
            texts = []

            @self.callback
            def child(control, unused):
                if self.user.IsWindowVisible(control):
                    # Excluir campos de entrada, incluida cualquier contrasena.
                    kind = ctypes.create_unicode_buffer(256)
                    self.user.GetClassNameW(control, kind, len(kind))
                    if kind.value.lower() in {"static", "button"}:
                        value = self.text(control)
                        if value:
                            texts.append(value)
                return True

            self.user.EnumChildWindows(hwnd, child, 0)
            windows.append({"handle": int(hwnd), "title": self.text(hwnd), "messages": texts})
            return True

        self.user.EnumWindows(visit, 0)
        return windows


def server_tail(source, target, limit=3000):
    if source.is_file():
        with source.open(encoding="utf-8", errors="replace") as stream:
            target.write_text("".join(deque(stream, maxlen=limit)), encoding="utf-8")


def monitor(process_id, root, seconds=21600):
    destination = HERE / "evidence" / (time.strftime("diagnostico-%Y%m%d-%H%M%S-") + str(process_id))
    destination.mkdir(parents=True, exist_ok=False)
    logfile = destination / "client-events.ndjson"

    def emit(event, **fields):
        with logfile.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"time": time.time(), "event": event, "pid": process_id, **fields}, ensure_ascii=False) + "\n")

    client = None
    baseline = signatures(root)
    emit("monitor_started", client_root=str(root), baseline_files=len(baseline), coverage="window titles and standard static/button controls; custom rendered text may be unavailable")
    try:
        client = WindowsClient(process_id)
        previous = None
        deadline = time.monotonic() + seconds
        next_collect = 0
        while client.alive() and time.monotonic() < deadline:
            windows = client.windows()
            if windows != previous:
                emit("client_windows", windows=windows)
                previous = windows
            if time.monotonic() >= next_collect:
                collect_changed(root, baseline, destination, emit)
                server_tail(HERE / "evidence" / "runtime-server.ndjson", destination / "server-tail.ndjson")
                next_collect = time.monotonic() + 2
            time.sleep(0.25)
        if client.alive():
            emit("monitor_timeout", seconds=seconds)
        else:
            emit("process_exit", exit_code=client.exit_code(), note="El codigo de salida por si solo no identifica la causa del cierre")
            time.sleep(1)
    except Exception:
        emit("monitor_error", detail=traceback.format_exc())
    finally:
        if client is not None and client.handle:
            client.kernel.CloseHandle(client.handle)
        collect_changed(root, baseline, destination, emit)
        for name in ("runtime-server.ndjson", "server-stderr.log"):
            server_tail(HERE / "evidence" / name, destination / name)
        emit("monitor_finished")
        summary = ["DIAGNOSTICO LoveRitmoLab", "Cliente: " + str(root),
                   "Texto: titulos y controles estandar del proceso; el texto dibujado por el motor puede no ser accesible.",
                   "Sin depurador: no captura la pila nativa ni garantiza observar excepciones internas.", "", "EVENTOS DEL CLIENTE"]
        for line in logfile.read_text(encoding="utf-8").splitlines():
            item = json.loads(line)
            summary.append(time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(item["time"])) + " " + json.dumps(item, ensure_ascii=False))
        summary.extend(["", "ULTIMOS EVENTOS DEL SERVIDOR"])
        snapshot = destination / "runtime-server.ndjson"
        if snapshot.exists():
            summary.extend(snapshot.read_text(encoding="utf-8").splitlines()[-120:])
        (destination / "diagnostico.txt").write_text("\n".join(summary), encoding="utf-8")
        shutil.make_archive(str(destination), "zip", destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--client-root", type=Path, required=True)
    parser.add_argument("--seconds", type=int, default=21600)
    args = parser.parse_args()
    monitor(args.pid, args.client_root.resolve(), args.seconds)
