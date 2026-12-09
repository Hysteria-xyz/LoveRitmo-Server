"""Perfiles completos del laboratorio: instantáneas SQLite y edición validada.

El lanzador debe detener cliente y servidor antes de activate(). Cada instantánea
incluye las compras y equipos, no solamente los campos visibles del personaje.
"""
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import struct
import uuid

from servidor.juego.characters import CharacterStore


class ProfileRepository:
    def __init__(self, base):
        self.base = Path(base).resolve()
        self.database = self.base / "data" / "characters.sqlite"
        self.directory = self.base / "data" / "profiles"
        self.manifest_path = self.directory / "index.json"
        self._manifest = None

    @staticmethod
    def _name(value):
        if not isinstance(value, str):
            raise ValueError("El perfil necesita un nombre")
        value = value.strip()
        if not value or len(value) > 80 or any(ord(c) < 32 for c in value):
            raise ValueError("El nombre del perfil debe tener entre 1 y 80 caracteres")
        return value

    def _path(self, identifier):
        if not isinstance(identifier, str) or not re.fullmatch(r"[0-9a-f]{32}", identifier):
            raise ValueError("Identificador de perfil inválido")
        return self.directory / identifier / "characters.sqlite"

    def _write_manifest(self, manifest):
        self.directory.mkdir(parents=True, exist_ok=True)
        temporary = self.directory / ("index-" + uuid.uuid4().hex + ".tmp")
        try:
            with temporary.open("x", encoding="utf-8") as stream:
                json.dump(manifest, stream, indent=2, ensure_ascii=False)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.manifest_path)
        finally:
            temporary.unlink(missing_ok=True)
        self._manifest = manifest

    @staticmethod
    def _snapshot(source, destination):
        """SQLite backup recoge también transacciones confirmadas en WAL."""
        source, destination = Path(source).resolve(), Path(destination).resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_name(destination.name + "." + uuid.uuid4().hex + ".tmp")
        try:
            with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src:
                with closing(sqlite3.connect(temporary)) as dst:
                    src.backup(dst)
                    if dst.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                        raise ValueError("La copia del perfil no superó la comprobación SQLite")
                    dst.execute("PRAGMA journal_mode=DELETE")
                    dst.commit()
            # Nunca mezclar una base nueva con transacciones de un servidor anterior.
            wal = Path(str(destination) + "-wal")
            if wal.exists() and wal.stat().st_size:
                raise ValueError("Cierra el juego y el servidor antes de cambiar de perfil")
            os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)

    def _backup_current(self, reason):
        folder = self.database.parent / "backups"
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        target = folder / ("launcher-" + reason + "-" + stamp + "-" + uuid.uuid4().hex[:8] + ".sqlite")
        self._snapshot(self.database, target)
        return target

    def ensure_initialized(self):
        if self._manifest is not None:
            return self
        if self.manifest_path.exists():
            manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            if manifest.get("version") != 1 or not isinstance(manifest.get("profiles"), list) or not manifest["profiles"]:
                raise ValueError("El índice de perfiles no tiene un formato válido")
            identifiers = set()
            for entry in manifest["profiles"]:
                path = self._path(entry.get("id"))
                self._name(entry.get("name"))
                if entry["id"] in identifiers or not path.is_file():
                    raise ValueError("Falta una base de perfil o su identificador está duplicado")
                identifiers.add(entry["id"])
            if manifest.get("active_id") not in identifiers:
                raise ValueError("El perfil activo no existe en el índice")
            self._manifest = manifest
            return self
        self.database.parent.mkdir(parents=True, exist_ok=True)
        if not self.database.exists():
            with closing(CharacterStore(self.database)):
                pass
        self._backup_current("importacion")
        identifier = uuid.uuid4().hex
        self._snapshot(self.database, self._path(identifier))
        try:
            with closing(CharacterStore(self.database)) as store:
                name = store.profile()["name"]
        except ValueError:
            name = "Perfil inicial"
        self._write_manifest({"version": 1, "active_id": identifier, "profiles": [
            {"id": identifier, "name": name, "created_at": datetime.now(timezone.utc).isoformat()}
        ]})
        return self

    @property
    def active_id(self):
        self.ensure_initialized()
        return self._manifest["active_id"]

    def list_profiles(self):
        self.ensure_initialized()
        return [dict(entry) for entry in self._manifest["profiles"]]

    def _entry(self, identifier):
        self._path(identifier)
        self.ensure_initialized()
        for entry in self._manifest["profiles"]:
            if entry["id"] == identifier:
                return entry
        raise ValueError("El perfil no existe")

    def save_active(self):
        self.ensure_initialized()
        destination = self._path(self.active_id)
        self._snapshot(self.database, destination)
        return destination

    def create(self, name):
        name = self._name(name)
        self.save_active()
        identifier = uuid.uuid4().hex
        self._snapshot(self._path(self.active_id), self._path(identifier))
        manifest = json.loads(json.dumps(self._manifest))
        manifest["profiles"].append({"id": identifier, "name": name,
                                     "created_at": datetime.now(timezone.utc).isoformat()})
        self._write_manifest(manifest)
        return identifier

    def create_empty(self, name):
        """Cuenta nueva: el cliente solicita nombre y género sin heredar compras."""
        name = self._name(name)
        self.save_active()
        identifier = uuid.uuid4().hex
        target = self._path(identifier)
        target.parent.mkdir(parents=True, exist_ok=True)
        with closing(CharacterStore(target)):
            pass
        manifest = json.loads(json.dumps(self._manifest))
        manifest["profiles"].append({"id": identifier, "name": name,
                                     "created_at": datetime.now(timezone.utc).isoformat()})
        self._write_manifest(manifest)
        return identifier

    def create_character_profile(self, name, form):
        from servidor.juego.avatar_inventory import basic_body_clothing
        if form not in basic_body_clothing():
            raise ValueError("Género/cuerpo inválido")
        appearance = list(basic_body_clothing()[form])
        value = CharacterStore.validate_profile(dict(name=name, level=1, experience=0, cash=0,
            bonus_cash=0, beat=0, points=0, hearts=0, appearance=appearance))
        identifier = self.create_empty(name)
        with closing(CharacterStore(self._path(identifier))) as store:
            store.create(struct.pack("<20s5I", value["name"].encode("cp1252"), *appearance))
            store.update_profile(value)
        return identifier

    def rename(self, identifier, name):
        self._entry(identifier)
        name = self._name(name)
        manifest = json.loads(json.dumps(self._manifest))
        next(entry for entry in manifest["profiles"] if entry["id"] == identifier)["name"] = name
        self._write_manifest(manifest)

    def activate(self, identifier):
        """Cambiar únicamente con cliente y servidor detenidos por el lanzador."""
        self._entry(identifier)
        if identifier == self.active_id:
            return self.read_profile()
        self.save_active()
        backup = self._backup_current("cambio-perfil")
        self._snapshot(self._path(identifier), self.database)
        manifest = json.loads(json.dumps(self._manifest))
        manifest["active_id"] = identifier
        try:
            self._write_manifest(manifest)
        except Exception:
            self._snapshot(backup, self.database)
            raise
        try:
            return self.read_profile()
        except ValueError:
            return None  # Cuenta nueva, aún sin personaje.

    def read_profile(self):
        self.ensure_initialized()
        with closing(CharacterStore(self.database)) as store:
            value = store.profile()
            value["appearance"] = store.current_appearance()
            return value

    @staticmethod
    def cosmetics(part, form):
        from servidor.juego.avatar_inventory import SLOT_PARTS
        from servidor.juego.shop_catalog import catalog
        if part not in SLOT_PARTS:
            raise ValueError("Parte del personaje desconocida")
        return sorted(((entry["sn"], entry["name"]) for entry in catalog().values()
                       if entry["kind"] == 1 and entry["part"] == part and entry["avatar_class"] == form),
                      key=lambda entry: (entry[1].casefold(), entry[0]))

    @staticmethod
    def _validate_cosmetics(value):
        from servidor.juego.avatar_inventory import SLOT_PARTS, BODY_ITEMS
        from servidor.juego.shop_catalog import catalog, key
        entries = [catalog().get(key(1, sn)) for sn in value["appearance"]]
        if any(entry is None or entry["part"] != part for entry, part in zip(entries, SLOT_PARTS)):
            raise ValueError("Elige pelo, cara, torso, pantalón y zapatos válidos")
        forms = {entry["avatar_class"] for entry in entries}
        genders = {entry["gender"] for entry in entries}
        if len(forms) != 1 or not forms.issubset(BODY_ITEMS) or len(genders) != 1:
            raise ValueError("Las cinco prendas deben corresponder al mismo cuerpo y género")
        return next(iter(forms))

    def write_profile(self, data):
        self.ensure_initialized()
        value = CharacterStore.validate_profile(data)
        self._validate_cosmetics(value)
        with closing(CharacterStore(self.database)) as store:
            current = store.current_appearance()
            base = store.profile()
            self._backup_current("editar-personaje")
            # Editar monedas/nivel no transforma el equipo comprado en ropa base
            # ni elimina los accesorios/conjuntos que el juego tenía equipados.
            if value["appearance"] == current:
                value["appearance"] = base["appearance"]
            store.update_profile(value)
        self.save_active()
        return self.read_profile()

    @staticmethod
    def _cosmetic_extras(store, form=None):
        from servidor.juego.avatar_inventory import BODY_ITEMS, equipped_extra, selected_form
        from servidor.juego.shop import owned_items
        from servidor.juego.shop_catalog import catalog, key
        form = selected_form(store) if form is None else form
        if form not in BODY_ITEMS:
            raise ValueError("El cuerpo seleccionado no es válido")
        entries = catalog()

        def compatible(kind, entry):
            if entry is None:
                return False
            cls = entry.get("avatar_class", "")
            if kind == 9 and cls != form:
                return False
            if cls.startswith("Form_") and cls != form:
                return False
            gender = entry.get("gender")
            return gender not in ("Male", "Female") or form.endswith("_" + gender)

        lists = {}
        for kind in (7, 9):
            available = []
            for uid, sn, *_ in owned_items(store, kind):
                entry = entries.get(key(kind, sn))
                if compatible(kind, entry):
                    available.append({"uid": uid, "sn": sn, "name": entry["name"],
                                      "part": entry.get("part", "")})
            lists[kind] = sorted(available, key=lambda item: (item["name"].casefold(), item["uid"]))
        whole_sn, accessory_sns = equipped_extra(store)
        row = store.connection.execute(
            "SELECT fullset_uid, accessories FROM character_equipment_extra WHERE account=1").fetchone()
        sets = {item["uid"]: item for item in lists[9]}
        accessories = {item["uid"]: item for item in lists[7]}
        whole = row[0] if row and row[0] in sets and sets[row[0]]["sn"] == whole_sn else 0xffffffff
        selected = []
        if row:
            selected = [uid for uid in struct.unpack(f"<{len(row[1]) // 4}I", row[1])
                        if uid in accessories and accessories[uid]["sn"] in accessory_sns]
        return {"body_form": form, "fullset_uid": whole, "accessory_uids": selected,
                "owned_sets": lists[9], "owned_accessories": lists[7]}

    def cosmetic_extras(self, form=None):
        self.ensure_initialized()
        with closing(CharacterStore(self.database)) as store:
            return self._cosmetic_extras(store, form)

    def write_cosmetic_extras(self, fullset_uid, accessory_uids):
        self.ensure_initialized()
        if type(fullset_uid) is not int or not isinstance(accessory_uids, (list, tuple)):
            raise ValueError("La selección de cosméticos no tiene un formato válido")
        if (len(accessory_uids) > 50 or any(type(uid) is not int for uid in accessory_uids)
                or len(set(accessory_uids)) != len(accessory_uids)):
            raise ValueError("Selecciona hasta 50 accesorios distintos")
        with closing(CharacterStore(self.database)) as store:
            available = self._cosmetic_extras(store)
            sets = {item["uid"] for item in available["owned_sets"]}
            accessories = {item["uid"] for item in available["owned_accessories"]}
            if fullset_uid != 0xffffffff and fullset_uid not in sets:
                raise ValueError("El conjunto no pertenece a este perfil, venció o no corresponde al cuerpo")
            if any(uid not in accessories for uid in accessory_uids):
                raise ValueError("Un accesorio no pertenece a este perfil, venció o no corresponde al cuerpo")
            row = store.connection.execute(
                "SELECT body_uid FROM character_equipment_extra WHERE account=1").fetchone()
            body_uid = row[0] if row else 1000001
            self._backup_current("editar-cosmeticos")
            with store.connection:
                store.connection.execute(
                    "INSERT INTO character_equipment_extra VALUES (?,?,?,?) "
                    "ON CONFLICT(account) DO UPDATE SET fullset_uid=excluded.fullset_uid, accessories=excluded.accessories",
                    (1, body_uid, fullset_uid, struct.pack(f"<{len(accessory_uids)}I", *accessory_uids)))
        self.save_active()
        return self.cosmetic_extras()
