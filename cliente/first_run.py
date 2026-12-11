"""Prepare local user-owned resources before importing the launcher."""
if __package__ in (None, ""):  # ejecutado como archivo: la raiz del repositorio da acceso a los paquetes
    import sys as _sys, pathlib as _pathlib; _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[1]))
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import traceback

BASE = Path(__file__).resolve().parents[1]
EXPECTED = "c9d6f39b0cd6d41cafea6f6cac479cdd3bc38b706c915c68a2adfa165e788803"

def validate_game(game):
    game = Path(game).resolve(strict=True)
    exe = game / "LoveRitmo.exe"
    if not exe.is_file() or hashlib.sha256(exe.read_bytes()).hexdigest() != EXPECTED:
        raise ValueError("Instalación incompatible. Se necesita el ejecutable original admitido; no una copia parcheada.")
    for name in ("itemtable", "itemtable_acc", "generalitemtable", "itemtable_set", "leveltable", "musictable", "lobbymusic", "soundhashtable"):
        if not (game / "MediaPath/PARAM" / (name + ".slk.spak")).is_file():
            raise ValueError("Falta una tabla de la instalación: " + name)
    if not (game / "MediaPath/Sound/BKG").is_dir():
        raise ValueError("Falta la carpeta de música BKG.")
    if BASE == game or game in BASE.parents:
        raise ValueError("Extrae este proyecto fuera de la instalación original.")
    return game

def prepare(game, ffmpeg):
    game = validate_game(game)
    ffmpeg = Path(ffmpeg).resolve(strict=True)
    subprocess.run([str(ffmpeg), "-version"], check=True, capture_output=True, timeout=15)
    from servidor.comun.dump_room_themes import decode_table
    from servidor.comun.sylk import rows
    from servidor.juego import shop_catalog
    (BASE / "data").mkdir(exist_ok=True)
    tables = BASE / "evidence/tables"
    tables.mkdir(parents=True, exist_ok=True)
    for name in ("leveltable", "musictable", "lobbymusic", "soundhashtable"):
        text = decode_table(game / "MediaPath/PARAM" / (name + ".slk.spak"), game / "LoveRitmo.exe")
        (tables / (name + ".slk")).write_text(text, encoding="utf-8")
    print("Preparando catálogo de objetos...", flush=True)
    shop_catalog.build(game)
    levels = rows((tables / "leveltable.slk").read_text(encoding="utf-8"))
    (BASE / "data/levels.json").write_text(json.dumps({r[1]: int(r[2]) for r in levels[1:] if r.get(1, "").isdigit()}), encoding="utf-8")
    table = rows((tables / "musictable.slk").read_text(encoding="utf-8"))
    songs = []
    for row in table[1:]:
        record = {label: row.get(col, "") for col, label in table[0].items()}
        if not str(record.get("ID", "")).isdigit(): continue
        for field in ("ID", "SoundSourceSN", "Difficulty", "Popularity", "Newsong"):
            if field in record: record[field] = int(record[field] or 0)
        for field in ("BPM", "Second", "StartDelayTime"):
            if field in record: record[field] = float(record[field] or 0)
        songs.append(record)
    if not songs: raise ValueError("La instalación no contiene canciones compatibles.")
    (BASE / "evidence/songs.json").write_text(json.dumps(songs), encoding="utf-8")
    catalog = BASE / "data/music-catalog.json"
    # Fresh attempt directory; failed attempts are retained, never deleted recursively.
    import uuid
    overlay = BASE / "local-media" / uuid.uuid4().hex
    overlay.parent.mkdir(exist_ok=True)
    from cliente.prepare_audio_overlay import prepare as prepare_audio
    print("Reconstruyendo y validando la música local...", flush=True)
    prepare_audio(game, overlay, ffmpeg, catalog)
    from servidor.juego.musicdata import MusicCatalog
    MusicCatalog(catalog)  # Validate binary fields before marking setup ready.
    document = json.loads(catalog.read_text(encoding="utf-8"))
    playable = [k for k in document["entries"] if k.startswith("0:")]
    if not playable:
        raise ValueError("No se pudo recuperar ninguna canción con los recursos locales. No se inicia el juego. Consulta evidence/audio-audit/overlay-report.json.")
    settings = {"game_root": str(game), "playable_songs": len(playable), "missing_audio": document.get("unrecovered_files", [])}
    temp = BASE / "local_settings.tmp"
    temp.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    os.replace(temp, BASE / "local_settings.json")
    return settings

def ready():
    paths = ["local_settings.json", "data/music-catalog.json", "data/shop-items.json", "data/avatar-items.json", "data/levels.json", "evidence/songs.json"]
    if not all((BASE / p).is_file() for p in paths): return False
    config = json.loads((BASE / "local_settings.json").read_text(encoding="utf-8"))
    validate_game(config["game_root"])
    from servidor.juego import shop_catalog
    if not shop_catalog.current():
        # Catalogo de una version anterior: se rehace solo (es rapido, no toca la musica).
        print("Actualizando catálogo de objetos...", flush=True)
        shop_catalog.build(Path(config["game_root"]))
        shop_catalog.catalog.cache_clear()
    music = json.loads((BASE / "data/music-catalog.json").read_text(encoding="utf-8"))
    if not (Path(music["media_root"]) / "Sound/BKG").is_dir():
        raise ValueError("Los recursos preparados se movieron. Conserva la carpeta del proyecto y la instalación en sus ubicaciones originales.")
    ffmpeg = shutil.which("ffmpeg")
    if music.get("unrecovered_files") and not music.get("splice_checked") and ffmpeg:
        # Preparación de una versión anterior: se reintentan una vez las canciones no recuperadas.
        print("Reintentando las canciones que no se recuperaron...", flush=True)
        from cliente.prepare_audio_overlay import repair
        try:
            repaired = repair(BASE / "data/music-catalog.json", Path(ffmpeg))
        except Exception as error:  # la música que ya funcionaba se queda como estaba
            print("No se pudieron reintentar:", error, flush=True)
            repaired = []
        if repaired:
            music = json.loads((BASE / "data/music-catalog.json").read_text(encoding="utf-8"))
            config["missing_audio"] = music.get("unrecovered_files", [])
            config["playable_songs"] = len([k for k in music["entries"] if k.startswith("0:")])
            temp = BASE / "local_settings.tmp"
            temp.write_text(json.dumps(config, indent=2), encoding="utf-8")
            os.replace(temp, BASE / "local_settings.json")
    return True

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--game",type=Path)
    parser.add_argument("--ffmpeg",type=Path)
    parser.add_argument("--prepare-only",action="store_true")
    args=parser.parse_args()
    try:
        if args.game:
            if not args.ffmpeg: raise ValueError("Indica --ffmpeg con la ruta a ffmpeg.exe.")
            print(json.dumps(prepare(args.game,args.ffmpeg)))
        elif not ready():
            import tkinter as tk
            from tkinter import filedialog,messagebox
            root=tk.Tk(); root.withdraw()
            game=filedialog.askdirectory(title="Selecciona tu instalación ORIGINAL de LoveRitmo")
            if not game: return
            ffmpeg=shutil.which("ffmpeg") or filedialog.askopenfilename(title="Selecciona ffmpeg.exe para validar tu música local",filetypes=[("FFmpeg", "ffmpeg.exe")])
            if not ffmpeg: return
            messagebox.showinfo("Preparación local", "La primera preparación puede tardar varios minutos. No cierres la consola. No se descargarán archivos del juego.")
            root.destroy()
            report=prepare(game,ffmpeg)
            if report["missing_audio"]:
                root=tk.Tk();root.withdraw()
                messagebox.showwarning("Música parcial",f"Se recuperaron {report['playable_songs']} canciones. Hay {len(report['missing_audio'])} archivos no recuperados. Esta demo no reproduce todo el contenido del laboratorio original.")
                root.destroy()
        if not args.prepare_only:
            from cliente.launcher_app import main as launch
            launch()
    except Exception as error:
        (BASE / "evidence").mkdir(exist_ok=True)
        (BASE / "evidence/setup-error.log").write_text(traceback.format_exc(),encoding="utf-8")
        print("No se pudo preparar el laboratorio:",error,file=sys.stderr)
        if not args.game:
            import tkinter as tk
            from tkinter import messagebox
            root=tk.Tk();root.withdraw();messagebox.showerror("Preparación incompleta",str(error));root.destroy()
        return 1
    return 0

if __name__ == "__main__": sys.exit(main())
