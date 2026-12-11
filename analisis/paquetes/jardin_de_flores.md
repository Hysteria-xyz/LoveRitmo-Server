# Jardín de flores (2033 / 2034 / 2035 + 104/105, 198/199): especificación para el servidor
Análisis estático de `client\LoveRitmo.exe`. **R** = leído en el desensamblado (dirección). **I** = inferido.
Scripts en esta carpeta: `d.py` (capstone por rango / `dd` / `s`), `slk2.py` (SYLK con `;;`), `dect.py` (descifra TextTable).
Extractos: `s1.asm` (sub 1), `h2.asm` (subs 7–15 y errores), `r2033.asm`, `h105.asm`, `slot.asm` (UI de maceta), `tload.asm` (carga de GardenItemTable), `items.txt`.
Gestor `[0xd5c840]` = CFlowerGardenInfoMgr. Personaje `[0xd5c640]`: +0x95 Beat, +0x99 corazones, +0x9d cash, +0xa1 bonus cash, +0xd0 puntos (orden de saldos del 105, R 0x467c7b–0x467cbb), +0xa5 cuenta, +0xad exp, +0xb5 nivel (R 0x8535b1–0x8535c9).

## 1. Maceta (60 B en el cable → objeto de 0x5d B)
Copia del sub 1: R 0x5d4a70–0x5d4cc8. Índice de cable → offset del objeto:

| cable | tipo | obj | significado |
|---|---|---|---|
| 0 | u8 | +0x00 | número de maceta = índice en el vector (los subs 2–15 hacen `idx*0x5d` directo, R 0x851db9). Enviar 0..n-1 (I) |
| 1 | u8 | +0x04 | estado de ayuda: **1** creciendo sin ayudante, **2** solicitud de ayudante pendiente, **0** ayudante aceptado / maceta en reposo (R UI 0x680407/0x680540/0x6805ce; subs 9/13/15) |
| 2 | u8 bool | +0x08 | regada = crecimiento iniciado (sub 6 lo pone a 1, sub 7 a 0, R 0x851f05/0x853569) |
| 3 | u32 | +0x09 | SN de la maceta (0 = hueco vacío, R 0x6803d1) |
| 7 | u32 | +0x0d | uid de la maceta en el inventario del jardín (R 0x851dca) |
| 11 | u32 | +0x11 | SN de la semilla (0 = sin semilla, R 0x6803e3) |
| 15 | u32 | +0x15 | uid de la semilla (R 0x851e85) |
| 19 | u32 | +0x19 | cuenta del ayudante (sub 8 escribe mi `+0xa5`, R 0x8533ef) |
| 23 | u8 | +0x1d | nivel de personaje del ayudante (mi `+0xb5`, R 0x853403) |
| 24 | char[20] | +0x21 | nombre del ayudante (R 0x853424) |
| 44 | u16×4 | +0x3d | **crecimiento restante**: días, horas, minutos, segundos (R 0x851d0b, 0x5d40ab) |
| 52 | u16×4 | +0x4d | **tiempo restante hasta pudrirse**: días, h, min, s |

* Temporizadores **relativos**: el cliente resta 1 s por tic a los dos a la vez (R 0x853188–0x85335c, macetas propias `+0x58` y visitadas `+0x7c`). No hay época ni hora de servidor en el jardín; el paquete 16 (hora, enviado con CS 15) no se usa aquí (I).
* Imagen de etapa: restante < 0,5 × `Time_Growth`×60 s → etapa 2, si no etapa 1 (R 0x680364–0x68039d; 0,5 en 0xac9588). Texto `GARDEN_REMAINTIME_*` (días/h/min, "Completo").
* Qué dibuja la maceta (R 0x6803c3–0x68069c; `[slot+0x34]` = jardín propio): SN maceta 0 → hueco "instalar maceta"; semilla 0 → "plantar"; regada 0 → "regar"; crecimiento > 0 → creciendo (estado 1), solicitud (2) o "ayudando" (0); crecimiento 0 y pudrir > 0 → **cosechar**; ambos 0 → **podrida (limpiar)**.
* Visitante: con estado 1 y crecimiento > 0 ve el botón "ayúdame" (color según `byPriceType` de la semilla) salvo que ya sea ayudante de alguna maceta de ese jardín (0x85337b, R 0x680443).
* Huecos desbloqueados por nivel: página p (0–6, R 0x677332) fila 1 = huecos 8p..8p+3 si nivel ≥ 10p, fila 2 = 8p+4..8p+7 si nivel ≥ 10p+5 (R 0x67684f–0x676932). Total **4·(1+⌊nivel/5⌋), máx. 56** (nivel ≥ 65). La página lee `slots[8p+k]` **sin comprobar el tamaño** (R 0x6768c5, 0x676999): **n debe ser ≥ huecos desbloqueados**. Enviar siempre 56 macetas es seguro (I).

### Cabecera del sub 1 (R 0x5d49ba–0x5d4a5f)
`u32 dueño | u8 nivel | u32 exp | u32 SN piel | u8 d | u8 n | n×60 B`. Dueño = mi id → `mgr+0x40..` (nivel +0x44, exp +0x48, piel +0x4c, d +0x50, vector +0x58); si no → `mgr+0x64..` (vector +0x7c) (R 0x85411f). `d` se pinta como `GARDEN_HELPER_COUNT` (R 0x676344–0x67635a): contador de ayudantes (I: ayudas/plazas restantes).

## 2. Tablas
**GardenItemTable.slk** (registro cargado en 0x854b78–0x854d42, R): `iItemSN`(+0xc) · `bType` (+0xce: **garden_skin=0, garden_pot=1, garden_seed=2**, R 0x854e4f–0x854e79) · nombre/fichero/desc · `bSellEnable` · `bPresentEnable` · `byCondition` (+0x8a, vfunc +0x24: Basic=0, Default=1, New=2, Hot=3, SoldOut=4, Plus=5, Sale=6, Discount=7, Time=8, Discount2=9, VIP=10, Limited=11; R 0x854a59–0x854b13) · `byPriceType` (+0x8e, vfunc +0x28: Cash=2 → pago 3, si no pago 2 = Beat, R 0x8524e6) · `strBuyDate` (A|B|C para pieles = día/semana/mes; D = permanente) · `iPrice/_Week/_Month/_infinite/iFixedPrice` · `Heart` · `limit_total/single_quantity` · `limit_level` (+0xb2, nivel de jardín) · `byDay/byMonth/wYear` · **`Time_Growth`** (+0xd2, **minutos**, R 0x680364 ×60) · **`Time_Spoil`** (+0xd6, minutos, I) · `Reward_Cha_exp, Reward_Garden_exp, Reward_Gmoney(Beat), Reward_Couple_exp, Reward_Fam_exp` · lo mismo `Reward_Helper_*` · `Bonus_Basic, Bonus_Helper` (pots: % extra, I) · `Bonus_Random, _ItemType, _ItemSeq, _itemowner` (semillas: objeto aleatorio por correo, I) · `Lord_Resource1–4` (imágenes).
* Pieles (bType 0): SN 1 "básico" (Basic, GMoney 100, no vendible), 2–3 (Beat 5000/15000/45000/180000), 4–5, 64, 65, 70–73, 78, 79, 86, 89, 94, 98, 101 (Cash 600/1200/2400/7200).
* Macetas (1): SN 6–19, 66, 74 por Beat (1300…289000, nivel 1–34, sin bonus); 20–34, 67, 75, 80, 81, 84, 87, 90, 92, 96, 99, 102 por Cash (600–4400) con Bonus_Basic 3–18 / Bonus_Helper 2–22 / Random 0–3.
* Semillas (2): SN 35–48, 68, 76 por Beat; 49–63, 69, 77, 82, 83, 85, 88, 91, 93, 95, 97, 100, 103 por Cash. Ejemplos `SN: crece/pudre min → cha_exp, garden_exp, beat (ayudante: cha, garden, beat)`:
  35: 5/60 → 2,3,4 (1,2,2) · 36: 30/120 → 9,14,18 · 37: 120/480 → 35,53,70 · 41: 360/1440 → 86,129,172 · 48: 480/1920 → 102,153,204 · 49: 180/720 → 59,89,118 · 52: 1440/5760 → 296,444,592 (+Random tipo 15 seq 36) · 82: 1680/6720 → 320,480,0, couple 384 · 103: 2880/11520 → 651,977,0, couple 781. Siempre `Time_Spoil = 4×Time_Growth` salvo SN 35 (12×). Lista completa en `items.txt`.
* **GardenLevel.slk**: nivel 1–65 → exp acumulada: 1:0, 2:500, 3:1500, 4:3000, 5:5000, 6:7500, 7:10500, 8:14000, 9:18000, 10:22500, 15:67500, 20:183000, 25:442000, 30:946000, 35:1749000, 40:2683500, 45:3643000, 50:4638000, 55:5670500, 60:6745500, 65:7870500. Huecos por nivel: no están en la tabla, los fija el código (§1).

## 3. Peticiones 2034 → respuestas 2035 (`01 | sub | …`)
Cada 2034 pone el candado `mgr+0x8a`; **cualquier** 2035 lo quita (R 0x5d566a). Los índices de maceta de las respuestas **no se comprueban** salvo en el sub 13 (R 0x8537c7). Ninguna busca nulos al buscar uid en el inventario del jardín.

| petición (cuerpo tras sub) | quién | respuesta esperada | efecto local (R) |
|---|---|---|---|
| 1 `u32 dueño` | propio/visita | sub 1 (§1) | guarda cabecera y macetas; propio: comprobación de piel (§5) |
| 2 `u8 maceta, u32 uid` (instalar maceta, 0x678549) | propio | sub 2 `u8 maceta, u32 uid` | busca uid (0x853e23, sin nulo) → maceta SN/uid, objeto +0x18=1, `mgr+0x94=0` |
| 3 `u8 maceta` (mover maceta al almacén, menú 0x6813a1) | propio | sub 3 `u8 maceta` | objeto de la maceta +0x18=2, SN/uid maceta = 0 (no toca semilla: rechazar si hay semilla, I) |
| 4 `u8 maceta, u32 uid` (plantar, 0x67f8ab) | propio | sub 4 `u8 maceta, u32 uid` | semilla SN/uid, objeto +0x18=1 (R 0x851e0e) |
| 5 `u8 maceta` ("SEEDRESELL", 0x68141b) | propio | sub 5 `u8 maceta, u32 Beat` | objeto semilla +0x18=2, semilla = 0, Beat = valor (R 0x851e6f) |
| 6 `u8 maceta` (regar, 0x67f906) | propio | sub 6 `u8 maceta, u16×4 crecer, u16×4 pudrir` | estado=1, regada=1, temporizadores (R 0x851eed) |
| 7 `u8 maceta, u8 1` (cosechar 0x67fa48 / limpiar 0x67fab8) | propio | **sub 7** (abajo) | — |
| 8 `u8 flag, u32 dueño visitado (mgr+0x64), u8 maceta` | visita: ayudar (0x67ea27, flag 0; tras pagar corazones flag 1, 0x852f73) · propio: "completar ya" en info de semilla (0x679fe8, flag 0) | visita → **sub 8** `u8 maceta, u32 corazones`; propio → **sub 14** | sub 8: maceta visitada estado=2, ayudante = yo (cuenta, nivel, nombre), corazones (R 0x8533cb) |
| 9 `u8 decisión, u8 maceta` (dueño responde: aceptar 0x67ec31 = 0, rechazar 0x67ec4e = 1) | propio | sub 9 `u8 decisión, u8 maceta` | 0 → estado 0 (ayudante queda); 1 → estado 1 y borra ayudante (R 0x85348a) |
| 10 `u32 uid piel` (0x67855c y automático 0x854196) | propio | sub 10 `u32 uid` | todas las pieles (bType 0) +0x18=2; la del uid +0x18=1 y `mgr+0x4c` = su SN (R 0x851f45, sin nulo en 0x851fad) |

* **Sub 7** `u8 a | u32 exp_personaje | u32 Beat | u32 exp_jardín | u32 x | u32 puntos_amor | u8 maceta | u32 corazones | u8 b` (R 0x5d504d → 0x853512): valores **absolutos**: exp (+0xad) y nivel recalculado (0x813bb8), Beat, `mgr+0x48` exp de jardín (el nivel `mgr+0x44` no cambia, I), corazones. Maceta → estado 0, regada 0, ayudante borrado, temporizadores 0; **no borra SN/uid de semilla** (R 0x853537–0x85358f). `puntos_amor` → notificación NotificationArgFlowerGarden_LovePoint (0xd3f668, I: pantalla de pareja). `b == 1` → mensaje GARDEN_RANDOMREWARD ("revisa tu buzón", R 0x85361e). `a == 1` → eventos de misión 0x501 (valor `x`) y 0x403/0x503 (nivel de jardín) (R 0x85375d; I: a = cosecha real, x = cantidad).
* **Sub 13** (empuje al **dueño**) `u8 maceta, u32 cuenta_ayudante, u8 nivel, char[20] nombre`: mi maceta estado=2 con ese ayudante + mensaje GARDEN_HELPER_REQUEST de ese nombre (R 0x8537ac).
* **Sub 14** (completar ya) `u8 maceta, u16×4 crecer, u16×4 pudrir, u32 corazones` (R 0x851fdd).
* **Sub 15** (empuje al **ayudante**) `u8 decisión, u8 maceta, u32 dueño, 1 B ignorado, char[20] nombre_dueño`: solo si dueño == jardín visitado (`mgr+0x64`, R 0x8538b4): 1 → estado 1 + ayudante borrado + "Lamento… no"; 0 → estado 0 + "¡Gracias por ayudarme!" (R 0x853937–0x853979). El mensaje sale aunque no esté visitando.
* Sub 11 = nada; tras soltar el candado el cliente pide de nuevo **su** jardín (sub 1) (R 0x5d557c → 0x85225c). Sub 12 = nada.
* Errores (`u8 resultado ≠ 1`): 0xfd → GARDEN_RENEWAL + recarga del propio; 0xfc → ídem + recarga del visitado (`mgr+0x90`); 0xfb → HELPER_HEART_SHORTAGE; **0xff `u8 maceta`** → "¿usar 3 corazones?" y, si corazones ≥ 3, reenvía petición 8 con flag 1 para esa maceta (R 0x85308e, 0x852f5a); otro valor (00) → solo suelta el candado.
* Ambigüedad del 8 (I): la petición lleva `mgr+0x64`, que en el jardín propio es el **último dueño visitado** (no se pisa al abrir el propio, R 0x85411f). Distinguir por el último sub 1 pedido en la sesión: si fue el propio → "completar ya" (sub 14); si fue otro → ayudar (sub 8 + sub 13 al dueño).

## 4. Tienda del jardín: 104/105 y 198/199
* Compra 104 (R 0x85243c): `u8 pago (2 Beat, 3 Cash; 4/5 en variantes de cupón/regalo, I) | u8 0x11 | u32 SN | u8 duración (1 día, 2 semana, 3 mes, 4 permanente, I según strBuyDate) | u8 cupón | u32 uid cupón` (12 B, igual que `shop.REQUEST`).
* **El candado lo suelta el 105** (CCommonNetEvent_SC_ITEM_BUY_UpdateInventoryInfo 0x4678c8, todas las salidas llegan a 0x46816d, R), con cualquier resultado. Formato = `shop.RESPONSE` (63 B). Con `resultado 1` y tipo **0x11** (R 0x467e75–0x467fc6): cantidad (u32) 0 → borra el uid del inventario del jardín (0x80a7f8); si no, busca el uid y lo actualiza o crea un objeto nuevo: `+8 uid, +0xc SN, +0x10 u64 caducidad, +0x18 = byte de estado (el u8 tras table_sn; el servidor manda 0 → enviar **2**, I), +0x1c duración, +0x20 cantidad, +0x24 fecha`. Copia los 5 saldos y avisa a la UI. **No hace falta 2033** tras comprar.
* Venta 198 (R 0x8525c9): `u8 tipo (0x11, I) | u32 uid`. Respuesta **199** (NetComponent_FlowerGardenItemSell 0x5d5731, R): `u8 resultado | (si 1) u8 tipo | u32 uid | u32 Beat`; tipo 0x11 → borra el uid; Beat absoluto; suelta el candado (R 0x5d58b3). Resultado ≠ 1 → mensaje de error.

## 5. 2033 dentro de CS_REQ_INVENTORY (15)
* Registro del cliente (R 0x5e8e78–0x5e8f30): 0x10, 0x18, 0x11, 0x12, 0x13, 0x14, 0x15, 0x16, 0x17, 0xbc, 0x5e2, **0x7f1**. Cada receptor se da de baja al recibir el suyo; **solo el 2033 señala el evento 0xd5a0dc** (R 0x5e8b4d; ningún otro de 0x5e7f00–0x5e8f30 lo hace) → es el cierre de la cadena: enviarlo **el último** (I). Fuera de la cadena no hay receptor (I).
* El servidor ya lo hace: `servidor\main.py` líneas 954–961 (`identifier == 15`): 16, 0x18, 0x11, 0x12…0x17, 0xbc, 0x5e2, **0x7f1 = `00`** (último). Ahí hay que cambiar solo el contenido del 0x7f1.
* Registro (R 0x5e89a5–0x5e8b15) = `avatar_inventory.SET_ITEM` (`<IIQBBH5B`, 25 B): `u32 uid | u32 SN | u64 caducidad | u8 estado (+0x18: 1 en uso, 2 libre; constructor = 2, R 0x80a665) | u8 duración (+0x1c) | u16 año, u8 mes, día, hora, min, s (+0x24..0x2a)`. **No hay cantidad**: +0x20 queda 0 (R 0x80a66f) → un registro por unidad (I). El receptor vacía antes el inventario del jardín (0x80b3b5, I). Límite de la UI: 150 (GARDEN_INVENTORY_MAX, I).
* **Abrir el jardín propio** (R 0x854150–0x85418d): si la piel de la cabecera no está (por SN, 0x80b695) en el inventario del jardín → 0x854529 toma la primera fila con `byCondition == 0 (Basic)` y `bType == 0 (piel)` = **SN 1** (I: orden de filas) → suelta el candado → busca SN 1 en el inventario y hace `push [eax+8]` **sin nulo** → cuelgue si falta; si existe, envía sub 10 con su uid. Con `00` el jardín propio **cuelga**. Hace falta: 2033 con la piel básica `01 | uid | 01000000 | 0×8 | 01 04 | 0000 0000000000` (uid único, p. ej. cuenta·1000000+900) y cabecera del sub 1 con piel SN 1 (así no se manda el sub 10 automático).

## 6. Riesgos y diseño mínimo del servidor
**Cuelgues (R):** sub 1 propio con piel ausente y SN 1 ausente (0x85418d); n < huecos desbloqueados (0x6768c5); subs 2/4/10 con uid que no está en el inventario del jardín (0x853e28, 0x851e21, 0x851fad); subs 3/5 con maceta cuyo uid de maceta/semilla no está (0x851dd2, 0x851e8d); cualquier índice ≥ n en subs 2–9, 14, 15 (sin comprobar). Sin respuesta, jardín y tienda quedan mudos (candado).
**Estado por personaje (I):** `nivel, exp, piel_uid, ayudas_restantes`, inventario de jardín (uid, SN, estado, caducidad) en `character_shop_items` con `item_type=17`, y 56 macetas `{maceta_uid, semilla_uid, regada_en, ayudante(cuenta,nivel,nombre), estado}`. Al crear: piel SN 1 (estado 1) en el inventario; sugerido regalar 1 maceta SN 6 instalada en el hueco 0.
**Tiempos (I):** al regar: `fin_crecer = ahora + Time_Growth·60 s`, `fin_pudrir = ahora + Time_Spoil·60 s` (Time_Spoil > Time_Growth en todas las semillas). Al enviar: `max(0, fin − ahora)` en d/h/m/s.
**Reglas (I salvo citas):**
1. Sub 1: cabecera real, piel = SN de la piel en uso (debe estar en el 2033), siempre 56 macetas con índice 0..55; vacías = todo 0 salvo el índice. Ajeno: mismas reglas con sus datos.
2. 104 tipo 0x11: precio por `byPriceType` (Beat/Cash) y duración (`iPrice`/`_Week`/`_Month`/`_infinite`; macetas y semillas = D), exigir `nivel_jardín ≥ limit_level`; responder 105 con tipo 0x11, cantidad 1, estado 2. 198 → 199 con Beat nuevo.
3. Instalar (2) / plantar (4): validar hueco desbloqueado, objeto libre, del tipo correcto (maceta: bType 1; semilla: bType 2, hueco con maceta y sin semilla); marcar en uso; eco del sub. Mover maceta (3): solo sin semilla. Quitar semilla (5): solo si no regada; Beat igual (o reembolso).
4. Regar (6): solo con semilla y no regada; sub 6 con los dos tiempos.
5. Cosechar/limpiar (7): si crecer ≤ 0 < pudrir → recompensa = columnas `Reward_*` de la semilla × (1 + Bonus_Basic% + Bonus_Helper% si estado 0 con ayudante) de la maceta (I); sumar exp de jardín y subir nivel con GardenLevel; sub 7 con `a=1, b=0` y totales nuevos. Si podrida → sub 7 con `a=0` y totales sin cambios. Después borrar la semilla del servidor y mandar **también sub 11** para que el cliente pida el sub 1 y limpie el SN de semilla que el sub 7 no borra (R 0x853537). La semilla seguirá en el inventario del cliente hasta el próximo CS 15 (o 105 tipo 0x11 con cantidad 0 → la borra, R 0x467e8d, pero la otra tienda 0x5e996c también recibe el 105: sin verificar).
6. Ayuda (8 de visitante): si `ayudas_restantes == 0` y flag 0 → `ff <maceta>`; flag 1 → cobrar 3 corazones (`fb` si faltan). Si la maceta está en estado 1 con crecimiento > 0: estado 2 con el ayudante; al visitante sub 8 (corazones); al dueño conectado sub 13. Al aceptar (9, decisión 0): estado 0; dar `Reward_Helper_*` al ayudante al cosechar (correo de exp de jardín, I). Rechazar (1): estado 1. Eco sub 9 al dueño y sub 15 al ayudante conectado.
7. Completar ya (8 en el jardín propio, según el último sub 1): cobrar corazones (cantidad libre, p. ej. 1 por hora restante, I); sub 14 con crecer = 0 y pudrir restante. Sin corazones → `fb`.
8. Piel (10): validar uid de piel propia → sub 10 con ese uid.
9. Cualquier caso no válido → `00` (suelta el candado sin mensaje).
