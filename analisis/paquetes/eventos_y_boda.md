# Eventos y extras de boda: especificación estática del cliente (LoveRitmo.exe)

Notación: **R** = leído en el desensamblado (con dirección); **I** = inferido.
Todos los cuerpos van tras la cabecera de 0xd bytes, en little endian. «sel» = primer byte de 272/273.
Implementado en `servidor/juego/wedding.py` (extras de boda, tablas en `wedding_tables.json`) y `servidor/main.py` (298, 1504, 211); 2083 en `servidor/juego/fam.py`. La caja aleatoria y la combinación quedan pendientes: el juego no trae qué dan.
Envío: 0x40150f sobre [0xd58d40]. Las cadenas de texto se buscan en [0xd5c6c4] (systemmsg, clave N = fila SN N).

## A1. 208–224: evento de tienda, palabras y cupones

- R: el único envío del rango es **211**, en 0x4fb22d (CGameStage_Event, vtable 0xae33f0, función 0x4fafce).
  - R: no hay envío de 213, 214, 215, 217, 219, 221 ni 223 (barrido de escrituras de cabecera).
- R **211** CS_USER_EVENT_SHOP_BUY (5 B): `[u8 eventID = [0xd5c6f8]+0][u32 uid de la recompensa]`.
  - R: antes de enviar, el cliente mira el tipo de la recompensa (1/7/8/9) y si el inventario está lleno.
  - R: si está lleno, muestra systemmsg 234–237 («El inventario está lleno»); el límite de objetos generales es 100.
  - R: después marca la ventana como ocupada (+0x35 = 1).
- R **212** (handler 0x4fb2a0, registrado en 0x4fbb1a): `[u8 r]`.
  - r=0 → `[u8 n]`: el contador [0xd5c6f8]+2 pasa a valer n y la ventana se cierra (0x6b5ba1).
  - r=1 → systemmsg 244 («Falta en la cantidad que debe poseer»).
  - Cualquier otro r → no muestra nada.
  - En los casos r≠0 libera +0x35.
- **Sin respuesta:** la ventana queda ocupada (+0x35 = 1), pero no hay cuelgue global (I).
- R **208** SC_USER_EVENT_COUNT (evento común, 0x469bec): `[u8 eventID][u8 count]`. Pone mgr+0 = id, +1 = 1 (activo), +2 = count.
- R **210** SC_USER_EVENT_PROPERTY (0x85fa49, CGameStage_MainGame, registrado en 0x8614d4): `[u8 a][u8 b]`.
  - Incrementa el contador, arranca StampEventTimer y abre GameStage_Event (0x4faea9(a,b)).
- R **220** SC_WORD_EVENT_PROPERTY (0x85fb25): `[u8 ignorado][u8 x]`. Arranca PpepperoDayEventTimer y abre el popup del evento.
- R **216**: handler 0x469c9c, es un stub (solo escribe en el log).
- R: **218, 222 y 224** no tienen receptor.
- Accesos al gestor [0xd5c6f8] (R): 0x823b0a pone el id, 0x823b16 pone +1 = 1, 0x823b1b borra el contador, 0x823b20 lo incrementa, 0x823b24 lo lee.
- Tablas:
  - stampeventreward: uid 1/2/3 → propiedad 10/20/30, tipo 8, SN 81/246/396.
  - specialdayevent: 13 eventos (1 Halloween/Chuseok, 2 PpepperoDay…).
  - ppepperodayevent_item: 8 premios según el número de letras.
  - couponeventlist: 5 eventos de cupón (solo imágenes).
- **Servidor mínimo:**
  - Al entrar, 208 `[id][count]`; para mostrar el evento, 210 `[a][b]`.
  - A 211 `[id][uid]`: comprobar que count ≥ propiedad del uid y restarla.
  - Entregar el objeto con 105 o por correo (I).
  - Responder 212 `[0][nuevo count]`, o `[1]` si no alcanza.

## A2. 298/299: horóscopo

- R: UI CUIPopupContentConstellationFortune (Diario → StarFortune).
- R: componente NetComponent_RequestHoroscopes: vtable 0xafa818, creado en 0x6718aa, OnEvent 0x5e7c49, receptor 0x5e7af2.
- R **298** (2 B): `[u8 sangre 0..3 = A,B,O,AB][u8 signo 0..11]`. Orden de los signos: Acuario, Piscis, Aries, Tauro, Géminis, Cáncer, Leo, Virgo, Libra, Escorpio, Sagitario, Capricornio.
- R **299** (7 B): `[u8 res]`, y si res=1 `[u8 sangre][u8 signo][u32 corazones]`.
  - Callback 0x671143, res=1 → abre el popup de resultado y pone [0xd5c640]+0x99 (corazones) = u32.
  - Callback 0x671143, res≠1 → mensaje STAR_FORTUNE_HEART_ERROR.
- R: el texto del horóscopo lo elige el propio cliente al azar en starfortune.slk ([0xd5c7a0]).
  - starfortune.slk: 480 filas, Pattern_Blood × Pattern_Star.
  - textfortune.slk está en [0xd5c79c].
- I: cuesta corazones, pero el precio no aparece en el cliente.
- **Sin respuesta:** el popup no avanza; no hay cuelgue (I).
- **Servidor mínimo:** restar N corazones (I) y responder `[1][sangre][signo][corazones restantes]`; si no alcanzan, `[0]`.

## A3. 1504/1505: no es la caja aleatoria, sino la emoción especial por SN

- R **1504** CS_REQ_SNEMOTION: `[u32 SN]`, enviado desde CGameStage_WaitingRoom_Renew::OnWaitingRoomSpecialItemStart_Open (0x53836c; envío en 0x5384d5).
  - SN viene de SpecialtemInfo.slk ([0xd5c798]).
- R **1505** (0x544fea): `[u8 res]`.
  - res≠1 → mensaje de chat SUPERNATURAL_NOUSEITEM.
  - res=1 → `[u32 idx usuario][u32 SN][u32 ?]` → notificación 0xd3f304 → 0x579173 reproduce el efecto sobre ese jugador.
- **Servidor mínimo:** comprobar que el usuario tiene el objeto, gastarlo y difundir 1505 `[1][userindex][SN][0]` a toda la sala (I).

### Caja aleatoria real (184/185 y 1500)

- R: abrir CUIPopup_RandBox (0x6a218f) envía **184** `<I boxSN>` (0x6a1cc6).
  - Versión mascota: CUIPopup_PetRandBox (0x6a0bb9), con type 2.
- R: el servidor responde **185** `[u32 sn][u8 1][u8 n]{u8 tipo,u32 sn,u8 dur}×n`.
  - Handler 0x468dd0; rama de caja en 0x469490.
  - dur 1..4 = 1 día / 7 días / 30 días / ilimitado.
  - Tipos: 1, 7, 8, 9, 0x11.
- R: al cerrar, el cliente envía **1500** `[3][u32 boxSN][u8 n]{tipo,sn,dur}` (0x6a1f14 y 0x6a08eb). El servidor puede ignorarlo (I).
  - NetComponent_CheckRandBox envía 1500 `[1]` (0x5ce7a3).
  - **1501 no tiene receptor.**
- R: randomboxtable.slk tiene 394 filas: SN | tooltip | BoxType. **No contiene probabilidades**; el reparto lo decide el servidor.
- R: el cliente no toca el inventario por su cuenta. El servidor debe:
  - enviar 128 `<BBBI 1,1,8,uid>` para borrar la caja;
  - entregar el premio con 105, o por correo (I).
- Cajas relevantes: SN 186 «Disfraz Sorpresa», 211 «Sorpresa EXP x2», 418 «Random Mascota».

## A4. 2015/2016: combinación («Lala Jackpot»)

- R: UI GeneralItemContent_Combination. Se abre con el objeto general SN 416; el catalizador es SN 417 «Lala mágica».
- R: envío en 0x4ea9c8, llamado desde el botón 0x4eacda tras INVEN_COMBINATION_CONFIRM.
  - Requiere n ≥ 2; si no, muestra INVEN_COMBINATION_COUNT_ERROR.
- R **2015** (longitud 5n+10):
  `[u8 n]{u8 tipo,u32 uid}×n [u8 cantidad de 417 usada][u32 uid del montón de 417][u32 uid del 416]`.
- R: antes de enviar pone +0x30 = 1, y solo se vuelve a 0 en el constructor (0x4ec0d0): un intento por apertura.
- R **2016** (NetComponent_Combination 0x5cf8f2, callback 0x4ea4dd): `[u8 res]`.
  - res=1 → exactamente 5×`{u8 tipo,u32 sn}` (26 B en total) → CUIContent_CombinationResult (0x4d6e9f) muestra 5 casillas.
  - La pantalla de resultado admite los tipos 0, 1, 7, 8, 9, 10, 0xb y mayores.
- R: con res≠1, o sin respuesta, no pasa nada (sin cuelgue ni mensaje), pero la ventana queda bloqueada hasta reabrirla.
- R: no hay tabla de combinación en el cliente.
- **Servidor mínimo** (I):
  - 128 por cada material, por los 417 y por el 416 (o actualizar su cantidad);
  - 105 por cada recompensa;
  - responder `[1]` + 5 recompensas (rellenar los huecos con `{0,0}`; I).

## A5. 2083/2084: historia Fam

- R: NetComponent_FamStory_TargetAcquire (vtable 0xaf71f4), creado por CFamStoryInfoMgr [0xd5c838] en +0x14. La tabla famstory_info.slk se carga en 0x851746.
- R: se dispara desde 0x851303 con códigos de condición 0x101…0x503 notificados tras las partidas (p. ej. 0x8609d9).
  - Si se cumple la condición de la historia actual: 0x851198 → 0x5d3db4.
- R **2083** (14 B): `[u16 idx historia][u32 valor][u64 mgr+0xc]` (I: el u64 es el id de la Fam).
- R **2084** (0x5d3dc7): `[u8 ignorado][u16 idx siguiente][2 B ignorados][u32 progreso][u64 ignorado]`.
  - Escribe en [0xd5c6d4]: +0xc2 = idx, +0xc6 = entrada+0xc (por defecto 0x15), +0xca = progreso.
  - Después lanza la notificación 0xd3f658.
- I: sin Fam no se envía nunca. Es «disparar y olvidar»: ignorarlo es seguro.
- Tabla famstory_info: 200 filas.
  - Columnas: índice, nivel, story_seq, título, texto, patrón, condition1..4, target, remitente, asunto, mensaje.
  - Recompensas hombre/mujer: siempre itemtype 101 (EXP).
- **Servidor mínimo:** acumular el valor; al llegar al target, avanzar idx, entregar la recompensa (correo, I) y responder 2084.

## B. Extras de boda: todo va por 272 (CS) / 273 (SC) con selector

Recordatorio de 273/5 (spec_couple3): byte 34 nivel de boda, 35 EXP, 40 índice de anillo, 41/45 lovestory idx/count, 49 weddingstory idx, 57 progreso, 61 nivel del árbol (0..999, sin comprobar NULL), 65/69 EXP del árbol.

### B1. «Recuerdo infinito», objeto 357 → selector 0xa5

- R: 357 no es un paquete. Es el objeto general eternal_recollection (7000 Cash, eRelavieType WeddingRemember); solo se puede comprar casado.
- R: UI CUIPopup_Wedding_Infinity_Remember (0x629bfc).
  - En 0x62970a recorre el inventario ([0xd59854]) buscando el objeto elegido que no sea ya ilimitado (+0x11≠1) y guarda su +8 en comp+0x35 (I: uid).
  - Si no lo encuentra: WEDDING_INFINITI_REMEMBER_NO («ítem ilimitado o inexistente») o WEDDING_INFINITIREMEMBER_FAIL_1.
- R: CS 272 `[a5][u32 uid]`, enviado en 0x6507ae (NetComponent_RequestWeddingInfinitiRemember_Reward).
- R: SC 273 (0x65066d) `[a5][u8 res]`.
  - res=1 → `[u32 → +0x35]` → WEDDING_INFINITIREMEMBER_SUC (0x62995f).
  - res≠1 → WEDDING_INFINITIREMEMBER_FAIL_2 (0x628ded).
- I: el objeto elegido pasa a ser ilimitado.
- **Servidor mínimo:**
  - consumir 357 (128, o restar cantidad);
  - marcar el uid como ilimitado y reenviar su estado (105/inventario, I);
  - responder `[a5][1][uid]`.

### B2. Historia de amor: 0x97 (progreso) y 0x98 (recompensa)

- R: CWeddingLoveStoryInfoMgr ([0xd5c7d8]). 0x849dcb compara los eventos de juego con la historia actual (+0x11).
  - Se llama desde la ceremonia (0x57cd8e), 0x72e63f, 0x87da5b y 0x8a8d50.
  - Requiere +0x19 ≠ 0, valor que llega en 273/5.
- R: 0x849d31 (NextLvLoveStorySentence): si count < target, hace +8 = 1, +9 = incremento, +0x15 += incremento.
- R CS `[97][u32 idx historia (+0x11)][u32 incremento (+9)]`, enviado en 0x65089c. Es «disparar y olvidar».
- R SC 273/0x97 (escuchador 0x820ab4): `[97][u32 idx][u32 count]` → +0x11/+0x15 y callback.
- R CS `[98]`, enviado en 0x650c5e (LoveStory_Reward).
- R SC 273/0x98 (0x650aac / 0x820ab4): `[98][u8 res]`; res=1 → `[u32 idx][u32 count][u8 completada]`.
- Tabla wedding_lovestory_info: 14 historias.
  - target: 10, 10, 10, 10000, 10, 10, 50000, 250, 10, 400, 10, 100000, 100, 1.
  - Recompensa: tipo 101 (EXP de boda, I) por 3000…100000.
  - La 13 además da tipo 8 SN 355 (dur 4); la 14 da tipo 11 SN 37 (dur 2).
  - Texto WEDDING_LOVESTORY_COMPLETE.
- **Servidor mínimo:**
  - En 0x97: count += inc, persistir y responder `[97][idx][count]`.
  - En 0x98: si count ≥ target, sumar la EXP, pasar al idx siguiente con count = 0 y responder `[98][1][idx'][0][1]`; si no, `[98][0]`.

### B3. Árbol del amor y agua del amor: 0xa1–0xa4

- R 0xa1 «mi inventario de agua del amor» (MyLoveWaterInventory, creado en 0x648bf0):
  - CS `[a1]` (0x651480).
  - SC (0x65117f): `[a1][u8 res]`; res=1 → `[u8 n]`.
  - n=0 → vista vacía (0x648d0d).
  - n>0 → n entradas de 26 B: `[u32 a(+8)][u32 b(+0xc)][8 B (0x406ed9)][u8][u8][u8][u16][u8×5]`, añadidas en 0x646276.
  - I: a = uid, b = SN de itemtable_lovewater, los 8 B = fecha de caducidad; el resto, cantidad o estado (sin confirmar).
- R 0xa2 inicio del minijuego (LoveWaterTreePlay, creado en 0x65039b):
  - CS `[a2][u32 comp+0x34]` (0x65191d); I: uid o SN del agua.
  - SC (0x651617): `[a2][u8 res]`; res=1 → `[u32 → +0x34]` → callback de éxito 0x64cd98 (arranca el juego).
  - res≠1 → callback 0x64ce65 (WEDDING_MINIGAME_FAIL).
- R 0xa3 fin del minijuego (creado en 0x6503c5):
  - CS `[a3][u8 +0x40][u8 +0x41]` (0x651a0b); I: éxito y combo.
  - SC (0x65171b): `[a3][u8 res]`; res=1 → `[u32 a][u32 b][u32 c]` → 0x64cf0a → notificación 0xd3f5b8 → 0x648127(a,b,c).
  - res≠1 → solo libera [0xd5c64b].
- R 0xa4 recompensa del árbol (LoveTree_Reward, creado en 0x648c25):
  - CS `[a4]` (0x650fd9).
  - SC (0x650dcf): `[a4][u8 res]`; res=1 → `[u32 a][u32 b][u32 c]` → 0x6480ce → árbol +0x70/+0x74/+0x78 = a/b/c y redibujado.
  - res=3 → popup WEDDING_TREE_LEVELUP_ERROR; otro res → nada.
- I: a = nivel del árbol (se usa para indexar la tabla y la textura; **debe ser 0..999**, si no el cliente cae), b/c = EXP actual/acumulada (como 273/5 offsets 61/65/69).
- Tablas:
  - wedding_lovetree_level: 1000 filas (nivel 0..999 | EXP | título | TextureIndex 1..5). EXP 100000 («Mata árboles.») … 3000000 («Mano de dios.»).
  - itemtable_lovewater: 60 objetos de agua (Lovewater/Blovewater SN 1..60, 10000 Beat).
- **Servidor mínimo:**
  - 0xa1 → `[a1][1][0]` (inventario vacío) es válido.
  - 0xa2 → `[a2][1][mismo u32]`, o `[a2][0]` para negar.
  - 0xa3 → sumar EXP y responder `[a3][1][nivel][exp][exp2]`.
  - 0xa4 → `[a4][1][nivel][exp][exp2]`, o `[a4][3]`.

### B4. Historia de boda: 0xaa (progreso) y 0xab (recompensa)

- R: CWeddingStoryMgr ([0xd5c850]).
  - 0x855f77 evalúa condiciones 0x101…0x501, como Fam: la entrada debe coincidir en +0xb0 y requiere +0x64 > progreso.
  - Llamadores: 0x53e70d, 0x5f2266, 0x724a67, 0x85337b, 0x853512, 0x860284.
- R CS `[aa][u32 idx historia (me+0x110)][u32 valor]` (0x855daa, SendWeddingStoryAcquire).
- R CS `[ab][u32 idx]` (0x855e9a, SendWeddingStoryReward). Lo envía el botón 0x652c99, una sola vez (flag +0x51).
- R SC: receptor común **0x468b43** para los selectores 0xaa–0xab: `[sel][u8 res]`.
  - res=1 → `[u32 idx][u32 progreso]` → me+0x110 = idx, me+0x114 = entrada+0xc (o 0x1a si no existe), me+0x118 = progreso.
  - res=1 o 2 → notificación 0xd3f678 (si [0xd94f90] existe). Otros res se ignoran.
- Tabla weddingstory_info: 250 filas, niveles 1..25 × 10.
  - Recompensas: 244 de tipo 101 (EXP de boda), 5 de tipo 7 y 1 de tipo 9 («Recompensa especial»).
- **Servidor mínimo:**
  - 0xaa: progreso += valor; responder `[aa][1][idx][progreso]`.
  - 0xab: si progreso ≥ target, dar la recompensa (EXP o correo), avanzar idx y responder `[ab][1][idx'][0]`.
  - Ignorar ambos es seguro (I).

### B5. Nivel de boda y mejora del anillo

- R: **no existe paquete dedicado** ni para el nivel ni para mejorar el anillo.
- R: el nivel viene solo de 273/5 byte 34 (+ EXP 35).
  - wedding_level.slk: nivel 1..25 | EXP | max_ring; nivel 1 = 0 EXP / anillo 1 … nivel 25 = 28.127.807 EXP / anillo 12.
- R: el anillo viene de byte 40 → me+0xf5.
  - weddingring.slk: índices 0..12; nivel requerido 1, 3, 5, …, 25.
- R: CUIPopupContent_Diary_ItemList_WeddingRing (0x652003) solo emite la notificación local 0xd3f598.
- R: la escritura de +0xf5 en 0x650250 es local (constructor de UI 0x64e465).
- I: «mejorar el anillo» = el servidor sube el nivel con la EXP (101) de las historias y del árbol, y reenvía 273/5 con el byte 40 ≤ max_ring del nivel.

## C. Ids que NO existen (o no son lo que parecen) en el cliente

- Sin envío: 213, 214, 215, 217, 219, 221, 223. Sin receptor: 218, 222, 224, 1501. Stub: 216.
- 357 es un SN de objeto, no un paquete. 1504 es la emoción por SN, no la caja aleatoria; la caja usa 184/185 + 1500.
- No hay paquete de nivel de boda ni de mejora de anillo. 273/0x74 no tiene receptor (ya conocido).
- 139 también está registrado en CGameStage_Event (0x4fb384); no se ha analizado.
