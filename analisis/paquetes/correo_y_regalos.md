# Correo del mensajero (MSN) y regalos: 523–532 y 137–141

Análisis estático de `client\LoveRitmo.exe`. **R** = leído en el desensamblado (con dirección). **I** = inferido.
Implementado en `servidor/juego/mail.py` (MailStore) y en el premio del jardín (`garden.py`, GardenStore.prize).
Cuerpo desde el cursor 4 (tras la cabecera), little endian. Cadenas `char[N]` de ancho fijo, sin NUL obligatorio (el cliente añade un 0 en un búfer de N+1).

## 0. Resumen
* No hay un paquete "pedir lista de correo". 523 y 524 (MEMORENEW) no tienen emisor ni receptor (R: los únicos `0x20b`/`0x20c` del ejecutable son la tabla de nombres 0x6afc11, texturas 0x4b8fc6 y 0x4947c6, y mensajes de Windows 0x6ca2f8). 140 y 141 tampoco tienen emisor (R: `0x8c`/`0x8d` solo aparecen en la tabla de nombres 0x6b208f/0x6b20c1 y en otros usos).
* La lista llega en paquetes **526 sueltos**, un correo por paquete. El receptor 526 es 0x450400 y vive en `CGameStage_Community` (registro en R 0x451b56), siempre activa.
* Un **regalo** es un correo de tipo 3 con un adjunto. Se envía con **527** (no con 104: el 104 no lleva destinatario, son 12 bytes según `shop.py`).
  - Para ver el adjunto, el cliente manda 531 y recibe 532.
  - Para cogerlo, manda **138** y recibe **139**. El 139 lleva el registro de inventario y **el cliente lo añade él solo**.
* 137 confirma un "deseo" ya regalado. No espera respuesta.

## 1. Clases (RTTI, R)
`NetComponent_MsnAddMail` (vt 0xaf862c, envío 0x5db9e0), `_MsnCheckMail` (0xaf8720, 0x5dbd11), `_MsnSubMail` (0xaf8920, 0x5dc65f), `_MsnMailItem` (0xaf8824, 0x5dc573), `_CheckMailItem` (0xaf5a90, 0x5cdf76), `_RequestPresentItem` (0xafcbdc, 0x5f2ddb).
Gestor de correo: `[0xd5c75c]`. Guarda un mapa `u64 id → CMail` en +0x1c. Alta en 0x8168db, marcar leído en 0x8164f8, baja en 0x816925.
Interfaz: `CUIPopupContent_RenewalMailBox`, `_Mail_Read`, `_Mail_Write`, `_Mail_Reply`, `_Mail_Send_Gift*`, `CUIContent_Mail_Read_Gift_*`, `_Mail_Read_Wish_*`, `CGameStage_ShopSendGifts`, `CGameStage_ShopImport`.

## 2. CMail (ctor 0x8162f8, R) y tipos
* Campos:
  - +8/+0xc: id u64.
  - +0x10: tipo.
  - +0x14: estado. Vale 2 por defecto. 2 = no leído (lo cuenta 0x8163ee); 1 = leído (lo pone 0x8164f8).
  - +0x18: remitente.
  - +0x34: segundo nombre.
  - +0x50: título.
  - +0x6c: texto.
  - +0x88: fecha 1.
  - +0x8c: fecha 2.
  - +0x90: días restantes − 1. Se calcula a partir de +0x8c (R 0x450720–0x450739) y se muestra como "%d(d)" (cadena 270).
  - +0x94: tipo de adjunto.
  - +0x98: SN del adjunto.
* Tipos de correo (+0x10):
  - 3 = regalo: la lectura pide 531 (R 0x42cb24) y el buzón lo trata como regalo (R 0x4352e8).
  - 4 = deseo, "Wish" (R 0x42cb29).
  - 9 = mensaje instantáneo guardado: otra pestaña (notas, `CNoteBox [0xd5c860]`). No llega por 526: ver «Buzón de notas» al final.
  - Los demás tipos son carta normal (0x422e1c). `Mail_Write` y `Mail_Reply` envían el tipo **1** (R 0x430f97, 0x42d446).
* El remitente es +0x18: `Read_Wish` lo usa como destinatario del regalo (R 0x427a87–0x427aa7). El segundo nombre debe de ser el destinatario (I).

### Tipo de adjunto en el cable (532, 139, CMail+0x94 y 527.kind)
Fuentes: R 0x5dc18e–0x5dc388 y el icono del buzón (0x42adbe).

0 Beat · 1 Part (ropa) · 7 Acc · 8 General · 9 Set · 10 Heart · 11 NewCouple · 12 NewFam (sin vista: "Request Item Info Failure") · 15 DiscountCoupon · 16 LoveWater · 17 FlowerGarden · 100 Point · 101 Exp · 102 CoupleExp · 103 FlowerGardenExp · 104 FamPoint.
Cualquier otro valor → `CMailItemInfo` base → "Request Item Info Failure" (R 0x42c6d5).
Son los mismos números de tipo de objeto que usa la tienda: 1/7/8/9/0x11 (I).

## 3. 526 SC_MSN_MAIL (servidor → cliente; receptor 0x450400)
Un correo por paquete (R 0x4504ca–0x450714):

```
u64 id | u8 tipo | char[20] remitente | char[20] nombre2 | u8 estado(2 no leído,1 leído)
fecha1: u16 año,u8 mes,u8 día,u8 hora,u8 min,u8 seg
fecha2 (caducidad): mismo formato
char[40] título | u16 len | len bytes texto | u32 tipoAdjunto | u32 SNadjunto
```
* Las fechas pasan a 0x96cfc2 como (año, mes, día, 0, hora, min, seg, 0) (R 0x8161b9). Tienen forma de SYSTEMTIME (I).
* Un id que ya existe se ignora (R 0x8168e9). No hay forma de "actualizar" un correo con 526.
* Si estado = 2, avisa con `[0xd5c5d0]→0x7f7139(0xa)` (R 0x45074b): indicador o sonido de "correo nuevo" (I). **Este es el aviso de correo nuevo**: un 526 enviado en caliente. No existe otro paquete de notificación (R: no hay otros receptores de correo).
* **Riesgo de cuelgue (R)**:
  - El texto se copia sin tope (0x4010ea, R 0x450615–0x450635) en un búfer de pila de 501 bytes (0x4504b8).
  - Con len > 500 se pisan el título y los nombres. Con len > 0x254 se pisa la cookie de pila y el cliente se cierra.
  - El servidor debe recortar a ≤ 500. El cliente nunca escribe más de 200: comprobación 0xc8 en R 0x42eaed y 0x430e9f.
* Sin adjunto: tipoAdjunto y SN a 0. Se dibuja "NoImage" o el icono de Beat (I: elegir 0/0 solo si tipo ≠ 3).

## 4. 527 CS_MSN_ADDMAIL (cliente → servidor) / 528 SC_MSN_ADDMAIL
### Petición (constructor 0x5db9e0, R 0x5dbb59–0x5dbca6)
```
u8 tipo | char[20] remitente | char[20] destinatario (por NOMBRE) | char[40] título | u16 len | len bytes texto
u8 hayAdjunto
  si 1: u8 kind | u32 SN | u8 duración(1..4, como 104) | u8 pago
u8 cupón | u32 uidCupón
```
* Longitud del cuerpo: len + 0x59 sin adjunto, len + 0x60 con adjunto (R 0x5dbb17–0x5dbb45, 0x45b59d).
* Remitente: el cliente pone su propio nombre (`[0xd5c640]+0x29`, R 0x42ebec y 0x45b5f3). **El servidor debe usar el nombre de la conexión**, no este campo.
* Quién lo envía (R):
  - Carta (`Mail_Write` 0x430f97, `Mail_Reply` 0x42d446): tipo 1, sin adjunto (0x5db7cd), título vacío, texto de 1 a 200 bytes.
  - "Regalar" de la tienda (`ShopSendGifts` 0x45db7a): tipo 3, con adjunto y el pago en Beat (2) o Cash (3). Es el mismo cálculo que el 104 (R 0x45b58a). Cupón = (`+0x8a`≠0, `+0x86`).
  - "Pedir" de la tienda (`ShopImport` 0x45b5be): **tipo 4 = deseo**, con adjunto (el objeto deseado), cupón 0. No es un pago (I).
  - Regalar desde un deseo recibido (`Mail_Send_Gift` 0x42ec7c): tipo 3, adjunto (`0x5db79b`), pago 2 o 3. Vale 4 o 5 según la opción de precio 0x81b4a9 (I: variantes de cupón o de puntos).
  - Enviar corazones (`CUIContents_SendHeart` 0x61b482): tipo 3, título "499" ("Sin título"), adjunto kind 10, SN = **cantidad**, duración 1, pago 4.
* Los códigos de pago coinciden con `shop.py`: 2 = Beat, 3 = Cash (R para 2/3; I para 4/5).

### Respuesta 528: `u8 resultado`
Receptores: 0x5db8ee, 0x45ad06, 0x45d063 y 0x430936 (R).

| código | clave (errormsg) | texto |
|---|---|---|
| 1 | MAIL_SEND | "El regalo fue enviado con éxito a %s." |
| 2 | MAIL_NOUSER | "El usuario %s no existe." |
| 3 | MAIL_BLOCK | "No se puede enviar el correa a %s." |
| 4 | MAIL_FULL | "%s Tiene el inbox repleto…" |
| 5 | MAIL_ITEMFAIL | "%s No puede obtener este ítem." |

Con otro valor no se muestra nada (R 0x42e2d8). `MAIL_NOEQUIP` sale en local antes de enviar (R 0x45b50d).
* **Candados (R)**:
  - `ShopSendGifts +0x81`: lo pone el envío (0x45dd4e) y lo comprueba 0x45dacf. Solo lo libera el 528 (0x45d1cb, 0x45d227).
  - `ShopImport +0x69`: igual (0x45b77d, 0x45b53f, 0x45ae3f).
  - **Sin 528, el botón Regalar/Pedir de la tienda no vuelve a enviar.** No hay ningún 528 que limpie el estado de `Mail_Write`: solo queda abierto (I).
* El cliente no descuenta Beat/Cash con el 528 (R: el camino de éxito 0x45d22f no toca el saldo). Tras cobrar, el servidor tiene que mandar **136** al remitente (I).

## 5. 530 CS_MSN_CHECKMAIL: `u64 id` (8 B, R 0x5dbd5d)
* Lo envía `Mail_Read` al abrir un correo con estado 2 (R 0x42caf8).
* En local, marca leído (0x8164f8) sin esperar nada. **No hay respuesta** (R: no registra receptor).

## 6. 529 CS_MSN_SUBMAIL: `u64 id` (8 B, R 0x5dc6ab)
* En local, borra el correo enseguida (0x816925, R 0x5dc70c). **No hay respuesta.**
* Origen: botón eliminar de la lectura ("271" "¿Eliminar email?", R 0x423d4f) y borrado múltiple del buzón (0x431f59).
  - Si es un regalo sin recoger, antes pide 531, y si estado = 2 pregunta "290" ("Es un email que posee un presente adjuntado…", R 0x433a68).
  - El borrado múltiple va encadenado. Si no llega el 532, se para sin borrar (I, R: solo continúa en la retrollamada 0x433a46).

## 7. 531 CS_MSN_MAILITEM: `u64 id` → 532 SC_MSN_MAILITEM
* Lo envía `Mail_Read` para el tipo 3 o 4 (R 0x42cb6c) y el buzón (borrado o recogida).
* Respuesta (receptor 0x5dc0b9, R 0x5dc0f7–0x5dc177):
```
u8 (se salta; ¿resultado?) | u32 idAdjunto | u8 kind | u32 SN_o_cantidad | u8 duración | u64 uidExtra | u8 estadoAdjunto
```
* Correspondencia con `CMailItemInfo`:
  - +0x10 = idAdjunto, +0x14 = kind, +0x1c = SN o cantidad, +0x20 = duración, +0x24 = uidExtra (solo Acc), +0x18 = estado.
  - Estado: 2 = sin recoger, 1 = recogido. R: el buzón 0x433a68 compara con 2; el botón "recoger" 0x4242f8 solo actúa si el estado de la vista es 2 (I: viene de +0x18).
* Uso de SN_o_cantidad:
  - Beat, Heart, Exp, Point…: es la cantidad que se muestra (`%BEAT%`, `%HEART%EA`; I).
  - Part, Acc, Set, General y deseos: es el SN que se busca en las tablas (R 0x427a45).
* Con Acc y uidExtra ≠ 0, busca en `[0xd5c714]` comprobando nulo (R 0x5dc247). Enviar 0.
* La respuesta tiene que referirse al **mismo correo** pedido. El cliente no comprueba el id: asigna a ciegas el que guardó (R 0x5dc20b).
* **Riesgo**: en los deseos (0x427a45) y en la tienda, un SN fuera de tabla se indexa sin comprobar límites (R). Usar SN reales.

## 8. 138 CS_REQ_PRESENTITEM → 139 SC_SEND_PRESENTITEM (recoger el adjunto)
* Petición: `u64 idCorreo | u32 idAdjunto` (12 B, R 0x5f2e1c–0x5f2e5d). Orígenes:
  - Botón "recibir regalo" (getgift_bt) de `Mail_Read_Gift`: usa 532.idAdjunto (R 0x42430a–0x42431c).
  - "Recibir todo" del buzón: idAdjunto = **0** (R 0x433fed). El servidor tiene que localizar el adjunto **por idCorreo**.
* Respuesta 139 (receptor 0x5f2266; otro en `CGameStage_Event` 0x4fb384 cuando esa etapa está activa):

```
u8 resultado
si resultado == 1:
  u8 kind
  kind 0 (Beat), 10 (Heart), 100..104:   u32 x | u32 valor                  (formato corto, R 0x5f258b)
  resto (1,7,8,9,11,15,17…):             u32 uid | u32 SN | u8 equipado | u8 duración | u64 caduca
                                          | u64 extra | u16 año | u8 mes,día,hora,min,seg | u32 cantidad   (37 B)
```
* El formato largo es el mismo registro que el inventario 16/24, en otro orden. Llama a los **mismos** setters que el receptor de inventario 0x5e81ac–0x5e8221 (R):
  - 0x80a8e6 = caduca, 0x80a89e = equipado, 0x778c61 = duración, 0x80a8a8 = cantidad.
  - `extra` = 2.º u64 de Acc (como `purchased` en `ACCESSORY_ITEM`).
* El cliente **mete el objeto en su inventario él mismo** (R):
  - kind 1, 7 y 9: registro en `[0xd5d964]` con 0x809d15 (0x5f2910, 0x5f27e8).
  - kind 8: `[0xd5d968]`; si cantidad = 0, se borra (0x5f25c0–0x5f2733).
  - kind 15: `[0xd5d96c]`.
  - kind 17: `[0xd5d97c]`.
* Formato corto, valor = **nuevo total**, no un incremento (R):
  - 0 → +0x95 (Beat).
  - 10 → +0x99 (corazones).
  - 100 → +0xa1 (bonus cash/puntos según el 136).
  - 101 → +0xad (EXP) y recalcula el nivel en +0xb5.
  - 102 → 0x855f77(0x501, x…) (I: EXP de pareja).
  - 103 y 104: nada.
* **No hace falta reenviar la cadena 15/16 ni el 136** para el objeto recogido (R). El 136 sigue siendo útil para que el saldo cuadre (I).
* Con kind 7, si 0x46a55f(item) es cierto, el cliente envía **243 CS_REQ_RENEWCOUPLE** (`u64 uid+0x2d`, u8 1; R 0x5f2803–0x5f286a). Es un objeto de pareja (I).
* Códigos y textos de la vista (R 0x423e97–0x4241c3):

| código | texto (systemmsg) |
|---|---|
| 1 | 282 "Recibiste un regalo." (+ "283" si General SN 0x22/0x23/0x24/0x44/0x45/0x82; + "284" si es un Acc de pareja) |
| 2 | 285 "Es um ítem que usted no puede obtener." |
| 3 | 286 "El inventario está lleno." |
| 6 | 287 "Es un ítem con plazo de validad." |
| 7 | 288 "Es um ítem com limite de nível." |
| 8 y 19 | 289 "Falla en la obtención del ítem." |
| 10 | DIARY_COUPLE_INFO_NOT_COUPLE |
| otros (0, 4, 5…) | nada |

* Si el resultado es 1, la vista pasa a "recogido" (+0x10 = 1, R 0x423fe5).
* **Riesgo de cuelgue (R)**: con kind 1, 9 y 7 el SN se indexa sin comprobar nulo (`[[0xd5c914][[0xd5c9a8][SN]]]→vt+0x1c`, 0x5f2551; Acc `[0xd5c924][SN-1]`, 0x5f27d2). Con un SN que no existe, el cliente se cierra.
* **Bloqueo (R + I)**:
  - "Recibir todo" muestra la ventana modal `MAIL_RECEIVE_LOADING_MSG` ("Al recibir los artículos adjuntos.", R 0x434297) y pone el flag `+0x2d = 1`.
  - Solo pasa al siguiente correo en la retrollamada del 139 (0x433ba3).
  - **Sin 139 la ventana se queda colgada.** Responder siempre, aunque sea con un código de error.

## 9. 137 CS_CHECK_MAILITEM: `u64 idCorreoDeseo | u32 idAdjunto` (12 B, R 0x5cdfb7–0x5cdff8)
* Solo lo envía `Mail_Send_Gift` abierto desde un **deseo** (`Read_Wish_*` pasa flag = 1, id del correo y 532.idAdjunto; R 0x427a87–0x427ab4, 0x42f4bc). Va justo después de un 528 = 1 (R 0x42e4ce–0x42e510).
* Significado: "ya regalé lo que pedía este deseo" (I). **No espera respuesta** (R: no registra receptor).
* Servidor: marcar el deseo como cumplido y, si se quiere, borrarlo o avisar (I).

## 10. 140 CS_INVENTORY_PRESNTITEM y 141 CS_ROLLBACK_MAILITEM
Sin emisor en este cliente (R, búsqueda negativa de `0x8c`/`0x8d` como identificador de paquete). Servían para pasar el regalo al inventario y para deshacerlo si fallaba (I). El servidor puede ignorarlos.

## 11. Qué envía el cliente sin que lo pida el usuario
* **Al entrar y al abrir el buzón: nada de correo** (R: en la interfaz de correo 0x421000–0x436000 el único envío directo es 2051 en 0x431f43; el constructor del buzón 0x4354b0–0x435541 solo crea componentes). El servidor manda los 526 por su cuenta, tras 500 → 504/505 (I).
* Al **leer**: 530 si no está leído (sin respuesta) y, para tipo 3/4, 531 → espera 532 (sin él la vista queda vacía pero se cierra, I).
* Esperas que bloquean: 528 (botones de la tienda, R), 139 ("recibir todo", R/I), 532 (borrado múltiple con regalos, I).

## 12. Diseño mínimo del servidor (I, basado en R)
### Tablas
```
mail(id INTEGER PK (u64), owner INT, type INT, sender_name BLOB(20), receiver_name BLOB(20),
     title BLOB(40), text BLOB(<=200 entrada; <=500 salida), sent REAL, expires REAL,
     state INT DEFAULT 2, deleted INT DEFAULT 0)
mail_item(mail_id PK→mail, kind INT, sn_or_amount INT, duration INT, extra_uid INT DEFAULT 0,
          state INT DEFAULT 2)       -- 2 sin recoger, 1 recogido; id_adjunto = mail_id
```
### Reglas
1. **Login / 500**: tras 504 y 505, un 526 por cada correo de `owner` (no borrado y sin caducar). Rellenar tipoAdjunto y SN desde `mail_item`, o 0/0.
2. **527 tipo 1** (carta):
   - Validar len ≤ 200; nombre destino → cuenta (`MessengerStore.account_by_name`).
   - Errores: no existe → 2; bloqueado (`is_blocked(dest, yo)`) → 3; buzón lleno (p. ej. 100) → 4.
   - Si va bien: insertar el correo, 528 = 1 al emisor y, si el destino está conectado, `push` 526 (estado 2).
3. **527 tipo 3 con adjunto** (regalo de la tienda):
   - Mismas comprobaciones que el 104: tipo 1/7/8/9, en venta, duración, moneda 2 = Beat o 3 = Cash.
   - Cobrar al emisor y mandarle **136**.
   - Crear `mail_item(kind, SN, duración)` en el correo del destino; 528 = 1; 526 en caliente.
   - kind 10 con pago 4 = corazones: SN = cantidad. Restar corazones al emisor (`transfer` sin abonar todavía).
4. **527 tipo 4** (deseo): crear el correo con `mail_item` sin cobrar; 528 = 1.
5. **530**: estado = 1. **529**: borrar (o `deleted = 1`). Si el adjunto estaba sin recoger, se pierde: el cliente ya avisó con "290".
6. **531**: 532 con `00 | u32 mail_id | kind | sn_o_cantidad | duración | u64 0 | estado`.
   - Si no hay adjunto, contestar igual con kind 0xFF: el cliente muestra "Request Item Info Failure" y no se queda esperando.
7. **138** (por idCorreo; ignorar el u32):
   - Si no es suyo, no existe o ya está recogido → 139 = `08` (texto "289").
   - Si no, crear el objeto en `character_shop_items` (uid nuevo, caducidad según la duración, como en `shop.buy`), marcar estado = 1 y responder 139 = 1 con el registro largo (uid, SN, 0, duración, caduca, 0, fecha, cantidad 1).
   - Beat, corazones y EXP: sumar en la base de datos y enviar el formato corto con el **total nuevo**, más un 136 (opcional).
   - Inventario lleno → 3.
8. **137**: marcar el deseo como cumplido (opcional).
9. **Correo del sistema** (premio del jardín): `sender_name = b"Sistema"`, `type = 3` y `mail_item(kind=1/7/8/9/17, SN real, duración, estado 2)`, sin cobrar. Si el jugador está conectado, push 526. Se recoge con el flujo 531 → 138 → 139 sin código nuevo en el cliente.
10. Siempre: SN existentes en la tabla del kind (si no, el cliente se cierra), texto ≤ 500, nombres ≤ 19 + NUL y fechas válidas.

## Buzón de notas (2051 / 2052)

El 2051 (`CS_REQ_INSTANCE`) no tiene que ver con instancias de juego: es la 4.ª pestaña del buzón, la de los mensajes instantáneos guardados (tipo de correo 9).

* **2051** (único emisor 0x431ea6): `u8 3 | u64 id_nota` (9 B, R 0x431f1b, 0x431d97). Solo desde la pestaña 3 (`[this+0x4d]==3`); en las demás el mismo camino manda 529. Uno por cada nota marcada al pulsar Eliminar (0x433edb → 0x4339c6 → 0x43333c). El cliente no borra nada por su cuenta ni se queda esperando.
* **2052** (receptor 0x4512dd, registrado en `CGameStage_Community` 0x451d87): `u8 sub | u8 resultado`; con resultado ≠ 1 no hace nada.
  * sub 2: alta de una nota, 161 B en total: `u64 id | u32 decoración | char[20] remitente | char[120] texto | u16 año, u8 mes, día, hora, min, seg`. Crea un `CMail` tipo 9 ya leído en `CNoteBox`. Un id repetido se ignora. El cliente nunca la pide: la manda el servidor. Texto y nombre van seguidos en la pila sin NUL forzado: texto ≤ 119 y nombre ≤ 19, rellenando con NUL. La fecha se muestra como días restantes (I: es la caducidad).
  * sub 3: `u64 id`; quita la nota de `CNoteBox` (0x816925) y de la lista de la pestaña (0x432c0e).
* Los ids de nota no deben coincidir con los de una carta: al pulsar una nota también se busca ese id en `CMailBox` (R 0x432039).
* El u32 del 541/543/2052 es la decoración del mensaje (se busca en la tabla `[0xd5c6a4]`, R 0x52fb9f).
* Servidor: cada 541 entregable deja una nota al destinatario (tabla `mail`, tipo 9, sin contar para el límite del buzón ni salir en los 526); se mandan al entrar en el mensajero y al momento si está conectado.
