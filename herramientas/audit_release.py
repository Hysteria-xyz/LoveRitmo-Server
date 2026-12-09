"""Reject added, modified or private files in the clean distribution."""
import hashlib
import json
from pathlib import Path
import sys

BASE=Path(__file__).resolve().parents[1]

def audit():
    expected=json.loads((BASE/"release-manifest.json").read_text(encoding="utf-8"))["files"]
    actual={p.relative_to(BASE).as_posix():p for p in BASE.rglob("*") if p.is_file() and ".git" not in p.relative_to(BASE).parts and "__pycache__" not in p.relative_to(BASE).parts}
    actual.pop("release-manifest.json",None)
    errors=[]
    for name in sorted(set(actual)-set(expected)): errors.append("Archivo no autorizado: "+name)
    for name,digest in expected.items():
        if name not in actual: errors.append("Falta: "+name)
        elif hashlib.sha256(actual[name].read_bytes()).hexdigest()!=digest: errors.append("Cambió: "+name)
    for name,p in actual.items():
        if p.suffix.lower() in {".exe",".dll",".spak",".snb",".ogg",".slk",".sqlite",".dmp"}: errors.append("Recurso prohibido: "+name)
    return errors

if __name__=="__main__":
    errors=audit()
    print("\n".join(errors) if errors else "Paquete limpio: integridad y lista de archivos correctas.")
    sys.exit(bool(errors))
