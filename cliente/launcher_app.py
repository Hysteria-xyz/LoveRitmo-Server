"""Lanzador local con perfiles completos, registros y opciones de pantalla."""
from __future__ import annotations
if __package__ in (None, ""):  # ejecutado como archivo: la raiz del repositorio da acceso a los paquetes
    import sys as _sys, pathlib as _pathlib; _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[1]))

from datetime import datetime
from collections import deque
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, simpledialog, ttk
import zipfile

from servidor.juego.avatar_inventory import BODY_ITEMS, basic_body_clothing, character_form
from cliente.launcher_profiles import ProfileRepository
from herramientas.live_console import OpcodeConsoleLogger, format_event
from servidor.juego.bots import load_settings as load_bots, save_settings as save_bots, default_profiles
from cliente.key_bindings import KEYS, ACTIONS, DEFAULTS as DEFAULT_KEYS, validate_bindings
from cliente.launcher_dialogs import BotDialog, CharacterDialog
from cliente.autoplay import AutoplayService, HOTKEYS, load_settings as load_autoplay, save_settings as save_autoplay

# Raiz del repositorio (o carpeta del ejecutable empaquetado).
BASE = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]
CLIENT_ROOT = BASE / "client"
FIELDS = (("name", "Nombre del personaje"), ("level", "Nivel"), ("experience", "Experiencia"),
          ("cash", "Cash"), ("bonus_cash", "Cash adicional"), ("beat", "Beat"),
          ("points", "Puntos R"), ("hearts", "Corazones"))
PARTS = (("Head", "Pelo"), ("Face", "Rostro"), ("Tunic", "Parte superior"),
         ("Pants", "Pantalón"), ("Shoes", "Calzado"))
FORM_LABELS = {key: f"{('Masculino' if key.endswith('Male') else 'Femenino')} · Cuerpo {int(key[5:7]) + 1}"
               for key in BODY_ITEMS}
RESOLUTIONS = {"Original · 1024 × 768": "original",
               "16:9 · 1280 × 720 (720p)": "720p", "16:9 · 1366 × 768 (portátil)": "768p",
               "16:9 · 1600 × 900 (900p)": "900p", "16:9 · 1920 × 1080 (1080p)": "1080p",
               "16:9 · 2560 × 1440 (1440p)": "1440p", "16:9 · 3840 × 2160 (4K)": "2160p",
               "16:10 · 1280 × 800": "800p-16x10", "16:10 · 1440 × 900": "900p-16x10",
               "16:10 · 1680 × 1050": "1050p-16x10", "16:10 · 1920 × 1200": "1200p-16x10",
               "16:10 · 2560 × 1600": "1600p-16x10",
               "21:9 · 2560 × 1080 (ultrapanorámica)": "1080p-21x9", "21:9 · 3440 × 1440 (ultrapanorámica)": "1440p-21x9"}


FPS_LABELS = {"Sin límite (lo que dé la tarjeta gráfica)": "libre",
              "Sincronizados con el monitor (vsync, menos calor)": "vsync"}


def available_resolutions():
    """Solo las que caben en la pantalla principal y son modos de su monitor."""
    from cliente.display_adapter import fits_screen
    return [label for label, key in RESOLUTIONS.items() if key == "original" or fits_screen(key)]
PRIVATE_PACKETS = {1, 2, 5, 6, 25, 38, 39, 601, 603, 910, 911, 912, 913}
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class IncrementalTail:
    """Lectura limitada con líneas parciales, rotación y truncado de archivos."""
    def __init__(self, limit=256 * 1024):
        self.limit = limit
        self.path = None
        self.offset = 0
        self.partial = b""
        self.identity = None

    def read(self, path):
        path = Path(path)
        try:
            stat = path.stat()
            identity = (getattr(stat, "st_dev", 0), getattr(stat, "st_ino", 0))
            changed = path != self.path or identity != self.identity or stat.st_size < self.offset
            if changed:
                self.path, self.identity = path, identity
                self.offset, self.partial = max(0, stat.st_size - self.limit), b""
            start = self.offset
            if stat.st_size - start > self.limit:
                start, self.partial = stat.st_size - self.limit, b""
            with path.open("rb") as source:
                source.seek(start)
                if start and (changed or start != self.offset):
                    source.readline()  # no mostrar una línea cortada por el límite
                data = source.read(self.limit)
                self.offset = source.tell()
            lines = (self.partial + data).split(b"\n")
            self.partial = lines.pop()[-self.limit:]
            return [line.decode("utf-8-sig", errors="replace").rstrip("\r") for line in lines]
        except OSError:
            return []

    def skip_to_end(self, path):
        path = Path(path)
        try:
            stat = path.stat()
            self.path = path
            self.identity = (getattr(stat, "st_dev", 0), getattr(stat, "st_ino", 0))
            self.offset = stat.st_size
            self.partial = b""
        except OSError:
            self.path, self.identity, self.offset, self.partial = path, None, 0, b""


def safe_network_event(event):
    event = dict(event)
    if event.get("identifier") in PRIVATE_PACKETS:
        event.pop("body_hex", None)
        event["body_redacted"] = True
    for key in ("password", "token", "secret", "credential", "credentials"):
        if key in event:
            event[key] = "[oculto]"
    return event


def stop_local_processes(base, client_root=CLIENT_ROOT):
    """Solo cliente del laboratorio y servidor de este proyecto, por rutas exactas."""
    script = r"""
$ErrorActionPreference='Stop'
$taskRoot=[IO.Path]::GetFullPath($env:LRLAB_TASK_ROOT)
$taskClient=[IO.Path]::GetFullPath($env:LRLAB_CLIENT_EXE)
$taskXm=Join-Path (Split-Path -Parent $taskClient) 'XIGNCODE\xm.exe'
$taskServer=Join-Path $taskRoot 'servidor\main.py'
Get-CimInstance Win32_Process | ForEach-Object {
    $isClient=$_.Name -in @('LoveRitmo.exe','xm.exe') -and $_.ExecutablePath -in @($taskClient,$taskXm)
    $isServer=$_.Name -in @('python.exe','pythonw.exe') -and $_.CommandLine -and $_.CommandLine.Contains(('"'+$taskServer+'"'))
    if($isClient -or $isServer){Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop}
}
"""
    env = dict(os.environ, LRLAB_TASK_ROOT=str(Path(base).resolve()),
               LRLAB_CLIENT_EXE=str(Path(client_root) / "LoveRitmo.exe"))
    subprocess.run(["powershell.exe", "-NoProfile", "-Command", script], env=env,
                   capture_output=True, text=True, errors="replace", check=True, timeout=25, creationflags=NO_WINDOW)


def export_diagnostics(base, destination):
    base, destination = Path(base), Path(destination)
    evidence = base / "evidence"
    files = [evidence / name for name in ("runtime-server.ndjson", "server-stderr.log", "launcher.log", "server-stdout.log")]
    diagnostics = sorted(evidence.glob("diagnostico-*"), key=lambda p: p.stat().st_mtime, reverse=True)
    if diagnostics:
        files.extend(p for p in diagnostics[0].rglob("*") if p.is_file())
    files.extend(p for p in evidence.glob("*native*.json") if p.is_file())
    skipped, written, total = [], set(), 0
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            try:
                if path.resolve() == destination.resolve():
                    continue
                relative = path.relative_to(base).as_posix()
                if relative in written or not path.is_file():
                    continue
                size = path.stat().st_size
                if size > 32 * 1024 * 1024 or total + size > 64 * 1024 * 1024:
                    skipped.append(relative)
                    continue
                archive.write(path, relative)
                written.add(relative)
                total += size
            except OSError:
                skipped.append(str(path.name))
        archive.writestr("CONTENIDO.json", json.dumps({"created": datetime.now().isoformat(),
                         "files": sorted(written), "omitted": skipped,
                         "note": "Registros locales. No incluye bases de datos de perfiles."}, ensure_ascii=False, indent=2))
    return len(written)


class LogPane:
    def __init__(self, parent, title):
        self.frame = ttk.Frame(parent, padding=18)
        self.paused = tk.BooleanVar(parent, False)
        self.search = tk.StringVar(parent)
        self.source = tk.StringVar(parent, "Esperando registros…")
        self.history = deque(maxlen=5000)
        bar = ttk.Frame(self.frame)
        bar.pack(fill="x", pady=(0, 10))
        self.bar = bar
        ttk.Label(bar, text=title, style="Section.TLabel").pack(side="left")
        ttk.Checkbutton(bar, text="Pausar", variable=self.paused).pack(side="right", padx=8)
        ttk.Button(bar, text="Limpiar vista", command=self.clear).pack(side="right")
        tools = ttk.Frame(self.frame)
        tools.pack(fill="x", pady=(0, 8))
        ttk.Label(tools, text="Filtrar").pack(side="left", padx=(0, 10))
        ttk.Entry(tools, textvariable=self.search).pack(side="left", fill="x", expand=True)
        ttk.Label(self.frame, textvariable=self.source, style="Muted.TLabel", wraplength=950).pack(anchor="w", pady=(0, 8))
        area = ttk.Frame(self.frame)
        area.pack(fill="both", expand=True)
        self.text = tk.Text(area, background="#0b1220", foreground="#d4deed", insertbackground="white",
                            relief="flat", borderwidth=0, font=("Consolas", 10), wrap="none", state="disabled")
        vertical = ttk.Scrollbar(area, orient="vertical", command=self.text.yview)
        horizontal = ttk.Scrollbar(area, orient="horizontal", command=self.text.xview)
        self.text.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        area.columnconfigure(0, weight=1)
        area.rowconfigure(0, weight=1)
        self.text.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        for tag, color in (("recv", "#69c5ff"), ("sent", "#8ce3b3"), ("warn", "#ffb387"), ("info", "#a9b7cd")):
            self.text.tag_configure(tag, foreground=color)
        self.search.trace_add("write", lambda *args: self.refilter())

    def append(self, text, style="info"):
        self.history.append((text, style))
        if self.search.get().casefold() not in text.casefold():
            return
        following = self.text.yview()[1] >= .98
        self.text.configure(state="normal")
        self.text.insert("end", text + "\n", style)
        if int(self.text.index("end-1c").split(".")[0]) > 5000:
            self.text.delete("1.0", "1000.0")
        self.text.configure(state="disabled")
        if following:
            self.text.see("end")

    def clear(self):
        self.history.clear()
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.configure(state="disabled")

    def refilter(self):
        query = self.search.get().casefold()
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        for text, style in self.history:
            if query in text.casefold():
                self.text.insert("end", text + "\n", style)
        self.text.configure(state="disabled")
        self.text.see("end")


class LauncherApp:
    def __init__(self, window, base=BASE):
        self.window, self.base = window, Path(base)
        self.repository = ProfileRepository(self.base)
        self.messages = queue.Queue()
        self.busy = False
        self.closed = False
        self.profile_rows = []
        self.current_data = None
        self.cosmetic_choices = {}
        self.values = {key: tk.StringVar(window) for key, _ in FIELDS}
        self.cosmetics = {part: tk.StringVar(window) for part, _ in PARTS}
        self.fullset = tk.StringVar(window, "Sin conjunto")
        self.set_choices = {"Sin conjunto": 0xffffffff}
        self.accessory_rows = []
        self.selected_profile = tk.StringVar(window)
        self.selected_form = tk.StringVar(window)
        self.tutorial_replay = tk.BooleanVar(window, False)
        self.resolution = tk.StringVar(window)
        self.fps_mode = tk.StringVar(window, value=next(iter(FPS_LABELS)))
        self.status = tk.StringVar(window, "Cargando perfiles…")
        try:
            bot_settings = load_bots(self.base)
        except (OSError, ValueError, TypeError):
            bot_settings = {"count": 0}
        self.bot_profiles = bot_settings.get("profiles", default_profiles())
        self.bot_count = tk.StringVar(window, str(bot_settings["count"]))
        self.bot_status = tk.StringVar(window, "Se aplican al crear una nueva sala.")
        autoplay_settings = load_autoplay(self.base)
        self.key_bindings = {k:tk.StringVar(window,v) for k,v in autoplay_settings["key_bindings"].items()}
        self.keys_status = tk.StringVar(window, "Configura las teclas y guarda antes de jugar.")
        self.autoplay_accuracy = tk.StringVar(window, str(autoplay_settings["accuracy"]))
        self.autoplay_interval = tk.StringVar(window, str(autoplay_settings["key_interval_ms"]))
        self.autoplay_hotkey = tk.StringVar(window, autoplay_settings["hotkey"])
        self.autoplay_start = tk.BooleanVar(window, autoplay_settings["start_enabled"])
        self.autoplay_status = tk.StringVar(window, "Conectando autoplay…")
        self.autoplay_enabled = autoplay_settings["start_enabled"]
        self.network_tail, self.console_tail, self.crash_tail, self.stderr_tail, self.launcher_tail = (
            IncrementalTail(), IncrementalTail(), IncrementalTail(), IncrementalTail(), IncrementalTail())
        self.console_opcodes = tk.BooleanVar(window, True)
        self.show_keepalive = tk.BooleanVar(window, False)
        self.opcode_logger = OpcodeConsoleLogger()
        self.console_tail.skip_to_end(self.base / "evidence" / "runtime-server.ndjson")
        self.opcode_logger.banner(self.base / "evidence" / "runtime-server.ndjson")
        self.crash_path = None
        self.crash_scan = 0
        self._style()
        self._build()
        self.autoplay = AutoplayService(self.base, CLIENT_ROOT / "LoveRitmo.exe")
        try:
            self.repository.ensure_initialized()
            self.refresh_profiles()
        except Exception as error:
            self.status.set(f"No se pudieron cargar los perfiles: {error}")
        try:
            from cliente.display_adapter import load_settings
            display_settings = load_settings(self.base)
            current = display_settings.get("resolution", "original")
            fps = display_settings.get("fps", "libre")
        except (ImportError, OSError, ValueError, AttributeError):
            current, fps = "original", "libre"
        self.fps_mode.set(next((label for label, key in FPS_LABELS.items() if key == fps), next(iter(FPS_LABELS))))
        labels = available_resolutions()
        self.resolution_combo.configure(values=labels)
        self.resolution.set(next((label for label in labels if RESOLUTIONS[label] == current), labels[0]))
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.bind("<Control-s>", lambda event: self.save())
        self.window.after(150, self.poll)

    def _style(self):
        self.window.title("LoveRitmoLab · Lanzador")
        width = min(1120, max(920, self.window.winfo_screenwidth() - 60))
        height = min(780, max(620, self.window.winfo_screenheight() - 100))
        self.window.geometry(f"{width}x{height}")
        self.window.minsize(920, 620)
        self.window.configure(background="#0d1420")
        style = ttk.Style(self.window)
        style.theme_use("clam")
        style.configure(".", font=("Segoe UI", 10), background="#182334", foreground="#e8eef8")
        style.configure("TFrame", background="#182334")
        style.configure("TLabel", background="#182334", foreground="#e8eef8")
        style.configure("Title.TLabel", font=("Segoe UI", 25, "bold"))
        style.configure("Section.TLabel", font=("Segoe UI", 13, "bold"))
        style.configure("Muted.TLabel", foreground="#a7b7ce")
        style.configure("TButton", padding=(14, 9), background="#2b405b", foreground="#ffffff")
        style.map("TButton", background=[("active", "#3c597d"), ("disabled", "#273247")])
        style.configure("Launch.TButton", background="#6751c9", font=("Segoe UI", 11, "bold"))
        style.map("Launch.TButton", background=[("active", "#8068e0"), ("disabled", "#39334f")])
        style.configure("TEntry", fieldbackground="#0d1726", foreground="white", padding=6)
        style.configure("TCombobox", fieldbackground="#0d1726", foreground="white", padding=5)
        style.map("TCombobox", fieldbackground=[("readonly", "#0d1726")], foreground=[("readonly", "white")])
        style.configure("TNotebook", borderwidth=0, background="#182334")
        style.configure("TNotebook.Tab", padding=(20, 12), background="#26364e")
        style.map("TNotebook.Tab", background=[("selected", "#6751c9")], foreground=[("selected", "white")])
        style.configure("TLabelframe", background="#182334", bordercolor="#3b4c64")
        style.configure("TLabelframe.Label", background="#182334", foreground="#becce0", font=("Segoe UI", 10, "bold"))

    def _build(self):
        shell = ttk.Frame(self.window, padding=22)
        shell.pack(fill="both", expand=True, padx=12, pady=12)
        heading = ttk.Frame(shell)
        heading.pack(fill="x", pady=(0, 18))
        title = ttk.Frame(heading)
        title.pack(side="left")
        ttk.Label(title, text="LoveRitmoLab", style="Title.TLabel").pack(anchor="w")
        ttk.Label(title, text="Perfiles, juego y diagnóstico local", style="Muted.TLabel").pack(anchor="w", pady=(2, 0))
        self.restart_button = ttk.Button(heading, text="Guardar y reiniciar", command=lambda: self.launch(True))
        self.restart_button.pack(side="right", padx=(10, 0))
        self.launch_button = ttk.Button(heading, text="Lanzar juego", style="Launch.TButton", command=self.launch)
        self.launch_button.pack(side="right")
        self.tabs = ttk.Notebook(shell)
        self.tabs.pack(fill="both", expand=True)
        profile_page = ttk.Frame(self.tabs)
        self.tabs.add(profile_page, text="Perfiles")
        profile_canvas = tk.Canvas(profile_page, background="#182334", highlightthickness=0)
        profile_scroll = ttk.Scrollbar(profile_page, orient="vertical", command=profile_canvas.yview)
        profile_canvas.configure(yscrollcommand=profile_scroll.set)
        profile_scroll.pack(side="right", fill="y")
        profile_canvas.pack(side="left", fill="both", expand=True)
        profile = ttk.Frame(profile_canvas, padding=18)
        profile_window = profile_canvas.create_window((0, 0), window=profile, anchor="nw")
        profile.bind("<Configure>", lambda event: profile_canvas.configure(scrollregion=profile_canvas.bbox("all")))
        profile_canvas.bind("<Configure>", lambda event: profile_canvas.itemconfigure(profile_window, width=event.width))
        self.network = LogPane(self.tabs, "Solicitudes del cliente y respuestas del servidor")
        ttk.Button(self.network.bar, text="Resumen opcodes", command=self.show_opcode_summary).pack(side="right", padx=(0, 8))
        ttk.Checkbutton(self.network.bar, text="Incluir 901/902", variable=self.show_keepalive).pack(side="right", padx=(0, 8))
        ttk.Checkbutton(self.network.bar, text="Consola en vivo", variable=self.console_opcodes).pack(side="right", padx=(0, 8))
        self.tabs.add(self.network.frame, text="Cliente / servidor")
        self.crashes = LogPane(self.tabs, "Cierres y errores")
        self.tabs.add(self.crashes.frame, text="Cierres")
        options = ttk.Frame(self.tabs, padding=24)
        self.tabs.add(options, text="Opciones extra")
        keys_tab=ttk.Frame(self.tabs,padding=20)
        self.tabs.add(keys_tab,text="Teclas")
        ttk.Label(keys_tab,text="Teclas de juego",style="Section.TLabel").grid(row=0,column=0,columnspan=2,sticky="w",pady=12)
        for row,(action,(label,_)) in enumerate(ACTIONS.items(),1):
            ttk.Label(keys_tab,text=label).grid(row=row,column=0,sticky="w",padx=(0,20),pady=8)
            ttk.Combobox(keys_tab,textvariable=self.key_bindings[action],values=list(KEYS),state="readonly",width=22).grid(row=row,column=1,pady=8)
        ttk.Button(keys_tab,text="Usar WASD",command=self.use_wasd).grid(row=6,column=0,pady=15)
        ttk.Button(keys_tab,text="Restaurar flechas",command=self.reset_keys).grid(row=6,column=1,pady=15)
        ttk.Button(keys_tab,text="Guardar teclas",command=self.save_keys).grid(row=7,column=0,columnspan=2,sticky="w")
        ttk.Label(keys_tab,text="Mantén el launcher abierto. Las flechas originales siguen disponibles.\nLas asignaciones se aplican a Classic, Monstruo, Jump y Nonstop.\nEsto cambia las teclas manuales; no habilita autoplay en Jump o Nonstop.",wraplength=750).grid(row=8,column=0,columnspan=2,sticky="w",pady=15)
        ttk.Label(keys_tab,textvariable=self.keys_status,wraplength=750).grid(row=9,column=0,columnspan=2,sticky="w")

        bots_tab = ttk.Frame(self.tabs, padding=20)
        self.tabs.add(bots_tab, text="Bots de prueba")
        ttk.Label(bots_tab, text="Participantes locales", style="Section.TLabel").pack(anchor="w")
        ttk.Label(bots_tab, text="Cantidad de bots (0 desactiva)").pack(anchor="w", pady=(18, 6))
        ttk.Spinbox(bots_tab, from_=0, to=5, textvariable=self.bot_count, width=8).pack(anchor="w")
        ttk.Label(bots_tab, text="Equipos al azar y equilibrados. Puedes cambiar tu equipo dentro de la sala.\nCada participante tiene nombre, género, ropa y precisión propios.", style="Muted.TLabel").pack(anchor="w", pady=12)
        self.bot_summaries = []
        for index in range(5):
            row = ttk.Frame(bots_tab)
            row.pack(fill="x", pady=5)
            summary = tk.StringVar(self.window)
            self.bot_summaries.append(summary)
            ttk.Label(row, textvariable=summary).pack(side="left", fill="x", expand=True)
            ttk.Button(row, text="Personalizar", command=lambda i=index: self.edit_bot(i)).pack(side="right")
        self.refresh_bot_summaries()
        ttk.Button(bots_tab, text="Guardar bots para la próxima sala", command=self.save_bot_options).pack(anchor="w")
        ttk.Label(bots_tab, textvariable=self.bot_status, wraplength=850).pack(anchor="w", pady=12)
        chooser = ttk.Frame(profile)
        chooser.pack(fill="x", pady=(0, 16))
        ttk.Label(chooser, text="Perfil activo").pack(side="left", padx=(0, 12))
        self.profile_combo = ttk.Combobox(chooser, textvariable=self.selected_profile, state="readonly", width=32)
        self.profile_combo.pack(side="left", fill="x", expand=True)
        self.profile_combo.bind("<<ComboboxSelected>>", self.select_profile)
        ttk.Button(chooser, text="Nuevo perfil / género", command=self.create_empty_profile).pack(side="left", padx=8)
        ttk.Button(chooser, text="Duplicar perfil", command=self.create_profile).pack(side="left", padx=8)
        ttk.Button(chooser, text="Renombrar", command=self.rename_profile).pack(side="left")
        columns = ttk.Frame(profile)
        columns.pack(fill="both", expand=True)
        columns.columnconfigure(0, weight=1)
        columns.columnconfigure(1, weight=1)
        account = ttk.LabelFrame(columns, text="Personaje y monedas", padding=16)
        account.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        account.columnconfigure(1, weight=1)
        self.editors = []
        for row, (key, label) in enumerate(FIELDS):
            ttk.Label(account, text=label).grid(row=row, column=0, sticky="w", pady=5, padx=(0, 14))
            entry = ttk.Entry(account, textvariable=self.values[key], width=21)
            entry.grid(row=row, column=1, sticky="ew", pady=5)
            self.editors.append(entry)
        appearance = ttk.LabelFrame(columns, text="Cosméticos", padding=16)
        appearance.grid(row=0, column=1, sticky="nsew")
        appearance.columnconfigure(1, weight=1)
        ttk.Label(appearance, text="Género y cuerpo").grid(row=0, column=0, sticky="w", padx=(0, 14), pady=5)
        self.form_combo = ttk.Combobox(appearance, state="readonly", textvariable=self.selected_form, values=list(FORM_LABELS.values()), width=29)
        self.form_combo.grid(row=0, column=1, sticky="ew", pady=5)
        self.form_combo.bind("<<ComboboxSelected>>", lambda event: self.load_cosmetics(reset=True))
        self.cosmetic_combos = {}
        for row, (part, label) in enumerate(PARTS, 1):
            ttk.Label(appearance, text=label).grid(row=row, column=0, sticky="w", padx=(0, 14), pady=7)
            combo = ttk.Combobox(appearance, textvariable=self.cosmetics[part], width=29)
            combo.grid(row=row, column=1, sticky="ew", pady=7)
            combo.bind("<KeyRelease>", lambda event, p=part: self.filter_cosmetics(p, event))
            self.cosmetic_combos[part] = combo
        ttk.Label(appearance, text="Escribe parte del nombre para buscar.\nLas prendas se filtran por cuerpo y género.", style="Muted.TLabel", wraplength=340).grid(row=6, column=0, columnspan=2, sticky="w", pady=(12, 16))
        ttk.Label(appearance, text="Conjunto completo").grid(row=7, column=0, sticky="w", padx=(0, 14), pady=5)
        self.set_combo = ttk.Combobox(appearance, state="readonly", textvariable=self.fullset, width=29)
        self.set_combo.grid(row=7, column=1, sticky="ew", pady=5)
        ttk.Label(appearance, text="Accesorios propios").grid(row=8, column=0, columnspan=2, sticky="w", pady=(14, 6))
        accessory_frame = ttk.Frame(appearance)
        accessory_frame.grid(row=9, column=0, columnspan=2, sticky="ew")
        self.accessory_list = tk.Listbox(accessory_frame, height=5, selectmode="multiple", exportselection=False,
            background="#0d1726", foreground="#edf2f8", selectbackground="#6751c9", selectforeground="white",
            relief="flat", borderwidth=0, font=("Segoe UI", 10))
        accessory_scroll = ttk.Scrollbar(accessory_frame, orient="vertical", command=self.accessory_list.yview)
        self.accessory_list.configure(yscrollcommand=accessory_scroll.set)
        self.accessory_list.pack(side="left", fill="x", expand=True)
        accessory_scroll.pack(side="right", fill="y")
        ttk.Label(appearance, text="Marca los accesorios que quieres llevar.\nSolo aparecen objetos propios, vigentes y compatibles.", style="Muted.TLabel", wraplength=340).grid(row=10, column=0, columnspan=2, sticky="w", pady=(8, 0))
        bottom = ttk.Frame(profile)
        bottom.pack(fill="x", pady=(16, 0))
        ttk.Button(bottom, text="Recargar", command=self.refresh_profiles).pack(side="left")
        self.save_button = ttk.Button(bottom, text="Guardar perfil", command=self.save)
        self.save_button.pack(side="left", padx=8)
        ttk.Label(bottom, text="Nivel: 1–99 · Saldos y experiencia: 0–2 147 483 647", style="Muted.TLabel").pack(side="right")
        ttk.Checkbutton(options, text="Jugar tutorial al iniciar (conserva el progreso guardado)", variable=self.tutorial_replay).pack(anchor="w", pady=(0, 12))
        ttk.Label(options, text="Pantalla", style="Section.TLabel").pack(anchor="w", pady=(0, 12))
        self.resolution_combo = ttk.Combobox(options, textvariable=self.resolution, values=list(RESOLUTIONS), state="readonly", width=43)
        self.resolution_combo.pack(anchor="w", pady=(0, 12))
        ttk.Label(options, text="FPS").pack(anchor="w", pady=(0, 6))
        self.fps_combo = ttk.Combobox(options, textvariable=self.fps_mode, values=list(FPS_LABELS), state="readonly", width=43)
        self.fps_combo.pack(anchor="w", pady=(0, 12))
        ttk.Label(options, text="Chat centrado abajo e indicadores distribuidos en los bordes.\nLa resolución elegida se aplica al iniciar el juego.", style="Muted.TLabel").pack(anchor="w", pady=(0, 18))
        display_buttons = ttk.Frame(options)
        display_buttons.pack(anchor="w")
        ttk.Button(display_buttons, text="Guardar opción", command=self.save_resolution).pack(side="left")
        ttk.Button(display_buttons, text="Aplicar y reiniciar", command=self.apply_resolution).pack(side="left", padx=10)
        ttk.Separator(options).pack(fill="x", pady=14)
        ttk.Label(options, text="Autoplay · Classic y Monstruo", style="Section.TLabel").pack(anchor="w")
        ttk.Label(options, text="Ejecuta flechas y espacio. 100 % busca la máxima precisión.\nActívalo antes de la ronda. Compatible con controladores Classic y Monstruo. Jump y Nonstop pendientes.", style="Muted.TLabel").pack(anchor="w", pady=(4, 8))
        auto_config = ttk.Frame(options)
        auto_config.pack(anchor="w")
        ttk.Label(auto_config, text="Precisión (%)").pack(side="left")
        ttk.Spinbox(auto_config, from_=1, to=100, width=5, textvariable=self.autoplay_accuracy).pack(side="left", padx=(8, 20))
        ttk.Label(auto_config, text="Tecla en el juego").pack(side="left")
        ttk.Combobox(auto_config, values=list(HOTKEYS), textvariable=self.autoplay_hotkey, state="readonly", width=6).pack(side="left", padx=8)
        ttk.Label(auto_config, text="Intervalo entre flechas (ms)").pack(side="left", padx=(12, 4))
        ttk.Spinbox(auto_config, from_=20, to=200, increment=10, width=5, textvariable=self.autoplay_interval).pack(side="left")
        ttk.Checkbutton(options, text="Activar automáticamente al abrir el lanzador", variable=self.autoplay_start).pack(anchor="w", pady=6)
        auto_buttons = ttk.Frame(options)
        auto_buttons.pack(anchor="w")
        self.autoplay_button = ttk.Button(auto_buttons, text="Activar autoplay", command=self.toggle_autoplay)
        self.autoplay_button.pack(side="left")
        ttk.Button(auto_buttons, text="Guardar configuración", command=self.save_autoplay_options).pack(side="left", padx=10)
        ttk.Label(options, textvariable=self.autoplay_status, style="Muted.TLabel", wraplength=950).pack(anchor="w", pady=(6, 0))
        ttk.Separator(options).pack(fill="x", pady=14)
        ttk.Label(options, text="Diagnóstico", style="Section.TLabel").pack(anchor="w", pady=(0, 10))
        ttk.Label(options, text="Guarda las solicitudes, respuestas y registros de cierre en un archivo ZIP.", style="Muted.TLabel").pack(anchor="w", pady=(0, 12))
        ttk.Button(options, text="Exportar diagnóstico", command=self.export).pack(anchor="w")
        ttk.Button(options, text="Abrir carpeta de registros", command=self.open_evidence).pack(anchor="w", pady=10)
        footer = ttk.Frame(shell)
        footer.pack(fill="x", pady=(14, 0))
        ttk.Label(footer, textvariable=self.status, wraplength=1000).pack(side="left", fill="x", expand=True)
        self.controls = [self.profile_combo, self.form_combo, self.resolution_combo, self.fps_combo, self.launch_button, self.restart_button, self.save_button,
                         self.set_combo, self.accessory_list, *self.editors, *self.cosmetic_combos.values()]

    def refresh_bot_summaries(self):
        for value, profile in zip(self.bot_summaries, self.bot_profiles):
            value.set(f"{profile['name']} · {FORM_LABELS[profile['form']]} · Nivel {profile['level']} · WOW {profile['accuracy']} %")

    def edit_bot(self, index):
        if self.busy:
            return
        dialog = BotDialog(self.window, self.bot_profiles[index])
        if dialog.result:
            self.bot_profiles[index] = dialog.result
            self.refresh_bot_summaries()
            self.bot_status.set("Ficha editada. Guarda los bots antes de crear otra sala.")

    def save_bot_options(self):
        try:
            settings = save_bots(self.base, {"count": self.bot_count.get(), "profiles": self.bot_profiles})
            self.bot_status.set(f"Guardado: {settings['count']} bots. Sal de la sala actual y crea otra. Si el servidor ya estaba abierto antes de esta actualización, reinicia el juego desde el lanzador.")
        except (OSError, ValueError, TypeError) as error:
            self.bot_status.set(str(error))

    def use_wasd(self):
        for k,v in dict(left="A",up="W",right="D",down="S",space="Espacio").items(): self.key_bindings[k].set(v)
        self.keys_status.set("WASD seleccionado. Pulsa Guardar teclas.")

    def reset_keys(self):
        for k,v in DEFAULT_KEYS.items(): self.key_bindings[k].set(v)
        self.keys_status.set("Flechas seleccionadas. Pulsa Guardar teclas.")

    def save_keys(self):
        try:
            bindings=validate_bindings({k:v.get() for k,v in self.key_bindings.items()})
            settings=load_autoplay(self.base)
            settings["key_bindings"]=bindings
            settings=save_autoplay(self.base,settings)
            self.autoplay.configure(settings)
            self.keys_status.set("Teclas guardadas. Se aplican cuando el launcher se conecta al juego.")
        except (OSError,ValueError) as error:
            self.keys_status.set(str(error))

    def save_autoplay_options(self, enabled=None):
        try:
            settings = save_autoplay(self.base, {"accuracy": self.autoplay_accuracy.get(),
                "key_interval_ms": self.autoplay_interval.get(),
                "hotkey": self.autoplay_hotkey.get(), "start_enabled": self.autoplay_start.get(),
                "key_bindings": load_autoplay(self.base)["key_bindings"]})
            self.autoplay.configure(settings, enabled)
            self.autoplay_status.set("Configuración guardada. Esperando respuesta del juego.")
        except (OSError, ValueError) as error:
            self.autoplay_status.set(str(error))

    def toggle_autoplay(self):
        self.save_autoplay_options(not self.autoplay_enabled)

    def poll_autoplay(self):
        while True:
            try:
                event = self.autoplay.events.get_nowait()
            except queue.Empty:
                break
            if "enabled" in event:
                self.autoplay_enabled = event["enabled"]
                self.autoplay_button.configure(text="Desactivar autoplay" if self.autoplay_enabled else "Activar autoplay")
            if "error" in event or event.get("event") == "error":
                self.autoplay_status.set(str(event.get("error", event.get("detail"))))
            elif "state" in event:
                detail = f" · Rondas: {event['notes']} · Acciones: {event['actions']}" if event.get("notes") else ""
                self.autoplay_status.set(event["state"] + detail)

    def form_key(self):
        return next((key for key, label in FORM_LABELS.items() if label == self.selected_form.get()), None)

    def refresh_profile_names(self):
        self.profile_rows = self.repository.list_profiles()
        labels = [row["name"] for row in self.profile_rows]
        self.profile_combo.configure(values=labels)
        active = next((i for i, row in enumerate(self.profile_rows) if row["id"] == self.repository.active_id), None)
        if active is not None:
            self.profile_combo.current(active)

    def refresh_profiles(self):
        if self.busy:
            return
        self.refresh_profile_names()
        try:
            self.current_data = self.repository.read_profile()
            for key, _ in FIELDS:
                self.values[key].set(str(self.current_data[key]))
            form = character_form(self.current_data["appearance"])
            self.selected_form.set(FORM_LABELS.get(form, next(iter(FORM_LABELS.values()))))
            self.load_cosmetics()
            self.saved_data = self.collect_data()
            self.saved_extras = self.collect_extras()
            self.status.set(f"Perfil activo: {self.selected_profile.get()} · {self.current_data['name']}")
        except (ValueError, OSError) as error:
            self.current_data = None
            for value in self.values.values():
                value.set("")
            self.status.set("Perfil sin personaje: lanza el juego para elegir nombre y género. " + str(error))

    def load_cosmetics(self, reset=False):
        form = self.form_key()
        desired = basic_body_clothing()[form] if reset or not self.current_data else self.current_data["appearance"]
        for index, (part, _) in enumerate(PARTS):
            choices = self.repository.cosmetics(part, form)
            mapping = {f"{name} · {sn}": sn for sn, name in choices}
            self.cosmetic_choices[part] = mapping
            self.cosmetic_combos[part].configure(values=list(mapping))
            selected = next((label for label, sn in mapping.items() if sn == desired[index]), next(iter(mapping), ""))
            self.cosmetics[part].set(selected)
        self.load_extras(reset=reset)

    def load_extras(self, reset=False):
        extras = self.repository.cosmetic_extras(form=self.form_key())
        self.set_choices = {"Sin conjunto": 0xffffffff}
        self.set_choices.update({f"{row['name']} · {row['uid']}": row["uid"] for row in extras["owned_sets"]})
        selected_set = 0xffffffff if reset else extras["fullset_uid"]
        self.set_combo.configure(values=list(self.set_choices))
        self.fullset.set(next((label for label, uid in self.set_choices.items() if uid == selected_set), "Sin conjunto"))
        self.accessory_rows = extras["owned_accessories"]
        self.accessory_list.delete(0, "end")
        selected = set() if reset else set(extras["accessory_uids"])
        for index, row in enumerate(self.accessory_rows):
            self.accessory_list.insert("end", row["name"])
            if row["uid"] in selected:
                self.accessory_list.selection_set(index)

    def collect_extras(self):
        if self.fullset.get() not in self.set_choices:
            raise ValueError("Selecciona un conjunto completo válido.")
        return (self.set_choices[self.fullset.get()],
                [self.accessory_rows[index]["uid"] for index in self.accessory_list.curselection()])

    def filter_cosmetics(self, part, event):
        if event.keysym in ("Up", "Down", "Return", "Tab", "Escape", "Left", "Right"):
            return
        query = self.cosmetics[part].get().casefold()
        self.cosmetic_combos[part].configure(values=[label for label in self.cosmetic_choices.get(part, {}) if query in label.casefold()][:500])

    def collect_data(self):
        if self.current_data is None:
            raise ValueError("Crea un personaje en el juego para editar este perfil.")
        data = {key: self.values[key].get() if key == "name" else int(self.values[key].get()) for key, _ in FIELDS}
        try:
            data["appearance"] = [self.cosmetic_choices[part][self.cosmetics[part].get()] for part, _ in PARTS]
        except KeyError as error:
            raise ValueError("Selecciona una prenda válida de la lista en cada campo.") from error
        from servidor.juego.characters import CharacterStore
        return CharacterStore.validate_profile(data)

    def persist_editor_data(self, data, extras):
        # Revalidar propiedad y vigencia antes de modificar nivel, nombre o saldo.
        current = self.repository.cosmetic_extras(form=character_form(data["appearance"]))
        fullset, accessories = extras
        sets = {row["uid"] for row in current["owned_sets"]}
        owned = {row["uid"] for row in current["owned_accessories"]}
        if fullset != 0xffffffff and fullset not in sets:
            raise ValueError("El conjunto seleccionado ya no está disponible para este cuerpo.")
        if len(accessories) > 50 or len(set(accessories)) != len(accessories) or any(uid not in owned for uid in accessories):
            raise ValueError("Algún accesorio seleccionado ya no está disponible para este cuerpo.")
        self.repository.write_profile(data)
        self.repository.write_cosmetic_extras(fullset, accessories)
        self.repository.save_active()

    def task(self, operation, done=None):
        if self.busy:
            return
        self.busy = True
        for control in self.controls:
            control.configure(state="disabled")
        def work():
            try:
                result = operation()
                self.messages.put((True, result, done))
            except Exception as error:
                self.messages.put((False, str(error), None))
        threading.Thread(target=work, daemon=True).start()

    def save(self):
        if self.busy:
            return
        try:
            data = self.collect_data()
            fullset, accessories = self.collect_extras()
        except (ValueError, TypeError) as error:
            self.status.set(f"No se guardó: {error}")
            return
        def operation():
            self.persist_editor_data(data, (fullset, accessories))
            return "Perfil guardado. Reinicia el juego para ver los cambios."
        self.task(operation, lambda result: self.refresh_profiles())

    def select_profile(self, event=None):
        if self.busy:
            return
        index = self.profile_combo.current()
        if index < 0:
            return
        target = self.profile_rows[index]["id"]
        if target == self.repository.active_id:
            return
        try:
            pending_data = self.collect_data() if self.current_data else None
            pending_extras = self.collect_extras() if pending_data else None
        except (ValueError, TypeError) as error:
            self.refresh_profile_names()
            self.status.set(f"No se cambió el perfil: {error}")
            return
        def operation():
            stop_local_processes(self.base)
            if pending_data and (pending_data != self.saved_data or pending_extras != self.saved_extras):
                self.persist_editor_data(pending_data, pending_extras)
            self.repository.activate(target)
            return "Perfil cambiado. El juego está cerrado; pulsa Lanzar juego."
        self.task(operation, lambda result: self.refresh_profiles())

    def create_empty_profile(self):
        if self.busy:
            return
        dialog = CharacterDialog(self.window, "Nuevo perfil: selecciona género")
        if not dialog.result:
            return
        choice = dialog.result
        try:
            pending_data = self.collect_data() if self.current_data else None
            pending_extras = self.collect_extras() if pending_data else None
        except (ValueError, TypeError) as error:
            self.status.set(str(error))
            return
        def operation():
            stop_local_processes(self.base)
            if pending_data and (pending_data != self.saved_data or pending_extras != self.saved_extras):
                self.persist_editor_data(pending_data, pending_extras)
            target = (self.repository.create_character_profile(choice["name"], choice["form"])
                      if choice["form"] else self.repository.create_empty(choice["name"]))
            self.repository.activate(target)
            return "Perfil creado con el género elegido." if choice["form"] else "Perfil vacío: crea el personaje dentro del juego."
        self.task(operation, lambda result: self.refresh_profiles())

    def create_profile(self):
        if self.busy:
            return
        name = simpledialog.askstring("Duplicar perfil", "Nombre del nuevo perfil:", parent=self.window)
        if not name:
            return
        try:
            pending_data = self.collect_data() if self.current_data else None
            pending_extras = self.collect_extras() if pending_data else None
        except (ValueError, TypeError) as error:
            self.status.set(f"No se duplicó el perfil: {error}")
            return
        def operation():
            stop_local_processes(self.base)
            if pending_data and (pending_data != self.saved_data or pending_extras != self.saved_extras):
                self.persist_editor_data(pending_data, pending_extras)
            profile_id = self.repository.create(name)
            self.repository.activate(profile_id)
            return "Nuevo perfil creado a partir de la cuenta actual."
        self.task(operation, lambda result: self.refresh_profiles())

    def rename_profile(self):
        if self.busy:
            return
        name = simpledialog.askstring("Renombrar perfil", "Nombre del perfil:", initialvalue=self.selected_profile.get(), parent=self.window)
        if not name:
            return
        self.task(lambda: (self.repository.rename(self.repository.active_id, name), "Perfil renombrado.")[1], lambda result: self.refresh_profile_names())

    def save_resolution(self):
        if self.busy:
            return False
        try:
            from cliente.display_adapter import save_settings, fits_screen, screen_size
            key = RESOLUTIONS[self.resolution.get()]
            if not fits_screen(key):
                width, height = screen_size()
                raise ValueError(f"tu monitor ({width} × {height}) no admite ese modo; elige otra de la lista")
            save_settings(self.base, key, FPS_LABELS[self.fps_mode.get()])
            self.status.set("Resolución guardada. Se aplicará al iniciar el juego.")
            return True
        except (ValueError, OSError, KeyError, ImportError) as error:
            self.status.set(f"No se pudo guardar la resolución: {error}")
            return False

    def apply_resolution(self):
        if self.save_resolution():
            self.launch(True)

    def launch(self, restart=False):
        if self.busy:
            return
        try:
            data = self.collect_data() if self.current_data else None
            extras = self.collect_extras() if data is not None else None
            changed = data is not None and (data != getattr(self, "saved_data", None) or extras != getattr(self, "saved_extras", None))
        except (ValueError, TypeError) as error:
            self.status.set(f"No se inició el juego: {error}")
            return
        if not self.save_resolution():
            return
        tutorial_mode = "replay" if self.tutorial_replay.get() else "skip"
        self.status.set("Iniciando juego y servidor…")
        if self.console_opcodes.get():
            self.opcode_logger.notice("Iniciando juego y servidor local…", "head")
        def operation():
            # Cada lanzamiento aplica el perfil guardado y la resolución, aun si
            # ya había un cliente abierto con valores de la sesión anterior.
            if tutorial_mode == "replay":
                music = json.loads((self.base / "data/music-catalog.json").read_text(encoding="utf-8"))
                if "1:1" not in music.get("entries", {}):
                    raise RuntimeError("El audio del tutorial no pudo recuperarse en esta instalación. Desmarca el tutorial para jugar las canciones disponibles.")
            stop_local_processes(self.base)
            if changed:
                self.persist_editor_data(data, extras)
            script = self.base / "cliente" / "start_lab.ps1"
            if not script.is_file():
                raise FileNotFoundError("No se encuentra start_lab.ps1 en la carpeta del lanzador.")
            log = self.base / "evidence" / "launcher.log"
            log.parent.mkdir(parents=True, exist_ok=True)
            with log.open("a", encoding="utf-8") as stream:
                stream.write(f"\n{datetime.now().isoformat()} inicio del laboratorio\n")
                stream.flush()
                result = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-Tutorials", tutorial_mode],
                    cwd=self.base, env=dict(os.environ, LOVERITMO_LOG_BODIES="1"), stdout=stream,
                    stderr=subprocess.STDOUT, creationflags=NO_WINDOW, timeout=120)
            if result.returncode:
                raise RuntimeError("El juego no pudo iniciarse. Revisa el registro del lanzador.")
            return "Juego iniciado con el perfil y la resolución seleccionados."
        self.task(operation, lambda result: self.refresh_profiles())

    def export(self):
        if self.busy:
            return
        destination = filedialog.asksaveasfilename(parent=self.window, title="Guardar diagnóstico", defaultextension=".zip",
            initialfile="LoveRitmo-diagnostico-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".zip", filetypes=[("Archivo ZIP", "*.zip")])
        if destination:
            self.task(lambda: f"Diagnóstico guardado: {destination} ({export_diagnostics(self.base, destination)} archivos).")

    def open_evidence(self):
        folder = self.base / "evidence"
        folder.mkdir(parents=True, exist_ok=True)
        os.startfile(folder)

    def show_opcode_summary(self):
        self.opcode_logger.show_summary()
        for line in self.opcode_logger.summary_lines():
            self.network.append(line, "info")

    def logs(self):
        evidence = self.base / "evidence"
        path = evidence / "runtime-server.ndjson"
        if self.console_opcodes.get():
            include_ping = self.show_keepalive.get()
            for line in self.console_tail.read(path):
                try:
                    event = safe_network_event(json.loads(line))
                except (ValueError, TypeError, KeyError):
                    continue
                self.opcode_logger.log_event(event, show_noise=include_ping)
        if not self.network.paused.get():
            include_ping = self.show_keepalive.get()
            self.network.source.set("Registro en tiempo real (GUI + consola) · credenciales ocultas")
            for line in self.network_tail.read(path):
                try:
                    event = safe_network_event(json.loads(line))
                    if not include_ping and event.get("identifier") in (901, 902):
                        continue
                    text, tag = format_event(event)
                except (ValueError, TypeError, KeyError):
                    continue
                self.network.append(text, tag)
        if not self.crashes.paused.get():
            if time.monotonic() - self.crash_scan > 2:
                self.crash_scan = time.monotonic()
                try:
                    candidates = list(evidence.glob("diagnostico-*/client-events.ndjson"))
                    self.crash_path = max(candidates, key=lambda p: p.stat().st_mtime) if candidates else None
                except OSError:
                    pass
            self.crashes.source.set(self.crash_path.parent.name if self.crash_path else "Esperando la próxima sesión del juego…")
            if self.crash_path:
                for line in self.crash_tail.read(self.crash_path):
                    try:
                        event = json.loads(line)
                        when = datetime.fromtimestamp(event.get("time", 0)).strftime("%H:%M:%S")
                        kind = event.get("event", "evento")
                        if kind == "client_windows" and not any(window.get("messages") for window in event.get("windows", [])):
                            continue
                        detail = {key: value for key, value in event.items() if key not in ("time", "event")}
                        text = f"{when} · {kind} · {json.dumps(detail, ensure_ascii=False)}"
                        self.crashes.append(text, "warn" if kind in ("process_exit", "monitor_error", "client_windows") else "info")
                    except (ValueError, TypeError, OSError):
                        continue
            for line in self.stderr_tail.read(evidence / "server-stderr.log"):
                self.crashes.append("Servidor · " + line, "warn")
            for line in self.launcher_tail.read(evidence / "launcher.log"):
                tag = "warn" if any(word in line.casefold() for word in ("error", "exception", "traceback", "fall")) else "info"
                self.crashes.append("Inicio · " + line, tag)

    def poll(self):
        if self.closed:
            return
        self.poll_autoplay()
        try:
            while True:
                success, result, done = self.messages.get_nowait()
                self.busy = False
                for control in self.controls:
                    control.configure(state="readonly" if control in (self.profile_combo, self.form_combo, self.resolution_combo, self.fps_combo, self.set_combo) else "normal")
                if success and done:
                    try:
                        done(result)
                    except Exception as error:
                        success, result = False, str(error)
                self.status.set(str(result) if success else "Error: " + str(result))
        except queue.Empty:
            pass
        try:
            self.logs()
        except Exception as error:
            self.crashes.append(f"Lanzador · No se pudo leer un registro: {error}", "warn")
        self.window.after(150, self.poll)

    def close(self):
        if self.busy:
            self.status.set("Espera a que termine la operación en curso.")
            return
        self.closed = True
        self.opcode_logger.close()
        self.autoplay.stop()
        self.status.set("Desactivando autoplay y cerrando…")
        self.finish_close()

    def finish_close(self):
        if self.autoplay.thread.is_alive():
            self.window.after(100, self.finish_close)
        else:
            self.window.destroy()


def main():
    window = tk.Tk()
    LauncherApp(window)
    window.mainloop()


if __name__ == "__main__":
    main()
