# Ranking (231–236, 285/286, 173/174) y MyRoom / tablón (100–103, 300–317)

Análisis estático de `client\LoveRitmo.exe`. **R** = leído en el desensamblado (con dirección). **I** = inferido.
Cuerpo desde el cursor 4 (tras la cabecera), little endian. `char[20]` = 20 bytes fijos sin NUL obligatorio (se copian con 0x4010ea, que es un `memcpy` de n bytes, R 0x4010ea–0x401114).
Implementado en `servidor/juego/ranking.py`.

## 0. Qué existe y qué no
* Emisores reales (R, `sends.py`): **231** (0x5de6ec y 0x5f72b8), **233** (0x5df304), **235** (0x5e0053), **285** (0x68ac69), **300** (0x5d2b59), **100** (0x5eb945).
* Receptores reales (R, `regsb.py`): **232** (0x5de36d y 0x5f7062), **234** (0x5de816), **236** (0x5df453), **286** (0x68a420), **301** (0x5d28ea), **317** (0x5d2988), **101** (0x5eb810).
* **173/174 (CS_REQ_RANKING / SC_SEND_RANKING), 102/103, 306–314 (MYROOMLIST, BILLBOARD*) no tienen emisor ni receptor.** Los únicos `0xad/0xae/0x66/0x67/0x132–0x13a` del ejecutable son la tabla de nombres (0x6b2713, 0x6b2a9f…0x6b2c66), ids de texturas de interfaz (0x51fe..0x520270, 0x4bfbe3, 0x88cd9f…) o constantes ajenas (R). En las cadenas solo aparecen como `[CS_COM_BILLBOARDADD]` etc. de esa tabla (R). Son restos: el servidor puede ignorarlos.
* La interfaz de ranking es el popup `CUIPopupContentRanking` (vtable 0xb0c074, constructor 0x68fec6), creado desde `CGameStage_Lobby_Renewal` (R 0x515af2). El botón es `CLobbyMainMenuItem_Rank` (I, por nombre).

## 1. Tipos de ranking (byte "tipo" en 233/234/235/236/285/286)
Tabla pestaña × periodo → tipo, en 0x68cc11–0x68cd93 (R). `ui+0x31` = pestaña, `ui+0xd3` = periodo (0 total, 1 semana, 2 semana pasada; cadenas RANKING_TOTAL_VIEW / RANKING_WEEK_VIEW / RANKING_LAST_WEEK_VIEW).

| pestaña | total | semana | sem. pasada | registro | tablero |
|---|---|---|---|---|---|
| 0 | 0 | 0x10 | 0x20 | usuario (38 B) | `UIRankingBoardLevel` (`ui+0xbd`) |
| 1 | 4 | 0x14 | 0x24 | pareja (66 B) | `UIRankingBoardCouple` (`ui+0xc9`) |
| 2 | 1 | 0x11 | 0x21 | usuario (38 B) | `UIRankingBoardPopular` (`ui+0xc1`) |
| 3 | 3 | 0x13 | 0x23 | Fam (69 B) | `UIRankingBoardFam` (`ui+0xc5`) |
| 4 | 5 | 0x15 | 0x25 | boda (66 B, `RankingWedding_Info`) | Couple, estilo 2 (`ui+0x151`) |
| 5 | 6 | 0x16 | — | Guerra Fam (81 B) | `UIRankingBoardGuildRanking` (`ui+0x161`) |

* Del objeto creado por tipo (R): `RankingUser_Info` 0x68b2cb (tipos 0,1,2), `RankingFam_Info` 0x68b304 (3), `RankingCouple_Info` 0x68b33d (4; con vtable 0xaf8c28 = boda, 5), `RankingGuildRanking_Info` 0x68b376 (6).
* Tipo 3 = Fam también por el error del buscador: tipos 3/0x13 → texto 305 "La Fam… no esta en el Ranking"; 0,1,2,4,5 → 304 "fuera de los 1000 usuarios" (R, tabla 0x6909ed).
* El tipo 2 solo lo rellena el 232 (tercera lista de usuario, array `+8` del tablero de nivel) y el 234; ninguna pestaña lo pide (R). Qué muestra: no determinado (I).
* Tipo 0 = "mejores bailarines" (icono `ranking_week_exp.png`, texto "Niv. %d") y tipo 1 = "más populares" (textos 532/533) (I).

## 2. Registros (comunes a 232/234/236/286)
* **Usuario, 38 B** (0x5dcf73, R): `u32 puesto | u32 id | char[20] nombre | u8 sexo | u8 nivel | u32 valor | u32 puestoAnterior`.
  - sexo: 1 → flag 1, 2 → flag 0. Cualquier otro valor deja el flag sin inicializar (objeto de `new` sin constructor en +0x24, R 0x5dd082–0x5dd091). Las texturas se cargan en orden male.png, female.png (R 0x6945e9), así que 1 = chico y 2 = chica (I).
  - Pintado (0x6938xx, R): "%d th/st/rd" = puesto, "Niv. %d" = nivel (+4), "%d" = valor (+0x25).
  - Flecha (R 0x693a5e–0x693c6e): diferencia = anterior − puesto. Si anterior = 0, la diferencia es 0 (icono "igual"). Si puesto ≤ 100 y anterior > 100 → icono "nuevo"; > 0 sube; < 0 baja.
  - El 2.º u32 el popup lo ignora (SKIP), pero el consumidor del vestíbulo lo guarda (0x5f6ac4 → [ebp-0x40]). Es el id de cuenta (I).
* **Pareja / boda, 66 B** (0x5dd52e, R): `u32 puesto | u32 – | u32 – | char[20] nombre1 | u8 – | u32 – | char[20] nombre2 | u8 – | u32 valor | u32 puestoAnterior`. Pinta "%d" con +0x3c (valor) y la flecha con +0x40 (R 0x695600, 0x69566a).
* **Fam, 69 B** (0x5dd372, R): `u32 puesto | u32 idFam | char[20] nombreFam | u32 ? | char[20] maestro | u8 sexo | u32 – | u32 A | u32 B | u32 puestoAnterior`. Pinta "%d" (+0x49) y "%d FP" (I: A = FP, B = nivel o miembros).
* **Guerra Fam, 81 B** (0x5ddf01, R): como Fam hasta el sexo, `u32 –`, y luego 6×u32 (+0x45…+0x59; el último es puestoAnterior, R 0x6991f5). Lo demás son "%d"/"%d FP" (I).
* El cliente nunca comprueba que la lectura quepa en la longitud recibida: lee de su búfer de 8 KB (patrón `[cursor+buf+9]`, R). Si falta un trozo, lee bytes viejos.

## 3. 231 CS_USER_RANK_INFO_REQ → 232 SC_USER_RANK_INFO_ANS (resumen inicial)
### Petición: cuerpo vacío (R 0x5de6ce–0x5de6fc)
Hay dos emisores:
* **Al abrir el popup de ranking**: el constructor termina en 0x690484 → 0x6906ea, que crea `NetComponent_RankInfo` y lo dispara (R 0x690739).
* **Al entrar al vestíbulo**: `NetComponent_RequestUserRankInfo` (constructor 0x5f7015) se crea en cinco escenarios de red, 0x5fb003, 0x5fbc32, 0x5fdb96, 0x600331 y 0x601523 (R). Son las transiciones "→ Lobby" (I, por la posición junto a CombineConnectGameServerToEnterLobby / FromChannelToLobby).
### Respuesta: dos paquetes 232 seguidos
**sub 0** (0x5de421–0x5de5ef, R):
```
u8 0 | u8 pagU | u8 nU | nU×usuario(t0) | nU×usuario(t1) | nU×usuario(t2)
     | u8 pagF | u8 nF | nF×Fam(t3)
     | u8 pagC | u8 nC | nC×pareja(t4)
     | u8 pagW | u8 nW | nW×boda(t5)      (pagW se guarda como max(1,pagW))
     | u8 pagG | u8 nG | nG×guerra(t6)
```
**sub 1** (0x5de3b6–0x5de410, R). No lleva contadores: reutiliza los del sub 0.
```
u8 1 | nU×usuario(0x10) | nU×usuario(0x11) | nC×pareja(0x14) | nW×boda(0x15) | nF×Fam(0x13) | nG×guerra(0x16)
```
* Popup (`NetComponent_RankInfo`):
  - El sub 0 crea `Ranking_Info` en `+0x30` y no avisa.
  - El sub 1 rellena ese objeto, se da de baja (0x5de410) y lanza el evento → 0x691a78 llena los tableros. pagX va a los paginadores; puesto i va al hueco i (R).
  - **Un sub 1 sin sub 0 previo cuelga el cliente**: `+0x30` está a 0 desde el constructor (0x5dcf1f) y 0x5dd7e0 lee `[obj+9]` (R).
* Vestíbulo (`RequestUserRankInfo`, 0x5f7062):
  - Se da de baja nada más recibir (0x5f707c) y solo procesa el sub 0. Si llega antes un sub 1, sale sin evento (R 0x5f70b5).
  - Lee las listas de usuario, Fam, pareja y boda hacia un gestor global `[0xd5c718]`; ignora la de guerra (R 0x5f70ab–0x5f7180).
  - Lo que espera el escenario del vestíbulo si falta la respuesta: no verificado (I: probable bloqueo de la entrada).
* **Límites (riesgo de cuelgue)**:
  - Cada tablero tiene 10 huecos de 45 B: los borra en 0x693db9/0x693dda (0..3 y 3..10, R).
  - El 232 escribe en el hueco i sin comprobar el límite (0x6935cf, R). **nU, nF, nC, nW y nG deben ser ≤ 10** (con más, se desborda el montón, I).
  - Las listas total y semanal de un mismo tablero comparten contador, así que deben tener la misma longitud (R).
* **Estado actual del servidor** (`main.py`: `send(232, b"\0"*9)`):
  - Al vestíbulo le basta: lee exactamente 9 bytes.
  - En el popup, el sub 0 se queda 2 bytes corto (lee pagG/nG de bytes viejos, R) y nunca llega un sub 1: **el popup no se rellena** (I).

## 4. 233 CS_USER_RANK_PAGE_REQ → 234 SC_USER_RANK_PAGE_ANS
* Petición (0x5df2e9–0x5df333, R): **`u8 tipo | u8 página`** (longitud 2). La página empieza en 1 (`ui+0xd1 + 1`, R 0x6904e6).
* Cuándo (R):
  - Al cambiar de pestaña o de periodo total/semana (0x68cdac → 0x6904cf).
  - Al pulsar un número del paginador (0x68c3a7 → 0x6904cf; el valor 0xff no envía).
* Respuesta (0x5de816, R): **`u8 tipo | u8 n | n registros`** del tipo de §1. Lleva el contador pero no el número de páginas.
  - Si el tipo ≠ el pedido, se ignora sin evento y el componente sigue registrado (R 0x5de85b).
  - Solo se aceptan los tipos 0–6 y 0x10–0x16 (tabla 0x5df1d2/0x5df1ea). Con otro tipo se lanza el evento sin datos.
* La UI (0x6915a5) borra los huecos 3..9 y pone el registro i en el hueco **3+i** (R 0x691787–0x691797). Los puestos 1–3 (el podio) vienen siempre del 232.
  - **n ≤ 7**: con 8 o más se escribe fuera de los 10 huecos (I).
  - Página p = puestos 4+7(p−1) … 10+7(p−1) (I).
* Sin bloqueo: no hay candado. Si no llega respuesta, se quedan los datos anteriores (I).

## 5. 235 CS_USER_RANK_FIND_REQ → 236 SC_USER_RANK_FIND_ANS (buscador)
* Petición (0x5e0030–0x5e00b0, R): **`u8 tipo | char[20] nombre`** (longitud 21). El tipo es el de la vista actual (`ui+0xd7`).
  - Solo se envía si el nombre no está ya en la página visible (0x68d457 lo busca en local, R 0x68e1d9).
  - Con el texto vacío, nada (R).
* Respuesta (0x5df453, R): **`u8 tipo | u8 página | u8 n | n registros`**.
  - tipo ≠ pedido → se ignora.
  - **página 0 y n 0 → "no encontrado"**: evento de fallo `+0x30` (R 0x5dfc9e–0x5dfcaa) → texto 304 (usuarios) o 305 (Fam).
  - página 0 con n > 0 → `+0x55 = 1`: abre un popup con el primer registro (0x69300f, R 0x690a76). Valdría para un encontrado del podio (I).
  - página ≥ 1 → huecos 3+i como en el 234. Además fija la página actual = página−1 y resalta el nombre (R 0x691058–0x69109a).
* Límite: n ≤ 7 (I, igual que el 234). El cliente marca el tope de 1000 puestos con el texto 304.

## 6. 285 CS_LAST_WEEK_RANK_REQ → 286 SC_LAST_WEEK_RANK_ANS
* Petición (0x68ac47–0x68ac86, R): **`u8 tipo`** (longitud 1). Se envía al elegir periodo 2 (0x68cda3 → 0x690747) **solo si** el tipo es 0x20, 0x21, 0x23, 0x24 o 0x25 (R 0x690794–0x6907a9).
* Respuesta (0x68a420, R): **`u8 tipo | u8 n | n registros`** (0x20/0x21 usuario, 0x23 Fam, 0x24 pareja, 0x25 boda).
  - Tipo distinto → se ignora (R 0x68a47d).
  - Huecos 0..n−1 (R 0x6912a5): **n ≤ 10**, sin páginas.

## 7. MyRoom y tablón
* **No hay escenario de juego MyRoom**: en la RTTI no existe ningún `CGameStage_*MyRoom*` (R, lista completa de `CGameStage_*`). Solo quedan escenarios de red (`NetScenario_FromLobbyToMyRoom`, `…MarketToMyRoom`, `…MyRoomToMyRoom`, `…WaitingRoomToMyRoom`, creados de serie por la fábrica 0x5cbc80–0x5cbf80) y sus componentes. Ningún elemento de la interfaz lleva a ellos (I).
* Secuencia de esos escenarios (I por la proximidad: 0x600107 EnterMyRoom, 0x60012b CreateMyRoom, 0x600176 RequestMyRoomComposition):
  1. **300 CS_COM_ENTERMYROOM**: `char[20] nombreDueño` (0x5d2b19–0x5d2b69, R).
  2. Espera **301 y 317, los dos**, en cualquier orden (0x5d2694 exige `+0x38` y `+0x39`, R):
     - **301**: `u8 r`. Con r = 1 sigue `u32 idServidor | u32 numSala`. Si el servidor es el actual → evento "JoinRoom"(numSala); si no → "ConnectGameServer" (R 0x5d26c5–0x5d2724). Con r = 2 → evento de fallo. Otro valor → queda esperando para siempre (R).
     - **317 SC_COM_MYROOMUV**: `u32 a | u32 b` → `[0xd5cae4]+0x72/+0x76` (R). Serían contadores de visitas hoy/total (I).
  3. CreateMyRoom envía **38** (1 byte) y espera **39** SC_SEND_ROOMINFO (R 0x5d1f91, registro 0x5d1fdc).
  4. **100 CS_REQ_MYROOMCOMPOSITION**: cuerpo vacío. **101**: el cuerpo no se lee; solo cierra el componente (R 0x5eb811–0x5eb838). El `send(101, b"")` actual es correcto.
* El tablón (306–314), la lista de MyRooms (306/307), el cambio de composición (102/103) y 173/174 no existen en el cliente (§0).
* Mínimo: no hace falta nada. Si llegara un 300 (no debería), responder `301 = 02` y `317 = 0,0` para que falle limpio (I).

## 8. Diseño mínimo de servidor (I salvo lo citado)
**Destinatario: siempre solo quien pide.** Ninguno de estos paquetes se difunde.
* **231** → enviar **dos** paquetes: `232 sub 0` y después `232 sub 1`.
  - El vestíbulo consume el sub 0 y deja de escuchar; el sub 1 sobrante se descarta (I: sin receptor registrado).
  - El popup necesita los dos.
  - Vacío válido: sub 0 = `00` + `00 00`×5 (11 B); sub 1 = `01`.
* **Rankings calculados de la BD** (sin tablas nuevas para "total"):
  - t0 nivel: `character_levels` + `character_settings`, ORDER BY level DESC, experience DESC. nivel = level, valor = experience.
  - t1 popular: ORDER BY hearts DESC (u otro contador de popularidad; decisión de diseño). valor = ese contador.
  - t2: igual que t0 (no se ve).
  - t4 parejas: `couples` ORDER BY level DESC, exp DESC. nombres = a, b; valor = exp.
  - t5 bodas: igual, filtrando `married = 1`.
  - t3/t6 (Fam): implementados en el servidor con la Fam (`servidor/juego/fam.py`).
  - Usuario: sexo = 2 si `character_gender(...) == "Female"` y si no 1. id = cuenta. nombre = `creation[:20]`.
* **Semana / semana pasada**:
  - Tabla opcional `ranking_snapshot(tipo, semana, puesto, clave, valor)`, con una foto cada lunes.
  - Semanal (0x1x) = mismo orden que el total (o la diferencia de valor desde la foto).
  - Semana pasada (0x2x) = foto anterior, máximo 10. Vacío si no hay foto.
  - puestoAnterior = puesto en la foto o 0 (0 → icono "igual").
* **Paginación**:
  - El 232 lleva el top 10 (n ≤ 10) y pag = max(1, ceil((N−3)/7)), con N acotado a 1000.
  - El 234 de la página p lleva los puestos 4+7(p−1)…, como mucho 7.
  - El 236 lleva la página = max(1, ceil((r−3)/7)) del encontrado, o `tipo,0,0` si no existe o r > 1000. Para r ≤ 3 se puede usar `tipo,0,1,registro`.
  - Todas las cadenas en `char[20]` (`messenger.NAME = 20`).
* **Riesgos a evitar** (§3–§6):
  - Más de 10/7/10 registros.
  - Un sub 1 sin sub 0.
  - Sexo distinto de 1/2.
  - Cuerpos más cortos de lo anunciado.
  - Listas total y semanal de distinta longitud dentro del mismo 232.
* **MyRoom**: mantener `100 → 101` vacío e ignorar 102, 173, 306–314. Opcional: `300 → 301(02) + 317(0,0)`.
