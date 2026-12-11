# Partida rápida de Fam (Fam Quick Match): 2040 CS_REQ_QUICKMATCH / 2041 SC_ANS_QUICKMATCH

Análisis estático de `LoveRitmo.exe` (LRlab). **R** = leído en el desensamblado, con dirección. **I** = inferido.

## 0. Convenciones

* Cuerpo = lo que va después de la cabecera de 4 bytes `u16 longitud, u16 id` (la longitud no cuenta la cabecera). Igual que en el resto del servidor (`send(id, cuerpo)`).
  Ej. R 0x5d30b1–0x5d30e7: `[+9] u16 len = n*4+2`, `[+0xb] u16 0x7f8`, `[+0xd]` = primer byte del cuerpo. El cursor de lectura empieza en 4.
* Little endian. `char[20]` = nombre ASCII con ceros (leído con 0x4010ea, 20 bytes). `char[8]` = clave.
* «Id» de jugador = id de cuenta, el mismo `u32` que va en el registro de miembro Fam (407/415, `member_record` en `fam.py`). R: el cliente busca los ids en su lista de miembros de la Fam con 0x81d199 (compara con `miembro+8`, que es el primer `u32` del registro). Mi id = `personaje+0xa5` (I: el id de cuenta del login).
* Todos los paquetes 2041 empiezan con el **subcomando** (u8). En el cliente hay **dos** receptores del mismo paquete 2041, y los dos lo procesan:
  1. `CCommonEvent_SC_ANS_QUICKMATCH::OnEvent` **0x466116**: siempre registrado (I, como los demás CommonEvent). Despacha por sub (R 0x466183–0x4661b3): **2, 3, 4, 5, 7, 8, 9**. Los subs 0, 1, 6 y ≥10 los ignora.
  2. Los `NetComponent_FamQuickMatch_*` (0x5d2xxx–0x5d3xxx): solo escuchan 2041 **mientras esperan respuesta** a su propio 2040. Al recibir un 2041 con *su* sub, quitan la escucha (0x5ee399) y llaman a la continuación `[comp+0x2c]->vtbl[4]`. Si el sub no coincide, lo ignoran y siguen esperando. **No tienen tiempo de espera** (R): sin respuesta, el paso queda pendiente para siempre.
* Gestor global `CFamQuickMatchInfoMgr` = `[0xd5c848]` (vtable 0xb6f030, ctor 0x85510d), R:
  * `+8` u8 **«registrado»**. Lo escribe 0x854fc8. Mientras vale 1:
    * el dueño de una sala no puede empezar la partida: «El registro de la partida rápida no está listo, no puede iniciar el juego» (FAM_QUICKMATCH_REGISTRATION_USER_ERROR, R 0x5378a8–0x537912 y 0x53fda1).
    * no se puede usar la misión del árbol del amor (FAM_QUICKMATCH_REGISTRATION_USER_GAME_ERROR, 0x46146a).
  * `+0xa` → subobjeto de información. Campos:
    * `+0` u32 resultado del sub 1.
    * `+4` u32 cantidad n de registrados.
    * `+8` vector `lista1` de u32 (ids registrados).
    * `+0x18` vector `lista2` de u32 (ids elegibles).
  * `+0xe` u8 «info de sala pendiente», `+0xf` u16 canal, `+0x11` u32 sala, `+0x15` string clave. Los escribe 0x855087 y los borra 0x8550aa.
* Gestor de escenas `GameStage_StateManager`:
  * `+0xe9` u8 «ocupado en una transición».
  * `+0x182` estado de la pantalla. R por las tablas 0x5c7a2a y 0x5c7b02; los nombres de pantalla son I:
    * 4/5: selección de canal.
    * 6 y 10–12: lobby.
    * 7: sala de espera o, con `[0xd5c648]==1`, en partida.
    * 9: mercado.
    * 8 y <4: no hay partida rápida.

## 1. Cliente → servidor: 2040 CS_REQ_QUICKMATCH

| sub | Cuerpo exacto | Emisor | Cuándo | Respuesta que espera |
|---|---|---|---|---|
| **1** ApplyInfo | `01` (1 byte) | R 0x5d380c (id en 0x5d3876) | Al abrir la ventana de partida rápida: botón *Fam_quickmatch_bt* de «Mi Fam» (`CUIContent_MyFamInfo`, R 0x65f70e). Si `[[0xd5c6d4]]≠1` (no estás en una Fam) sale FAM_QUICKMATCH_BUTTON_NO_FAM_ERROR y no se abre. El constructor del popup `CUIPopupContentFamQuickMatch` (0x66f06a) lo envía nada más crearse (R 0x66f3cf–0x66f3d9). | 2041 sub 1 (NetComponent, 0x5d359a). |
| **2** Apply (registrar) | `02 \| u8 N \| N × u32 id` (longitud 2+4N) | R 0x5d3058 (id en 0x5d30ce) | Botón *registrar* del popup (0x66d50f). Requiere `[[0xd5c6d4]]==1` (R 0x66d522); si no, NO_FAM_ERROR. N = valor del combo «2 vs 2 / 3 vs 3 / 4 vs 4» (`popup+0x50`, R 0x66d53b; combo = N−2, R 0x66ee80/0x66ef44). Los ids son los de **todas** las casillas del equipo, en orden, empezando por el propio líder (casilla 0 = mi id, R 0x66e609–0x66e648), seguidos de los N−1 miembros elegidos de la lista. El botón solo se activa si no queda ninguna casilla con id 0 (R 0x66d6ee/0x66d70b). | 2041 sub 2 (NetComponent, 0x5d2d9b). |
| **4** RoomInfo | `04 \| u16 canal \| u32 sala \| char[8] clave` (15 bytes) | R 0x5c87b0 (id en 0x5c8856, log «CGameStage_StateManager::OnFromSomeWhereToWaitingRoomByFamQuickMatch_Master_Success_WaitingRoom»). Hay un segundo emisor idéntico, 0x5d3c34, en `NetComponent_FamQuickMatch_RoomInfo`. | Lo envía el **creador de la sala** en cuanto el servidor confirma la sala de espera (escenario Master con éxito, ver §3). `canal` = id del canal Fam elegido (`escenario+0x6e` ← `canal+8`, R 0x60ee83). `sala` = número de sala de SC 26 extendido a u32 (R 0x60cc19, 0x5c883d). `clave` = 8 bytes copiados del `std::string` de la clave (R 0x5c888c): 4 cifras ASCII + NUL y **posible basura detrás del NUL** (I). Hay que tratarla como cadena C. Después pone `registrado=0` (R 0x5c88ca). | Ninguna (no escucha). |
| **5** Apply_Cancel | `05` (1 byte) | R 0x5d3461 (id en 0x5d34cb) | Botón *cancelar* del popup (0x66d5f5). Requiere estar en una Fam. | 2041 sub 5 (NetComponent, 0x5d31dc). |
| **6** Req_Match (sondeo) | `06` (1 byte) | R 0x5d3b4c (id en 0x5d3bb6) | Lo envía la escena invisible `GameStage_FamQuickMatch_Req_Match` (ctor 0x5c142b) nada más crearse (R 0x5c148f–0x5c1499). Esa escena se crea: **(a)** en el líder, tras un sub 2 con resultado 1 (R 0x66d6ab–0x66d6dd); **(b)** en quien reciba 2041 sub 8 (R 0x4662dd). Con respuesta 0 repite el envío a los **10 s** (float 10.0 en 0xac969c, R 0x5c1352–0x5c1361 con el temporizador 0x5c1259→0x5c124b). | 2041 sub 6 (NetComponent, 0x5d3a46). |
| **7** CreateRoom_FullChannel | `07` (1 byte) | R 0x5d38f4 (id en 0x5d3951) | El creador no pudo pasar al canal Fam porque está lleno. Evento de error del escenario Master con código 11 → 0x5c8d27 → `GameStage_FamQuickMatch` → 0x5c0f8c → 0x5d38f4 (R). Código 11 = canal lleno, I por 0x6158f1 (`push 0xb` cuando `usuarios ≥ capacidad`). | Ninguna. |
| **9** «ya tengo otra partida» | `09 \| u32 idCreador \| char[20] mi nombre` (25 bytes) | R 0x46672e y 0x4668df, dentro del receptor de 2041 sub 4 | Recibes un ROOMINFO (2041 sub 4) cuando ya tenías otro pendiente: escena `GameStage_FamQuickMatch` con `+0x50==1` (0x7eaa2f) o `InfoMgr+0xe==1` (0x854e93). `idCreador` = el u32 del ROOMINFO recibido. Nombre = el mío (`[[[0xd5cae4]+0x18]+0xc]+0x29`). | Ninguna. El servidor debe reenviar 2041 sub 9 al creador. |

No hay emisores de los subs 0, 3 y 8 (R: búsqueda de `0x7f8` en todo el binario; solo aparecen los anteriores y una tabla de nombres en 0x6b4d55).

## 2. Servidor → cliente: 2041 SC_ANS_QUICKMATCH

### sub 1: información del registro (solo NetComponent, 0x5d359a)
`01 | u8 resultado | [si resultado==1: u8 n | n × u32 idRegistrado | u8 m | m × u32 idElegible]` (R 0x5d35ce–0x5d36c8)
* **resultado 0**:
  * Ventana «Error» (0xac952c) con FAM_QUICKMATCH_REQUEST_INFO_FAILED: «La solicitud de la Batalla FAM partida rápida ha fallado, Inténtelo de nuevo en un minuto.»
  * `info+0=0`. El popup se cierra (callback 0x66f012 → `vtbl[0x10](0)`).
* **resultado 1**:
  * `info+0=1` y `info+4=n`.
  * `lista1` = los n ids: los miembros ya registrados.
  * `lista2` = los m ids: los miembros que se pueden elegir. El cliente la ordena de mayor a menor por `miembro+0x24` (0x854eee; I: el nivel).
  * El popup se dibuja (0x66ea17) en uno de dos modos:
    * **n>0** (ya registrado): N = n, el combo muestra n−2 y las casillas son la lista1 (R 0x66ee6b–0x66ee96).
    * **n=0**: N=2; casillas = yo + 1 vacía (R 0x66ef44–0x66ef52).
  * La lista de la derecha muestra la lista2 menos los que ya ocupan casilla (0x66e6e7, 0x66d4ec).
  * Todos los ids deben existir en la lista de miembros Fam del cliente (407): si no, la casilla queda sin datos (I, 0x66d1fa).
* Sin respuesta: el popup se queda abierto y vacío (I).

### sub 2: registrado (NetComponent 0x5d2d9b **y** CommonEvent 0x466a40)
`02 | u8 resultado | [si resultado==1: char[20] nombreDelLíder]`
* **NetComponent** (solo el que pidió). R 0x5d2df9–0x5d2fa1:
  * resultado 0: ventana Error con FAM_QUICKMATCH_REGISTRATION_MESSAGE_FAILED, «El registo de la Batalla FAM partida rápida ha fallado».
  * resultado 1 y nombre == mi nombre: `registrado=1` (0x854fc8) y ventana Error/aviso con FAM_QUICKMATCH_REGISTRATION_MESSAGE, «La Batalla FAM Partida Rápida se ha registrado correctamente».
  * Siempre se completa: el popup se cierra. Si resultado==1, se crea `Req_Match`, que empieza el sondeo con el sub 6 (R 0x66d6ab).
* **CommonEvent** (todos los que lo reciban). Requiere byte==1 y un nombre **distinto** del mío (strcmp 0xa373c0, R 0x466aa8). Entonces:
  * caja de mensaje (0x42a348 / 0x7a7a0b) con título = nombre recibido y texto FAM_QUICKMATCH_REGISTRATION_MEMBER_MESSAGE: «…se ha registrado, no puede utilizar la misión del árbol del amor durante el registro».
  * `registrado=1` y sonidos.
* Por tanto **un único paquete** `02 01 nombreLíder` vale para el líder y para sus miembros.

### sub 3: «tú creas la sala» (CommonEvent 0x466972)
`03 | 01` (si el 2º byte no es 1 se ignora, R 0x466985)
* Necesita que exista la escena `GameStage_StateManager` (R 0x46699b).
* Si el StateManager está ocupado (`+0xe9==1`): crea `GameStage_FamQuickMatch` y lo apunta para más tarde (0x5c0f9a → `+0x4f=1`). Lo ejecuta en cuanto se libera (0x5c11eb). Log «CREATEROOM 1».
* Si no: cierra la ventana «Error», crea `GameStage_FamQuickMatch`, llama a 0x5c0fb3 y suena un sonido. Log «CREATEROOM 2».
* 0x5c0fb3 abre el popup `CUIPopupContentFamQuickMatch_MatchSuccess_Master` (0x689505) con FAM_QUICKMATCH_CREAT_ROOM_MESSAGE, «…La sala de espera se creará despues de 10 segundos», y cuenta atrás en «Segundo».
* Al pulsar el botón (0x689175) o al acabar la cuenta (0x6891ce) llama a `StateManager.StartMaster` (0x5c7a2a). Este lanza el escenario Master de la pantalla actual (§3).

### sub 4: «únete a esta sala» (CommonEvent 0x46660a)
`04 | 01 | u32 idCreador | u16 canal | u32 sala | char[8] clave` (R 0x466628–0x466697)
* Se ignora si `idCreador == mi id` (R 0x4666ac). También se ignora si no existe el StateManager.
* **StateManager ocupado** (`+0xe9==1`):
  * Si ya hay uno pendiente (escena FamQuickMatch con `+0x50==1`, o `InfoMgr+0xe==1`): envía **2040 sub 9** (`09|idCreador|minombre`).
  * Si no: lo apunta en la escena FamQuickMatch (0x5c11bc). Log «ROOMINFO 1».
* **StateManager libre**: cierra la ventana «Error». Mira si la pantalla actual no permite moverse:
  * condición: `+0x182` es 0xb o 0xc, o `[0xd5c64b]==1`, o (`[0xd5c648]==1` y un byte de mi asiento ==0) (R 0x466810–0x46683c).
  * Si se cumple: con otro pendiente envía el sub 9; si no, guarda la info en InfoMgr (0x855087) para usarla al salir de esa pantalla (0x5473c7, 0x5c925f, 0x53cd3a…). Log «ROOMINFO 2».
  * Si no se cumple: crea `GameStage_FamQuickMatch` y llama a 0x5c114e (sonido). Abre el popup `…MatchSuccess_Slave(canal, sala, clave)` (0x689e71) con FAM_QUICKMATCH_MOVE_ROOM_MESSAGE, «…La sala de espera cambiará despues de 10 segundos». Al pulsar o al acabar la cuenta: `StateManager.StartSlave(canal, sala, clave)` (0x5c7b02) → escenario Slave (§3). Log «ROOMINFO 3».

### sub 5: cancelado (NetComponent 0x5d31dc **y** CommonEvent 0x466496)
`05 | u8 resultado | [si resultado==1: u32 idQuienCancela]`
* **NetComponent** (el que pidió):
  * resultado 0: Error «No se puede cancelar una partida que ya empezó» (FAM_QUICKMATCH_CANCEL_MATCH_MESSAGE_FAILED).
  * resultado 1 e id == mi id: `registrado=0` y aviso FAM_QUICKMATCH_CANCEL_MATCH_MESSAGE, «El registro de la partida rápida ha fallado, inténtelo de nuevo.».
  * Al completarse, si resultado==1, el popup cierra `Req_Match`, que deja de sondear (R 0x66d867).
* **CommonEvent**: requiere byte==1, `id ≠ mi id` e id ∈ mi lista de miembros Fam (0x81d199). Entonces:
  * caja con título FAM_QUICKMATCH_CANCEL_MATCH_MESSAGE_SENDER, «La alarma de cancelación de partida rápida», y texto FAM_QUICKMATCH_CANCEL_MATCH_MESSAGE.
  * cierra `Req_Match` y pone `registrado=0`. Log «APPLY_CANCEL».

### sub 6: respuesta al sondeo (solo NetComponent 0x5d3a46)
`06 | u8 r` → `comp+0x31 = r`. Continuación 0x5c1334 (R):
* **r=0**: vuelve a enviar el sub 6 a los 10 s.
* **r=1**: cierra la escena `Req_Match` y deja de sondear.
* otro valor: no hace nada; la escena sigue sin temporizador.

No muestra textos. Significado I: 0 = «sigues en cola», 1 = «ya no hace falta sondear» (emparejado, cancelado o no registrado).

### sub 7: canal Fam lleno (CommonEvent 0x466321)
`07 | 01`
* Caja con título FAM_QUICKMATCH_CANCEL_MATCH_MESSAGE_SENDER y texto FAM_QUICKMATCH_FULL_CHANNEL_FAIL: «El canal está lleno, no se puede crear partida. La partida rápida se ha cancelado…».
* Cierra `Req_Match` y pone `registrado=0` (0x854fc8(0), R 0x466487).

### sub 8: el creador se fue antes de crear la sala (CommonEvent 0x4662dd)
`08` (no lee nada más).
* Cierra `Req_Match`, crea uno nuevo (0x4660ce) y con eso vuelve a sondear con el sub 6.
* Sin texto. Log «MATCH_OK_CREATEROOM_MASTER_OUT».

### sub 9: un miembro tenía otra partida (CommonEvent 0x4661b9)
`09 | 01 | char[20] nombre`
* Ventana «Error» con `swprintf(FAM_QUICKMATCH_DUPLICATION_USER_ERROR, nombre)`: «%s Se ha registrado correctamente, la partida continuará sin éste usuario.» (R 0x466224–0x4662ce).

## 3. Cómo entra el cliente en la sala (paquetes de sala existentes)

### Creador («Master»)
Escenario elegido por `+0x182` (R 0x5c7a2a; campos del StateManager R 0x5cc035–0x5cc0fa):

| Pantalla | Escenario Master | Campo del StateManager |
|---|---|---|
| Canal | `NetScenario_FromChannelToFamQuickMatch_Master` (0x60d446) | +0xc1 |
| Lobby | `NetScenario_FromLobbyToFamQuickMatch_Master` (0x60ee90) | +0xc5 |
| Mercado | `NetScenario_FromMarketToFamQuickMatch_Master` (0x60facc) | +0xc9 |
| Sala de espera | `NetScenario_FromWaitingRoomToFamQuickMatch_Master` (0x610772) | +0xcd |
| En partida | `NetScenario_FromInGameToFamQuickMatch_Master` (0x60e1b1) | +0xd1 |

Pasos, leídos en el de Lobby:
1. **Pide la info de canales** (`NetComponent_RequestChannelInfo`, R 0x60cbf4; respuesta SC 130).
2. Elige el canal (0x60edf3, R):
   * Recorre la lista de servidores y se queda con el canal de `canal+0x93==1` con **menos usuarios** (`+0x84`, con un máximo de 1000).
   * `+0x93` solo vale 1 para la **categoría 12 «Fam batalla»** (R 0x813277–0x81328a).
   * Si ese canal no está lleno (`usuarios < 0x812d89`):
     * si es el canal actual: crea la sala ahí (0x60eb98);
     * si no: cambia de canal (0x60ed5e: ChannelOut, Disconnect, reconectar con `CombineConnectGameServerToEnterLobby`).
   * Si **no hay canal de categoría 12** (o está lleno): R 0x60ee4b, no se hace nada más. Probable cuelgue (I): el StateManager sigue con `+0xe9=1` y nadie envía nada.
   * Si el cambio de canal acaba en error 11: 2040 sub 7 (§1).
3. **Crear sala** = el **CS 25 normal** (`NetComponent_CreateWaitingRoom`, emisor 0x5d2259). Argumento construido en 0x615a22 (R):
   * nombre aleatorio de la tabla de títulos;
   * **modo = 0x16 (22)** y **byte adicional = 1** (R 0x615b34/0x615b38);
   * **clave** = número aleatorio `int((rand/32767·0.8642+0.1234)·10000)`, es decir **4 cifras entre 1234 y 9876**, en ASCII con relleno de ceros hasta 8;
   * canción = 0.

   Cuerpo: `u8 lenNombre | nombre | u8 22 | u8 1 | char[8] clave | u32 0`. Ya lo decodifica `decode_create_room_request`.
4. **SC 26** (`01 | u16 sala`): el cliente guarda la sala (0x5d21a6). Crea la escena WaitingRoom_Renew y queda en la sala de espera como dueño, con los mismos paquetes que una sala normal (información de sala y 34 del jugador).
5. Evento de éxito → 0x5c87b0 → **2040 sub 4** con `canal|sala|clave` y `registrado=0`.

### Invitados («Slave»): `NetScenario_From{Channel,Lobby,Market,WaitingRoom,InGame}ToFamQuickMatch_Slave`
(campos +0xd5, +0xd9, +0xdd, +0xe1/+0xe5; parámetros en 0x6111ad: `+0x2c` canal, `+0x2e` sala, `+0x32` clave).
1. Comprobaciones previas (0x611606, 0x6158f1, R). Si alguna falla, evento JoinRoomError con el código:
   * el `canal` debe existir en la lista de servidores (si no, código 1);
   * si es otro canal y está lleno: código **11**;
   * nivel dentro del rango del canal;
   * un canal Fam (`+0x93`) exige estar en una Fam (código 9).
2. Si `canal == canal actual` (`canal+8`, R 0x61164d): se une directamente (0x61141a). Si no, cambia de canal (0x611599).
3. **CS 27 JoinRoom** (`NetComponent_JoinRoom`, R 0x5d6f6a): `u32 sala | char[8] clave`, la misma clave de 4 cifras.
4. **SC 29**: `u8` resultado. 1 = entra; 2–7 se traducen a errores (R 0x5d6e31). Después vienen los paquetes de sala normales, como cualquier entrada con clave.

Paquetes de sala que hay que **reutilizar sin cambios**:
* 130 SC_SEND_CHANNELINFO (incluido el canal categoría 12);
* 25/26 crear sala;
* 27/29 entrar en sala;
* información de sala, 34 por jugador y dueño de sala (`encode_room_info`, `encode_room_player`, `encode_room_master`);
* 112 cambio de equipo;
* después, todo el flujo del modo 22 (`analisis/modos/sec_22_25_27.md`).

## 4. Flujo mínimo propuesto para el servidor (I)

Estado en memoria del servidor: `cola[N] = [Registro]`, donde `Registro = {fam_id, líder, ids[N], creado}`, y `partidas = {match_id: {fams, creador, ids, sala, canal, clave, estado}}`.

1. **2040 sub 1** (abrir ventana):
   * Si el jugador no está en una Fam: `01 00`.
   * Si su Fam ya está en cola: `01 01 | n | ids registrados | m | elegibles`.
   * Si no: `01 01 00 | m | elegibles`.

   «Elegibles» = miembros conectados de la Fam, sin el propio jugador (I), que no estén ya en otro registro.
2. **2040 sub 2** `N, ids`. Validar:
   * N ∈ {2,3,4} y `len(ids)==N`;
   * `ids[0]` = quien pide (I: exigir que sea el líder o un rango alto de la Fam; el cliente no lo comprueba);
   * todos los ids son de la misma Fam, están conectados y no están en otro registro;
   * la Fam no está ya en cola.

   Si falla: `02 00` solo al que pide. Si vale:
   * enviar `02 01 nombreLíder` al líder **y a los ids elegidos**. Así todos tienen `registrado=1`. Mandarlo solo a los elegidos evita bloquear a los demás miembros (I);
   * meterlo en `cola[N]`.
3. **2040 sub 6** (sondeo cada 10 s): `06 00` si el registro sigue en cola. `06 01` si ya está emparejado, cancelado o no existe.
4. **Emparejar** (al registrar o en un temporizador): dos registros de la **misma N** y de **Fams distintas**.
   * Creador = líder de la Fam A (I).
   * Enviar `03 01` **solo al creador**.
   * Estado «esperando sala». Poner un tiempo límite de unos 40 s (I: 10 s de cuenta atrás más los cambios de canal).
5. El creador crea la sala con el **CS 25 de modo 22 y clave** (flujo normal de `rooms.py`), en el canal de categoría 12.
   * **Requisito**: la lista de servidores debe tener al menos un canal de **categoría 12 «Fam batalla»** (`--layout ...,12:1`), con id `5xx`. Ese canal debe ser accesible con el mismo mecanismo de cambio de canal que ya use el servidor.
   * Si los jugadores ya están en ese canal, no hay cambio de canal (lo más sencillo).
6. **2040 sub 4** `canal, sala, clave` del creador. Conviene comprobar que coincide con la sala que el servidor sabe que creó (usar la clave guardada en la sala, no la del paquete, por la posible basura tras el NUL). Entonces:
   * reenviar `04 01 | u32 idCreador | u16 canal | u32 sala | char[8] clave` a **todos los demás** ids de las dos Fams;
   * marcar los dos registros como emparejados (el siguiente sub 6 → `06 01`).
7. Los invitados entran con **CS 27** (`sala`, `clave`) → 29 = 1 y paquetes de sala.
   * **Equipos**: al sentar a cada jugador en una sala de partida rápida, poner equipo 1 para la Fam A y equipo 2 para la Fam B en su 34 (byte de equipo).
   * Añadir el modo 22 a `TEAM_MODES`.
   * Al terminar, `fam.record_war({1: cuentasA, 2: cuentasB}, victorias)`.
8. **2040 sub 9** `idCreador, nombre`: reenviar `09 01 nombre` a `idCreador`. Quitar ese id de la partida (I).
9. **2040 sub 5** (cancelar), solo mientras está en cola. Si se puede: `05 01 | u32 idQuienCancela` al que cancela y a los demás ids del registro; quitarlo de la cola. Si ya está emparejado: `05 00`.
10. **2040 sub 7** del creador: `07 01` a los demás ids de las dos Fams y anular la partida.
11. **El creador se desconecta o sale antes del sub 4**:
    * `08` a los demás ids. Con eso vuelven a sondear.
    * Devolver la Fam B a la cola.
    * La Fam A se puede quitar, porque su líder no está. A sus miembros, `07 01` o `05 01 idLíder` para poner `registrado=0` (I).
12. Mientras dure la partida, los sondeos del líder (si los hay) se responden con `06 01`.

**Ojo con la respuesta provisional actual** (`main.py` ~1477):
* Al sub 5 responde `04 01 00000000 0000 00000000 …`. El CommonEvent lo trata como un ROOMINFO de otro creador (id 0 ≠ el mío) y abre el popup de invitado con canal 0, que acaba en JoinRoomError 1. El componente de cancelar sigue esperando un sub 5 que no llega. Es mejor responder `05 00`.
* Al sub 1 responde `01 00`: ventana de error y se cierra el popup.
* Al sub 2 responde `02 00`: «ha fallado».
* Al sub 6 responde `06 00`: sondeo infinito cada 10 s.

## 5. Dudas abiertas
* Quién puede registrar: el cliente solo exige ser miembro de una Fam. No se ha encontrado ninguna comprobación de líder (I).
* El significado exacto de `06 01` frente a `06 00` (I, ver §2 sub 6).
* El byte adicional = 1 del CS 25 de partida rápida (`option` en `decode_create_room_request`): no se sabe qué controla.
* Duración exacta de la cuenta atrás de los popups MatchSuccess. El texto dice 10 s; el temporizador (0x689303) no se ha leído.
* La pantalla con `+0x182 = 0xb/0xc` y los globales `[0xd5c64b]`/`[0xd5c648]` (I: resultados o partida en curso).
* Qué hace el cliente si no existe canal de categoría 12. R: el escenario Master no continúa; que se quede colgado es I.

## 6. Lo que hace este servidor (`servidor/juego/fam_quickmatch.py`)

* Canal por defecto «Fam batalla 1» (categoría 12, id 501) además de «Libre 1»: sin él el creador se queda parado. Los dos llevan al mismo servidor.
* Cola en memoria. Cualquier miembro puede registrar; los ids deben ser de su Fam, estar conectados y no estar en otro registro. Se emparejan dos Fam distintas con el mismo N, por orden de llegada; crea la sala quien registró primero (03 01).
* Sub 4: se comprueba que la sala existe, es de modo 22 y es suya; se manda 04 01 con la clave guardada en la sala a los demás, y la sala fija los equipos (su Fam 1, la otra 2; 112 a quien ya estaba). Al acabar cuenta como guerra de Fam (`record_war`).
* Sub 6: 06 00 mientras está en cola; 06 01 en cualquier otro caso.
* Cambiar de canal desconecta y vuelve a conectar: una desconexión no cancela nada. Si el creador no manda el sub 4 en 60 s, su Fam sale (05 01 con su cuenta) y la otra vuelve a la cola (08). Un registro cuyo líder lleva 60 s sin conexión sale de la cola.
