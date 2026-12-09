"""Edición explícita de género y fichas individuales de bots."""
import tkinter as tk
from tkinter import ttk, simpledialog
from servidor.juego.avatar_inventory import BODY_ITEMS, SLOT_PARTS, basic_body_clothing
from cliente.launcher_profiles import ProfileRepository

FORM_LABELS = {form: f"{'Masculino' if form.endswith('_Male') else 'Femenino'} · Cuerpo {int(form[5:7])+1}" for form in BODY_ITEMS}

class CharacterDialog(simpledialog.Dialog):
    def body(self, master):
        self.name = tk.StringVar(master)
        self.gender = tk.StringVar(master, "Femenino")
        ttk.Label(master, text="Nombre del perfil y personaje").grid(row=0, column=0, sticky="w")
        entry = ttk.Entry(master, textvariable=self.name, width=28)
        entry.grid(row=0, column=1, padx=10, pady=8)
        ttk.Label(master, text="Género").grid(row=1, column=0, sticky="w")
        ttk.Combobox(master, textvariable=self.gender, values=("Femenino", "Masculino", "Elegir dentro del juego"), state="readonly", width=26).grid(row=1, column=1, padx=10, pady=8)
        self.error = tk.StringVar(master)
        ttk.Label(master, textvariable=self.error, wraplength=400).grid(row=2, column=0, columnspan=2)
        return entry

    def validate(self):
        name = self.name.get().strip()
        try:
            raw = name.encode("cp1252")
            if not 1 <= len(raw) <= 19 or any(c < 32 or c == 127 for c in raw):
                raise ValueError("Nombre: entre 1 y 19 caracteres occidentales")
        except (ValueError, UnicodeError) as error:
            self.error.set(str(error))
            return False
        self.result = {"name": name, "form": {"Femenino": "Form_00_Female", "Masculino": "Form_00_Male"}.get(self.gender.get())}
        return True

class BotDialog(simpledialog.Dialog):
    def __init__(self, parent, profile):
        self.profile = dict(profile)
        super().__init__(parent, "Personalizar participante")

    def body(self, master):
        self.name = tk.StringVar(master, self.profile["name"])
        self.level = tk.StringVar(master, str(self.profile["level"]))
        self.accuracy = tk.StringVar(master, str(self.profile["accuracy"]))
        self.form = tk.StringVar(master, FORM_LABELS[self.profile["form"]])
        for row, (label, value) in enumerate((("Nombre", self.name), ("Nivel (1–99)", self.level), ("Precisión WOW (0–100 %)", self.accuracy))):
            ttk.Label(master, text=label).grid(row=row, column=0, sticky="w", pady=5)
            ttk.Entry(master, textvariable=value, width=28).grid(row=row, column=1, pady=5)
        ttk.Label(master, text="Género y cuerpo").grid(row=3, column=0, sticky="w")
        form = ttk.Combobox(master, values=list(FORM_LABELS.values()), textvariable=self.form, state="readonly", width=37)
        form.grid(row=3, column=1, pady=5)
        form.bind("<<ComboboxSelected>>", lambda event: self.fill_clothes())
        self.clothes = []
        for row, part in enumerate(SLOT_PARTS, 4):
            ttk.Label(master, text={"Head":"Pelo", "Face":"Rostro", "Tunic":"Torso", "Pants":"Pantalón", "Shoes":"Calzado"}[part]).grid(row=row, column=0, sticky="w")
            value = tk.StringVar(master)
            combo = ttk.Combobox(master, textvariable=value, state="readonly", width=47)
            combo.grid(row=row, column=1, pady=5)
            self.clothes.append((part, value, combo))
        self.error = tk.StringVar(master)
        ttk.Label(master, textvariable=self.error, wraplength=500).grid(row=9, column=0, columnspan=2)
        ttk.Label(master, text="100 %: todos los juicios WOW. Menor precisión añade fallos.\nPuntuación simulada por compases; no usa tus puntos.").grid(row=10, column=0, columnspan=2, pady=10)
        self.fill_clothes(self.profile["appearance"])

    def fill_clothes(self, appearance=None):
        form = next(k for k,v in FORM_LABELS.items() if v == self.form.get())
        appearance = appearance or basic_body_clothing()[form]
        self.choices = []
        for sn, (part, value, combo) in zip(appearance, self.clothes):
            choices = {f"{name} · {item}": item for item,name in ProfileRepository.cosmetics(part,form)}
            combo.configure(values=list(choices))
            value.set(next(label for label,item in choices.items() if item == sn))
            self.choices.append(choices)

    def validate(self):
        from servidor.juego.bots import default_profiles, validate_settings
        try:
            form = next(k for k,v in FORM_LABELS.items() if v == self.form.get())
            profile = dict(name=self.name.get(), form=form, level=int(self.level.get()), accuracy=int(self.accuracy.get()),
                           appearance=[choices[value.get()] for choices, (_,value,_) in zip(self.choices,self.clothes)])
            profiles = default_profiles()
            # Validar la ficha independientemente de los nombres de las otras cuatro.
            for i,p in enumerate(profiles): p["name"] = f"__validar_{i}"
            profiles[0] = profile
            self.result = validate_settings({"count":1,"profiles":profiles})["profiles"][0]
            return True
        except (ValueError, KeyError) as error:
            self.error.set(str(error))
            return False
