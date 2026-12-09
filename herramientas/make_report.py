if __package__ in (None, ""):  # ejecutado como archivo: la raiz del repositorio da acceso a los paquetes
    import sys as _sys, pathlib as _pathlib; _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[1]))
import argparse
import json
import time
from collections import OrderedDict
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
NOISE = {901, 902}
MUSIC = {157, 158}
ROOM_LINES = 40


def load_events(path):
    events = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            events.append(json.loads(line))
        except ValueError:
            continue
    return events


def last_run(events):
    start = 0
    for index, event in enumerate(events):
        if event.get("event") == "listening":
            start = index
    while start > 0 and events[start - 1].get("event") == "listening":
        start -= 1
    return events[start:]


def stamp(value):
    return time.strftime("%H:%M:%S", time.localtime(value)) if value else "--:--:--"


def build_report(events, records, tail=40):
    run = last_run(events)
    out = ["REPORTE LoveRitmoLab", f"Eventos totales en el log: {len(events)}; en la ultima ejecucion del servidor: {len(run)}"]
    if run:
        out.append(f"Inicio {stamp(run[0].get('time'))}, ultimo evento {stamp(run[-1].get('time'))}")
    builds = [event.get("build") for event in run if event.get("event") == "listening" and event.get("build")]
    out.append("Version del servidor: " + (builds[-1] if builds else "DESCONOCIDA (codigo anterior; los archivos no se actualizaron)"))

    def name(event):
        identifier = event.get("identifier")
        return event.get("name") or records.get(identifier, {}).get("name") or "?"

    pending = OrderedDict()
    for event in run:
        if event.get("event") == "unimplemented":
            entry = pending.setdefault(event["identifier"], {"count": 0, "sizes": set(), "bodies": []})
            entry["count"] += 1
            entry["sizes"].add(event.get("payload_bytes"))
            body = event.get("body_hex")
            if body is not None and body not in entry["bodies"] and len(entry["bodies"]) < 3:
                entry["bodies"].append(body)
    out.append("")
    out.append("SOLICITUDES SIN RESPUESTA (lo que hay que implementar)")
    if not pending:
        out.append("  ninguna")
    for identifier, entry in pending.items():
        record = records.get(identifier, {})
        response = records.get(identifier + 1, {})
        out.append(f"  {identifier} {record.get('name', '?')}: {entry['count']} veces, tamanos {sorted(entry['sizes'])}")
        for body in entry["bodies"]:
            out.append(f"      cuerpo (hex): {body or '(vacio)'}")
        if response.get("name", "").startswith("SC_"):
            out.append(f"      respuesta probable: {identifier + 1} {response['name']} (buffer maximo {response.get('registry_size_resolved')} bytes)")

    problems = [event for event in run if event.get("event") in ("protocol_error", "server_error", "room_request_rejected", "character_rejected", "musicdata_unavailable")]
    out.append("")
    out.append("ERRORES")
    if not problems:
        out.append("  ninguno")
    for event in problems[-10:]:
        detail = event.get('detail')
        if event.get('event') == 'musicdata_unavailable':
            detail = f"falta clave/cabecera del tipo {event.get('kind')}, id {event.get('music_id')} en el catalogo local"
            if event.get('kind') == 1:
                detail += " (musica del tutorial: sin ella no avanza el reloj ni aparecen las notas; ejecuta finalize_tutorial_overlay.py y reinicia el servidor)"
        out.append(f"  {stamp(event.get('time'))} {event['event']}: {detail}")

    meaningful = [event for event in run if event.get("identifier") not in NOISE]
    requests = OrderedDict()
    for event in run:
        if event.get("event") == "musicdata_request":
            key = (event.get("kind"), event.get("music_id"))
            requests[key] = requests.get(key, 0) + 1
    out.append("")
    out.append("MUSICDATA PEDIDOS (tipo, identificador)")
    if not requests:
        out.append("  ninguno registrado (el servidor es anterior a 2026-10-19-lobby-probe o el cliente no pidio musica)")
    else:
        out.append(f"  {sum(requests.values())} pedidos, {len(requests)} distintos")
        by_kind = OrderedDict()
        for (kind, music_id), count in requests.items():
            by_kind.setdefault(kind, []).append((music_id, count))
        for kind, items in sorted(by_kind.items(), key=lambda item: (item[0] is None, item[0])):
            ids = sorted(music_id for music_id, _ in items if isinstance(music_id, int))
            ranges, start = [], None
            for index, value in enumerate(ids):
                if start is None:
                    start = previous = value
                elif value == previous + 1:
                    previous = value
                else:
                    ranges.append((start, previous))
                    start = previous = value
                if index == len(ids) - 1:
                    ranges.append((start, previous))
            text = ", ".join(f"{a}" if a == b else f"{a}-{b}" for a, b in ranges)
            repeated = sum(count for _, count in items) - len(items)
            out.append(f"  tipo {kind}: ids {text}" + (f" ({repeated} repetidos)" if repeated else ""))
    downloads = [event for event in run if event.get("event") == "bkg_http"]
    out.append("")
    out.append("MUSICA: DESCARGAS HTTP (/BKG)")
    listening = [event for event in run if event.get("event") == "listening" and event.get("scope") == "bkg-http"]
    if not listening:
        out.append("  servidor HTTP de musica desactivado (falta --media-root); la lista de musica va vacia")
    else:
        out.append(f"  carpeta servida: {listening[-1].get('directory')} (existe: {listening[-1].get('exists')})")
        if not downloads:
            out.append("  el cliente no pidio ningun archivo: o ya los tiene validos en disco, o no llego a cargarlos")
        for status in sorted({event.get("status") for event in downloads}):
            names = [event.get("target") for event in downloads if event.get("status") == status]
            out.append(f"  estado {status}: {len(names)} peticiones, p. ej. {', '.join(names[:3])}")
    shown = [event for event in meaningful if event.get("identifier") not in MUSIC and event.get("event") not in ("musicdata_request", "bkg_http", "handled_no_reply")]
    out.append("")
    out.append("SALA (desde CS_CREATE_ROOM)")
    room_start = next((index for index, event in enumerate(shown) if event.get("event") == "create_room"), None)
    if room_start is None:
        out.append("  el cliente no creo ninguna sala en esta ejecucion")
    else:
        room_events = shown[room_start:]
        for event in room_events[:ROOM_LINES]:
            kind = event.get("event")
            if "identifier" in event:
                out.append(f"  {stamp(event.get('time'))} {kind:<13} {event['identifier']:>5} {name(event)} ({event.get('payload_bytes')} bytes)")
                if event.get("body_hex") is not None:
                    out.append(f"      cuerpo (hex): {event['body_hex'] or '(vacio)'}")
            else:
                details = " ".join(f"{key}={value}" for key, value in event.items() if key not in ("time", "event"))
                out.append(f"  {stamp(event.get('time'))} {kind}" + (f" {details}" if details else ""))
        if len(room_events) > ROOM_LINES:
            out.append(f"  ... {len(room_events) - ROOM_LINES} eventos mas (usa --tail para ver el final)")
    out.append("")
    out.append(f"ULTIMOS {tail} EVENTOS (sin keepalive ni MUSICDATA, que van resumidos arriba)")
    for event in shown[-tail:]:
        kind = event.get("event")
        if "identifier" in event:
            out.append(f"  {stamp(event.get('time'))} {kind:<13} {event['identifier']:>5} {name(event)} ({event.get('payload_bytes')} bytes)")
        else:
            out.append(f"  {stamp(event.get('time'))} {kind}")

    out.append("")
    keepalives = sum(1 for event in run if event.get("identifier") == 901)
    traffic = [event for event in meaningful if "identifier" in event and event.get("identifier") not in MUSIC]
    last = traffic[-1] if traffic else None
    disconnected = bool(meaningful) and meaningful[-1].get("event") in ("disconnected", "connection_closed")
    out.append("DIAGNOSTICO")
    if last is None:
        out.append("  Sin actividad: el cliente no llego a conectar.")
    elif last.get("event") == "unimplemented":
        out.append(f"  Ultima solicitud sin implementar: {last['identifier']} {name(last)}.")
    else:
        out.append(f"  Ultimo paquete real: {last.get('event')} {last['identifier']} {name(last)}.")
    if disconnected:
        out.append("  Despues el cliente se desconecto.")
    out.append(f"  Keepalives en la ejecucion: {keepalives} (mucho tiempo en espera si es alto).")
    return "\n".join(out) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--log", type=Path, default=HERE / "evidence" / "runtime-server.ndjson")
    parser.add_argument("--registry", type=Path, default=HERE / "evidence" / "packet-registry.json")
    parser.add_argument("--out", type=Path, default=HERE / "evidence" / "report.txt")
    parser.add_argument("--tail", type=int, default=40)
    args = parser.parse_args()
    registry = json.loads(args.registry.read_text(encoding="utf-8"))
    records = {entry["id"]: entry for entry in registry["packets"]}
    report = build_report(load_events(args.log), records, args.tail)
    args.out.write_text(report, encoding="utf-8")
    print(report)
    print(f"Reporte guardado en {args.out}")


if __name__ == "__main__":
    main()
