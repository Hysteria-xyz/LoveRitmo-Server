# Fam nuevo (470/471 CS/SC_GENERIC_GUILD, 2036/2037, 2083/2084): especificación del cliente

Análisis estático de LoveRitmo.exe. Base 0x400000. Desensamblado en modo3\full.asm.
Marcas: **R** = leído en el desensamblado (con dirección). **I** = inferido.
Los cuerpos empiezan después de la cabecera del paquete y van en little endian. `charN` es un búfer fijo de N bytes con NUL.
Implementado en `servidor/juego/fam.py` (subcomandos 470/471 y tablón 2036/2037).

## 0. Mecánica común

- R: cada petición es una clase `Net::Event::NetComponent_*`.
  - OnEvent: arma 470 con el byte de subcomando en el cuerpo +0 y registra un oyente de 471 (`push cb; push this; push 0x1d7`).
  - El callback lee el subcomando. Si no es el suyo, lo ignora: reinicia el cursor y sigue registrado.
  - Si es el suyo: se da de baja (`0x5ee399(0x1d7)`), procesa el cuerpo y dispara `[this+0x2c]` (éxito) o `[this+0x30]` (fallo) con `0xd5a0dc`.
- R: oyentes permanentes de 471:
  - `CommonEvent_SC_GENERIC_GUILD` 0x467259, registrado en 0x465692. Trata los subcomandos 0x12, 0x13, 0x16 y 0x17.
  - `NetComponent_ListenGenericGuild` 0x5d86ed, creado por `CService_GenericGuild` en 0x821507. Trata el subcomando 1 con resultado 3.
- R: tamaño máximo de 470/471: 0x1fa4 = 8100 B (tabla de nombres de paquete en 0x6b417d).
- R: el campo de longitud de la cabecera no siempre cuadra con lo escrito:
  - 0xd declara 8+len, pero escribe 7+len (0x5ef24e).
  - 0xf declara 2, pero escribe 1 (0x5f180d).
  - Por eso el servidor debe interpretar el cuerpo según el subcomando y aceptar ese descuadre.
- Objetos globales:
  - `[0xd5c640]`: mi usuario.
    - R: +0x29 = std::string con el nombre de mi Fam (lo usa 0x5f9b1b).
    - R: +0xa5 = mi id de usuario.
    - R: +0xf9 = u32 relacionado con la Fam (I: nivel de Fam para la tienda VIP y descuentos; se lee en 0x4da5c7).
  - R `[0xd5c6d4]`: información de guild antigua, la que rellena 405 en 0x5e6ebc. Contiene miembros, solicitudes, historial y Fam story (+0xc2/+0xc6/+0xca).
  - R `[0xd5c6d8]`: «mi Fam nueva», la que rellena 471 sub 1. Tiene la misma disposición que el objeto de vista del sub 1 menos 8 bytes.
- R: notificaciones de UI mediante `[0xd94f90]->0x96ac03(nombre, arg)`. Los nombres están en 0xd3f14c…0xd3f1a0 (`NotificationNameDiary_FamInfo_*`).

## 1. Subcomandos 470 que el cliente ENVÍA (todos, R)

Búsqueda completa de `0x1d6` en full.asm: 34 apariciones; sin contar la tabla de nombres y el destructor, quedan 15 emisores.

| sub | Cuerpo 470 | Componente / OnEvent | UI que lo crea (R por llamador del ctor) |
|---|---|---|---|
| 1 | `[1][char20 nombrePersonaje]` | RequestNewFamInfo 0x5f0ee7 | Diary 0x62f67f (pide por el dueño del diario); UpdateMyNewFamInfo 0x5f9b30 (pide por `[0xd5c640]+0x29`, mi personaje) |
| 2 | `[2][u8 opción]` | NewFam_OptionChange 0x5efd3a | CFamOptionPopup 0x663ff8 (I: «Ingreso Disponible») |
| 3 | `[3]` | NewFam_Attend 0x5ef620 | CUIContent_MyFamInfo 0x661169 |
| 4 | `[4]` | NewFam_UpGrade 0x5effb9 | CUIContent_FamInfo 0x65a7ea (FAM_UPGRADE) |
| 6 | `[6]` | NewFam_ViewRecordData 0x5f03ac | CUIContent_MyFamInfo 0x661141 |
| 7 | `[7]` | RequestFamRecord 0x5e5d86 | 0x8d1d39 (escena 3D de partida; I: récord de batalla Fam) |
| 9 | `[9]` | Addmission_State_OK 0x5eea96 | CUIPopupContent_Diary 0x630838, al abrir el Diary |
| 0xa | `[0xa][char20 nombreFam]` | NewFam_Addmission 0x5ee5a3 | CUIContent_UserFamInfo 0x665b79 (unirse) |
| 0xb | `[0xb]` | RequestFamJoinCancel 0x5e5aa0 **y** Addmission_Cancel 0x5ee7e0 | CUIContent_UserFamInfo 0x665b29 / 0x665b51 |
| 0xc | `[0xc]` | Admission_List 0x5eee29 | CUIContent_MyFamInfo 0x66085e |
| 0xd | `[0xd][u32 idUsuario][u8 decisión][u8 len][len bytes de texto]` | Admission_Process 0x5ef1f1 | CUIPopupContent_WaitingJoin 0x669efd (aceptar/rechazar) |
| 0xf | `[0xf]` (cabecera dice 2) | RequestNewFamInventory 0x5f1791 | Diary 0x6308a7, Market 0x47580b, 0x5fe7d6, UpdateMy 0x5f9c88 |
| 0x10 | `[0x10][u32 itemSN][u32 serie]` | NewFam_Change_Skin 0x5ef979 | dentro de NewFamInfoModify 0x5f13af |
| 0x13 | `[0x13][u16 idx historia]` | CFamStoryMgr::SendFamStoryReward 0x8511c3 | Fam story (recompensa) |
| 0x18 | `[0x18]` | RequestGuildRankingHistory 0x5e79a3 | ranking NewRank 0x699e6e |

Detalles por subcomando:
- 0xd:
  - R: decisión 1 = aceptar (FAM_MAIL_JOIN_MSG) y 2 = rechazar (FAM_MAIL_REJECT_MSG), según 0x669692.
  - R: el texto es el cuerpo de un correo ya formateado por el cliente, con `%FAMNAME%`. Tiene como máximo 0x1f4 bytes, pero el campo de longitud es u8.
  - I: el servidor debe tomar `min(len, resto)` y enviar el correo al solicitante.
  - R: se envía un 470 por cada solicitante marcado (bucle en 0x669678).
- 0x10:
  - R: itemSN = item+0xc y serie = item+8 del inventario de Fam (0x5f1396). Son los mismos campos que lee el sub 0xf.
- NewFamInfoModify:
  - R 0x5f1143: lo dispara el botón «guardar» del Diary (I: `NotificationNameDiary_ApplyFamIntroandUrlSave`) y el paso final de UpdateMy.
  - R: envía el **429 antiguo** `[char800 intro]` y el **487 antiguo** `[char100 url]`, y después el 470/0x10.
  - R: escucha los antiguos 431 y 488 (0x5f10e8). No espera respuesta: dispara su éxito en 0x5f13b2.
- R: guardas globales que bloquean la repetición mientras no llega la respuesta. Si están puestas, el botón dispara directamente el «fin»:
  - 0xd59bc2: sub 0xb de Addmission_Cancel.
  - 0xd59bc3: sub 4.
  - 0xd59bc4: sub 1.
  - 0xd59bc5: sub 0xf.
- R: el sub 1 solo se envía si el nombre no está vacío (0x5f0f36). Sin Fam, no hay 470/1 en las transiciones de escena.

## 2. Subcomandos 471 que el cliente PROCESA

Por defecto, «res» es un u8: 1 = éxito.

| sub | Cuerpo 471 | Efecto en el cliente | Receptor |
|---|---|---|---|
| 1 res=1 | `[1][1][DISPOSICIÓN FAM §3]` | crea el objeto de vista `[comp+0x50]`; avisa con UserInfo_Update ×2 (0x5f049b) | R 0x5f0582 |
| 1 res≠1,3 | `[1][x]` | fallo (`[comp+0x30]`); libera 0xd59bc4 | R 0x5f0e03 |
| 1 res=3 | `[1][3][DISPOSICIÓN FAM §3]` | **push**: sobrescribe mi Fam `[0xd5c6d8]` y la lista de miembros de `[0xd5c6d4]` si coincide el número; UserInfo_Update | R 0x5d7e4f (Listen) |
| 2 | `[2][res][si 1: u8 opción]` | `[0xd5c6d4]+0xbd` = opción; UserInfo_Update; Close_FamOption | R 0x5efbe9 |
| 3 | `[3][res][si 1: u32 ignorado][u16 año][u8 mes][u8 día][u8 hora][u8 min]` | mi miembro +0x2a..+0x2f (última asistencia) y +0x30=1; Attend_Result(1), con condiciones de Fam story 0x101/0x102; res≠1: Attend_Result(0) | R 0x5ef38f |
| 4 | `[4][res]` | res=1: `[0xd5c6d4]+0xa5`++ y grado = ese valor (0x839a4f); siempre libera 0xd59bc3; res≠1: **no muestra nada** | R 0x5efe8a |
| 6 | `[6][u8 n] n×{u32; char20 nombre; u16 año; u8 mes; u8 día; u8 resultado}` (29 B; **sin byte res**; comprobado en 0x5f01e8–0x5f0261) | historial; resultado 1 = FAM_RECORD_WIN, 2 = DRAW, 3 = LOSE (0x65b823); Set_Record | R 0x5f0118 |
| 7 | `[7][res][si 1: 6×u32]` | guarda en comp+0x30,+0x38,+0x40,+0x34,+0x3c,+0x44 (I: récord de batalla) | R 0x5e5bf0 |
| 9 | `[9][u8 estado][char20 nombreFam]` | `[0xd5c6d8]+0x9a` = estado; +5 = nombre. Estado 1 = solicitud pendiente (0x664b8d → FAM_CANCEL_AND_ADMISSION) | R 0x5ee93f |
| 0xa | `[0xa][res][si 1: char20]` | 1: Admission_Confirm (FAM_ADMISSION_CONFIRM); si no, JoinUserError(res) | R 0x5ee400 |
| 0xb | `[0xb]` | JoinCancel: Request_Addmission (continúa con unirse a otra Fam); Addmission_Cancel: libera 0xd59bc2 | R 0x5e5991 / 0x5ee6ec |
| 0xc | `[0xc][res][si 1: u8 n, n×{u32 idUsuario; u8 x; char20 apodo}]` | vacía y rellena la lista de solicitudes (+0xc, +0x25, +0x10); n>0: Admission_List_New(1) | R 0x5eebd8 |
| 0xd | `[0xd][res][si 1: u32 ignorado]` | 1: vacía la lista (0x81d24d) y Admission_List_New(2) para recargar; si no, FamAddmissionProcess_Error | R 0x5ef05d |
| 0xf | `[0xf][res][u8 n][n×ITEM 29 B]` | **paginado**: con n>0 **sigue escuchando**; termina con n=0 (éxito) o res≠1 (fallo); libera 0xd59bc5 | R 0x5f145f |
| 0x10 | `[0x10][res][si 1: u32 ignorado]` | nada visible | R 0x5ef868 |
| 0x12/0x13 | `[s][res][si 1: u16 idx][u16 ignorado][u32 progreso]` | `[0xd5c6d4]` +0xc2 = idx, +0xc6 = target de famstory (o 0x15 por defecto), +0xca = progreso; res 1 o 2: FamStoryUpdateInfo | R 0x4672db |
| 0x16 | `[0x16]` | `[0xd5c640]+0xf9` = 0 | R 0x4672ca |
| 0x17 | `[0x17][u32 v]` | `[0xd5c640]+0xf9` = v | R 0x4672a1 |
| 0x18 | `[0x18][u8 n] n×{u32 temporada; char20 nombreFam; 6×u32 inicio a,m,d y fin a,m,d}` (48 B) | ganadores de la Batalla Fam: «%d» y «%d.%d.%d ~ %d.%d.%d», imagen `fambattle_winner_info_list%d.png` según la paridad de la temporada (0x61a26b, 0x68bda4) | R 0x5e76e5 |

Detalles:
- ITEM del sub 0xf (R 0x5f14f1):
  - `u32 serie(+8)`
  - `u32 itemSN(+0xc)`
  - `u64(+0x10)` (I: caducidad)
  - `u8(+0x18)`
  - `u8(+0x1c)`
  - `u32(+0x20)`
  - `u16(+0x24)`
  - `5×u8(+0x26..+0x2a)`
  - Se añade al gestor `[0xd5d978]` en 0x80b601.
- Códigos de 0xa (R 0x664df8):
  - 2: FAM_IN_FAM
  - 3: FAM_NOT_FAM
  - 4: FAM_NOT_ADMISSION
  - 5: FAM_OVER_ADMISSON_MEMBER
  - 6 y 7: FAM_OVER_MEMBER
  - Otros: sin mensaje.
- Ventana de mensajes `CUIPopupMiniMsgBox` (eGuildMsgPopup, R 0x66a8bb):
  - 1: FAM_ATTEND
  - 2: FAM_ATTEND_ERROR
  - 3: FAM_NOT_MASTER
  - 4: FAM_MAX_MEMBER_OVER
  - 5: FAM_ADDMIN_CHANGE
  - 6: FAM_NOT_AUTHORITY
  - 7: FAM_JOIN_PROCESS_FAIL
  - I: Attend_Result(1/0) produce los tipos 1 y 2; ProcessError produce el 7.
- Subcomandos 471 que **nadie** trata: 0, 5, 8, 0xe, 0x11, 0x14, 0x15 y ≥0x19. R: se ignoran sin efectos (oyentes por subcomando y switch de 0x467286).

## 3. DISPOSICIÓN FAM (471 sub 1, res 1 o 3)

R: mismo orden en 0x5f0582 (vista; «v» = desplazamiento en la vista, en el objeto creado en comp+0x50) y 0x5d7e4f (mi Fam; «m» = desplazamiento en `[0xd5c6d8]`, que es v-8).

| off cuerpo | tipo | v / m | Significado |
|---|---|---|---|
| 0 | u8 | | sub = 1 |
| 1 | u8 | | res: 1 = respuesta, 3 = push; otro = no existe |
| 2 | u32 | +9 / +1 | I: id o índice interno |
| 6 | char20 | +0xd / +5 | nombre de la Fam (R: se compara con [0xd5c640]+0x29 en 0x5f0c03) |
| 26 | u32 | +0x29 / +0x21 | **id de Fam** (R: lo envía 492 en 0x5e6abf) |
| 30 | u32 | +0x2d / +0x25 | **id de usuario del líder** (R: se compara con mi id en 0x666f63 y 0x668fd4) |
| 34 | char20 | +0x31 / +0x29 | I: nombre del líder |
| 54 | u8 | +0x4d / +0x45 | I |
| 55 | char800 | +0x4e / +0x46 | introducción o aviso (R: la reenvía el 429 en 0x5f11a6) |
| 855 | char100 | +0x6a / +0x62 | URL (R: la reenvía el 487 en 0x5f124c) |
| 955 | u32 | +0x86 / +0x7e | itemSN del **skin** (R: se busca en el inventario de Fam en 0x5f9b7e y 0x5f1350) |
| 959 | u32 | +0x8a / +0x82 | **grado o nivel** (R: 0x839a4f «NewFam Grade = %d») |
| 963 | u32 | +0x8e / +0x86 | I: puntos o EXP de Fam (va en el arg de UserInfo_Update junto al grado, 0x5f04ce) |
| 967 | 4×u32 | +0x92..+0x9e / +0x8a..+0x96 | I (contadores) |
| 983 | u8 | +0xa2 / +0x9a | estado de solicitud (1 = pendiente, R 0x664b87) |
| 984 | u16 | +0xa3 / +0x9b | I |
| 986 | u8 | +0xa5 / +0x9d | I |
| 987 | u8 | +0xa6 / +0x9e | I |
| 988 | 5×char20 | rango[1..5] | nombres de los rangos (R: 0x839809 y 0x839bcd con i=1..5) |
| 1088 | 8×u32 | +0xc8..+0xe4 / +0xc0..+0xdc | I (estadísticas o récord) |
| 1120 | 3×u16 | +0xe8.. / +0xe0,+0xe2,+0xe4 | **marca**: fondo, símbolo, decoración (R: 492 en 0x5e6ad2; tabla fammarktable) |
| 1126 | u8 | +0xb7 / +0xaf | n miembros |
| 1127 | n×38 B | MIEMBRO | |

MIEMBRO (R: 0x5f0a1d y 0x5d8287; objetos de 0x31 B):

| off | tipo | campo en el objeto | Significado |
|---|---|---|---|
| +0 | u32 | +8 | id de usuario |
| +4 | char20 | +0xe | apodo |
| +24 | u8 | +0xd | **género**: 0 = chico (`male.png`), ≠0 = chica (`female.png`, R 0x65e605) |
| +25 | u8 | +0x23 | **rango** 0..5: índice en los nombres de rango. R 0x65e206 **sin comprobación de límites** |
| +26 | u8 | +0x24 (u16) | número mostrado (I: nivel) |
| +27 | u32 | +0x26 | número mostrado (I: puntos aportados) |
| +31 | u16 | +0x2a | año de la última asistencia |
| +33 | u8 | +0x2c | mes |
| +34 | u8 | +0x2d | día |
| +35 | u8 | +0x2e | hora |
| +36 | u8 | +0x2f | minuto |
| +37 | u8 | +0x30 | ==1 se guarda como bool (I: conectado, FamOnOffPlayer_Check) |

- R 0x65ec16: la fecha de asistencia se muestra con el formato `%04d.%02d.%02d %02d:%02d`. Si el año es 0 o 2000, muestra FAM_NO_ATTEND.
- Tamaño total: 1127 + 38·n. Con el máximo de 150 miembros son 6827 B < 8100.

## 4. Mi Fam al iniciar sesión o al cambiar de escena

- R: las NetScenario (p. ej. 0x5fad89, 0x5fb934 y 8 más) crean primero `RequestGuildInfo` (**404/405 antiguos**, 0x5e6b6f) y después `UpdateMyNewFamInfo` (0x5f9c29).
- R: 405 con res 1 rellena `[0xd5c6d4]`. Al final escribe `[0xd5c640]+0xf9` (0x5e7326) y pide el 406 (0x5e73ac).
- R: secuencia de UpdateMy:
  1. 470/1 con el nombre de `[0xd5c640]+0x29`.
  2. Con éxito, 470/0xf.
  3. Comprueba que el inventario de Fam tiene un ítem con SN = skin (+0x86). Si no lo tiene, ejecuta NewFamInfoModify, que envía 429, 487 y 0x10 (0x5f9c1b).
- R: el nombre de mi Fam no lo pone ningún 471: viene de los datos del personaje.
  - Corrección (ver fam_guild.md §7): en el 34 la Fam va en 73 (marca) y 77 (nombre); 133/138 son de otro gestor. Lo más probable es que el nombre llegue con la ficha 554 propia (28 y 32), sin confirmar.
- Para que el cliente muestre «mi Fam», el servidor tiene que dar:
  1. El nombre en los datos del personaje.
  2. 405 res 1 (miembros, nivel antiguo y Fam story).
  3. 471 `[1][1][disposición]`.
  4. 471 `[0xf][1][k][ítems]` seguido de `[0xf][1][0]`, incluyendo un ítem cuyo itemSN sea el skin (I: usar SN 1 «Skin de Fam» básico).
  5. Opcional: 471 0x12 con la Fam story y 0x17 con el nivel para la tienda VIP.
- Sin Fam: nombre vacío, así que no hay 470/1 (R) y 405 responde 2 (ya implementado).

## 5. 2036/2037 CS/SC_GUILD_BOARD (tablón de la Fam en el Diary)

Componente: RequestGuildBoard, envío en 0x5e64c5 y callback en 0x5e6049. UI: CUIContentGuildBoard 0x65d710 y Diary 0x630773.

Peticiones (2036):

| modo | cuerpo 2036 | Notas |
|---|---|---|
| 1 lista | `[1][char20 nombrePersonaje]` | R: antes vacía el gestor `[0xd5c844]`; el Diary envía el dueño del diario (`0x62f67f`) |
| 2 escribir | `[2][char100 texto]` | |
| 3 borrar | `[3][u32 idMensaje]` | |

Respuestas (2037, R):
- `X` es el primer byte.
- `X=1` o `X=2`: página de lista `[X][u8 a][u8 b][u8 n] n×POST`.
  - Si `b` es 0 o 1, primero vacía la lista.
  - La lista termina cuando `a==b` o `b==0`, y entonces dispara éxito(modo).
  - I: `a` = última página y `b` = página actual. Para una sola página: `[1][1][1][n]…` o `[1][0][0][n]…`.
  - I: el modo 2 (escribir) espera una lista nueva como respuesta.
- POST (131 B; comprobado en 0x5e61b7–0x5e629d: u32, char20, u8, char100, u16 y cuatro u8):
  - `u32 id`
  - `char20 autor`
  - `u8` (I)
  - `char100 texto`
  - `u16 año` (se muestra módulo 100)
  - `u8 mes`, `u8 día`, `u8 hora`, `u8 min`
  - Formato `%02d.%02d.%02d %02d:%02d` en 0x5e62d7.
- `X=3`: `[3][u32 idMensaje]` → éxito {modo, id} y actualiza el gestor (0x81c51f).
- `X=4`: fallo → evento de fallo con 1/2/3 según el modo.
  - UI: DIARY_FAMBOARD_INFOREQUEST_FAIL, WRITE_FAIL o DELETE_FAIL.
- `X=0` y `X≥5`: se ignoran y sigue esperando.
- R: indicador de ocupado en +0x34 y **timeout de 5,0 s** (0x5e6361, float en 0xac995c): sin respuesta, se libera solo.
- I: máximo de 100 mensajes (DIARY_FAMBOARD_POPUP_MESSAGE).

## 6. 2083/2084 Fam story (ya conocido)

- R: 2083 = `[u16 idx][u32 valor][u64 famId]` (0x5d3f0d).
- La recompensa va por 470/0x13 `[u16 idx]` y la respuesta por 471/0x13 (§2).
- I: 471/0x12 es el push de estado de la historia, con la misma disposición.

## 7. Bloqueos y riesgos con respuestas ausentes o malformadas

1. **R, riesgo alto:** si falta 471/1, UpdateMy no avanza: la NetScenario espera el éxito o fallo del componente.
   - I: la transición de escena se queda colgada.
   - Además, 0xd59bc4 queda a 1: los siguientes 470/1 fallan al instante (0x5f0f29).
   - Responder siempre `[1][x]`.
2. **R, riesgo alto:** con 471/0xf y n>0 el cliente no termina nunca si no llega el paquete con n=0. Mismo cuelgue que el punto 1.
3. **R, posible fallo:** NewFamInfoModify, si el inventario no tiene el SN del skin, reintenta con SN 1 (0x5f1381) y lee el primer elemento sin comprobar si la lista está vacía (0x5f1393–0x5f1396).
   - I: si la lista está vacía, desreferencia NULL.
   - Se activa en cada transición si la disposición trae un skin que no está en el inventario.
4. R: guardas 0xd59bc2 (0xb), 0xd59bc3 (4) y 0xd59bc5 (0xf) sin respuesta: el botón queda muerto hasta reiniciar el cliente.
   - El 4 con res≠1 no avisa al usuario.
5. R: el destructor de RequestNewFamInventory da de baja 0x1d6 en vez de 0x1d7 (0x5f1444).
   - I: si se destruye esperando respuesta, el oyente 471 queda colgando. Un 471 posterior llamaría a un objeto liberado.
6. R: rango del miembro mayor que 5 → lectura fuera del array de nombres de rango (0x65e20b, sin comprobación).
7. R: n de miembros o de ítems grande → lectura más allá del cuerpo, con el límite de 8100 B. Hay que acotar en el servidor.
8. R: dos componentes escuchan el sub 0xb a la vez (JoinCancel y Addmission_Cancel). I: un solo 471/0xb satisface a ambos.
9. I: para 2037 no hay riesgo, gracias al timeout.

## 8. Tablas PARAM (descifradas en fam2\tab)

- **famleveltable** (20 niveles): Fam_Level, Fam_Point, Fam_BeatBonus, Fam_ExpBonus, Fam_PeopleMax.
  - Fam_Point acumulado: 0, 1000, 5000, 12000, 20000, 35000, 60000, 100000, 150000, 250000, 300000, 360000, 430000, 510000, 610000, 712800, 1622025, 2731725, 4185000, 6566400.
  - Máximo de miembros: 100 en los niveles 1–4, 110, 120, 130, 140, y 150 desde el nivel 9.
  - Bonos: de 0 a 150 %.
  - I: es la tabla de la mejora (sub 4) y del grado.
- **famitemtable** (21): todos son `NEW_FAM_ITEM_SKIN` (tienda de Fam).
  - El SN 1 «Skin de Fam» es básico y cuesta 100.
  - El resto cuesta 400, 800, 1600 o 4800 (semana, mes, permanente) en Cash.
  - I: solo puede comprar el líder (FAM_ONLY_MASTER).
- **famskintable** (21): de GeneralItemSN a imágenes del Diary. DurationTimeList anima los skins de dos fotogramas.
- **fammarktable** (25): fondo, símbolo y decoración. Se corresponde con los 3 u16 de la marca.
- **fambattlereward** (3): Rank_Min/Max, Discount_Rate de 10/10/5 y Parts/Acc.
- **famstory_info** (200): ver spec_eventos A5.
- **guildimagetable** (40): imágenes de la guild antigua.

## 9. Solapamiento con la guild antigua (404–497)

- R: el Diary nuevo (CUIPopupContent_Diary y CUIContent_*FamInfo) usa 470/471 para: ver la Fam, solicitar unirse, cancelar, gestionar solicitudes, asistencia, opción, mejora, historial, ranking, inventario y skin.
- R: el Diary nuevo **sigue usando paquetes antiguos** para:
  - mi info: 404/405, más 406/407;
  - introducción: 429/431;
  - URL: 487/488;
  - marca: 492/493 (CUIPopupContent_GuildEmblem 0x6684f8).
- R: el Market usa los antiguos para los ítems de cambio de Fam: 487, 492, 495 y 489 (0x46b3cd…0x46da4e).
- R: crear, salir, expulsar, disolver, invitar, aceptar invitación y cambiar rango **solo existen en paquetes antiguos**, desde la ventana Community (0x44xxxx).
  - Crear: 408, desde CCreateGuildPopup 0x4551ef.
  - Salir: 418, desde RequestWithDrawGuild_Ok 0x44bd96.
  - Expulsar: 418 (0x44be60).
  - Disolver: 421 (0x44bf22).
  - Invitar: 410 (0x45014e).
  - Aceptar o rechazar invitación: 413 (0x44bb8e / 0x44bcb0).
  - Rango: 423 (0x43dc49).
  - Nombres de nivel: 432.
  - Chat: 437.
- **No existen**:
  - Subcomandos 470 0, 5, 8, 0xe, 0x11, 0x12, 0x14–0x17 y ≥0x19.
  - Lista o búsqueda de Fams: R, no hay ningún emisor. Buscar una Fam = sub 1 con el nombre exacto.
  - Escribir el aviso por 470: el aviso va por 429.
  - Guerra de Fam por 470: va por 2040 quickmatch y por el ranking 232/234.

## 10. Diseño mínimo de servidor (I)

Tablas:
- `fam`:
  - id, nombre (≤20), lider_id, intro (800), url (100)
  - skin_sn (por defecto 1), grado (1..20), puntos, acepta_solicitudes (u8)
  - rangos[5] (char20), marca_bg/sym/deco (u16), creada
- `fam_miembro`: fam_id, user_id, rango (0..5), puntos, ultima_asistencia (año, mes, día, hora, minuto).
- `fam_solicitud`: fam_id, user_id, apodo, fecha. Límite: FAM_OVER_ADMISSON_MEMBER.
- `fam_inventario`: serie, fam_id, item_sn, caducidad. Siempre incluye el SN 1.
- `fam_tablon`: id, fam_id, autor_id, autor (20), texto (100), fecha. Máximo 100 por Fam.
- `fam_historial`: fam_id, rival (20), fecha, resultado (1/2/3).
- `fam_story`: fam_id, idx, progreso.

Respuestas:
- 1: res 1 con la disposición si la Fam existe; si no, `[1][0]`.
  - Tras cualquier cambio, push `[1][3][disposición]` a los miembros conectados.
- 9: `[9][estado][nombreFam]`, con estado 1 si hay solicitud pendiente.
- 0xa: comprobar en este orden y responder 2..7, o 1 si todo está bien:
  - ya está en una Fam;
  - la Fam no existe;
  - la Fam no acepta solicitudes;
  - lista de solicitudes llena;
  - Fam llena.
- 0xb: borrar la solicitud y responder `[0xb]`.
- 0xc: `[0xc][1][n][…]`.
- 0xd:
  - Aceptar: alta en fam_miembro (rango 0), correo al solicitante con el texto recibido, `[0xd][1][u32 0]` y push sub 1 a la Fam.
  - Rechazar: correo y `[0xd][1][0]`.
- 3: una vez al día; responder `[3][1][0][fecha]`. Si ya asistió hoy, `[3][0]`.
- 4: solo el líder y si puntos ≥ Fam_Point(grado+1); responder `[4][1]` y push sub 1.
- 2: responder `[2][1][opción]`.
- 6: `[6][n][…]`.
- 7: `[7][1][6×u32]`.
- 0x18: una temporada por semana ISO (lunes a domingo), gana la Fam con más puntos de guerra (3 por victoria, 1 por empate); solo semanas terminadas, la más reciente primero, máximo 20. `[0x18][0]` si no hay datos.
- 0xf: páginas y terminador `[0xf][1][0]`.
- 0x10: `[0x10][1][u32 0]` y actualizar skin_sn.
- 0x13: Fam story (spec_eventos).
- 0x16/0x17: al salir o entrar en una Fam, y al cambiar de nivel.
- 2036: modo 1 → páginas; modo 2 → guardar y reenviar la lista; modo 3 → `[3][id]`; error → `[4]`.

Destinatarios:
- Respuestas: solo a quien pide.
- Push `[1][3]`: a todos los miembros conectados.
- 0x16/0x17: al afectado.
- Correo: al solicitante.
