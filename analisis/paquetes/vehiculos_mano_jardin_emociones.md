# Paquetes 4: 2011/2012 (VEHICLES), 98/99 (DESC_EVENT), 2034/2035 (+2033) (FLOWERGARDEN), 2038/2039 (HANDGRIP)
Análisis estático de `client\LoveRitmo.exe`. **R** = leído en el desensamblado (con dirección). **I** = inferido.
Convenciones de `analisis\modos`: cuerpo desde el cursor 4 (tras la cabecera), little endian.
Scripts en esta carpeta: `regs.py` (todas las parejas `push handler / push id` → `regs.txt`), `cut.sh INI FIN` (extrae un rango de `modo3\full.asm`), `dec4.py` (copia de `tanda3\dec.py`), `slkrows.py` (filas de una SLK). Extractos: `r2012.asm`, `r2035.asm`, `r2039.asm`, `r99.asm`, `s1.asm`, `fg_send.asm`.

## 0. Registro de receptores
* Patrón A (sala `CGameStage_WaitingRoom_Renew`, función de registro 0x546020 = vtable+4): `push handler; push id; mov ecx,edi; call` (R 0x5461e3–0x54620a). **2012 → 0x54322e**, **2039 → 0x53eb31** (y 2025 → 0x53c365).
* `CGameStage_Chat_Renew` (0x40f285–0x40f2ed, `call 0x40db5f`): **99 → 0x40cdd3** (R 0x40f2da).
* Patrón B (`NetComponent_*`): `push handler; push this; push id` (R). **2035 → 0x5d4d26** (`NetComponent_FlowerGarden`, R 0x5d5711). **2033 → 0x5e8945** (`NetComponent_RequestInventory`, R 0x5e8f23), registrado junto a 0x18, 0x11–0x17, 0xbc y 0x5e2: forma parte de la respuesta a **CS_REQ_INVENTORY**. El receptor se da de baja al recibirlo (R 0x5e8969): un 2033 suelto, fuera de esa cadena, se ignora (I).

## 1. 2011 CS_REQ_VEHICLES → 2012 SC_ANS_VEHICLES (montar juntos / ir de la mano)
### Petición (9 B): `u8 sub | u32 cuentaA | u32 cuentaB`
* Sale del menú contextual de un jugador en la sala de espera. El callback 0x545fd3 (R, registrado en 0x5471fa) recibe `cmd` (+9) y la cuenta del objetivo (+0xd): cmd 1 → 0x533d57, cmd 2 → 0x53c24b, cmd 9 → 0x5451ff, el resto son cambios locales (0x543573) (R).
* **sub 1** (0x533d57, R 0x533dc8–0x533e3f): A = **mi** cuenta (`[[0xd5cae4]+0x18]+0xc → +0xa5`), B = cuenta del objetivo. Solo se envía si el estado del objetivo (`info+0xfd`) es 0 o 7, es decir, si no está enlazado (0x6b93f9, R).
* **sub 2** (0x53c24b, R 0x53c2a9–0x53c335): A = `info+0x101` y B = `info+0x105` del objetivo (la pareja actual). Solo se envía si el estado es 2, 3, 5 o 6 (0x6b93d1). Después llama a 0x53b477(A,B) en local: borra la pareja pendiente de la lista `this+0xb0` (R).
* No hay más subcomandos de 2011 (solo existen dos emisores, R). Ninguno de los dos bloquea la interfaz. Ambos se saltan el envío si `this+0x47 == 1` (salida de la sala, puesto en 0x53e4fe) (R).
* Log: `01 0a000000 0d000000`, la cuenta 10 pide enlazar con la 13 (cuadra con sub 1, R).

### Respuesta 2012 (0x54322e): `u8 sub | u32 A | u32 B` (R 0x54324e–0x54328b)
* Busca los dos jugadores **por cuenta** (0x807288 compara `info+0xa5`, R 0x8072ae).
  - Si faltan los dos, se ignora.
  - **Si falta solo uno, se cuelga**: hace `push [edi+0x10]` o `push [eax+0x10]` con un puntero nulo (R 0x5432ae–0x5432c2). Las dos cuentas tienen que estar en la sala de cada destinatario.
* **Rama "vehículo"**: se toma si el estado de A es 2, o si alguno de los dos lleva equipado un objeto de montura (0x7fcd4d(avatar) ≠ 0: revisa los huecos 0x14, 0xf, 0x21, 8, 0, 0x10, 0x11 y 0xa). Llama a 0x542236(sub,A,B) (R 0x5432cf–0x543386).
  - sub 1: A pasa a estado 2 (conductor, "Master") y B a 3 (pasajero, "Slave"); `+0x109 = 1` (R 0x542531–0x542560).
  - sub 2: ambos vuelven a 0; `+0x109 = 0` (R 0x54248c–0x542528).
  - Los subs 4–8 son estados locales.
* **Rama "pareja"** (ninguno tiene montura):
  - sub 1 → 0x53ea67(A,B,0): crea `NotificationArgWaitingRoomPlayer_DualCouplelink` y la mete en la lista `this+0xc9`. Si A o B ya están en esa lista, no hace nada (0x531cc4, R 0x53ea7c).
  - sub 2 → `…_DualCoupleUnlink` (evento 0xd3f640) + 0x538b71 (la quita de `+0xc9`). Si A soy yo, borra `info+0x10b`/`+0x10f` (R 0x5432f2–0x543366).
  - Con otros subs no hace nada.
* La tabla PARAM es `RideInfoTable.slk` (ItemSN, RideAlways, IsLink, Master_Dummy/Slave_Dummy…; p. ej. los SN 3028–3033 y 3133–3138 tienen IsLink=Yes) (R, descifrada). Decide qué monturas admiten dos jugadores (I).
### Lo mínimo que debe hacer el servidor (I, basado en R)
* Reenviar el cuerpo tal cual, como 2012, a **toda la sala, emisor incluido**. El emisor del sub 1 no aplica nada en local; con el sub 2 solo limpia la lista pendiente. El estado visual lo pone el 2012. Ejemplo: `01 0a000000 0d000000`.
* Antes de enviarlo, comprobar que A y B siguen en la sala. Si no, **no enviar** (cuelgue, R).
* Sin respuesta, el cliente no queda bloqueado: simplemente no ocurre nada.

## 2. 98 CS_DESC_EVENT → 99 SC_DESC_EVENT (línea de texto en el chat)
### Petición: `u8 tipo | u8 len | len bytes de texto` (sin NUL; longitud de la cabecera = len+2)
* **tipo 0** (0x4110f4, al que salta 0x40cbe2): texto descriptivo de una emoción. Sustituye `%M` (mi nombre) y `%T` (el objetivo) en la plantilla y recorta a 120 bytes (0x410b93(…,0x78), R 0x41130d–0x41137f). Es el caso del log `00 1f "larusa Esta enojado con Todos: "`.
* **tipo 1** (R 0x4d7aa1–0x4d7aed): mensaje "RARE_MESSAGE_CONGRATURATION" al combinar y obtener un objeto raro. También tiene un tope de 120 bytes (R 0x4d7a68).
* El emisor no pinta el texto en local: tras enviarlo solo libera memoria (R 0x41139b–0x4113c9).
### Respuesta 99 (0x40cdd3): `u8 len | len bytes` (sin byte de tipo, sin slot ni nombre)
* Copia `len` (≤255) en un búfer de 256 B puesto a cero (R 0x40ce0c–0x40ce44), lo convierte a ancho (0x9a0520) y lo añade a la ventana de chat: `[this+0x21]→0x4109bd → 0x414cfb(texto,1)` (R). No hay índices: **no puede colgar el cliente**.
### Lo mínimo que debe hacer el servidor (I)
* Difundir 99 = `cuerpo98[1:]` (es decir, `len + texto`) a **todos los de la sala/canal del emisor, emisor incluido**. Es una línea de "emote" ya formateada con los nombres. Ejemplo: `1f 6c61727573…3a20`.
* Para el tipo 1, la misma difusión vale (podría ser a todo el servidor, I).
* No hay espera ni bloqueo sin respuesta (R).

## 3. 2034 CS_REQ_FLOWERGARDEN → 2035 SC_ANS_FLOWERGARDEN (+2033): jardín de flores
### Petición: `u8 sub | …` (emisores 0x85204c–0x852ee9, gestor `[0xd5c840]` = CFlowerGardenInfoMgr)
* **Candado**: cada emisor sale si `mgr+0x8a == 1`, y lo pone a 1 al enviar (R, p. ej. 0x852097 y 0x852120). El CS_ITEM_BUY (104) del jardín (0x85243c) y el CS_ITEM_SELL (198) (0x8525c9) usan **el mismo candado**.
* **Solo lo libera un 2035, sea cual sea su contenido** (R 0x5d566a). Sin respuesta, todas las acciones del jardín y de su tienda quedan mudas para siempre en esa sesión.

| sub | cuerpo tras sub | emisor (R) | uso (I salvo nota) |
|---|---|---|---|
| 1 | u32 dueño | 0x85204c y 0x85225c: `[0xd5c6c0]` = mi id (viene del SC_LOGIN, R 0x5db2d5). 0x85214d: `mgr+0x8c`. 0x85234c: `mgr+0x90` | Abrir el jardín (propio o de otro). Logs: `01 01000000`, `01 0d000000` |
| 2 | u8 maceta (`mgr+0x94`), u32 objeto | 0x8526ab (llamado desde 0x678549, CUIContent_FlowerGardenItem) | Instalar una maceta u objeto |
| 3 | u8 maceta | 0x85279e (0x6813a1, junto a "FlowerGardenReward/CleanUp") | Recoger / limpiar |
| 4 | u8 maceta (`+0x94`), u32 objeto | 0x85287b (0x67f8ab, GardenSeed) | Plantar semilla |
| 5 | u8 | 0x85296e | Limpiar |
| 6 | u8 | 0x852a4b | Acción sobre la semilla |
| 7 | u8, u8 | 0x852b28 | — |
| 8 | u8 b, u32 `mgr+0x64`, u8 a | 0x852c1d (0x679fe8 "IMMEDIATELY_COMPLETE", 0x852f73 "HELPER_HEART_USE") | Completar ya / usar corazón de ayudante |
| 9 | u8, u8 | 0x852d1f | Responder a una petición de ayuda |
| 10 | u32 SN de la piel | 0x852e0e (0x67855c y el automático 0x854196) | Cambiar la piel del jardín |

### Respuesta 2035 (0x5d4d26): `u8 resultado | (si resultado = 1) u8 sub | …`
* Resultado ≠ 1:
  - 0xfd o 0xfc → mensaje GARDEN_RENEWAL_ERRMSG y nueva petición del sub 1 propio (R 0x5d553e–0x5d568c);
  - 0xfb → HELPER_HEART_SHORTAGE;
  - 0xff → `u8 código` → 0x85308e;
  - **cualquier otro valor (p. ej. 00): ningún mensaje, solo se libera el candado** (R 0x5d550c → 0x5d560b → 0x5d566a).
* Resultado = 1: sub de 1 a 15 por tabla (0x5d56b6, R).
* **Sub 1** (0x5d4971, R): `u32 dueño | u8 nivel | u32 exp | u32 SN de la piel | u8 d | u8 n | n × maceta`.
  - Nivel y exp se cruzan con `GardenLevel.slk` (nivel 1 = 0 … 39 = 2495000). Los candados de maceta se pintan por nivel (R 0x676852 y 0x676929). La piel se busca en `GardenItemTable` (0x8301a1, R 0x6765b8). `d`: significado desconocido.
  - Maceta (60 B): `u8, u8, u8 (bool), u32×5, u8, char[20], u16×8`.
  - Si el dueño es mi id → se guarda en mi jardín (`mgr+0x40`); si no, en el de visita (`mgr+0x64`) (R 0x85411f).
* Los subs 2–15 tocan **mi** vector de macetas (`mgr+0x58`, paso de 0x5d) **sin comprobar el índice** (R 0x851db9, 0x851e28, 0x851e74, 0x851eff). Buscan el objeto en el inventario del jardín (0x80b6b6) y escriben `[eax+0x18]` **sin comprobar nulo** (R 0x851dd2, 0x851e2b, 0x851e8d).
  - Disposición de los subs: 2 = u8,u32; 3 = u8; 4 = u8,u32; 5 = u8,u32; 6 = u8 + 8×u16; 7 = u8 + 5×u32 + u8 + u32 + u8; 8 = u8,u32; 9 = u8,u8; 10 = u32; 11 = nada (vuelve a pedir el propio); 12 = nada; 13 = u8,u32,u8,char[20]; 14 = u8 + 8×u16 + u32; 15 = u8,u8,u32,(1 B saltado),char[20] (R).
* **Riesgo al abrir el jardín propio** (R 0x854150–0x85418d):
  - Si la piel no está en el inventario del jardín (el que llena el 2033), busca en la tabla una piel básica (0x854529).
  - Si la encuentra, vuelve a buscarla en el inventario y hace `push [eax+8]` **sin comprobar nulo** → cuelgue si tampoco está. Si existe, envía solo un sub 10.
  - Que la piel básica (SN 1, "Basic") cumpla la condición `+0xce == 0` de 0x854529 es I.
### 2033 SC_SEND_INVENTORY_FLOWERGARDEN (0x5e8945): `u8 n | n × 25 B`
* Registro (R 0x5e89a5–0x5e8b15): `u32 uid | u32 SN | u64 (fecha, I) | u8 | u8 | u16 | u8×5`.
* `n = 0` (`00`) es seguro. Al terminar, señala el evento 0xd5a0dc (fin de la cadena de inventario, I).
### Lo mínimo que debe hacer el servidor
* **A cualquier 2034, responder solo al emisor con 2035 = `00`** (1 byte). No hay mensaje, se libera el candado y nada se cuelga (R). La interfaz no recibe datos del jardín, pero deja de quedarse muda.
* Jardín vacío visible (I, más arriesgado):
  1. Durante CS_REQ_INVENTORY, enviar un 2033 con la piel básica: `01 | 01000000 | 01000000 | 0000000000000000 | 00 00 0000 0000000000`.
  2. Responder al sub 1 con `01 01 <dueño pedido u32> 01 00000000 01000000 00 00` (nivel 1, exp 0, piel SN 1, `d = 0`, 0 macetas).
  - Para un jardín ajeno, cualquier piel es segura (rama 0x85419d, R).
* **Nunca** enviar resultado 1 con subs 2–6 o 14 si el cliente no tiene esas macetas (cuelgue, R).

## 4. 2038 CS_REQ_HANDGRIP → 2039 SC_ANS_HANDGRIP (ir de la mano)
### Petición (11 B): `u8 sub | u32 A | u32 B | u16 X`
* **sub 1** (0x57b4dd en `CRndWaitingRoomContent_Default` y 0x582e72 en `…_VIP`, R):
  - Al procesar la notificación DualCouplelink (la crea el 2012 sub 1 de la rama "pareja"), el cliente de **A** envía `01 A B X`, con X = `notif+0x1e` (0 si viene del 2012).
  - El cliente de **B** envía en su lugar un CS_SEND_MOVE (49) con su posición (R 0x57b391–0x57b487).
  - Es un aviso de que la pareja ya está formada (I).
* **sub 2**, soltarse, `02 A B 0000`:
  - 0x5b4b7d (R 0x5b4c49) es llamado desde unos 30 sitios (al moverse, al hacer emociones…) cuando la cuenta implicada soy yo. Suelta el agarre en local (0x5b4f92) antes de cualquier respuesta.
  - 0x57f18d y 0x58a059, al montar la sala: si `info+0x10f == 1` envía `02 <yo> <info+0x10b> 0000` (R 0x57f145–0x57f1dc).
  - Ese indicador se guarda al salir de la sala si yo estaba en pareja (0x53e4c8–0x53e4e4).
  - **Es el caso del log** `02 0c000000 00da5f52 0000`: la cuenta 12 y una pareja guardada que no parece una cuenta (I).
### Respuesta 2039 (0x53eb31): `u8 sub | u32 A | u32 B | u16 X` (R 0x53eb50–0x53eb99)
* **sub 1**: si A y B están en la sala → 0x53ea67(A,B,X): enlace, con la misma protección contra duplicados que antes (R 0x53ebc3–0x53ebdb). Si falta alguno, se ignora (seguro).
* **sub ≠ 1**: DualCoupleUnlink + 0x538b71 (quita de `+0xc9`). Si A soy yo, borra `info+0x10b`/`+0x10f`. No busca jugadores: **siempre es seguro** (R 0x53ebe2–0x53ec48).
* Sin el 2039 sub 2:
  - en el emisor sigue la entrada en `+0xc9`, y 0x531cc4 **bloquea cualquier enlace nuevo** de A o B (R);
  - los demás siguen viendo la pareja de la mano;
  - el emisor vuelve a enviar el sub 2 cada vez que entra en una sala, porque `+0x10f` no se borra.
### Lo mínimo que debe hacer el servidor (I, basado en R)
* **sub 2**: reenviar el cuerpo tal cual, como 2039, a **toda la sala, emisor incluido**. Ejemplo: `02 0c000000 00da5f52 0000`. Es seguro aunque B no exista.
* **sub 1**: basta con no responder, o reenviar `01 A B X` a la sala. Los que ya están enlazados lo ignoran y es seguro si falta un jugador (R).
* No hay tabla de precios del agarre. X se busca en el mapa `[0xd5da94]` (0x81073d, R): probablemente el id de `DualEmotionPopupInfoTable.slk` (columna `uID`) (I).

## 5. Resumen de destinatarios
| Respuesta | A quién | Bytes mínimos |
|---|---|---|
| 2012 | Sala completa (emisor incluido), solo si A y B están presentes | Eco del 2011 |
| 99 | Sala/canal completo (emisor incluido) | `cuerpo98[1:]` |
| 2035 | Solo el emisor | `00` |
| 2033 | Solo el que pidió el inventario (en la cadena CS_REQ_INVENTORY) | `00` |
| 2039 | Sala completa (emisor incluido) | Eco del 2038 (obligatorio en el sub 2) |
