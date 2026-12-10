# Tanda 3: modos 30 (jefe), 21 (escalera) y 22 (siguiente canción)
Análisis estático de `client\LoveRitmo.exe`. **R** = leído en el desensamblado (con dirección). **I** = inferido.
Convenciones de `analisis\modos`: cuerpo desde el cursor 4, little endian. `cab.` = `u16 modo | u8 sub`.
Scripts en esta carpeta: `s.py` (cadenas), `strs.py` (cadenas de un rango), `qp.py`/`dec.py` (tablas PARAM), `m21.asm`, `m22.asm`, `m30.asm` (extractos).

## A) Modo 30 "Derrota al monstruo" (CGameStage_MainGame_MonsterWin)

### A1. Receptor 187 (0x8f24bf)
* Se salta el u16 del modo **sin comprobarlo** y lee `u8 sub` (R 0x8f24c8). Sub 1 → 0x8f22ab. Subs 4 y 5 → cartas de premio. Los demás se ignoran (R 0x8f2506).
* **Sub 1** (0x8f22ab): `u8 n`, después n registros (0x8f11fe) y por último el estado común (R 0x8f22cf–0x8f22d7).

### A2. Registro del sub 1 (0x8f11fe): 32 bytes + m (offsets desde el inicio del registro)
| off | tipo | campo | uso |
|---|---|---|---|
| 0 | u8 | slot | 0x802606(slot, total) **asigna** (R 0x8f1386). Slot sin comprobar (I: debe tener jugador). |
| 1 | u32 | TOTAL | Puntuación del slot (R 0x8f1227). |
| 5–7 | 3 B | — | **Saltados** (R 0x8f122e `add ecx,7`). Hueco del `u16 x + u8` del 186. |
| 8 | i16 | baile | ≠ −1 indexa `[[+0xe6]+0x14][baile*4]` **sin comprobar** (R 0x8f13c9). Reenviar el del cliente. |
| 10–11 | 2 B | — | Saltados (R 0x8f1244). |
| 12 | u8 | juicio | 0xff = no aplica nada (R 0x8f1370). 4 = WOW. |
| 13 | f32 | tiempo | R 0x8f1267. |
| 17–19 | 3 B | — | Saltados (R 0x8f1263). |
| 20 | u8 | marca | Va a `[+0x1c2]+slot*6+5`. Con 1 llama a 0x8f09e5(slot): efecto del jugador que golpea (I). Copiar body[19]. |
| 21 | u8 | **combo de ataque** | → `[+0x133]`. Si es >0, múltiplo de 5 y ≠25, el jefe hace "MONSTER_COMBOATTACK_DANCE"; si no, "MONSTER_HIT_DANCE" cuando alguien acertó (R 0x8f23cc–0x8f246c). Contador de grupo (I). |
| 22 | u32 | **DAÑO acumulado (A)** | R 0x8f1299. |
| 26 | u32 | **VIDA MÁXIMA (B)** | `[+0x137] = B − A` = **vida restante del jefe** (R 0x8f12b0–0x8f12ea). |
| 30 | u8 | **ataque del jefe** (1..4) | Estado aplicado a los slots de la lista (abajo). |
| 31 | u8 | m | Seguido de `m × u8 slot`. Solo se aplica si el slot es <8 **y baile ≠ −1** (R 0x8f130a–0x8f131b). |
* Lo que el servidor llama "registro de 32 bytes" es este registro con `m = 0` (R). El ataque se guarda en `[+0x1d2]+slot*4+2` (y +1 si es 1). Con un valor fuera de 1..4 se pone 0 (R 0x8f131d–0x8f1357).
  - 1 = BOMB_SHOCK_MONSTER (bomba, R 0x8ef132–0x8ef14b).
  - 2 = efecto sobre las notas (CKeyNoteInfoService, R 0x8f1c37–0x8f1c79).
  - 3 = CHAOS_HIT / CHAOS_FAIL (R 0x8ef37f, 0x8ef4c2).
  - 4 = POLARBEAR, congelación (R 0x8f14e7, 0x8f153b).
  - El jugador que saca WOW (`[+0x1c2]+slot*6+1 == 4`) esquiva el ataque: rama FAIL (R 0x8ef0f5, 0x8ef494).
  Los cuatro jefes coinciden con MonsterInfo.slk (I). En cada nota se reinicia todo el estado (0x8eeadb, R).
* La vida (`[+0x137]`) y el combo (`[+0x133]`) se **sobrescriben con cada registro**: el último manda (R 0x8f12e4). El servidor debe enviar A y B coherentes en **todos** los registros.
* Fase del jefe, en 0x8f1dfc (R 0x8f1e3e–0x8f1ea2):
  - vida ≥ 70 % de la máxima → BASIC_DANCE;
  - entre el 30 y el 70 % → ANGER_DANCE;
  - por debajo del 30 % → CRAZY_DANCE.
  Umbrales: `[+0x1a6] = 0.7·máx` y `[+0x1aa] = 0.3·máx` (dobles 0xaf3698 y 0xae2070, R 0x8f3046–0x8f306f).
  La barra muestra 50000 por línea (`idiv 0xc350`, R 0x7a230e). Las imágenes Monster_hp_over0/3/7 sugieren capas de color (I).

### A3. Vida máxima y fin
* Vida máxima inicial = `[[0xd5c828]+0x14]` (CMonsterInfoMgr). Se copia en `[+0x1a2]` y `[+0x137]` al aparecer el jefe (R 0x8f055c–0x8f0570, 0x8f3025–0x8f3035).
  **Solo la escribe SC_ANS_MONSTERHUNT (2025) sub 3** (R 0x53c3c4–0x53c3f3). El constructor 0x84feac no la inicializa (R), así que sin el 2025 queda con basura de heap o 0 (I).
* **Fin**: no hay final anticipado. El único que compara la vida con 0 durante el juego es el fin de canción, `CGameController_Callback` posición 21 → 0x8f1ee2 (R vtable 0xb793cc).
  Las demás comparaciones de `[+0x137]` son 0x8eea66 y 0x8eee9f, ambas después del fin (R):
  - vida > 0 → "MONSTER_GAMEOVER" (derrota) (R 0x8f2016–0x8f205b);
  - vida == 0 → "MONSTER_CLEAR" (victoria) (R 0x8f2060).
  Matar al jefe antes no corta la canción (R, no hay otra comprobación en la clase).
* Tras el CLEAR (un temporizador, 0x8eea3d) se abren las **cartas de premio** (CRndMonsterWinRewardSelect, 8 cartas, `[0xd181d4] = 8`). Tras el GAMEOVER se va directo a resultados, 0x85a6b8(1) (R 0x8eea66–0x8eead0).
* Coste local (R 0x8f21e3–0x8f21fe): al terminar, el cliente resta de su Beat (`[0xd5c640]+0x95`) `[0xd5c828]+0x1c`, el coste según la dificultad (Cost_Easy/Normal/Hard, R 0x5b32d6–0x5b332f). El servidor debería descontar lo mismo (I).

### A4. Cartas: 186 y 187 subs 4/5
* Al pulsar una carta el cliente envía `186 = 30 | sub | u8 carta`, con sub 4 = primera carta (lista `+0x1c`) y sub 5 = segunda carta (lista `+0x30`) (R 0x7a113e–0x7a11c3). La carta es un número del 1 al 8 (R 0x7a37a6).
  Si se acaba el tiempo: `carta = 0xff` (R 0x8eef24, 0x8eeffe). El sub 5 automático solo lo envía quien tiene **rango 0** (primer puesto, ACE) (R 0x8eef7e; el rango está en `[rank+0x1d+slot]`, 0x7105df).
* 187 sub 4/5 (R 0x8f252c–0x8f25d8): `cab. | u8 ok(=1; otro valor = ignorar) | u8 slot | u32 X | u8 carta | u8 tipo`.
  → 0x7a308d / 0x7a30a1: `lista[carta−1]`, **sin comprobar** (R 0x7a3097, 0x7a30ab).
  **Con carta = 0 lee `buf[−1]` → cierre o corrupción (R + I).** El servidor de hoy responde `carta = 0` (room_runtime.py, `struct.pack("<HBBBIBB",30,sub,1,slot,0,0,0)`), y como hoy la vida siempre es 0 (A = B = 0), siempre hay CLEAR y cartas → **riesgo real de cierre**.
* `tipo` y `X` (0x7a1056, R): son el icono del premio.
  - Con tipo 7, `X` es un índice 1-based en la tabla de objetos `[0xd5c924]` (null comprobado, rango no).
  - Los tipos 0, 1, 8, 9, 10 y 101 son otros iconos. El sentido exacto (Beat, corazones…) es I. Se muestra el nick del slot en la carta (0x806ce4, con comprobación).
* En la segunda carta (sub 5), un jugador con rango ≠ 0 paga `[0xd5c828]+0x20` corazones, Cost_Heart = 5 (R 0x8f25fa–0x8f2621, MonsterInfo.slk).

### A5. Sala: CS_REQ_MONSTERHUNT 2024 → SC_ANS_MONSTERHUNT 2025 (0x7e8/0x7e9, receptor 0x53c365)
* El cliente envía:
  - `2024 = u8 1`: pedir los datos (R 0x5340f5);
  - `2024 = u8 2 | u16 idMonstruo | u8 nivel(1..3)`: el dueño elige (R 0x5b1fbe–0x5b1fe9, 0x5341d1).
* Respuestas 2025 (R 0x53c3b8–0x53c4b2):
  - **sub 1** `u8 1|u16 id|u8 nivel`;
  - **sub 2** `u8 2|u8 ok(1)|u16 id|u8 nivel` (→ `+0xc` = id, `+8` = nivel−1, aviso ChangeInfo);
  - **sub 3** `u8 3|u32 VIDA|u32 Y(+0x18; sentido I)`;
  - **sub 4** `u8 4|u8 n|n×u8 slot`: mensaje BATTLETOURNAMENT_BEAT_ERROR con los nicks (jugadores sin Beat, I).
* Hoy main.py **no maneja el 2024** (R grep): no hay vida máxima.
* Tablas (PARAM\monsterinfo.slk.spak, descifrada con `dump_room_themes.decode_table`):
  - **MonsterInfo.slk**: `Monster_uid | Monster_Name | Monster_Icon | BonFileName | MeshFileName | Cost_Type(BEAT) | Cost_Easy(100) | Cost_Normal(500) | Cost_Hard(1000) | Cost_Heart(5) | Monster Ani File | Monster Inro FileName | Monster Height`. 4 jefes: 1 Oveja bomba, 2 Trampa de Arhi, 3 Lalabit del Caos, 4 Oso polar.
  - **MonsterMusicInfo.slk**: `SN | MinBpm | MaxBpm | Min_Difficulty | Max_Difficulty` (1: 0–170 / 1–4; 2: 171–500 / 4–6; 3: 180–500 / 7–10).
  - **No hay columna de vida**: la vida la decide el servidor (R).

### A6. Regla mínima propuesta para el servidor (I salvo los formatos)
1. 2024 sub 1 → `2025 = 01 | u16 id | u8 nivel` (por defecto 1/1). 2024 sub 2 (solo el dueño, id 1..4, nivel 1..3) → `2025 = 02 01 | u16 id | u8 nivel` a toda la sala.
2. Al empezar (42 → antes del 44), a todos: `2025 = 03 | u32 VIDA | u32 0`, con `VIDA = 250000 · nivel · nHumanos` (I; ajustable).
3. Cada 186{30,1}:
   - `total = add_score`;
   - `daño = min(VIDA, Σ totales de la sala)` (daño = puntos; alternativa: WOW × k);
   - responder el registro con `A = daño`, `B = VIDA`, `[21] = rachaWOW_grupo % 256` (o 0) y `[30] = 0`, `[31] = 0` (sin ataques).
   Copiar `body[7:10]` en 5..7 y `body[12:14]` en 10..11 es opcional (se saltan).
4. Subs 4/5:
   - `carta = body[3]` si está en 1..8 y libre; si no, la primera carta libre del 1 al 8;
   - responder a todos `cab.|01|slot|u32 X|u8 carta|u8 tipo`; propuesta: tipo 1, X = Beat del premio (I);
   - sub 5 solo una vez por jugador; sumar el premio al Beat del 81.
   **Nunca carta 0 ni >8.**
5. Opcional, ataques: cada N notas elegir el ataque del jefe (1..4 según el id) y una lista de slots en el registro (con `baile ≠ −1`); WOW = esquivar.

## B) Modo 21 "Escalera del destino" (CGameStage_MainGame_Ladder)

### B1. Geometría (CLadderController, constructor 0x89baca, R 0x89bb54–0x89bde9)
* Hay **72 peldaños** (índice 0..71, `[+8]`), creados de 3 en 3 por fila r = 0..23. Para el índice i: `r = i/3`, `col = i%3`, `a = 2r+1+col`, `b = col`, `c = a`, `d = col+1` (R 0x89bba3–0x89bbf3).
  `(a, b) → (c, d)` = posición x y carril (b ↔ b+1). Los peldaños de la misma x nunca comparten carril (R por construcción).
  Se buscan por la clave de texto `"a,b,c,d"` (0x89b9b8 + "%d,%d,%d,%d", null-safe, R 0x89ba51).
* El cursor del jugador es col 0..2 y fila 0..11, `índice = fila*3 + col (+36 si es el equipo 2)` (R 0x89b8be, `+0x25 = (equipo == 2)` en 0x897730).
  **El equipo 1 edita los índices 0..35 (a = 1..25) y el equipo 2 los 36..71 (a = 25..49)** (R 0x89a055–0x89a09c).
* Posiciones (sub 1): 8 casillas. Las 0..3 a la izquierda (x = 106) y las 4..7 a la derecha (x = 918), con la misma y por carril: 148, 113, 78 y 43 (R 0x89a3f7–0x89a50d).
  Casilla con jugador → avatar (0x788f9b/0x7891a6); casilla vacía → objeto 0x788bfd, caja de premio (I). La escalera es horizontal y los 4 carriles van de izquierda a derecha (I).

### B2. Mensajes (R salvo que se indique)
* **186 que envía el cliente:**
  - **sub 2** = `21|2|u8 op(0 conectar, 1 desconectar)|u8 a|u8 b|u8 c|u8 d` (0x896f32, 0x8970a8). Solo si `MiWOW > 0` (0x896f00).
    Al enviarlo el control queda **bloqueado** (`+0x26 = 1`, 0x89b997) hasta recibir **187 sub 2**: ese 187 lo desbloquea siempre (0x89a34c → 0x89b892). El cliente **no** cambia el peldaño por su cuenta.
  - **sub 4** (3 B, OnTimer_RequestLadderResult 0x897b2e): pide el resultado.
  - **sub 6** (3 B, OnMissionStart_Round2): no tiene receptor 187 de vuelta. Ignorar.
* **187 sub 1** `u8 n; n×{u8 slot, u8 casilla}`:
  - reinicia `[+0xac]` y `[+0xbc]` a −1 y escribe sin comprobar (**slot/casilla ≥8 → corrupción**, 0x89a3c9/0x89a3d8);
  - **crea avatares cada vez** (0x898da7): **enviarlo una sola vez por cliente**.
* **187 sub 2** `u8 r`: r = 1 → `MiWOW−1` (si >0). Cualquier valor desbloquea (0x89a30b–0x89a352).
* **187 sub 3** = `u8 slot | u8 desconectado(0 = conectar) | u8 a,b,c,d | u8 tipoBonus | u16 valor` (**9 B**).
  Corrige el anexo: no hay "u16 índice"; los 5 bytes son a, b, c, d y tipoBonus (0x899f30–0x899fc8).
  - Marca el peldaño (`+0xc`) y "mío" (`+0xd`) si el slot soy yo (0x899fe4–0x89a035). Una clave inexistente → se ignora (0x899fde).
  - tipoBonus 1 = Beat extra (si es mío, MyBonusBeat += valor; sonido especial con 500).
  - tipoBonus 2 = puntos extra: para todos, `total[slot] += valor` vía 0x802606 (sonido especial con 50000).
  - Otros valores = sin bonus (0x89a112–0x89a286).
  - Siempre hace `contWOW[slot]−1` (indicador del slot) (0x89a296). **slot sin comprobar** (<8).
* **187 sub 4** `u8 n; n×{u8 casillaIni, u8 tipoIni, u8 casillaFin, u8 tipoFin, u8 bonus}` (0x899bc3–0x899c7e) se **añade** a la lista `+0xd8`, que no se vacía (0x895c84 solo escribe el log).
  - `MyBonusBeat += bonus` si (casillaIni == miCasilla y tipoIni 1 y tipoFin 2) o (casillaFin == miCasilla y tipoFin 1 y tipoIni 2) (0x899ce4–0x899d18).
  - Lo que se muestra: los caminos que empiezan en 0..3 con tipoIni 1 y los que terminan en 4..7 con tipoFin 1 y tipoIni ≠ 1 (0x899d3b–0x899eb0).
  - Tipo 1 = jugador, 2 = caja de premio (I).
  - **Enviarlo una vez por cliente**: si se repite, se duplica el bonus.
* **187 sub 5** = relay de la nota (ya hecho). Con juicio 4 hace `contWOW[slot]++` (0x899ab2–0x899acd). Al abrir cada fase de dibujo, `MiWOW = contWOW[miSlot]` (0x897724, 0x897a16).
  **Los WOW se acumulan**: los no gastados pasan a la ronda 2 (I: no se ve ningún reinicio).

### B3. Flujo y cuándo enviar (temporizadores del cliente, cadenas 0x8973d1–0x897da9)
1. Intro de la escalera: casillas y avatares. **187 sub 1, una vez, unicast**: propuesta, junto al 90 de la respuesta al 89 de cada cliente (I: el 187 ya está registrado, 0x89ab5a).
2. Ronda 1 (canción, sub 5) → DrawFirstLadder: entrada abierta, gastar WOW con 186 sub 2 → 187 sub 2 (al que pide) + 187 sub 3 (a todos).
3. OnMissionStart_Round2 (186 sub 6, ignorar) → segunda parte de la canción → DrawSecondLadder (igual que el paso 2).
4. RequestLadderResult (186 sub 4 de cada cliente) → **187 sub 4 unicast**. Después ShowLadderOfDestiny, GameDone → 182 → 136 y 80 → 81.

### B4. Servidor mínimo propuesto (I salvo los formatos)
* Al empezar:
  - permutación aleatoria de las casillas 0..7 entre los humanos (o equipo 1 → 0..3 y equipo 2 → 4..7, I);
  - casillas vacías = cajas con `bonus ∈ {10, 30, 50, 100}` (u8);
  - `wow[s] = 0`; `peldaño[0..71] = False`.
* 186 sub 5: relay + `wow[s] += (body[13] == 4)`.
* 186 sub 2 (8 B). Validar:
  - `d == b+1`, `c == a`, `0 ≤ b ≤ 2`, `(a−1−b)` par, `fila = (a−1−b)/2` entre 0 y 23;
  - equipo 1 ⇒ fila ≤ 11, equipo 2 ⇒ fila ≥ 12;
  - `wow[s] > 0` y que op cambie el estado.
  Si vale: `wow[s] −= 1`, cambiar el peldaño, enviar `187 = 21|2|01` al que pide y `187 = 21|3|s|op|a|b|c|d|00|u16 0` a todos. Si no: `187 = 21|2|00` al que pide (solo desbloquea).
* 186 sub 4: calcular una vez y responder `187 = 21|4|04|4×{ini, tIni, fin, tFin, bonus}` a cada cliente que lo pida (uno por cliente).
  - Camino: desde la casilla izquierda p (carril p), recorrer `a = 1..49`; si hay un peldaño conectado en esa a que toca el carril actual, pasar al otro carril. Fin = 4 + carril (I: orden de carriles).
  - Tipo = 1 si hay jugador en la casilla y 2 si es caja.
  - `bonus` = el de la caja si une jugador y caja, y 0 en otro caso. Sumar ese bonus al Beat del 81 del jugador (I).
* 186 sub 6 → `[]`.
* Riesgos de cierre: slot y casilla <8 en los subs 1, 3 y 5; no repetir los subs 1 y 4.
  Hoy (`[]` para 2/4/6): no hay cierre, pero **tras el primer peldaño pedido la entrada queda bloqueada** y la escalera sale vacía.

## C) Modo 22 "Batalla Fam": siguiente canción (OnRecvEnd 0x8d3628)
* Sin 2 victorias: `ronda++`; candidatas de la tabla local de canciones según la opción `[0xd5cae4+0x59]` (R 0x8d37c5–0x8d3a42).
  - La opción sale del **byte 9 del 69** (CS_SEND_GAMEINFO), en 0x544464 → 0x5447b1–0x5447d2:
    - 0 = mismo grupo `[+0x8a]` que la canción actual;
    - 1 = filtro por `[+0x5e]` (byte 10) y `[+0x62]`;
    - ≥2 = lista `[+0x5d] = v−2`.
  - Elige al azar con el RNG `[+0xf0]` (0x8d3a64). Ese RNG se siembra con la semilla de la partida, `[+0x6f]` en 0x8ce2e2 (I: viene del 71), así que todos los clientes deberían elegir lo mismo (I).
* "Request Next BGM Sound" (R 0x8d3a6e–0x8d3a84): `[+0x17c] = SN` y llama a 0x8198e8(categoría 0, SoundSourceSN `[cancion+0x74]`, callback).
  - Si la cabecera ya está en la caché (0x817a10), el callback se llama al momento (0x8199bd).
  - Si no, se envía **157 CS_REQ_MUSICDATA = `u32 0 | u32 SoundSourceSN`** (8 B, R 0x819a7e–0x819abe), una sola vez si ya hay otra petición pendiente (0x819a02).
  - El callback OnNextBGMSoundLoaded pone `[+0x180] = 1` (R 0x8ce1d0). Que lo dispare la llegada del 158 es I.
* TIMER_RECREATE (0x8d34d2): mientras `[+0x180] == 0` **se vuelve a armar indefinidamente** (R 0x8d35fb–0x8d360d).
  Cuando vale 1: `[0xd5cae4+0x26] = SN nuevo`, RecreateComponents (0x8d0b17) y TIMER_SEND_RESTART (0x8cfb32) → **186 `{22,2}`** (y se repite).
  **No envía 68, 45 ni 70** (R: no hay emisores en 0x8d34d2–0x8d3628 ni en 0x8d3a5d–0x8d3b5e).
* Nuestro servidor:
  - el 157 se atiende fuera de la sala y sin comprobar `started` (main.py:1139), así que **no lo bloquea** el estado de la partida;
  - el 68 no interviene;
  - fam_score sub 2 espera a todos (`ready` es un conjunto: los reenvíos no estorban) y responde `187 16 00 02` → reinicio de ronda.
* **Único bloqueo posible**: si el catálogo del servidor no tiene `0:SoundSourceSN` ("musicdata_unavailable"), no hay 158 y ese cliente se queda esperando para siempre (R 0x8d35fb).
  Cambios:
  - asegurar en el catálogo todas las canciones que puedan ser candidatas (las del grupo de la canción actual con la opción 0);
  - o forzar la opción con el byte 9 del 69 hacia un conjunto que sí esté;
  - registrar los 157 sin datos durante el modo 22.
  Opcional: ajustar `song_id` (para guardar resultados) cuando llegue un 157 de un jugador de la sala en el modo 22 (I).
