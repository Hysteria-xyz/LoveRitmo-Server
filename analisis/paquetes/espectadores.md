# Espectadores (watchers) en salas: modelo, paquetes y diseño mínimo
Análisis estático de `client\LoveRitmo.exe`. **R** = leído en el desensamblado (con dirección). **I** = inferido.
Cuerpo desde el cursor 4 (tras la cabecera), little endian. Implementado en `servidor/juego/rooms.py` (Room.watchers, move, toggle_watcher, handle_watcher).

## 1. Modelo: grupo + puesto
* La sala del cliente (`[0xd5cae4]`) guarda los jugadores en una tabla de **24 entradas = 3 grupos × 8 puestos**.
  La clave es `grupo*8 + puesto`, calculada en 8 bits (R 0x806ce4: `al = arg1<<3; al += arg2`; arg1 = grupo, arg2 = puesto).
  * 24 entradas: R (bucle `cmp ebx,0x18` en 0x8071ca y `cmp eax,0x18` en 0x806ec9).
  * Estado por clave: `sala+0x7a + clave*4` (dword, 2 = libre; R 0x806e40 y 0x806dbc). Bandera por clave: `sala+0xda + clave` (byte).
  * `sala+0x18` = mi jugador (se asigna en 0x80721a si la cuenta coincide con la mía).
* **Grupo 0 = jugadores, grupo 1 = espectadores.**
  * R: el botón de "listo" (0x5377d0) comprueba `info+9 != 0` y muestra WAITROOM_JOIN sin enviar el 40 (0x537818–0x5378a3).
  * R: las etapas de juego descartan mi entrada si `info+9 != 0` (por ejemplo 0x8673e8 tras la tecla 0x6fee71, 0x878e04, 0x87f8c8, 0x8b57cb, 0x8d45d9).
  * R: el arranque (0x53fcda) solo cuenta el grupo 0. 0x806c71 exige al menos un jugador en las claves 0..7 (si no, WAITROOM_NOJOIN). Los equipos se leen con `806ce4(0,i)` (0x53fe21).
  * El grupo 2 (claves 16..23) no lo usa nada de lo visto (I).
* Info por jugador (objeto de 0x16 B, ctor 0x406efe, R): `+8` puesto · `+9` grupo · `+0xa` listo · `+0xb` master · `+0xc` equipo · `+0xd` estado (dword, el 160 lo escribe en 0x53187b).
* **Salas 301/302** (0x40cd9d, modo `sala+0xc` ∈ [0x12d, 0x12e]): en 34, 35, 37 (grupo viejo), 50, 57, 86 y 88 el grupo recibido se fuerza a 0 (`dec/neg/sbb/and`, por ejemplo R 0x542d5f–0x542d67).
  En esas salas no hay espectadores (I).

## 2. Qué paquetes llevan grupo (recepción en `CGameStage_WaitingRoom_Renew`)
| id | cuerpo | grupo | notas |
|---|---|---|---|
| 34 JOIN broadcast (0x5438b5) | `u32 cuenta, u8 puesto, u8 grupo, u8 equipo, u8 estado, u8 listo, u8 master, u8 género, u8 nivel, …` | byte 5 (R 0x54394a → info+9 en 0x406f0c) | El orden de los bytes 4..9 es R (0x543fae–0x543fc5 → 0x406f38). Si `estado==1`, `sala+0xda[clave]=1` (R 0x54401a). |
| 35 LEAVE (0x542cf9) | `u8 puesto, u8 grupo` | 2.º | R 0x542d21–0x542d8c. Comprueba nulo (0x542d93). |
| 37 TOGGLE (0x542ee4) | ver §3 | sí | |
| 41 READY (0x537ee2) | `u8 res, u8 puesto, u32 cuenta` | **no**: grupo 0 fijo | R `push 0` 0x537fe8. **No comprueba nulo** (0x537fee). |
| 50 MOVE (0x5354c5) | `u8 grupo, u8 puesto, 5×f32` | **1.º** | R: el 1.er byte se enmascara (0x53559c) y va como arg1 de 806ce4 (0x5355a2). Comprueba nulo (0x5355aa). |
| 57 EMOTION (0x54170d) | `u8 grupo, u8 puesto, 3×u32` | 1.º | R 0x5417cc. |
| 86 MASTER (0x5356e9) | `u8 puesto, u8 grupo, u32, u32` | 2.º | R 0x5357bc → 0x806c8e(puesto, grupo). **0x806c8e no comprueba nulo** (0x806cc8–0x806cce: pone master=1 y listo=0). |
| 88 SLOT (0x531738) | `u8 puesto, u8 grupo, u8 estado` | 2.º | R 0x5317b0: `sala+0x7a+clave*4 = estado`. **Sin límite de índice.** |
| 160 DOSTATE (0x531807) | `u8 grupo, u8 puesto, u8 estado` | 1.º, sin máscara | R 0x531842–0x53186c. Comprueba nulo. |
| 39 ROOMINFO (0x5453f0) | … 24 bytes de estado … | por clave | R 0x5455f5–0x545615: byte i → `sala+0x7a+i*4`, i = clave 0..23. Los bytes 8..15 son los puestos de espectador. |
| 81 GAMEQUIT (0x860284) | registros con `puesto` | grupo 0 fijo | R 0x860670–0x86067e: `806ce4(0,puesto)` y `[eax+0xc]` **sin comprobar nulo**. |
* **Error en nuestro servidor (R):** `room_runtime.py` envía el 50 como `(slot, 0) + body`, pero el cliente lee `(grupo, puesto)`.
  Con el puesto ≥ 3 la clave sale ≥ 24: lectura fuera de la tabla (R 0x806cf8), con riesgo de cuelgue (I). Con el puesto 1 o 2 se mueve otra entrada o nada.
  Hay que enviar `bytes((grupo, slot)) + body`, igual que en el 57 y el 160.

## 3. 36 CS_TOGGLE_PLAYER_WATCHER → 37 SC_TOGGLE_PLAYER_WATCHER
### Petición 36: **cuerpo vacío** (R 0x53ca3e–0x53ca5e: longitud 0, id 0x24). Emisor 0x53c878 (`OnWaitingRoomTogglePlayerWatcher`).
Condiciones del cliente antes de enviar (R):
* `this+0x47 == 0` (no está saliendo de la sala) y existe `sala+0x18` (0x53c8ae–0x53c8c2).
* Si `info+0xa == 1` (estoy listo), muestra WAITROOM_READYSLOT y no envía nada (0x53c8cb–0x53c959).
* Si soy jugador (grupo 0) y `sala+0xda[puesto] != 0` (estado 1, ¿minitienda?), muestra MINISHOP_VIEW_REQUEST_WATCHER en el chat y no envía (0x53c95e–0x53ca03).
* Si estoy enlazado en vehículo (0x6b93d1), primero envía la desvinculación (0x53c24b, 2011 sub 2). Después envía el 36.
* No comprueba si soy master ni si hay sitio libre. Eso lo decide el servidor.
### Respuesta 37 (5 B): `u8 resultado | u8 puesto_viejo | u8 grupo_viejo | u8 puesto_nuevo | u8 grupo_nuevo`
R: lectura en 0x542f1e–0x542f8b. 0x806d80(nuevoP, nuevoG, viejoP, viejoG) busca `806ce4(viejoG, viejoP)` y escribe `info+8 = nuevoP` e `info+9 = nuevoG` (0x806d93–0x806db1).
* **resultado != 1**: muestra el mensaje **WAITROOM_NOSLOT** (0x543195–0x543201, cadena 0xacb4d0) y no cambia nada. Es lo que pasa hoy con `bytes(5)`.
* **resultado == 1** (R):
  * La clave vieja pasa a estado 2 (libre) y la nueva toma el estado del jugador (0x806dbc / 0x806dd7). Cambia la entrada de clave (0x806d34).
  * Mueve el avatar en la escena (0x40721a sobre `[0xd5b76c]`, 0x543008).
  * Publica el evento de UI 0xd3f398 con (viejoP, viejoG, nuevoP, nuevoG) (0x54302e–0x543052) y refresca la UI (0x5430d3–0x54311e).
  * Si el movido soy yo y el grupo nuevo es 1: `this+0x43 = 0` (borra mi "listo" local, 0x5430cc).
  * Si el grupo nuevo es 0: rutina de vehículo 0x542236(7, cuenta) (0x543140–0x54318f).
* El receptor es genérico: actualiza a cualquier jugador, no solo a mí. Así que **el 37 de éxito va a todos los miembros de la sala** (jugadores y espectadores). Si solo lo recibe el emisor, los demás se desincronizan (I, basado en R).
  El 37 de rechazo va solo al emisor (I).
* No hace falta 88: el 37 ya actualiza los estados de las claves vieja y nueva (I, por R 0x806dbc/0x806dd7).
* Riesgos (R):
  * Si `(viejoP, viejoG)` no existe, 0x806d93 desreferencia nulo: **cuelgue**.
  * Si `(nuevoP, nuevoG)` está ocupado, 0x806d34 libera al ocupante (0x806d4d–0x806d61) y se pierde ese jugador.
* Condiciones del servidor (I): solo en la sala de espera (sin partida), y el jugador no debe estar listo.
  Grupo 0→1 si hay un puesto de espectador libre; 1→0 si hay un puesto de jugador **abierto** (no cerrado ni ocupado por un bot). Si no, rechazo.
  El master puede quedarse como espectador (el cliente no lo impide, y el 86 admite grupo 1), pero es más sencillo prohibirlo.

## 4. Entrar como espectador
* **27 CS_JOIN_ROOM** = `u32 sala + 8 B clave` (R 0x5d6fef–0x5d7032). **No hay campo de "ver"**. No se encontró otro paquete de entrar como espectador (I).
* **29 SC_JOIN_ROOM** = solo `u8 resultado` (R 0x5d6e58–0x5d6e73: lee un byte y pone el cursor en 4; 1 = éxito, 2..7 son códigos de error).
  El puesto y el grupo llegan en los **34** que recibe el recién llegado (también el suyo: 0x80721a lo reconoce como "yo" por la cuenta).
  Para sentarlo como espectador basta con `34.byte4 = puesto` y `34.byte5 = 1` (R §2).
  Decisión del servidor (I): si no hay puesto de jugador abierto pero sí de espectador, entra como espectador en lugar de JOIN_FULL.
* **Entrar a mitad de partida: no está soportado (I, apoyado en R).**
  En `CGameStage_MainGame` el 34 (0x85ac60) solo actualiza a un jugador que ya existe, buscándolo por cuenta (0x85aed8 → `je` final). No crea entradas nuevas.
  El cliente que entra va a la sala de espera, que no registra 73/75/81/148/187. Hay que mantener el **rechazo 3 (JOIN_PLAYING)** con la partida en curso.
* Los espectadores que ya estaban en la sala al empezar **sí entran en la partida**:
  * El 44 (0x53e3ed) no mira mi grupo (R). Envía 0x124 con 5 y el 159 con estado 3 (0x53e6a9) y cuenta solo el grupo 0 para los equipos (0x53e5e6–0x53e602).
  * La partida tiene lista de espectadores (`CRndWatcherList`, `WatcherTab`, `CEventCameraFocusWatcher`; I).

## 5. 175 CS_REQ_MASTERPOWER selector 2
* Cuerpo (3 B): `u8 2 | u8 puesto | u8 grupo` **del objetivo**.
  * R: emisores `OnWaitingRoomPlayerPopup_SetWatch` 0x532d3b y `…_SetJoin` 0x532e36, ambos con el byte 2 (0x532db7 / 0x532eb2).
  * R: puesto = `evento+9` y grupo = `evento+0xa`, iguales a `popup+0x84/+0x85` (ctor 0x571000–0x571021; uso en 806ce4, 0x570324–0x57033a).
  * SetWatch pasa a un jugador a espectadores y SetJoin lo devuelve. Es el mismo selector: el servidor alterna el grupo del objetivo (I).
  * El selector 1 (`…_Delegate` 0x532b55) es "nombrar master", con el mismo formato. Kick es el 108 CS_REQ_BAN `(puesto, grupo)` (0x532c50).
* El 176 se ignora (0x531885: salta 2 bytes y devuelve, R). **La respuesta útil es un 37** con `(1, viejoP, viejoG, nuevoP, nuevoG)` del objetivo, a toda la sala (I).
  Mismas condiciones y riesgos que en §3. Solo lo puede pedir el master (I, por el menú del master).

## 6. 197 SC_SEND_VIEWROOM_DETAIL: lista de espectadores
* Después de los registros de jugadores: `u8 n` y luego `n × 24 B` (R 0x52a4a7–0x52a50f). De cada registro **salta 4 bytes y lee un nombre de 20 B** (0x4010ea).
  El nombre no se usa (lo lee en un búfer temporal). Mismo tamaño que el de jugadores, así que se puede reutilizar `<BBBB20s>`.
* `n` se pinta con "%d" (0x52a5dc–0x52a605, formato ancho 0xac8fa0): es la N de "Espectador N / 8". El "8" es fijo de la interfaz (I).
* El cliente no limita `n`, pero conviene n ≤ 8 (I).

## 7. Durante la partida (cliente espectador)
* No juega: las rutinas de juicio por tecla se saltan con `info+9 != 0` (R en varios modos, §1). **No envía 72/134/153/…** (I por R).
* No puede pulsar listo (R §1). No puede empezar sin jugadores en el grupo 0 (R 0x806c71). El 42 del master espectador es posible si hay jugadores (I).
* **Sí envía el 159** (estado de carga, R 0x53e6a9 en el 44) y el **80** al entrar en `CGameStage_Result` (0x861382 → 0x861468, sin mirar el grupo, R).
* Recibe, como todos, 44/69/71/90/73/75/148/187/81 (I). 73 y 148 se indexan por puesto del grupo 0 (R 0x8810df → 0x802606 por puesto). Así ve las puntuaciones de los jugadores (I).
* El servidor debe (I, apoyado en R):
  1. Responder su 159 con un **160 `(1, puesto, estado)`**, no `(0, puesto)` (R §2: el grupo es el 1.er byte).
  2. **Excluirlo** de: comprobaciones de inicio (parejas, equipos, mínimo de jugadores), `session.humans`, puntuaciones, `activity`, y la espera de fin (`finished`).
     Su 80 no debe contar como el 80 del jugador con el mismo número de puesto.
  3. **Excluirlo de los registros del 81**. El 81 busca `(0, puesto)` sin comprobar nulo (R 0x860679). Un puesto de espectador sin jugador en el grupo 0 cuelga el cliente; si coincide con uno ocupado, se le atribuye al jugador.
  4. Enviarle todos los broadcasts (73/75/148/187/81/86/35…) igual que a los jugadores. No darle premios (I).

## 8. Riesgos de cuelgue (resumen)
* Clave = `grupo*8+puesto` en 8 bits sobre una tabla de 24: con **grupo ≥ 3 o puesto ≥ 8** hay lectura fuera de la tabla (806ce4, R 0x806cf8) y, en el 88, **escritura** fuera (R 0x5317b0). Hay que validar siempre grupo ∈ {0,1} y puesto ∈ 0..7.
* Sin comprobación de nulo (R): 37 (posición vieja, 0x806d93), 41 (grupo 0 fijo, 0x537fee), 86 (0x806cc8), 81 (0x86067e).
  Nunca hay que enviar 41 ni registros de 81 de un espectador. El 86 solo con un jugador que exista en `(puesto, grupo)`.
* 34 con una clave ocupada: 0x807146 primero quita cualquier entrada con el mismo nombre (bucle 0x80715a–0x8071cd). Un 34 repetido mueve al jugador, no lo duplica (R).
* 50 de hoy, con el orden invertido (§2).

## 9. Diseño mínimo para el servidor (I)
Estado por sala: `seats` (grupo 0, como hoy) + `watchers: {puesto 0..7: Seat}` (grupo 1). Cada Seat lleva `group`. "Miembros" = jugadores + espectadores.
* Toda entrega "a la sala" (`deliver(self.seats.values())`) pasa a **todos los miembros**. La lógica de juego (session, finished, activity, 81, premios, bots, equipos) solo usa `seats`.
* **join**: puesto de jugador abierto → como hoy. Si no hay, puesto de espectador libre → `watchers`, 34 con byte5=1. Si tampoco → JOIN_FULL. Con la partida empezada → JOIN_PLAYING.
  El recién llegado recibe 39 (bytes 8..15 = 2 para los puestos de espectador libres), 34 de todos (con su grupo), 41 solo de jugadores listos, 88 con el grupo correcto y 86.
  Los demás reciben su 34.
* **36**: sin partida, emisor no listo (y no master, si se prefiere) → buscar destino → 37 `(1,vP,vG,nP,nG)` a todos. Al bajar a espectador, poner listo=0 y quitarlo de `session.humans` y de los equipos.
  Al subir a jugador, `add_human`. Si no se puede, 37 `bytes(5)` solo al emisor.
* **175 sel 2**: solo el master, sin partida, el objetivo existe en `(puesto, grupo)` → mismo movimiento y el mismo 37 a todos.
* **leave**: 35 `(puesto, grupo)` y 88 `(puesto, grupo, 2|3)` a todos. Si sale el master: elegir un jugador. Si solo quedan espectadores: uno de ellos, 86 con grupo 1 (I).
  La sala se cierra cuando no queda ningún miembro.
* **197**: la segunda lista = `watchers` con registros `<BBBB20s>` (puesto, género, 0, nivel, nombre) y n ≤ 8. La lista del lobby (96) no cuenta a los espectadores como plazas ocupadas (I).
* **Mínimo absoluto**: espectadores solo en la sala de espera. Al empezar, entran en la partida como meros receptores: 160 con grupo 1, sin juicios, fuera del 81 y de la espera de fin.
  Ven los resultados con el 81 de los jugadores. No se entra a mitad de partida.
* Corregir el 50 a `(grupo, puesto)`. Revisar el 48 (chat), que según el comentario de `room_runtime.py` también lleva el grupo, para usar el del emisor (no verificado aquí).
