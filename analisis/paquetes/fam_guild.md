# Fam (guild): paquetes 404–499 del cliente LoveRitmo.exe

Análisis estático. **R** = leído en el desensamblado (con dirección). **I** = inferido.
Implementado en `servidor/juego/fam.py`; la etiqueta de la sala en `servidor/comun/protocol.py` (34, offsets 73 y 77).

- Cuerpos tras la cabecera de 0xd bytes, little endian. `char[N]` = N bytes con relleno NUL.
- Envío: 0x40150f sobre [0xd58d40]. Textos: systemmsg por ID (0x82c351) y errormsg/miscmsg por clave (0x82c176/0x82c438).
- Gestores globales:
  - **CGuildInfo** `[0xd5c6d4]` (ctor 0x81d2e6, 0xe4 B). La interfaz Fam (Diario/MyInfo) lo lee casi siempre (R: 28 accesos en 0x658000–0x65b000).
  - **CFamInfo** `[0xd5c6d8]` (ctor 0x839aa3). Es el «NewFam» (470/471).
- Todos los receptores 405–497 «antiguos» son de **CGameStage_Community** (registro 0x451c44–0x451d54). Esta etapa es persistente y siempre está registrada (R).
  - Excepciones: 438 está en la etapa de chat (0x40f2ed); 490, 493 y 496 están en CGameStage_Market (0x475898–0x4758ba), solo activos con la tienda abierta.
- Identificador de personaje: el mismo en todos los campos «id».
  - Lo comparan 0x81d199 (miembro por id), `[0xd5c640]+0xa5` (mi id) y `[0xd5c6c0]` (id del login, 0x5db2d5) (I: es el player_id del servidor).

## 0. Qué se envía (hdrs.txt + registros)

- R: el cliente **envía** 404, 406, 408, 410, 413, 418, 421, 423, 429, 432, 437, 470, 487, 489, 492 y 495.
- R: el cliente **recibe** 405, 407, 409, 411, 412, 414, 415, 419, 422, 424, 431, 434, 438, 471, 486, 488, 490, 491, 493, 494, 496 y 497.
- R: **no existen** (ni envío ni receptor) 416, 417, 420, 425–428, 430, 433, 435, 436, 439–469, 472–485, 498 y 499.
  - Los inmediatos 0x1a0–0x1f3 que aparecen son números de línea de log (0x96c17f), IDs de texto (0x476985/0x52630c) o la lista 0x464fb9.
  - Ningún 0x1XX se empuja junto a una función de registro, salvo 0x1d7 (471).

## 1. Información y miembros

### 404 CS_REQUEST_GUILDINFO — cuerpo vacío (R)
- Emisores (R):
  - NetComponent_RequestGuildInfo::OnEvent 0x5e7471: paso de carga del lobby; registra 405 → 0x5e6ebc.
  - Tras 409 r=1 (0x44c706).
  - Tras recibir 415 con mi id (0x44e0d6).

### 405 SC_RESULT_GUILDINFO — al que lo pidió
Receptores: 0x4509de (Community, permanente) y 0x5e6ebc (NetComponent, temporal).
- R: ambos leen igual.
- I: los dos se ejecutan, porque el dispatcher es una lista por id y los NetComponent reponen el cursor a 4 (0x5e73e6).
- I: por eso el cliente puede enviar **406 dos veces**. Responde a cada 406.

Primer byte `r` (R 0x450aa2 y 0x5e6f7a):
- **2** = sin Fam: CGuildInfo+0 = 0 y completa el paso de carga (R 0x5e6fa6–0x5e6fb3). Es lo que hace hoy el servidor.
- **Otro valor (≠1, ≠2)**: el NetComponent sale sin completar → **la carga del lobby se queda esperando** (R 0x5e6f89 → 0x5e73e4).
- **1** = con Fam. Cuerpo de 1162 B (máx. registrado 1166 B; R 0x450aca–0x450dfd, 0x6b2cca):

| off | tipo | destino | significado |
|---|---|---|---|
| 0 | u8 | | 1 |
| 1 | u32 | +0xce (como u16) y avatar propio +0xb1 | **marca/emblema** de la Fam (I: 408 envía el id de imagen y 494 escribe el mismo campo, R 0x44b993). **≠0**: el avatar muestra «[Fam]» |
| 5 | char[20] | +0x31 y avatar +0x5d | **nombre de la Fam** (MyInfo lo pinta, R 0x520dd1) |
| 25 | char[20] | +0x4d (0x81d295) | **líder** (0x81d295 pone clase 1 al miembro con ese nombre y clase 5 al líder anterior, R) |
| 45 | char[800] | +0x69 | presentación |
| 845 | char[100] | +0x85 | URL |
| 945 | u32 | +0xa1 | ? |
| 949 | u32 | +0xa5 | **nivel de la Fam** (R: UpGrade hace +1 en 0x5efef1; famleveltable [0xd5c698] en 0x7356c7) |
| 953–969 | 5×u32 | +0xa9…+0xb9 | ? (I: puntos/experiencia; sin lector directo) |
| 973 | u8 | +0xbd | opción (casilla de CFamOptionPopup, R 0x663d0c; 471 sub 2 la cambia, R 0x5efc60) |
| 974 | u16 | +0xbe | ? |
| 976 | u8 | +0xc0 | ? |
| 977 | u8 | +0xc1 | ? |
| 978 | 5×char[20] | +0xd0[i] y CFamInfo (0x81d4bf, 0x839bcd) | nombres de rango, índice 1..5 (`cmp [ebp-0x14], 6`) |
| 1078 | u32 (se usa el u16 bajo) | +0xc2; +0xc6 = famstory[+0xc] o 0x15 | índice de historia Fam (R 0x450d59–0x450d85; ctor: 2 y 1) |
| 1082 | u32 | +0xca | progreso de historia (I; lo lee 0x851319) |
| 1086 | u32 | `[0xd5c640]+0xf9` (mi personaje) | ? (I: mis puntos Fam) |
| 1090 | char[64] | — | se lee y no se guarda (R) |
| 1154 | u64 | — | se lee y no se guarda (R 0x406ed9) |

- Después (R): +0 = 1, notifica a CGuildInfo+0xe0 y **envía 406** (0x450e27 y 0x5e73ac).
  - El NetComponent registra 407 → 0x5e6bc8 y **solo completa su paso de carga al recibir 407** (R 0x5e6e1a–0x5e6e23).
  - **Si llega 405 r=1 sin 407, el lobby se cuelga** (R).
- CGuildInfo+0xe0 lo crea siempre el ctor (R 0x81d3d1): no hay riesgo de puntero nulo.

### 406 CS_REQUEST_GUILDMEMBERLIST — cuerpo vacío (R 0x450e1f)
- **No hay paginado.**

### 407 SC_RESULT_GUILDMEMBERLIST — al que lo pidió
- Receptores: 0x44d977 y 0x5e6bc8 (R). Vacían la lista (0x81d271) y la rellenan.
- Formato: `[u8 n]` + n registros de **39 B**, de 0 a 255 (R):

| off | tipo | campo | significado |
|---|---|---|---|
| 0 | u32 | +8 | id del personaje |
| 4 | u8 | +0xc | **estado**: 1 = conectado. R: el contador «conectados» cuenta los ==1 (0x447fe4); el filtro «ver desconectados» lo usa (0x660185). I: 2 = desconectado (ver 486) |
| 5 | u8 | +0xd | **género**: 0 = chico (`male.png`), ≠0 = chica (`female.png`, R 0x65e605) |
| 6 | char[20] | +0xe | nombre |
| 26 | u8 | +0x23 | **clase 1..5** (1 líder, 2 sublíder … 5 miembro; ver §4) |
| 27 | u8 | +0x24 (u16) | I: nivel del personaje (se compara para ordenar, 0x854f41) |
| 28 | u32 | +0x26 | ? |
| 32 | u16 | +0x2a | ? |
| 34–37 | 4×u8 | +0x2c…+0x2f | ? |
| 38 | u8 | +0x30 = (b==1) | bandera «en línea» |

- Tras llenar la lista notifica +0xe0, refresca la interfaz (0x43ce01) y completa la carga (R).

### 415 SC_BROADCAST_JOIN_GUILD — a todos los miembros conectados, también al nuevo (I)
- Receptor: 0x44df3a. Cuerpo de **32 B** (R): `u32 id | u8 estado(+0xc) | u8 (+0xd) | char[20] nombre | u8 clase | u8 (+0x24) | u32 (+0x26)`.
- R: añade el miembro y muestra en el chat el texto 213 «Ingresó un miembro a su Fam».
- R: **si id == mi id, el cliente envía 404** (0x44e0b3–0x44e0e5) y carga la Fam con 405/407.

### 486 SC_NOTIFY_LOGOUT (en realidad, aviso de conexión de un miembro) — a los miembros conectados (I)
- Receptor: 0x451107. Cuerpo (R): `u32 id | u8 estado(+0xc) | u8 (+0x24)`.
- Si el id no es miembro, no hace nada (R 0x45117d).
- Muestra «Acaba de conectarse %s de su fam.» (errormsg MSN_FAM_CONNECT) solo si se cumple todo esto (R 0x4511ca–0x451202):
  - nuevo estado = 1 y estado anterior = 2;
  - han pasado más de 1000 ms desde mi 500 (servicio CConnectionTimeStamp);
  - la opción [0xd5e340] vale 0 o 2.
- Valores: 1 al conectarse y 2 al desconectarse (I).

## 2. Crear, invitar y unirse

### 408 CS_REQUEST_CREATE_GUILD (124 B) — CGameStage_CreateGuild, popup «Ok» 0x454eb4
- Formato (R 0x4551e3–0x455221): `char[20] nombre | char[100] texto | u32 marca`.
  - texto: segunda caja, pasada por 0x81aa49 (I: presentación corta).
  - marca: id de la imagen elegida en CGuildImageSlot (+0x10 → u16 +8).
- Validación local (R): textos de systemmsg por ID.
  - Ya tiene Fam → 229 «Pertenece a esa Fam».
  - Nombre vacío → 226.
  - Malsonante (0x81ac74/0x81ad08) → errormsg GUILD_SLANG.
  - Con espacios (0x81adf0) → 227.
  - Sin marca → 228.
- Cómo se abre: CGameStage_Market::OnGeneralItemContentOpen, tipo de contenido 1 (R 0x46f1ed–0x46f20f).
  - I: es el objeto general **SN 1 «Crear Fam»** (generalitemtable: 2000 GMoney/Beat, eRelavieType=Fam).
  - **El 408 no lleva SN de objeto:** el servidor debe comprobar que el jugador tiene el SN 1 y gastarlo, por ejemplo con 128 (I).
  - R: el cliente borra su servicio CInventoryVariable_UserGuildItem al recibir 409 (0x44c726).

### 409 SC_RESULT_CREATE_GUILD `[u8 r]` — al creador (R 0x44c4f3)
- 1 → 199 «Una Fam fue creada.» y **reenvía 404** (0x44c706). 2 → 200 «nombre ya existe». 3 → 201 «espacios/vulgaridades». 4 → 202 «Falla». Otro → nada.

### 410 CS_REQUEST_INVITE_GUILD — `char[20] nombre del invitado` (R 0x45000f)
- R: requiere tener Fam y que mi clase sea 1 o 2; si no, muestra 192 «sin autoridad».
- R: al enviar, muestra en el chat 191 «Invitación para la familia».
- I: lo usan /invitarfam y el menú de usuario «Invitar a Fam».

### 411 SC_RESULT_INVITE_GUILD `[u8 r][char[20] nombre]` — al que invita (R 0x44db99, chat «Chat»)
- 2 → 203 «Rechazó su invitación». 3 → 204 «Ahora es un miembro». 4 → 205 «sin autoridad». 5 → 206 «límite de integrantes». 6 → 207 «no conectado». 7 → 208 «no puede recibir invitaciones».
- 1 u otro valor → nada (I: 1 = enviada sin error).

### 412 SC_REQUEST_INVITE_GUILD — al invitado
- Receptor: 0x451702. Formato (R): `u32 marca/idFam | char[20] A | char[20] B`.
- Popup (R): texto 209 «%s» con B y texto 210 «invita a %s.» con A.
  - I: A = nombre de la Fam y B = nombre de quien invita.
- **Rechazo automático** (R 0x451784–0x4517c5): hay una ventana «Error» abierta, se está en MainGame o hay bloqueo de invitaciones (CGameInfo_Invite_Block+0x10 > 0).
  - El cliente responde solo con 413 `[7][u32][B]`.
- **Si 0x5c3204(1,2,B) devuelve falso, el cliente descarta la invitación sin responder** (R 0x4517d4–0x4517de).
  - I: filtro de bloqueados u opción de mensajería. Quien invita no recibe nada: hace falta un tiempo de espera en el servidor.

### 413 CS_REQUEST_JOIN_GUILD (25 B) — `u8 resp | u32 (el de 412) | char[20] B`
- R: resp vale 1 = acepta (0x44bb8e), 2 = rechaza (0x44bcb0) o 7 = automático (0x4519fe).

### 414 SC_RESULT_JOIN_GUILD `[u8 r][char[20]]` — al invitado (I)
- Receptor: 0x44f600.
- 2 → 211 «Rechazó la invitación».
- 7 → 212 «no puede recibir invitaciones», solo si tengo Fam y el líder soy yo (R 0x44f65b–0x44f6b1).
- **No hay rama de éxito:** el éxito llega con 415 (R).

## 3. Salir, expulsar y disolver

### 418 CS_REQUEST_KICKOUT_GUILD — `u32 id`
- **Salir:** en el Ok de «¿Desea salir de %s?» (193), envía 418 con `[0xd5c6c0]` (mi id) (R 0x44bd3c).
  - El líder no puede salir: 194 (R 0x44ca40).
- **Expulsar:** envía el id del miembro (R 0x44bdf5).
  - Requisitos (R 0x44cc25): mi clase es 1 o 2 y la clase del objetivo es mayor que la mía; si no, 196.
  - Confirmación: 197.

### 419 SC_RESULT_KICKOUT_GUILD `[u8 r][u32 actor][u32 objetivo]` — r=1 a todos los miembros, incluido el objetivo (I)
Receptor: 0x44e207.
- r=1 (R): quita al miembro (0x81d1ed), pone a 0 el campo +0xb1 del avatar del objetivo en la sala y elige el texto así:
  - actor == yo y objetivo == yo → 214 «Dejó la Fam.», vacía la lista y pone CGuildInfo+0 = 0;
  - actor == yo y objetivo ≠ yo → 215;
  - objetivo == yo → 216 «Usted fue expulsado…», vacía la lista y pone +0 = 0;
  - en otro caso → 217 con el nombre del objetivo.
- r=2 → 218; 3 → 219; 4 → errormsg GUILD_CANNOT_KICKOUT_ON_GAME (clave sin texto en las tablas); 5 → FAM_WITHDRAWAL_IMPOSSIBLE_MSG.
  - I: los códigos 2–5 solo al que lo pidió.

### 421 CS_REQUEST_DISSOLVE_GUILD — vacío (R 0x44bf22)
- R 0x44c7d6: requiere clase 1 (si no, 190) y **como mucho 1 miembro** (si no, 188).
- Confirmación: 189.

### 422 SC_RESULT_DISSOLVE_GUILD `[u8 r]` (R 0x44f76d)
- 1 → 220 «La Fam %s fue disuelta.», vacía la lista, +0 = 0 y +0xb1 = 0 en mi avatar.
- 2 → 221. 4 → GUILD_CANNOT_DISSOLVE_GUILD_ON_GAME (sin texto). 5 → FAM_WITHDRAWAL_IMPOSSIBLE_MSG2. 3/otro → nada.

## 4. Rangos, textos, chat

### 423 CS_REQUEST_CLASS_GUILD (5 B) — `u32 id | u8 nueva clase`
- Emisores: 0x43db76 y 0x43dcc2 (Community) y 0x661969 (CUIPopupContentPopup_FamInfoUser).
- Ascender = clase−1 (R 0x43dc78): mi clase es 1 o 2, la del objetivo es mayor que la mía y la diferencia es mayor que 1.
- Descender = clase+1 (R 0x43ddbc): solo si la clase del objetivo es menor que 5. Por tanto, **clases 1..5**.

### 424 SC_RESULT_CLASS_GUILD — `u32 id | u8 clase`, sin código de resultado (R 0x44b908)
- Comprueba que el miembro exista (nulo comprobado).
- I: a todos los miembros.

### 429 CS_REQUEST_MODIFY_GUILDINTRO — `char[800]`
- Emisores: 0x4427e3 y 0x5f11fb (NewFamInfoModify).
- R: solo copia 101 B en el búfer y envía 800, así que el resto es basura de pila. El servidor debe cortar en el primer NUL (≤100 caracteres).

### 431 SC_BROADCAST_MODIFY_GUILDINTRO — `char[800]` → +0x69 (R 0x450f17). A todos los miembros.

### 432 CS_REQUEST_NAMING_GUILDLEVEL (100 B) — `5×char[20]`
- R 0x442390: un nombre por caja de texto, hasta 10 caracteres, con filtro de palabras.
- I: con un nombre vacío muestra GUILD_LEVEL_NONAME.

### 434 SC_BROADCAST_NAMING_GUILDLEVEL (100 B) — `5×char[20]`, índice 1..5 (R 0x44ba39, 0x6b30c0)
- Escribe en CGuildInfo y en CFamInfo.
- R: el cliente recibe exactamente 100 B (`5×char[20]` para clases 1..5).

### 437 CS_GUILD_CHAT — `u8 len | char[len]`, sin NUL (R 0x416047–0x416088)
- R 0x415f8b: sin Fam muestra 95 y no envía.

### 438 SC_BROADCAST_GUILD_CHAT — `char[20] emisor | u8 len | char[len]` (R 0x40d9cb). A todos los miembros conectados (I).

## 5. Objetos de la tienda: URL, líder, marca y nombre

Los envía CGameStage_Market al usar objetos generales (I: se paga con el objeto; el servidor debe gastarlo): SN 23 «Cambiar el Líder», SN 24 «Cambiar info de Fam», SN 707 «Cambio de sello FAM», SN 709 «Cambio de nombre FAM».

### 487 CS_REQUEST_MODIFY_URL — `char[100]`
- Emisores: 0x442a65, 0x46b3cd (Market) y 0x5f1296.

### 488 SC_BROADCAST_MODIFY_URL — `char[100]` → +0x85 (R 0x450f89). A todos.

### 489 CS_CHANGE_GUILD_MASTER — `u32 id del nuevo líder` (R 0x46da4e)
- Si el nombre no es miembro, muestra 340; transferirse a uno mismo, 351.

### 490 SC_CHANGE_GUILD_MASTER `[u8 r]` — al que lo pidió (R 0x46a894)
- r=1 → `char[20]` y evento de éxito de Market (+0x22c).
- Otro valor → evento de fallo (+0x230). I: textos 356–361 en GeneralItemContent_FamMaster_Transfer.

### 491 SC_BC_CHANGE_GUILD_MASTER — `char[20]` (R 0x44e7ab). A todos.
- 0x81d295: el nuevo líder pasa a clase 1 y el anterior a 5.
- Chat: 223 «El nombre del Líder… cambió a %s».

### 492 CS_CHANGE_GUILD_MARK (10 B) — `u32 marca | u16 a | u16 b | u16 c`
- Market (0x46b47a): marca del argumento, con a = b = c = 0.
- NetComponent_RequestGuildEmblemChange (0x5e6aa6): CFamInfo+0x21 y las tres partes del emblema.

### 493 SC_CHANGE_GUILD_MARK `[u8 r]` — al que lo pidió (R 0x46a7c8 Market y 0x5e688a)
- **r=0** = éxito → `u32 marca | 3×u16`, guardado en CFamInfo +0x21, +0xe0, +0xe2 y +0xe4.
- Otro valor → fallo.

### 494 SC_BC_CHANGE_GUILD_MARK — `u32 marca | 3×u16` (R 0x44b96e). A todos.
- Guarda la marca en CGuildInfo+0xce y a, b, c en CFamInfo +0xe0, +0xe2 y +0xe4.

### 495 CS_CHANGE_GUILD_NAME — `char[20]` (R 0x46b59a)

### 496 SC_CHANGE_GUILD_NAME `[u8 r]` — al que lo pidió (R 0x46b91f)
- 1 → `char[20]` y 322 «…cambiado a %s». 2 → 323 «Ya existe». 3 → 324 «espacios/vulgaridades». 4 → 325 «Falla». 5 → GUILD_CANNOT_CHANGE_NAME_ON_GAME (sin texto). Otro → evento de fallo.

### 497 SC_BC_CHANGE_GUILD_NAME — `char[20]` → +0x31 (R 0x451001). A todos.
- Chat: 222 «El nombre de la Fam cambió a %s».

## 6. 470/471 (NewFam): resumen

470 = `[u8 sub]…`. Subcomandos según el emisor (R):

| sub | Emisor | Cuerpo |
|---|---|---|
| 1 | RequestNewFamInfo | `[1][char20 mi nombre]` |
| 2 | OptionChange | `[2][u8]` |
| 3 | Attend | `[3]` |
| 4 | UpGrade | `[4]` |
| 6 | ViewRecordData | `[6]` |
| 7 | RequestFamRecord | `[7]` |
| 9 | Addmission_State_OK | `[9]` |
| 0xa | Addmission | `[0xa][char20]` |
| 0xb | Addmission_Cancel / FamJoinCancel | `[0xb]` |
| 0xc | Admission_List | `[0xc]` |
| 0xd | Admission_Process | `[0xd][u32][u8][u8][char20]` |
| 0xf | Inventory | `[0xf]` |
| 0x10 | Change_Skin | `[0x10][u32][u32]` |
| 0x13 | CFamStoryMgr 0x85121b | `[0x13][u16]` |
| 0x18 | GuildRankingHistory | `[0x18]` |

- 471 sub 1, 2.º byte = 1 (R 0x5f059a): bloque completo. Es el mismo formato que ListenGenericGuild con `[1][3]` (R 0x5d7e4f):

```
u32 (+1) | char20 nombre (+5) | u32 marca (+0x21) | u32 (+0x25) | char20 líder (+0x29) | u8 (+0x45) |
char800 (+0x46) | char100 url (+0x62) | 7×u32 (el 2.º = nivel → 0x839a4f) | u8 opción (+0x9a) | u16 | u8 | u8 |
6×char20 rangos | 8×u32 (+0xc0..+0xdc) | 3×u16 emblema (+0xe0..e4) | u8 n (+0xaf) |
n × 38 B: u32 id, char20 nombre, u8 (+0xd), u8 clase, u8 (+0x24), u32, u16, 4×u8, u8 en línea
```

- Este bloque rellena CFamInfo y además corrige los miembros de CGuildInfo si el número coincide (R 0x5d8449).
- **No pone CGuildInfo+0**: la Fam del lobby y de MyInfo sigue saliendo de 405 (I por R 0x520da7).
- La respuesta `[1][0]` que da el servidor ahora es suficiente.

## 7. Qué necesita el cliente para «ver su Fam»

- **Lobby/MyInfo, chat /fam y Diario→Fam:** CGuildInfo+0 = 1, es decir, **405 r=1 + 407** (R 0x520da7 y 0x415f8b).
- **Sala (34 SC_BROADCAST_JOIN_ROOM):** `@73 u32` → avatar +0xb1 y `@77 char[20]` → avatar +0x5d (R 0x543afc, 0x543b1b → 0x543d73, 0x543d86).
  - Si +0xb1 ≠ 0, la etiqueta del jugador muestra «[nombre de la Fam]» (R 0x6ed4e2, formato 0xb573a8 «[%s]»).
  - Hoy el servidor pone @73 = 0 y el nombre del **jugador** en @77, así que no se ve ninguna etiqueta.
  - Con Fam: @73 = marca (≠0) y @77 = nombre de la Fam.
  - El `u32 @133` + `char[20] @138` de 34 va a otro gestor, `[0xd5c790]` (R 0x543c8f–0x543cc8): no es la Fam.
- **554 (perfil):** `@28 u32` → +0x27 y `@32 char[20]` → +0x2b (R 0x5e1563). No encontré quién los lee: no está confirmado que sean la Fam (I).

## 8. Diseño mínimo para el servidor (I)

Tablas:
- `fams(id PK, name UNIQUE ≤20, master_id, intro ≤100, url ≤100, mark u32≠0, emblem_a/b/c u16, level u32=1, option u8, rank_names 6×char20)`
- `fam_members(char_id PK, fam_id FK, class 1..5, joined_at)`
- `fam_invites(target_id, fam_id, inviter_id, ts)`

Flujos:
- **Login:** 404 → 405 r=1 (1182 B) o `[2]`; cada 406 → 407 (estado 1 conectado, 2 no); 470 sub 1 → `[1][0]`; 486 `[id][1][nivel]` a los demás (al salir `[id][2][nivel]`).
- **34:** rellenar @73 con la marca y @77 con el nombre de la Fam.
- **408:** validar (sin Fam, nombre libre sin espacios, tiene SN 1) → crear con clase 1, gastar el objeto (128), 409 `[1]`; errores `[2]` nombre usado, `[3]` malsonante, `[4]` otro.
- **410:** validar clase ≤2, objetivo conectado (si no, 411 `[6][nombre]`), sin Fam, límite (si no, `[5]`) → 412 `[marca][nombreFam][invitador]` al objetivo; sin 413 en ~30 s, olvidar.
- **413:** resp 1 → alta clase 5, 415 a todos (incluido el nuevo), 411 `[3][nuevo]` al invitador; resp 2 → 411 `[2][nombre]` y 414 `[2]` al invitado; resp 7 → 411 `[7]`.
- **418:** comprobar permisos (salir: el líder no puede; expulsar: mi clase ≤2 y menor que la del objetivo). Borrar y 419 `[1][actor][objetivo]` a todos, incluido el objetivo.
- **421:** líder y miembros ≤1 → borrar la Fam y 422 `[1]`; si no, `[2]`.
- **423:** validar 1 ≤ clase ≤ 5 y los permisos → guardar y 424 `[id][clase]` a todos.
- **Difusión a todos los miembros conectados:** 429 → 431, 432 → 434, 437 → 438 `[emisor][len][texto]`, 487 → 488.
- **489:** 490 `[1][nombre]` al que lo pidió y 491 `[nombre]` a todos; las clases pasan a 1 y 5.
- **492:** 493 `[0][marca][a][b][c]` al que lo pidió y 494 `[marca][a][b][c]` a todos.
- **495:** 496 `[1][nombre]` al que lo pidió (o `[2]`/`[3]`/`[4]`) y 497 `[nombre]` a todos. Gastar SN 709/707/23 según el caso (I).

**Lo imprescindible para no colgar al cliente:** 405 r ∈ {1, 2}; tras r=1, siempre 407; 471 a cada 470 sub 1; un tiempo de espera para las invitaciones que el cliente descarta.

