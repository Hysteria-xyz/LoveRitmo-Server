# Sala (2): expulsar, emociones dobles, ropa, caja de la suerte y paquetes sueltos
Análisis estático de `client\LoveRitmo.exe`. **R** = leído en el desensamblado (con dirección). **I** = inferido.
Cuerpo desde el cursor 4 (tras la cabecera), little endian.
Implementado en `servidor/juego/rooms.py` (kick, dual_emotion), `servidor/comun/protocol.py` (encode_change_equip) y `servidor/main.py` (83 tras el 109, 2018 → 2019).

## 0. Método para "¿lo envía el cliente?"
* Todos los envíos escriben el id dos veces (cabecera +0 y +0xb) antes de `call 0x40150f`. `snd4.py` encuentra 470. Todos usan un id inmediato (R).
* **No hay ningún envío de 51, 53, 82, 194, 610 ni 759** (R, búsqueda negativa). Esos ids solo aparecen en la tabla de nombres de depuración:
  0x6b0e40 (51), 0x6b0ea4/0x6b36f6 (53), 0x6b12c9 (82), 0x6b1d30 (194), 0x6af72e (610), 0x6b46b4 (759).
* Tampoco hay receptor registrado para 52, 54, 55 ni 760 (R: `regs.txt` + `regs3.py`).

## 1. 108 CS_REQ_BAN (expulsar)
### Petición
* Emisor `CGameStage_WaitingRoom_Renew::OnWaitingRoomPlayerPopup_KickOut` 0x532c50 (registrado en 0x546b90, R). Es la opción del menú emergente del jugador.
* Cuerpo (2 B): `u8 puesto | u8 grupo` **del objetivo** (R 0x532c9a–0x532cde: `evento+9`, `evento+0xa`; longitud 2 en 0x532ca1).
* El cliente no comprueba si soy master ni si hay partida (R: solo comprueba que el evento no sea nulo, 0x532c83). El menú solo se lo muestra al master (I).
* Nuestro `main.py` no incluye el 108 en la lista que pasa a `room.handle` (R, lectura del servidor).
### Respuesta al expulsado: **31 SC_LEAVE_ROOM con `u8 2`**
Receptor `CGameStage_WaitingRoom_Renew` 0x53cd59. Lee **1 byte** y pone el cursor en 4 (R 0x53cd7e–0x53cd8b):
* `1`: solo limpia `sala+0x66/+0x6a` y `[0xd5c828]+8` (R 0x53cf6b–0x53cf82). Es el acuse de la salida normal (30), que ya cambió de etapa (handler de un solo uso 0x5d70e0, registrado en 0x5d7274).
* **`2` = expulsado** (R 0x53cdb2–0x53cf66):
  * Si va en vehículo, envía la desvinculación (0x53c24b). Pone `sala+0xda[clave propia] = 0`.
  * Si `[0xd5c80c]+0x19 == 1` (otra ventana activa), solo marca `+0x1a = 1` y lo deja pendiente (R 0x53ce0e–0x53ce14).
  * Si no: cierra ventanas (CharacterInfo, Community, Error) y muestra el aviso **systemmsg 531 "Usted fue expulsado de la sala de espera."**
    (R: clave "531" en 0xacb3dc, 0x53ce7a; texto en systemmsg.txt, origen `WaitingRoomNetReceive.cpp:1135`).
  * Llama a `CGameStage_StateManager` 0x5c74db: si el estado es 7 (sala), pasa al **6 (vestíbulo con la lista de salas)** y publica 0xd5a0dc (R 0x5c74ea–0x5c751a).
    Si el gestor está ocupado, lo deja pendiente (`+0x186 = 1`, R 0x5c751e). Que el 6 sea el vestíbulo es I.
  * Limpia `sala+0x66/+0x6a`.
* `3`: solo `[0xd59bb0] = 0` (R 0x53cda7). Otros valores: nada.
* **Riesgo (R):** el caso 2 lee `[sala+0x18]+0xc` y `[sala+0x18]+8` **sin comprobar nulo** (0x53cdb7, 0x53cdee).
  El expulsado aún debe tener su propia entrada: **nunca se le envía su propio 35 antes del 31** (ni después: el 35 borra su entrada, 0x542e6e, I).
* En partida (`CGameStage_MainGame`, 0x85ab97) el 31 solo actúa con `1`. Con `2` no hace nada (R 0x85abde–0x85abe4).
  **Hay que rechazar el 108 con la partida empezada** (I).
### Lo que reciben los demás
* No existe paquete "X fue expulsado" para los demás (I: no hay receptor dedicado; WAITROOM_BAN y MYROOM_BAN no aparecen como cadena en el exe, R búsqueda negativa).
* Basta la salida normal: **35 `(puesto, grupo)` + 88 `(puesto, grupo, estado)`** a los miembros restantes (receptores R en spec_espectadores §2).
  El master no puede expulsarse a sí mismo, así que no hace falta 86 (I).
### ¿Impedir que vuelva a entrar?
* El 29 no tiene código de expulsión. Tabla del cliente (R 0x5d6e8b–0x5d6eab y 0x5c9ae1–0x5c9b23):
  2→ROOMLIST_INDEX "No existe la sala", 3→ROOMLIST_PLAYING, 4→ROOMLIST_PASS, 5→ROOMLIST_USEROVER "Servidor lleno", 6/otro→ROOMLIST_ERROR, 7→WAITINGROOM_WEDDING_ING.
* Recomendación (I): guardar las cuentas expulsadas en la sala mientras exista y rechazarlas con **29 = 6** (error genérico).
### Comportamiento mínimo del servidor (I)
1. Validar: el emisor es master, sin partida, `grupo ∈ {0,1}`, `puesto ∈ 0..7`, el objetivo existe y no es el emisor.
2. Al expulsado: `31 02`. Después, sacarlo con la misma lógica que `leave` (`rooms.leave`), `lobby.set_in_room(False)` y refrescar la lista.
3. Al resto: los paquetes que devuelve `leave` (35 + 88, más el 37 de ascenso si solo quedaban espectadores).
4. Ojo: el estado `room/seat/in_room` vive en la corrutina de **la conexión del expulsado**. Hace falta avisarla (callback o bandera) para que no siga enviando a la sala.

## 2. 51 / 53 (STAND / SETSTAND)
* No se envían ni se reciben en este cliente (R §0). No hace falta implementarlos.
* Lo más parecido en la sala es el cambio jugador↔espectador **36 → 37** (spec_espectadores §3) (I).

## 3. Emociones dobles: 58 → 59 → 60 → 61 → 66 → 67
### 58 CS_ASK_DUALEMOTION (A pide a B)
* Emisores `OnEmotionPopupMenuItem_Mutual` (0x539717) y `…_CoupleDual_Mutual` (0x539f42) (R, cadenas 0xae9f68/0xae9fa4).
* Cuerpo (8 B): `u32 cuenta_objetivo | u32 id_emoción` (R 0x539727–0x539739; la cuenta es `jugador+0xc → +0xa5`).
* El cliente comprueba antes (R 0x5394fa–0x5395d7): que ninguno vaya en vehículo (0x6b9416) y el género en las de pareja (mensaje systemmsg 561 "No es posible hacer %s entre dos personas del mismo sexo").
### 59 SC_ASK_DUALEMOTION (solo a B)
* Receptor 0x535c37: `u32 cuenta_A | u32 id_emoción` (R 0x535c5e–0x535c6b). Publica el evento (0xd3f2e0 o 0xd3f630 si es de pareja, tipo `+0xca == 0x10`) que abre la ventana Aceptar/Rechazar.
* **Riesgo (R 0x535c75–0x535c83):** el id indexa la tabla `[0xd5e310]` sin límite. Hay que reenviar solo el id que mandó A (I).
### 60 CS_ANS_DUALEMOTION (B contesta)
* Cuerpo (9 B): `u32 cuenta_A | u8 respuesta | u32 id_emoción` (R 0x537670–0x537699, 0x53a560–0x53a588).
  * `Accept` (0x53a4f0…, cadena 0xaea080): respuesta = resultado de la comprobación local 0x5365c1 (`1` = bien; si no, el código de error).
  * `Refuse` (0x537640, cadena 0xae9b68) y 0x534270: respuesta = **2**.
  * 0x53a1c0: respuesta = resultado de 0x538687 (códigos ≥ 2).
### 61 SC_ANS_DUALEMOTION (solo a A)
* Receptor 0x53a75b: `u8 resultado | u32 cuenta_B | u32 id_emoción` (R 0x53a7ce–0x53a7ff).
  * `1` → A **envía el 66** (R 0x53ab1c–0x53ac3f) y muestra 538 "%1$s aceptó la expresión…" (o 638 si es de pareja).
  * `2` → 539 "%1$s rechazó la expresión…" (o 639). Busca a B por cuenta (0x807288) y lee `[eax+0xc]` **sin comprobar nulo** (R 0x53a9a9).
  * `3`→540 "no se puede encontrar", `4`→541 "siendo observador no es posible", `5`→542 "en medio de una expresión", `6`→543 "taaan lejos", `7`→632 "Estoy ocupado", otro→544 (R 0x53a809–0x53a98d).
  * El caso 1 también busca a B sin comprobar nulo (R 0x53ac4b–0x53ac50).
### 66 CS_REQ_MULTIEMOTION (A, tras 61 = 1)
* Cuerpo (45 B, longitud 0x2d R 0x53ab2d): `u32 id_emoción | u8 n=2 | n × (u32 cuenta | 4 × f32 = 0.0)`.
  Primero la cuenta de A y luego la de B (R 0x53ab49–0x53ac2a).
### 67 SC_BROADCAST_MULTIEMOTION (a todos los miembros)
* Receptor 0x53e70d. **Mismo formato que el 66**: `u32 emoción | u8 n | n × (u32 cuenta + 16 B que salta)` (R 0x53e743–0x53e7a4, `add eax,0x14`).
* Si `n == 2` y yo soy uno de los dos, busca al otro **sin comprobar nulo** (R 0x53e7e7→0x53e808 y 0x53e8b4→0x53e8d5). También registra logros de pareja (0x851303/0x855f77).
* Después crea el evento de animación para cualquier receptor (R 0x53e967–0x53ea49). Así que va **a toda la sala** (I).
### Comportamiento mínimo del servidor (I)
* 58: si B está en la misma sala, en el grupo 0, y A también → 59 `(A, emoción)` solo a B.
  Si no: 61 `(3, B, emoción)` a A (con espectadores, `4`). Los códigos 3..7 no buscan cuentas, así que son seguros (R).
* 60: si A sigue en la sala → 61 `(respuesta, B, emoción)` solo a A. Con `respuesta == 1` o `2`, B debe seguir en la sala (búsqueda sin nulo).
* 66: validar `n == 2`, que el emisor sea una de las cuentas y que ambas estén en la sala → reenviar el cuerpo tal cual como **67 a todos los miembros**.
* No hay bloqueo si no se responde: solo se queda sin hacer nada (I).

## 4. Ropa en la sala: 82 no existe, es **109 → 110 + 83**
* El 82 no se envía (R §0). En la sala la ropa se guarda con **109 CS_CHANGE_EQUIPCOMPOSITION**: emisores 0x540c19, 0x541104, 0x54153f y 0x542b22, dentro de `CGameStage_WaitingRoom_Renew` (R por dirección).
  Nuestro servidor ya contesta **110 `u8 1/0`** al emisor (R `main.py`).
* Para que **los demás** vean el traje nuevo: **83 SC_SEND_CHANGEEQUIP**, registrado en la sala (0x54610c → 0x544b77) y en el vestíbulo (0x517eca → 0x517b07) (R).
* Cuerpo del 83 (receptor 0x544b77, R 0x544ba4–0x544cd9):
  | off | tipo | uso (R) |
  |---|---|---|
  | 0 | u32 cuenta | busca al jugador, 0x807288 |
  | 4 | u32 | `obj+0x10 → +0xc` |
  | 8,12,16,20,24 | 5 × u32 | prendas; el cliente las guarda en el orden (12, 8, 16, 20, 24) en `+0x11[0..4]` |
  | 28 | u32 | conjunto; `-1` = ninguno (rama 0x544d7b). Si no es `-1`, solo usa las prendas que el conjunto no cubre (0x544d3e) |
  | 32 | u32 | 0/1 → mapa `[0xd5c790]+0x20[cuenta]`, y luego 0x838638 |
  | 36 | u8 | `obj+0x95` |
  | 37 | 20 B | nombre |
  | 57 | u8 n | accesorios; los 52 huecos `+0x39` se ponen a −1 antes (0x544e0a–0x544e25) |
  | 58… | n × (u32 id + bloque de 0x406ed9) | igual que la lista final del 34 |
* Analogía con nuestro 34 (I): los 7 u32 de los desplazamientos 4..28 son los mismos que el 34 lleva en 105..129: forma, cabeza, cara, torso, pantalón, zapatos, `0xffffffff`.
  El intercambio de los dos primeros al guardarlos coincide con el comentario de cabeza/cara del 34. Para lo mínimo: `off32 = 0`, `off36 = 0`, nombre y `n = 0`.
* **Riesgo (R 0x544ce9–0x544cf3):** el 83 busca la cuenta y desreferencia `[eax+0x10]` **sin comprobar nulo**. Solo hay que enviarlo a quien tenga a esa cuenta en su sala.
  Con `n > 0`, el id indexa `[0xd5c924]` sin límite (0x544e5a).
* Mínimo (I): si el 109 sale bien y el emisor está en una sala → 83 con su apariencia nueva a **los demás miembros** (el emisor ya tiene el 110).
  Además, hay que guardar la apariencia nueva en `seat.appearance` para los 34 posteriores.
  Alternativa peor: reenviar el 34 (lo reubica, 0x807146, pero repite la entrada y el estado de listo).

## 5. 2004 CS_SEND_JUMP / 2005 SC_SEND_JUMP: caja de la suerte (no es un salto)
* Clases `CRndInstantObject_DefaultLuckyBox`, `CJumpBoxMainContent` (RTTI 0xaee45c/0xaee420). Textos miscmsg HUGELUCK_CREATION "Ya llegué~~!!!" y HUGELUCK_DISAPPEAR (R 0xaea124/0xaea110).
* El 2005 (receptor 0x53ae07) tiene subcomandos (R):
  * `1, a, b, c`: aparece; si `a == 1`, chat CREATION.
  * `2, x, y`: con `y == 0`, desaparece (chat DISAPPEAR si `x == 1`).
  * `3, u32`: evento 0xd3f4fc.
  * `4, r`: con `r == 1`, evento 0xd3f504.
* 2004 (R): `[3]` (1 B, 0x5900fc) una sola vez por caja (bandera `+0x54`, 0x590092/0x590137), al pulsarla.
  `[4, b]` (2 B, 0x590d71) solo si la cuenta del evento es la mía (0x590d23–0x590d2c).
* Mínimo (I): el servidor nunca envía `2005 sub 1`, así que el cliente nunca envía 2004. Si llega, se ignora. No bloquea nada.

## 6. Paquetes sueltos
* **2018 CS_REQ_USER_TIMEGAGE** (evento "barra de tiempo"): `u32 [obj+0xc] | u8 [obj+0x10] | u8 sub` (6 B, R 0x84b11b–0x84b16e).
  * sub 0 desde la interfaz (0x56cdca), sub 1 y 2 desde su ventana (0x5bc607 y 0x5bc67a).
  * Tras enviar, pone `obj+0x16 = 1` y no reenvía hasta recibir el 2019 (R 0x84b0fb/0x84b190). El 2019 la limpia (0x5f8f21 → 0x84af29).
  * **2019** (0x5f8af3): `u8 sub | u8 resultado | …`.
    * resultado 0 → TIMEGAGE_ERROR.
    * resultado 1 y sub 0 → `u8 nivel, u32 tiempo` y abre la ventana. Con sub 1 o 2 → `u8`: CLEAR_ALL o STEP_UP.
    * resultado 2 y sub 2 → `u32`, FAIL.
    * 3 ERROR_DATE, 4 TRY_TWICE, 5 ENOUGH_TIME, 6 MAX_USER (R 0x5f8b85–0x5f8e8c).
  * Mínimo (I): `2019 = (sub, 3)` → "No es tiempo del evento". Desbloquea el botón.
* **2081 CS_REQ_ITEM_NOTYFY_CAST**: `u8 | u8 | u16 len | texto[len]` (R 0x469829–0x469894).
  Lo envía el receptor de abrir una caja aleatoria (`SC_SEND_USEITEM RandBox`, 0xad77f0) si la caja está en una lista fija (0x468cde). El texto lleva el usuario, el objeto y la fecha.
  * Respuesta **2082** (`CommonEvent_SC_ANS_ITEM_NOTIFY_CAST` 0x465c2f): `u8 tipo | u16 len | texto` (R 0x465ca7–0x465ce3). La pinta en el chat con la clave `RANDOMBOX_GET_%02d`.
  * Mínimo: nada (I, no espera respuesta). Opcional: reenviar 2082 a todos los conectados con el texto. Qué byte del 2081 es el `tipo` es I.
* **610 CS_LOGOUT**: no se envía (R §0). El cliente cierra el socket. Sí existe el receptor **611 SC_ACCOUNTKICK** en `StateManager` 0x5cae79 (R).
* **759 CS_REQ_MAP / 760**: ni emisor ni receptor (R). Nada que hacer.
* **194 CS_REQ_TUTORIALCLEAR**: no se envía (R). El 195 solo lo registra `CGameStage_MissionBase` (0x460b20) con un receptor que salta 1 byte (0x460273, R). Nada que hacer.

## 7. Resumen de riesgos de cuelgue (R)
* 31 = 2 sin entrada propia (0x53cdb7). 61 = 1/2, 67 y 83 con una cuenta que no está en la sala (0x53a9a9, 0x53ac50, 0x53e808, 0x544cf3).
* 59/61/67 con un id de emoción fuera de la tabla (0x535c7a, 0x53a9d2, 0x53e987). 83/34 con un id de accesorio fuera de `[0xd5c924]`.
