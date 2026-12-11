# Venta de objetos (198/199), lista de deseos (123–126) y compra de partes (106/107): análisis estático
`client\LoveRitmo.exe`. **R** = leído en el desensamblado (dirección). **I** = inferido.
Implementado en `servidor/juego/shop.py` (sell, sell_price).

## 0. Tabla de nombres/tamaños de paquetes (0x6af5a0…)
Cada entrada: `[ebp+0x68]=id`, `[ebp+0x6a]=tamaño del cuerpo`, `[ebp+0x6c]=marca` (R, `tbl.py`). `si`=0 (R 0x6af62f).
| id | nombre | tamaño | dirección |
|---|---|---|---|
| 104 / 105 | CS/SC_ITEM_BUY | 12 / 63 (coincide con shop.py) | R 0x6b1733 / 0x6b1768 |
| 106 / 107 | CS/SC_PARTSITEM_BUY | **126 / 435** | R 0x6b179b / 0x6b17ce |
| 123 | CS_REQ_WISHLIST | **0** (sin cuerpo) | R 0x6b1ade |
| 124 | SC_SEND_WISHLIST | **501** | R 0x6b1b0e |
| 125 / 126 | CS_REQ_WISHLISTADD / SUB | **5** | R 0x6b1b41 / 0x6b1b73 |
| 127 / 128 | CS/SC_ITEM_DELETE | 5 / 7 | R 0x6b1bb4 / 0x6b1bea |
| 198 / 199 | CS/SC_ITEM_SELL | 5 / 10 | R 0x6b1e11 / 0x6b1e46 |
(I) el campo `+0x6a` es el tamaño: concuerda en 104, 105, 128, 198 y 199 con lo ya verificado.

## 1. 198 CS_ITEM_SELL para tipos 1, 7, 8, 9

### 1.1 Formato (cliente → servidor)
`198: u8 tipo | u32 uid` (5 B, `<BI>`), igual para todos los tipos. **No hay cantidad** (R 0x46b1b8–0x46b262: longitud 5,
`byte [arg]` y `dword [arg+4]`). El mismo emisor sirve el jardín (0x11). El otro emisor de 198 (0x852635) es el del jardín.
* El emisor pone el **candado de venta** `[0xd59854]+0x83 = 1` antes de enviar (R 0x46b1ed → 0x487c77(1)).
  El único lector del candado es la venta (R: único `call 0x487c84` en 0x46c12f); el único que lo suelta es el 199 (R 0x46c635).

### 1.2 Quién lo envía (interfaz)
* Botón **papelera** `trash_bt_normal` (R 0x4b7a7c, cadena 0xadf2f8) de cada objeto del inventario de la tienda
  (`Market::Inventory`): `CInventoryFashionContentAll/Hair/Accessory/Set/Premium/Rare/Pet` y `CInventoryBalloonContentBase`
  (R: llamadores de 0x4b753d, 0x4c5ee1, 0x4c6bfc, 0x4c9f02, 0x4cabc3, 0x4d2946, 0x4d56e9, 0x4d8a3e, 0x4d956b, 0x4f5a0a).
* El botón llama a 0x4d8710 → evento `[0xd5983c]+0xfc` (R 0x4d871f) → `CGameStage_Market::OnInventoryReSellItem` 0x46c104
  (suscrito en R 0x4750f7). Es el **único** disparo de `+0xfc` (R búsqueda).
* Al aceptar el diálogo: `CErrorMesCallback_ReSellItem` (vtable 0xad7ac8, ctor 0x46aa34: `+8 tipo`, `+0xc uid`, R 0x46aa3a–0x46aa4e)
  → 0x6783c9 → evento `+0x238` (R 0x6783df) → emisor 0x46b1b8 (suscrito en R 0x4752fd). El mismo callback lo usa el jardín.
* **Los objetos generales (tipo 8) no se pueden vender desde la interfaz** (I fuerte): el evento usa `EventArg_EquipItemInfo`
  (objetos de `[0xd5d964]`: ropa/acc/conjunto); los generales viven en `[0xd5d968]`. Además, en 0x46c20f–0x46c21c el tipo 8
  cae en "otro" (`dec; dec; jne`), sin nombre ni precio (R): si llegara, el diálogo diría "0 Beats".

### 1.3 Comprobaciones del cliente antes de enviar (R 0x46c104–0x46c353)
Objeto de inventario (`BaseInvenItemInfo`, ctor 0x80abe8 copia 0x2d B del registro, R 0x80ac07–0x80ac17):
`+8 uid · +0xc SN · +0x10 estado (1 = puesto) · +0x11 duración (0 = básico) · +0x21 tipo`.
1. Si el candado está puesto → no hace nada (R 0x46c12f–0x46c136).
2. `+0x11 == 0` → **INVEN_NORESELL** "No se puede vender los ítems básicos." (R 0x46c141, 0x46c180). Ese byte es la
   **duración** del registro de inventario: en 105 es el 7.º byte (`B` tras `state`, R 0x5e9aa7 → 0x5ea05d → struct+9);
   en la cadena de ropa también (R 0x5e82fd). El servidor ya manda duración 0 en las prendas de creación y del cuerpo
   (`inventory_record(..., duration=0)`) → el cliente no deja venderlas (I, coherente).
3. `+0x10 == 1` → **INVEN_NORESELLEQUIP** "No se puede vender los ítems que están equipados en este momento." (R 0x46c187, 0x46c1c7).
   Es el byte `selected/state` del registro (R 0x5e9a92 → 0x5ea057; 0x5e82e8).
4. Si no: diálogo de texto **systemmsg 332**: "Venderá el ítem [%1$s] obteniendo %2$d Beats. ¿Usted está seguro?"
   (clave "332" en 0xad7d88, R 0x46c2fd; nombre = vfn +8 del dato de tabla, R 0x46c25c; precio = 0x487bbe, R 0x46c276).
* **No se consulta `bSellEnable`** en este camino (R: solo +0x10/+0x11). El 199 con resultado ≠ 1 da INVEN_NOSELL.

### 1.4 Precio que ve el jugador (R 0x487bbe)
```
p = vfn+0x3c (precio PERMANENTE de la tabla)      ; ropa/acc: fila+0x2c (R 0x7fbcd6), conjunto: fila+0x2d (R 0x7fbe3c)
t = vfn+0x28 (byPriceType)                         ; = dato+0x1c = fila+0x1b (ropa/acc, R 0x7fbb22/0x7fbc37), fila+0x1c (conjunto, R 0x7fbd63)
t <  0           → p
t == 0 o 1       → trunc(p * 0.25)                 ; constante 0xacc0d0 = 0.25 (R)
t == 2           → trunc(p * 8.0)                  ; constante 0xac915c = 8.0 (R)
t >= 3           → p
```
* Truncado con `cvttsd2si` (R 0xa35445). Valores del enumerado: **GMoney = 1, GameMoney = 1, Cash = 2, Event = 3** (R 0x7fd261–0x7fd295).
* (I) vfn12..15 = fila+0x20/+0x24/+0x28/+0x2c = iPrice_Day/Week/Month/**Indefinite** (mismo interfaz `CAbstractAvaItemData`
  que la tabla general, donde vfn12..15 son iPrice/Week/Month/infinite; spec de pareja). En `shop-items.json` es `prices[3]`.
* Es decir: **Beat → 25 % del precio permanente; Cash → 8 Beats por cada Cash del precio permanente.** No depende de lo que
  se pagó ni de la duración comprada (R: no lee nada del objeto de inventario salvo SN y tipo).
  Ej.: SN 3 ropa GMoney permanente 198000 → 49500 Beats; SN 2 Cash permanente 10800 → 86400 Beats (I, con el catálogo).

### 1.5 199 SC_ITEM_SELL (servidor → cliente), receptor común 0x46c60a (R)
`u8 resultado | u8 tipo | u32 uid | u32 Beat_total` (10 B, `<BBII>`).
* Al entrar **suelta el candado** siempre (R 0x46c635, `0x487c77(0)`), antes de leer nada.
* `resultado != 1` → solo lee 1 byte y muestra **INVEN_NOSELL** "No se puede vender este ítem." (R 0x46c654, 0x46c8c6).
* `resultado == 1` (R 0x46c65a–0x46c89b):
  | tipo | acción del cliente |
  |---|---|
  | 1 ropa | busca uid en `[0xd5d964]` (0x80a058, **nulo → nada**, R 0x46c821); evento `+0xc0` con el dato de tabla; borra (0x809a50) |
  | 7 acc | busca (0x80a09a, nulo comprobado R 0x46c762); limpia registros asociados (0x48e273/evento `+0x1f4`, `[0xd5c790]` con `+0x25/+0x29`), evento `+0xc4`; borra (0x80993c) |
  | 8 general | `[0xd5d968]`→0x80938f: borra **la entrada entera** sin mirar cantidad (nulo comprobado R 0x8093a5) |
  | 9 conjunto | busca (0x80a010, nulo R 0x46c700); evento `+0xc8`; borra (0x8099c6) |
  | 0x11 | jardín (ver spec_semilla) |
  | otro | nada |
  Después, para todos: eventos `+0xe8` y `+0x94` (refresco de inventario, R 0x46c85b–0x46c87f), **Beat = valor absoluto**
  en `[0xd5c640]+0x95` (R 0x46c88a) y evento `+0x20` (saldos, R 0x46c895). Sin mensaje de éxito.
* **El cliente borra el objeto y pone el Beat él mismo: no hace falta 128 ni 136** (R). El 136 sirve si también cambian
  otros saldos (I). No mandar 128 además: el 128 (0x46ab46) es otro camino de borrado (I: redundante).
* Si el jardín está creado, `NetComponent_FlowerGardenItemSell` 0x5d5731 también recibe el 199: con tipo ≠ 0x11 solo pone
  el Beat y refresca (R 0x5d57bc–0x5d580c); con resultado ≠ 1 también muestra INVEN_NOSELL (I: posible aviso doble).

### 1.6 Riesgos
* **Sin 199 el candado no se suelta nunca** → la papelera deja de responder el resto de la sesión, sin aviso (R 0x46c136).
  Hoy `main.py:1154` solo atiende el 198 con tipo 0x11: el 198 de tipos 1/7/9 queda sin respuesta (I: bloqueo).
* uid desconocido: sin cuelgue (todas las búsquedas comprueban nulo, R arriba), pero el Beat se aplica igual.
* Vender un objeto puesto: el cliente lo impide con `+0x10`, pero si el servidor lo aceptara el cliente lo quitaría del
  inventario sin quitárselo al avatar (I: estado incoherente; tipo 7 sí limpia parte de lo asociado). El servidor debe rechazarlo.
* Tipo 8 con varias unidades: el 199 borra la entrada completa (R 0x80938f) → no usar 199 para restar cantidad.

## 2. Lista de deseos 123 / 124 / 125 / 126
* **Este cliente no la usa.** No hay emisor de 123/125/126 (R: los únicos `mov word [..], 0x7b/0x7d/0x7e` son la tabla del §0;
  ninguno con el patrón de construcción `[ebp-0x201c]/[ebp-0x2011]`) ni receptor de 124 (R: ningún `push manejador; push 0x7c`;
  regs.txt tampoco lo tiene). Las cadenas `[CS_REQ_WISHLIST]`… (0xb0fdc8…) son solo nombres de depuración (R 0x6b1ac4).
* El botón "deseo" de la tienda (`CShopItemWishButton`, `CBtnCallback_Wish` 0x49f83e → 0x4b59ee → evento `+0x6c`)
  llama a `CGameStage_Market::OnShopWishItem` 0x46d1c3, que **abre `CGameStage_ShopImport`** ("Pedir", R 0x46d1e3–0x46d200).
  Eso envía el **527 de tipo 4 (correo de deseo)**, ya documentado en `correo\spec_correo.md` (R 0x45b5be).
* Formatos (I, solo por tamaños): 123 vacío; 125/126 = 5 B (I: `u8 tipo, u32 SN`); 124 = 501 B (I: `u8 n + 100 × (u8 tipo, u32 SN)`).
* No se pide al entrar ni al abrir la tienda (R: no hay emisor). **Sin riesgo de bloqueo**: no hay nada esperando respuesta.
  Mandar un 124 no sirve: no tiene receptor (I: se ignora).

## 3. 106 / 107 CS/SC_PARTSITEM_BUY ("Comprar partes")
* **Tampoco se usa.** Sin emisor de 106 (R: solo `mov word [ebp+0x68], 0x6a` en la tabla, 0x6b1785) y sin receptor de 107
  (R: ningún registro con id 0x6b). Tamaños de tabla: 106 = 126 B, 107 = 435 B (R). 126 = 10 × 12 + 6 (I: lista de hasta
  10 compras tipo 104) — sin código que lo confirme.
* La tienda compra todo (ropa, acc, generales, conjuntos, carrito) con **104 → 105** (6 emisores de 104: 0x41deab, 0x5e978e,
  0x667835, 0x686d3f, 0x69d363, 0x8524a6, R). `CUIContent_SlotList_Element::BtnOnItemPartsItem` (0x5aaa2f) no envía nada (R).

## 4. Comportamiento mínimo del servidor (198 de tipos 1/7/9; 8 por si acaso)
Entrada: `len(body) == 5`, `tipo, uid = <BI>`. Respuesta siempre un 199 (para soltar el candado).
1. Buscar `character_shop_items` con `uid, account, item_type = tipo`, sin caducar. Si no existe → `199 <BBII 0,tipo,uid,beat>`.
   Las prendas de creación (`character_clothing_inventory`, uid `cuenta*1000000+2..6`), las del cuerpo (`body_starter_items`)
   y el cuerpo (`character_event_inventory`) **no están** en esa tabla → rechazadas sin regla extra (I).
2. Rechazar (resultado 0) si:
   * está puesto: ropa en `store.equipped(account)` (o en las 5 de creación si no hay conjunto guardado); acc en
     `character_equipment_extra.accessories`; conjunto = `fullset_uid`; general = `body_uid`;
   * es anillo de pareja (`ring_couples`) (I: prudencia);
   * duración 0 (básico) o el catálogo no lo tiene; tipo 8 (la interfaz no lo envía; I).
3. Reembolso = **lo que mostró el cliente**: `e = catalog[f"{tipo}:{sn}"]`; `p = e["prices"][3]`;
   `GMoney → p // 4`; `Cash → p * 8`; otro → `p`. (Alternativa de política: limitarlo a lo pagado `price` de la fila;
   entonces el diálogo no coincidirá.)
4. En una transacción: `DELETE` de la fila y `beat = MIN(2147483647, beat + reembolso)`.
5. Responder `199 <BBII 1, tipo, uid, beat_nuevo>` (+ 136 opcional). No mandar 128.
Ejemplo: tipo 1, uid 3000007, Beat final 60000 → `01 01 C7 C6 2D 00 60 EA 00 00`.

## 5. Qué es inferido
* Que `+0x6a` de la tabla sea el tamaño del cuerpo; formatos de 124/125/126 y 106/107.
* Que vfn15 sea `iPrice_Indefinite` (por el interfaz común); el factor por moneda y la fórmula sí son R.
* Que el tipo 8 nunca llegue a la venta desde la interfaz; el aviso doble con el jardín abierto.
* Efecto de vender por servidor un objeto puesto.
