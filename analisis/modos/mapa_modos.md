# Mapa de los modos de juego restantes (cliente LoveRitmo.exe vs servidor actual)

Análisis estático de `client\LoveRitmo.exe` (x86, base 0x400000). **R** = leído en el desensamblado (con dirección). **I** = inferido.
Convenciones como en `..\modo3\spec_modo3.md`: cuerpo desde el cursor 4, little endian. "Cab." = `u16 modo | u8 sub` (3 bytes) del 186/187.
Scripts de esta carpeta: `fact.py` (fábricas), `ctor.py` (fábrica→clase), `ranges.py` (rango de cada clase), `lay.py` (formato de un emisor), `head.py`/`rng.py` (volcados), `subtab.py`, `str.py`.
Anexos con más detalle (mismo formato R/I): `sec_4_5.md`, `sec_12_13_14.md`, `sec_16_17_18.md`, `sec_20_21_23.md`, `sec_22_25_27.md`.

## 0. Fábricas de etapa (R)
La tabla de fábricas por modo se registra en 0xac6112 (33 punteros, índice = modo; 0 y 1 = Clásico). La clase sale del ctor que llama cada `create` (vtable RTTI, `ctor.py`).
| Modo | Fábrica | Clase | Receptores que registra |
|---|---|---|---|
| 1 | 0x85d712 | Classic | 73→0x881034, 75→0x880708 |
| 2 | 0x85d781 | Team_Classic | 135→0x8b4b63 |
| 4 | 0x85d849 | Bomb | 151→0x87e1dc, 154→0x87dcaa |
| 5 | 0x85d8be | Meeting | 162→0x89cdb8, 164→0x89fae5, 166→0x89e3c7, 551→0x89c28f |
| 6 | 0x85d955 | Trap | 73→0x8c9317, 75→0x8c81c5 |
| 7 (oculto en gamemodetable) | 0x85d9c4 | Trap_Team | 135→0x8cdb5a |
| 8 | 0x85da28 | Team_Survival | 180→0x8b8133 |
| 12 | 0x85dc1e | Ace | 187→0x86e2a5 |
| 13 | 0x85dc82 | BeatPangPang | 187→0x878610 |
| 14 | 0x85dce6 | Title | 187→0x8c43e1 |
| 16 | 0x85ddae | TeamDanceFighter | 187→0x8c1bf0 |
| 17 | 0x85de12 | Nonstop | 187→0x8a3bd4 |
| 18 | 0x85de5f | Nonstop_Crazy | 187→0x8a85ce |
| 20 | 0x85deac | **WorldCupMode** (deriva de EventMode) | 187→0x86b531 |
| 21 | 0x85bc13 | Ladder | ninguno en la fábrica; 187→0x89987d lo registra 0x89ab5a |
| 22 | 0x85df46 | FamBattle_TeamSurvival | 46→0x8cf9c7, 187→0x8d3bd1 |
| 23 | 0x85dfa1 | WowFighter | 187→0x8d7c2c |
| 25 | 0x85e052 | TeamPangPang | 187→0x8e0bfc |
| 27 | 0x85e0b6 | BattleTournament | 73→0x8e324f, 187→0x8e43fa |
| 29 | 0x85e197 | WowHolic | 187→0x8eb95e |
| 30 | 0x85e1fb | MonsterWin | 187→0x8f24bf |
Para referencia, también 3/9/15/19 (parejas, ya hechos), 10/11 Pet, 24 TeamRival, 28 NewKeyNote, 31 Zombie y 32 Frozen (ocultos).

## 1. Sala de espera: comprobación del dueño antes del 42 (R 0x53fe0f–0x5403a1)
* Cuenta los jugadores de los slots 0..7 y agrupa por equipo `+0xc` ≠ 0. **Los de equipo 0 no cuentan para las reglas de equipo** (R 0x53fe48).
* **Modos 22, 24 y 25: hacen falta ≥4 jugadores** (si no, WAITROOM_TEAM_NOT_READY) (R 0x53fee5–0x53ff1b).
* Con **<2 jugadores** (tabla 0x540781):
  - Se puede empezar en 1, 6, 13, 16, 17, 18, 19, 26, 27, 28 y ≥31.
  - En el resto sale CANNOT_SINGLE_PLAY.
* Con **≥2 jugadores** (tabla 0x5407a9, modos 2..25; el 1 y los ≥26 pasan sin comprobar):
  - **2, 7, 8, 12, 22, 24 y 25** → 0x540029: todos los equipos ≠ 0 con el mismo número de miembros.
    Si todos están en equipo 0, pasa. **No exige que haya dos equipos** (R).
  - **21** → 0x54023a: cada equipo ≤4.
  - **5** → 0x5400f6: por equipo ≠ 0, n(género 0) ≥ 2 y n0 == n1 (WAITROOM_COUPLE_NOT_READY).
  - 3, 9, 15 y 19: ver spec_modos_pareja.
  - **4, 6, 13, 14, 16, 17, 18, 20 y 23** → OK sin más.
* El servidor solo pone equipos 1/2 en `TEAM_MODES = (2, 7, 8)` (`add_human` y `assign_teams` en el 68).
  **12, 16, 21, 22 y 25 también usan los botones de 2 equipos** (tabla 0xd5d084, spec_modo3), pero hoy quedan en equipo 0 si nadie pulsa 111 (R room_runtime.py:130, 549).

## 2. Grupos de protocolo
* **A. Clásico 72/73 + 74/75:** 1, 6 (y 28 oculto). Servidor: funciona.
* **B. Equipo 134/135:** 2 y 7. **C. Supervivencia 179/180:** 8.
* **D. 186 "reenvío con total" → 187 = cab. + slot + u32 TOTAL + resto del 186:** 13, 17, 18, 20 (sub 1), 21 (sub 5), 23, 29 (hecho) y 30 (hecho, sub 1).
  Es la parte barata: `total = add_score(slot, v)` y responder a toda la sala (rooms.py ya reparte el 186 en SCORES).
* **E. 186 → 187 con estado del servidor:** 12, 14, 16, 22, 25 y 27 (equipos, rondas, NPC o votos).
* **F. Paquetes propios:** 4 (153 → 151/154) y 5 (161/163/165 → 162/164/166/551). Hoy no están en main.py:1064 → `unimplemented`.
* Común a todos: 80 → 81 (registros de 78 bytes). En todos, la puntuación en pantalla **la asigna** el paquete del servidor (0x802606/0x80262d): sin respuesta todos ven 0, también el propio jugador.
  Hoy el 81 de los grupos D/E/F sale con 0 → 0 Exp/Beat, porque no se llama a `add_score` (R room_runtime.py:343-382).
* `tick_bots` solo juega en 1, 2, 6, 7, 8, 27, 28 y 30 (R room_runtime.py:457). En los demás, los bots se quedan quietos y su registro del 81 sale a 0.

## 3. Modo por modo

### 1 Clásico (Classic): **funciona**
* El cliente envía 72 (18 B: `u32 v|u16 x|u8 combo|u16 carril(-1)|u16|u8 juicio|f32|u8|u8`, R 0x880969, 0x8814c2).
* Recibe 73 (19 B: `slot|u32 TOTAL|u16 x|u8 combo|i16 carril|u16|u8 juicio|f32|u16`, R 0x881034–0x8810ca) y 75 (6 B: `slot|u32|u8`, R 0x880708).
* El servidor responde `slot + total + body[4:]`, que encaja byte a byte (R). Nada que hacer.

### 6 Cuidado trampas (Trap): **funciona** (I)
* Mismo 72/73/75. El 72 lleva en el byte 16 la marca de trampa `[etapa+0xf4]` (R 0x8c9844), que vuelve en el byte 17 del 73 (R 0x8c93ba). Con ella el receptor toma la rama de trampa (R 0x8c9431).
* El servidor copia `body[4:]`, así que la marca llega. Las trampas las genera el cliente con la semilla del 71: no hay receptor propio (R fábrica).
* Esfuerzo: nada (comprobar en juego).

### 2 Batalla en equipos (Team_Classic) y 7 Trampas en equipo (Trap_Team, oculto): **parcial, con un fallo de alineación**
* El cliente envía 134 (17 B, R 0x8b274b): `0 u32 v | 4 u16 x | 6 u8 combo | 7 u16 carril(-1) | 9 u16 | 11 u8 juicio | 12 f32 | 16 u8 marca`.
  La marca es 0 en el 2 y la trampa `[+0x138]` en el 7 (R 0x8cbf88).
* El 135 que espera (29 B, R 0x8b4b6e–0x8b4c3a y 0x8cdb6b–0x8cdc49):
  `0 slot | 1 u32 TOTAL | 5 u16 x | 7 i16 carril | 9 u16 | 11 u8 juicio | 12 f32 | 16 u32 ptsRojo | 20 u32 ptsAzul | 24 u16 comboRojo | 26 u16 comboAzul | 28 u8 marca`.
  En el 7, el byte 28 es la trampa (R 0x8cdc3d). En el 2 se ignora.
* **Fallo (R):** `team_score` copia `body[4:15]` en 5..15. Como el 135 **no lleva el u8 combo** del 134, todo queda corrido 1 byte:
  - `carril = combo | carril_lo<<8`;
  - `juicio = byte alto del u16 en 9` (casi siempre 0 = Miss);
  - `f32` con basura.
  El receptor compara `carril` con −1 e indexa `[tabla + carril*4]` sin comprobar (R 0x8b4d21–0x8b4d38). **Riesgo de cierre** con jugadores humanos.
  Los bots usan `"<HhhBf"`, que sí está alineado (R room_runtime.py:476).
* **Arreglo (S):**
  - `tail = body[4:6] + body[7:16]` (11 B).
  - En el 7, el byte 28 = `body[16]` (marca de trampa) en vez de 0.
* Sin más protocolo: el 7 solo registra 135 (R).

### 8 Sobrevivencia en equipo (Team_Survival): **parcial (puntúa, nadie se elimina)**
* El cliente envía 179 (15 B: `u32 v|u16|u16 carril|u16|u8 juicio|f32`, R 0x8b61ae).
* Recibe 180 (R 0x8b8133–0x8b82f2):
  `u8 h0 | u32 ptsRojo | u32 ptsAzul | u8 gR | u8 gA | u8 n | n × {slot,u32 TOTAL,u16,i16 carril,u16,u8 juicio,f32,u8 estado}`.
  - El registro de 17 bytes encaja con `survival_score` (R).
  - `estado`: 1 = "탈락" (eliminado) → 0x9025c6(slot, …) y 2 = "생존" (sigue vivo) (cadenas 0xb75a48/0xb75a24, R 0x8b83ae–0x8b8463).
  - `gR`/`gA` van a 0x901ff3 por equipo (I: medidor o vivos).
* Hoy el servidor envía siempre `estado = 0`: **nadie queda eliminado** y la regla de supervivencia no existe (I).
* Esfuerzo **M**: decidir la eliminación (p. ej. fallo o Miss en una nota de "supervivencia", I) y enviar `estado = 1` una vez por jugador eliminado.
  Riesgo: con `estado` 1 o 2, un slot sin jugador desreferencia sin comprobar (R 0x8b839f, igual que en el 22).

### 29 WOW!! (WowHolic): **funciona**
* Un solo sub (1). 187 = registro de 21 bytes copiado (0x8ea3e8). Asigna con 0x80267c (R 0x8eb990). La racha de WOW es local.
* El servidor ya inserta el slot y el total (room_runtime.py:349). Nada que hacer.

### 30 Derrota al monstruo (MonsterWin): **parcial**
* Sub 1 (20 B) ya implementado (187 sub 1, registros de 32 bytes).
* El cliente envía también **186 `{30, 4, 0xff}` y `{30, 5, 0xff}`** (3+1 B, R 0x8eeee5, 0x8eefb2), uno u otro según `[obj+0x46]`.
  Espera **187 sub 4/5** = `u8 ok(1) | u8 slot | u32 X | u8 a | u8 b` → 0x7a308d / 0x7a30a1 (R 0x8f252c–0x8f25d8).
  Con sub 5 en mi slot y `ok` sin marcar, descuenta `[0xd5c828+0x20]` de un saldo (R 0x8f2600–0x8f2621; I: compra o habilidad con coste).
* Hoy los subs 4 y 5 se rechazan (`body[2] != 1`) y no hay respuesta. El jefe no recibe daño ("sin cambios", comentario del servidor).
* Esfuerzo: **M** para responder 4/5; **L** para la vida del jefe.

### 13 Mucho Beat (BeatPangPang): **roto (sin marcador y 81 = 0) → S**
* Al cargar envía 70, 89 y 186 `{13,1}` (3 B) (R 0x874f3f).
* Por nota envía 186 sub 2 (20 B, R 0x874fc5/0x875176):
  `13|2|u32 v|u16 A|u16 carril|u16 nota|u8 juicio|f32|u16 beatNuevo`.
* El receptor ignora otro modo y otros subs (R 0x878610): no hay riesgo con el sub.
* 187 sub 1: `13|1|u8 numUser` (R 0x873c39).
* 187 sub 2 (22 B, R 0x876af3): `13|2|slot|u32 TOTAL|body[7:18]|u8 enBeatTime|u16 beatAcum`.
  `carril` y `nota` indexan sin comprobar (R 0x876c4c, 0x876d00): reenviar los del 186.
* Sin esperas (I). Detalle en sec_12_13_14.md.

### 17 Sin parar individual (Nonstop) y 18 Sin parar de locura (Nonstop_Crazy): **roto → S**
* Envían:
  - 186 sub 1 (16 B, R 0x8a2f7b/0x8a7ad8): `m|1|u32 v|u16 0|u16 0|f32 0|u8 1`;
  - 186 sub 2 (5 B, R 0x8a30af/0x8a7cd4): `m|2|u16 máximo`.
* 187 sub 1 (20 B): `m|1|slot|u32 TOTAL|12×0` (R 0x8a3c21–0x8a3c35, asigna).
* 187 sub 2: `m|2|slot|i16 valor` (máximo propio para resultados, R 0x8a3d49).
* Sin esperas. Slot sin comprobar (R 0x802609): solo slots con jugador. Detalle en sec_16_17_18.md.

### 20 La rebelión de Rodolfo (WorldCupMode): **roto → S (marcador) / L (rondas)**
* 186 que envía:
  - sub 1 por nota (18 B, R 0x8686d0, 0x86a72e): `20|1|u32 v|u16 x|u16 baile(-1)|u16 k|u8 juicio|f32`;
  - sub 2 `20|2|u8 ronda` (4 B, solo el dueño, R 0x86be01);
  - sub 3 y sub 5 (3 B, R 0x8699ee, 0x8689e0);
  - además 901 KeepAlive (el servidor ya responde).
* 187 que espera:
  - sub 1 = `20|1|slot|u32 TOTAL|body[7:18]` (asigna, R 0x86b858);
  - sub 2 = `20|2|u8 ronda|u8 éxito` (veredicto de la ronda, lo decide el servidor);
  - sub 5 = secuencia final (una vez, R 0x86b269); los subs 3 y 4 no hacen nada.
* Sin bloqueo encontrado (I). La regla de éxito no está en el cliente (L).

### 21 Escalera del destino (Ladder): **roto → S (jugable) / L (escalera)**
* Sala: equipos 1/2, ≤4 por equipo (R 0x54023a). Hay que meterlo en TEAM_MODES.
* 186 que envía:
  - sub 5 por nota (18 B, R 0x896369/0x896863): `21|5|u32 v|u16 x|u16 carril|u16 k|u8 juicio|f32`;
  - sub 2 (conectar o desconectar peldaño, 8 B);
  - sub 4 (pide el resultado) y sub 6 (empieza la ronda 2);
  - 182 (el servidor ya responde 136).
* 187 sub 5 = `21|5|slot|u32 TOTAL|body[7:18]` (19 B, asigna, R 0x8998a0–0x899952).
* Subs 1–4 de la escalera (sec_20_21_23.md):
  - el sub 1 escribe vectores de 8 sin comprobar (R 0x89a3c9);
  - las fases van por temporizador: sin respuesta, el resultado sale vacío y no se congela (I).

### 23 Capturar WOW (WowFighter): **roto → M**
* 186 sub 1 (20 B, R 0x8d74f7/0x8d7718): `23|1|u32 v|u16 x|u8 b|u16 carril|u16 k|u8 juicio|f32|u8 f`.
* 187 (R 0x8d7c2c, no mira el sub): `cab.|u8 n|n×24 B {slot,u32 TOTAL,body[7:20],u16 g,i32 estrellas}`.
  - Asigna con 0x80262d.
  - `estrellas ≥ 0` fija el valor; si es <0, solo muestra el efecto de restar.
  - `g = 0xFFFF` = ningún SoloWOW.
* La regla de las estrellas la pone el servidor (I).

### 27 Torneo de batalla (BattleTournament): **roto → M**
* El "72" de 0x8e3025 **no se envía** (no llama a 0x40150f); su `v` se suma al siguiente 186 (R).
* 186 sub 1 (16 B, R 0x8e3caf): `27|1|u32 v|u16 danza|u16 misión|u8 juicio|f32`.
* 187 sub 1 (R 0x8e43fa):
  `27|1|u32 ptsJugadores|u8 balance(0..100, empieza en 50)|u32 ptsNPC|u8 juicioNPC(0..4, sin comprobar)|u8 n|n×14 B {slot,u32 TOTAL,body[7:16]}`.
  Con `balance == 0` hay KO y fin de la canción (R 0x8e48c4). El NPC lo simula el servidor (I).

### 25 Equipo Pang Pang (TeamPangPang): **roto → M**
* Sala: ≥4 jugadores y equipos iguales. Meterlo en TEAM_MODES.
* 186 (20 B, mismo formato que el 15, R 0x8def82).
* 187 sin sub (R 0x8e0bfc):
  `cab.|u32 ptsR|u32 ptsA|u8 estR|u8 estA|u8 cR|u8 cA|u8 gR|u8 gA|u8 n|n×{slot,u32 TOTAL,u16 combo,u16 danza,u8 juicio,f32,u16 beatTotal}`.
* Se puede reutilizar la máquina de estado del 15 por equipo 1/2 (`BEAT_TIME_WOWS`…). Detalle en sec_22_25_27.md.

### 14 Título ¡Arriba! (Title): **roto → M**
* **Un 187 con sub 0 o ≥5 cierra el cliente** (tabla `[+0x2177]` sin sub 0, R 0x8c4404).
* Mensajes:
  - Al cargar, 186 `{14,1}` → 187 sub 1 `14|1|u32 idTítulo` (con comprobación).
  - Por nota, 186 sub 2 (18 B) → 187 sub 2 (22 B, igual que el 13 pero con `u8 marca|u16 valor`).
  - El voto 186 `14|3|slot` se reenvía como 187 sub 3. El slot se usa sin comprobar (R 0x8c4911).
  - Al final, 187 sub 4 `14|4|u8 ganador/255`.
* El premio real del título no está reconstruido (I).

### 4 Revientate bomba (Bomb): **roto → S (puntos) / M (bomba)**
* Envía solo el **153** (15 B, R 0x87e0f0/0x87d6d0): `u32 v|u16 A|u16 carril|u16 noteKey|u8 juicio|f32`. Es el 72 sin los 3 bytes finales.
* Recibe:
  - **154** (16 B): `slot|u32 TOTAL|body[4:15]` (asigna, R 0x87dd43);
  - **151** (8 B): `u8 portador|u8 anterior(I)|u8 c(0)|5×0`.
* La explosión la detecta el cliente (portador con juicio ≠ 4, R 0x87ddc6). **Quién lleva la bomba lo decide el servidor.**
* Riesgos: `carril` y `noteKey` sin comprobar (R 0x87dd95, 0x87df82): reenviar los del 153.

### 5 Fiesta de encuentros (Meeting): **roto → M (jugable) / L (fiel)**
* Mensajes:
  - **161** vacío al cargar → **162** `u8 n|n×{slot, índice en su género}`;
  - **163** (17 B) por nota → **164** (22 B) `slot|u32 TOTAL|body[4:17]|u32 bonus` (con `tipo = 2` en el byte 15 del 163 copiado, asigna);
  - **165** `[slot elegido]` → sin respuesta;
  - al final, **166** `u8 n|n×{a,b|0xFF}`.
* La sala debe comprobar en el servidor 4–8 jugadores mitad y mitad (con equipo 0, el cliente no lo comprueba, R 0x5400f6). Detalle en sec_4_5.md.

### 12 Batalla de puntaje (Ace): **roto → L**
* Duelos rojo contra azul:
  - 187 sub 1 = cruces `u32 R|u32 A|n×{slot,orden 1..4}` (el `orden` no se comprueba → heap, R 0x871f94);
  - sub 2 = por nota (17 B, asigna);
  - sub 3 = fin de duelo `u8 resultado|u32|u32`.
* **El sub ≥4 salta a basura** (R 0x86e2c6). El fin de cada duelo lo decide solo el servidor (no hay 186 de fin). Sin sub 1 no hay duelos, pero tampoco bloqueo (I).

### 16 Batalla de baile en equipos 1:1 (TeamDanceFighter): **roto → L (S intermedio)**
* 186: sub 3 al empezar el temporizador, sub 4 al saltar la intro y sub 1 (16 B) solo del luchador activo.
* 187:
  - sub 1 (17 B, asigna; `a` indexa sin comprobar, R 0x8bc5c3);
  - **sub 2 = fin de pelea** `u8 ganador(0..2, sin comprobar, R 0x8c0340)|4×u32`; sin él, la primera pelea no acaba;
  - sub 4 = cierra la intro.
* Hay que meterlo en TEAM_MODES y exigir ≥1 por equipo en el 42.

### 22 Batalla Fam 3 rondas (FamBattle_TeamSurvival): **hoy se congela al empezar → M (arrancar) / L (3 rondas)**
* El 46 de esta etapa no arranca la canción: envía 186 `{22,2}` (R 0x8cf9c7, 0x8cfa51).
* **Solo el 187 `{22,2}` sin cuerpo llama al arranque 0x858196** (R 0x8cfca9). Hoy no se responde → congelado.
* Resto:
  - sub 3 = por nota con registros de 17 B como el 180;
  - sub 4 = `u8 ganador|u8 vR|u8 vA`; con 2 victorias se va a resultados y si no, se vuelve a crear la etapa con otra canción (R 0x8d37b1).
* Riesgos: slot sin jugador con `sobrevive` ≠ 0, `danza` y `misión` sin comprobar (R 0x8d2f65, 0x8d33da).

## 4. Resumen
| Modo | Clase | Grupo | Hoy | Esfuerzo |
|---|---|---|---|---|
| 1 Clásico | Classic | A | funciona | — |
| 6 Cuidado trampas | Trap | A | funciona (I) | — |
| 29 WOW!! | WowHolic | D | funciona | — |
| 2 Batalla en equipos | Team_Classic | B | parcial: 135 desalineado, riesgo de cierre | **S** |
| 7 (oculto) Trampas en equipo | Trap_Team | B | parcial: 135 desalineado y trampa a 0 | **S** |
| 17 Sin parar individual | Nonstop | D | sin marcador, 81 = 0 | **S** |
| 18 Sin parar de locura | Nonstop_Crazy | D | ídem | **S** |
| 13 Mucho Beat | BeatPangPang | D | ídem | **S** (M con tiempo de Beat) |
| 20 Rodolfo | WorldCupMode | D/E | ídem | **S** marcador / L rondas |
| 21 Escalera del destino | Ladder | D/E | ídem, sin equipos | **S** jugable / L escalera |
| 4 Revientate bomba | Bomb | F | roto (153 sin manejar) | **S** puntos / M bomba |
| 8 Sobrevivencia en equipo | Team_Survival | C | puntúa, nadie se elimina | M |
| 30 Derrota al monstruo | MonsterWin | D | sub 1 sí; 4/5 no; jefe intacto | M / L |
| 23 Capturar WOW | WowFighter | D/E | sin marcador, 81 = 0 | M |
| 25 Equipo Pang Pang | TeamPangPang | E | ídem, sin equipos | M |
| 27 Torneo de batalla | BattleTournament | E | ídem | M |
| 14 Título ¡Arriba! | Title | E | ídem; sub 0 = cierre | M |
| 5 Fiesta de encuentros | Meeting | F | roto (161/163/165 sin manejar) | M / L |
| 22 Batalla Fam | FamBattle | E | **congelado** antes de la 1.ª nota | M arrancar / L |
| 12 Batalla de puntaje | Ace | E | sin marcador | L |
| 16 Baile en equipos 1:1 | TeamDanceFighter | E | sin marcador ni rondas | L (S intermedio) |

## 5. Lote 1 recomendado (todo S; formatos R, lógica mínima I)
Patrón común para el grupo D:
`total = add_score(slot, v)` y devolver `[(187, ...)]`. rooms.py ya lo envía a toda la sala.
Validar siempre `modo == self.mode`, la longitud y que el slot tenga jugador.
1. **2 y 7, arreglo del 135.** En `handle(134)`:
   - `tail = body[4:6] + body[7:16]`;
   - `135 = slot|u32 total|tail(11)|u32 ptsR|u32 ptsA|u16 cR|u16 cA|u8 marca`, con `marca = body[16]` si el modo es 7 y 0 en el 2.
2. **17 y 18:**
   - 186 sub 1 (16 B), con `v = u32@3`, → `187 = u16 m|u8 1|u8 slot|u32 total|12×00` (20 B).
   - 186 sub 2 (5 B) → `187 = u16 m|u8 2|u8 slot|i16 body[3:5]` (6 B).
3. **13:**
   - 186 de carga `{13,1}` (3 B) → `187 = 13|1|u8 numHumanos` (4 B).
   - 186 sub 2 (20 B): `total = add_score(s, v)` y `beat[s] += min(u16@18, 20)`.
     Responder `187 = 13|2|u8 s|u32 total|body[7:18]|u8 0|u16 beat[s]` (22 B).
   - En el 81, sumar `beat[s]` al Beat, como `pair_beat` en el 15.
4. **20 (solo marcador):**
   - sub 1 (18 B) → `187 = 20|1|u8 s|u32 total|body[7:18]` (19 B).
   - sub 2 `20|2|r` → `187 = 20|2|u8 r|u8 1` (siempre éxito, I).
   - sub 3 → `187 = 20|3|u8 0`.
   - sub 5 → `187 = 20|5`, una vez por partida.
5. **21 (jugable, sin escalera):**
   - Añadir 21 a TEAM_MODES y en el 111 rechazar un equipo que ya tenga 4.
   - sub 5 (18 B) → `187 = 21|5|u8 s|u32 total|body[7:18]` (19 B).
   - Ignorar los subs 2, 4 y 6 sin error (hoy lanzan ValueError).
6. **4 (solo puntos):**
   - Añadir 153 a la lista de main.py:1064 y a SCORES.
   - 153 (15 B) → `154 = u8 s|u32 total|body[4:15]` (16 B) a todos.
   - La bomba (151) va en el lote 2.

Lote 2 (M): 27, 25, 23, 14 y 22 (al menos `187 16 00 02` para que no se congele).
También 8 (eliminación), 4 (bomba con 151 y temporizador), 5 (162/164/166) y 30 (subs 4/5). Formatos en las secciones 3 y en los anexos.
Lote 3 (L): 12, 16, 22 completo (3 rondas), 21 escalera, 20 rondas y 30 jefe. Necesitan reglas que no están en el cliente.
