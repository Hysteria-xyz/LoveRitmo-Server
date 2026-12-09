"""Asignaciones de teclas de juego; no instala un hook global de Windows."""
KEYS = {**{chr(n): n for n in range(65,91)}, **{str(n):48+n for n in range(10)},
        "Izquierda":37,"Arriba":38,"Derecha":39,"Abajo":40,"Espacio":32}
ACTIONS = {"left":("Izquierda",37),"up":("Arriba",38),"right":("Derecha",39),"down":("Abajo",40),"space":("Espacio",32)}
DEFAULTS = {k:v[0] for k,v in ACTIONS.items()}

def validate_bindings(value=None):
    if value is None: return dict(DEFAULTS)
    if not isinstance(value,dict) or set(value)!=set(ACTIONS):
        raise ValueError("Configura las cuatro direcciones y Espacio")
    if any(key not in KEYS for key in value.values()):
        raise ValueError("Selecciona una letra, número, flecha o Espacio")
    if len(set(value.values())) != len(ACTIONS):
        raise ValueError("No se puede usar la misma tecla para dos acciones")
    return dict(value)

def runtime_bindings(value):
    return {str(KEYS[label]):ACTIONS[action][1] for action,label in validate_bindings(value).items()}
