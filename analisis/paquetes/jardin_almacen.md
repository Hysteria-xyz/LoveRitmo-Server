# Semilla cosechada que sigue en el almacén: análisis estático
`client\LoveRitmo.exe`. **R** = leído en el desensamblado (dirección). **I** = inferido.

Implementado en `servidor/juego/garden.py` (harvest manda el 199; el sub 5 conserva la semilla).
## 1. Dónde vive el almacén del jardín
* Inventario del jardín = objeto global `[0xd5d97c]` (vtable 0xb6a928) (R 0x80b518):
  `+0xc/+0x10` vector de punteros a objeto (inicio/fin), `+0x18` lista de "en uso" (se rehace con `estado==1`, R 0x80b589),
  `+0x28` mapa uid→objeto, `+0x34` mapa por caducidad. Objeto (0x2b B, ctor 0x80b657): `+8 uid, +0xc SN, +0x10 u64 cad.,
  +0x18 estado (ctor = 2), +0x1c duración, +0x20 cantidad, +0x24.. fecha` (R).
* Funciones (R): añadir 0x80b601 · buscar uid 0x80b6b6 (devuelve 0 si no está) · buscar SN 0x80b695 ·
  **borrar uid 0x80a7f8 (comprueba nulo, R 0x80a80c: borrar un uid que no existe no hace nada)** · vaciar 0x80b3b5 · contar 0x80a94c.
* Quién toca el inventario (todas las refs a `[0xd5d97c]`, R): 2033 (0x5e8973 vacía + 0x5e8b18 añade), 105 tipo 0x11
  (0x467e84 borra si cantidad 0 / 0x467f67 actualiza o crea), 199 común tipo 0x11 (0x46c6b5 borra), 199 del jardín (0x5d57ca borra),
  0x5f2a82/0x5f2b68 (otro paquete de inventario por tipo, cantidad 0 → borra; no identificado), subs 2035 2/3/4/5/10 (solo cambian `+0x18`),
  sub 1 propio (busca la piel, 0x854153) y la UI.
* Cambios de estado en todo el código del jardín (R, búsqueda de `+0x18]` en 0x670000–0x690000 y 0x850000–0x856000):
  sub 2 maceta→1 (0x853e32), sub 3 maceta→2 (0x851dd2), **sub 4 semilla→1 (0x851e2b)**, **sub 5 semilla→2 (0x851e8d)**, sub 10 pieles (0x851f8f).
  **El sub 7 no toca el inventario** (0x5d504d → 0x853512 → nada sobre `[0xd5d97c]`, R 0x853537–0x85373b).

## 2. La lista del almacén (CUIContent_FlowerGardenShopInven, vtable 0xb0a598)
* Se rehace en 0x67d8f0 cuando llega la notificación `[0xd3f660]` (suscrita en 0x67e9c7 → 0x67dd68 → 0x67d8f0 + 0x67d170, R).
* Filtro por objeto (R 0x67da8d–0x67dae7): recorre todos los objetos del inventario; fila de GardenItemTable por SN (0x8301a1);
  **piel (bType 0) siempre se lista; maceta/semilla con `estado == 1` NO se lista**; el resto (estado 2, u otro) sí.
  Un widget por objeto que pasa el filtro (push_back 0x79b01d); el mapa fila→objeto guarda el último de cada SN (0x8365d2) y
  los widgets de un mismo SN apuntan a ese objeto (I: puntero crudo en widget `+0x3c`, R 0x6791a2).
* Contador "GARDEN_INVENTORY_MAX" = "%d / 150" (texto miscmsg 299) con 0x80a94c = **todos** los objetos, también los en uso (R 0x67d9b6–0x67da23).
* Quién envía `[0xd3f660]` (R): sub 3 (0x851df4), sub 4 (0x851e56), sub 5 (0x851ed3), sub 10 (0x851fc2), sub 2 (0x853e85),
  sub 1 (0x8541f2), 105 (0x467fee), 199 común (0x46c6e2), 199 jardín (0x5d5806). **El 2033 no** (I: no aparece en 0x5e8960–0x5e8b34).

## 3. Qué pasa en el cliente en cada acción
| acción | cliente (R) | servidor actual | ¿coincide? |
|---|---|---|---|
| plantar (sub 4 `u8 maceta,u32 uid`) | semilla estado 1 + refresco → **desaparece de la lista**; sigue contando en "%d / 150" | la deja en la BD y en la maceta | sí |
| "Conservar semillas" (sub 5 `u8 maceta,u32 Beat`) | texto GARDEN_POTMENU_SEEDRESELL = **"Conservar semillas"** (miscmsg 281); semilla **estado 2 → vuelve al almacén**, maceta sin semilla, Beat absoluto (R 0x851e6f–0x851ee3) | `drop_seed` **la borra** de `character_shop_items` | **NO**: el cliente la muestra, el servidor no la tiene |
| cosechar/limpiar (sub 7) | resultado, saldos y maceta a 0 **salvo SN/uid de semilla** (R 0x853537–0x85358f); el objeto semilla queda con estado 1 | la borra | no (objeto fantasma) |
| sub 11 (sin cuerpo) | marca recarga (R tabla 0x5d56b6[10] = 0x5d557c); tras soltar el candado llama 0x85225c → **2034 `01 <mi id>`** si la UI está abierta (`mgr+0x2c`) y sin candado; pone candado (R 0x852321) | — | — |
| sub 1 propio | copia cabecera/macetas, refresca slots y lista (R 0x854114–0x8541f8); no toca estados | — | — |
| comprar 104/105 0x11 | crea/actualiza objeto con el estado del paquete y refresca (R 0x467e75–0x467fee) | inserta, estado 2 | sí |
| vender 198/199 0x11 | borra uid, Beat absoluto, refresca, sin mensaje de éxito (R 0x5d57c7–0x5d580c, 0x46c6b5–0x46c6e8) | borra | sí |
| guardar maceta (sub 3) | maceta estado 2 → al almacén (R 0x851dd2) | quita la maceta del hueco, la conserva | sí |

* **Sub 11 no lee nada** (R 0x5d557c: solo `mov [ebp-0xe], bl`); un cuerpo extra se ignora (I). Sub 12 = salto a 0x5d560b (nada).
* Tras el sub 7 el objeto semilla sigue en memoria con estado 1: por el filtro del §2 **no debería listarse** (R) pero
  **sí cuenta en "%d / 150"** (R) hasta el próximo 2033. Si en el juego se ve en la lista, lo más probable es (I):
  (a) el contador, o (b) una semilla devuelta con "Conservar semillas" (sub 5), que el cliente sí lista y el servidor ya borró.
  Ningún código del cliente pone a 2 la semilla cosechada (R §1).

## 4. Por qué no reenviar el 2033
* El receptor del 2033 se da de baja al recibirlo (`push 0x7f1; call 0x5ee399`, R 0x5e8969); fuera de la cadena del CS 15
  no hay receptor (I) → un 2033 suelto se ignora.
* Si llegara: vacía todo el inventario (0x80b3b5 libera cada objeto) y **no** manda `[0xd3f660]` → los widgets del almacén
  (puntero crudo `+0x3c`) quedarían apuntando a objetos liberados con la UI abierta → **riesgo de cuelgue** (I).

## 5. Arreglo mínimo (cosecha)
Mandar **199 de venta de tipo 0x11 con el uid de la semilla** justo después del sub 7 y **antes** del sub 11:
`199: u8 resultado=01 | u8 tipo=0x11 | u32 uid_semilla | u32 Beat_actual` (10 B, `<BBII`, igual que `sell()`), R 0x5d5766–0x5d57dd y 0x46c642–0x46c690.
* Efecto (R): `0x80a7f8(uid)` borra el objeto (sin cuelgue aunque ya no exista), Beat = valor (mandar el mismo Beat que en el sub 7),
  avisos `[0xd3f090]` (saldos) y `[0xd3f660]` (lista y contador), sin mensaje. Lo atienden dos receptores: el común 0x46c60a
  (registrado en 0x475846, I: siempre) y NetComponent_FlowerGardenItemSell 0x5d5731 (creado con el jardín, 0x853f82); el segundo
  borrado no hace nada (R 0x80a80c).
* El 199 del jardín pone `mgr+0x8a = 0` (R 0x5d58b3). Por eso va **antes** del sub 11: el sub 11 hace que el cliente pida el
  sub 1 y ponga el candado; un 199 detrás lo soltaría con la petición pendiente (I: doble 2034, sin cuelgue).
* Orden final: `2035 01 07 <cuerpo>` → `199 01 11 <uid> <Beat>` → `2035 01 0b` → `136`.
  Ejemplo uid 3000005, Beat 12345: `01 11 C5 C6 2D 00 39 30 00 00`.
* La maceta conserva SN/uid de semilla hasta que llega el sub 1 (R 0x853537); entre ambos ningún código de UI busca ese uid
  sin comprobar nulo (refs a `[0xd5d97c]` en 0x67xxxx: 0x678822 piel, 0x6791be/0x67963c con 0x80b3f7 que comprueba nulo, R 0x80b41e).
  Solo las respuestas sub 3/5 lo buscan sin nulo (0x851dd2, 0x851e8d) y el servidor ya no las da para esa maceta (I).
* Alternativa: 105 con resultado 1, tipo 0x11 y cantidad 0 también borra (R 0x467e8d), pero copia los 5 saldos, suelta el
  candado de tienda y tiene más receptores (0x46dd31, 0x8600dc) con posibles mensajes de compra (I): peor opción.

## 6. Arreglo para "Conservar semillas" (sub 5)
* El cliente devuelve la semilla al almacén (estado 2). El servidor **no debe borrarla**: vaciar solo la maceta
  (`seed_uid/seed_sn/tiempos/ayudante = 0`) y dejar la fila en `character_shop_items`; responder `01 05 <maceta> <Beat>` (R 0x851e6f).
  Si se quiere que la semilla se pierda, mandar además el 199 del §5 con su uid (I).
* Recomendable (I): permitirlo solo si no está regada, o reiniciar sus tiempos al volver a plantarla (el servidor ya pone 0 en el sub 4).

## 7. Riesgos
* Cuelgues (R): subs 2/4/10 con uid que el cliente no tiene (0x853e28, 0x851e21, 0x851fad); subs 3/5 si el uid de la maceta/semilla
  no está (0x851dd2, 0x851e8d) — p. ej. no mandar sub 5 de una semilla ya borrada con 199.
* 199 con tipo ≠ 0x11 en el receptor común entra en otros inventarios (tipos 1, 7, 8, 9; R 0x46c68c–0x46c6ac): usar siempre 0x11.
* 199 con resultado ≠ 1 muestra INVEN_NOSELL (R 0x5d583a, 0x46c8c6): no usarlo para borrar.
