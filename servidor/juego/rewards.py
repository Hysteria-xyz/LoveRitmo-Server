"""Experiencia y Beat que da cada canción terminada.

El cliente no trae tabla de premios por canción (musictable no tiene columnas de recompensa y
leveltable solo los umbrales): la fórmula base era del servidor original. Esta es propia del
servidor privado y se ajusta aquí.

El paquete 81 lleva por jugador la Exp ganada (int16 en 5) y el Beat ganado (int16 en 7). El cliente
los suma él solo: Exp a la XP del jugador en la sala (paquete 34), de ahí recalcula el nivel con
LevelTable, y Beat a su saldo. No espera otro paquete.
"""
from servidor.juego.progression import LEVEL_XP

# Las partidas más cortas no dan premio: empezar y terminar al instante no puede servir para acumular.
MIN_REWARD_S = 30.0
BASE_EXP, SCORE_PER_EXP = 20, 1000
BASE_BEAT, SCORE_PER_BEAT = 100, 200
WINNER_BONUS = 1.2  # primer puesto con dos o más personas en la sala
FIELD_MAX = 32767   # int16 del paquete


def song_rewards(score, rank=1, humans=1):
    """(exp, beat) por una canción con esa puntuación. Sin puntuación no hay premio."""
    if score <= 0:
        return 0, 0
    exp = BASE_EXP + score // SCORE_PER_EXP
    beat = BASE_BEAT + score // SCORE_PER_BEAT
    if humans > 1 and rank == 1:
        exp, beat = int(exp * WINNER_BONUS), int(beat * WINNER_BONUS)
    return min(exp, FIELD_MAX), min(beat, FIELD_MAX)


def level_for_experience(experience):
    """Nivel que corresponde a una XP total según LevelTable."""
    return max(level for level, threshold in LEVEL_XP.items() if threshold <= experience and level <= 99)
