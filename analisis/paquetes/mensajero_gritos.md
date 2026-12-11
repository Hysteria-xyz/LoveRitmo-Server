# Mensajero (2): opciones, bloqueo, gritos, pareja MSN, renombrar, visitar y aviso de objeto raro
Análisis estático de `client\LoveRitmo.exe`. **R** = leído en el desensamblado (con dirección). **I** = inferido.
Cuerpo desde el cursor 4 (tras la cabecera), little endian.
Implementado en `servidor/juego/shout.py` (gritos y altavoz) y `servidor/main.py` (social_packet: visitar, 562 → 563).

## 0. ¿Lo envía el cliente? (hdrs.txt + búsqueda de inmediatos en full.asm)
| id | envío | receptor de la respuesta |
|---|---|---|
| 525 CS_MSN_SETOPTION | **no** (R: 0x20d solo aparece como id de control UI 0x4c4e78 y en la tabla de nombres 0x6afc6c) | no hay SC propio (526 es SC_MSN_MAIL) |
| 534 CS_MSN_BLOCKED | **no** (R: solo 0x6afe09) | 535 sí tiene receptor 0x44d6ee (R), pero nadie lo provoca |
| 539 CS_MSN_SHOUT | sí, 0x415e8c (R) | 540 → 0x40d516 (R) |
| 550 CS_MSN_COUPLE | **no** (R: solo 0x6b0137) | 551 → 0x89c28f / 0x8abd02 (R) |
| 556 CS_MSN_RENAME | sí, 0x458cc2 (R) | 557 → 0x5cb0f8 (R); 558 → 0x45078c (R) |
| 560 CS_MSN_CASH_SHOUT | sí, 0x41c493 (R) | 561 → 0x40e004 (R) |
| 562 CS_MSN_VISITUSER | sí, 0x5eb16e (R) | 563 → 0x5eaf19, de un solo uso (R) |
| 2081 CS_REQ_ITEM_NOTYFY_CAST | sí, 0x469841 (R) | 2082 → 0x465c2f (R, registrado con `edi=0x7f9+0x29` en 0x4654b4/0x465718) |
* Las opciones (grito/susurro: 0 todos … 3 nadie) se guardan **solo en el cliente** (tablas 0xd5e32c/0xd5e320, lectores 0x81e254/0x81e260, R). **525 y 534 se pueden ignorar** (no hay emisor).
* **550 no se envía** (R). El 551 lee `u32 id, char[20] nombre, u8` y crea una entrada en la lista global 0xd5db90 (R 0x89c2ad–0x89c347). Es la misma lista que el 561 usa para filtrar por nombre (0x40e118) y que el 558 renombra (0x450800). El servidor no necesita enviarlo (I).
* 535 (legado): `u8 resultado, u32, u8`; casos 1–4 con mensajes de error (R 0x44d712–0x44d78a). El bloqueo actual va por 566/567, que ya está implementado. Ignorar (I).

## 1. 539 CS_MSN_SHOUT → 540 SC_MSN_SHOUT (grito gratuito por el chat)
### Petición
* Emisor 0x415ce7: es la entrada `+0x1c8` de la tabla de modos de chat (0x41889a, R), en la clase del formulario de chat. Comandos `/grito` y `/gritar` (systemmsg 49/50/105, I).
* Cuerpo: `u8 len | char[len] texto` (sin NUL). `len = StringCchLength(texto, 0x100)` (0x410b93), o sea **≤ 255** (R 0x415e2e–0x415ec8).
* Bloqueos solo en el cliente (R):
  * Si la opción de grito es 3 ("nadie"), no envía y muestra systemmsg 94 "No es posible usar el Grito. Configure en Opciones." (0x415d32–0x415d66).
  * **Espera de 120 s**: el temporizador `+0x80` se carga con `+0x84 = 120.0` (0x4210b6, constante 0xace158). Si queda tiempo, muestra errormsg `CHAT_SHOUTFAIL` "(… %d min %d s)" (0x415d7b–0x415e08).
* **No cuesta nada.** No comprueba objetos, corazones ni cash (R: no hay ninguna comprobación en 0x415ce7).
* Tras enviar, solo guarda el texto en el historial de entrada (0x420f37, máximo 20). **No pinta el grito en pantalla** (R).
### Respuesta 540 (receptor `CGameStage_Chat_Renew`, registrado en 0x40f29b, R)
* `char[20] nombre | u8 len | char[len] texto` (R 0x40d595–0x40d5c7; el búfer del texto es de 0x100).
* Filtro 0x5c3204(tipo 0, índice 0, nombre, propio=1) (R 0x5c3204):
  * opción 3: nunca;
  * si el nombre es el mío: siempre;
  * opción 0: todos;
  * opción 1: amigos (0x5c3121);
  * opción 2: amigos u otra lista (0x5c3082).
* Si pasa el filtro: línea "[Grito]" con nombre y texto en el chat (0x410972).
  Si no pasa, el nombre es el mío y la opción es 3: systemmsg 137 (R 0x40d69e–0x40d727).
* **Hay que devolver el 540 también al emisor**: es la única forma de que vea su propio grito (I, por lo anterior).
* No hay códigos de error: un 540 no responde a nada concreto. Sin respuesta el cliente no se bloquea (R: no hay estado de espera).
* Destinatarios: **todos los jugadores conectados** del canal/servidor (I). Con un solo canal: todos los que tengan sesión.

## 2. 560 CS_MSN_CASH_SHOUT → 561 SC_MSN_CASH_SHOUT (altavoz de pago)
### Interfaz
`Chat::UI::CPopupShout` (cadena 0xace0f8). Al enviar llama a `CPopupShout::SendShout` 0x41c1b2 (llamado desde 0x41db00). Campos (R 0x41c67a–0x41c6dd):
* `+0x5d` **alcance**: 1 = todo el servidor, 2 = este canal.
* `+0x61` **forma de pago**: 0 = cash, 1 = corazones, 2 = cupón.
* `+0x65` **categoría**: 0..9, por defecto 6 "común".
* `+0x69` **estilo/caja**: índice del cuadro de texto `[+0x1c + i*4]`.

Objetos de precio y cupones: `[0xd5e300][[0xd5e310][SN]]` (índice por SN, construido en 0x81c3eb–0x81c412, R):
* `+0x185` = **SN 14** "Mensaje Altavoz" (880 Cash, "todos los canales");
* `+0x189` = **SN 15** "Enviar Mensaje" (240 Cash, "sólo en este canal");
* cupones del alcance 1: `+0x18d` = SN 20 y `+0x195` = SN 25;
* cupones del alcance 2: `+0x191` = SN 21 y `+0x199` = SN 70.

Los SN salen de los desplazamientos 0x38/0x3c/0x50/0x64/0x54/0x118 ÷ 4 (R 0x41c95d–0x41c9e6). Nombres, precios y `ServerSendSN` (20,25→25; 15,21,70→21) vienen de generalitemtable (lectura de datos).
### Comprobaciones del cliente antes de enviar (0x41d634, R)
* Saldo `+0x59` (0x41b48c):
  * cash: `[yo+0x9d] + [yo+0xa1]` menos el precio del objeto (vfunc +0x30);
  * corazones: `[yo+0x99]` menos el precio en corazones (vfunc +0x44, valor no resuelto, I).
* Mensajes:
  * saldo < 0: errormsg `MSN_CASH_SHOUT_NO_CASH` (pago 0) o `MSN_CASH_SHOUT_NO_HEART` (pago 1);
  * pago 2 sin cupones en el inventario: `MSN_CASH_SHOUT_NO_TICKET`;
  * más de 2 líneas: `MSN_CASH_SHOUT_EXCEEDING_LINE` (0x41d829–0x41d8a3).
### Petición (R 0x41c2cb–0x41c535)
* Texto: `strlen`, **cortado a 120** (0x41c2df). En el alcance 2 los saltos de línea pasan a espacios (0x41c22d–0x41c264).
* **Pago 0 o 1 → 560:** `u8 tipo (3 = cash, 4 = corazones) | u8 alcance | u8 categoría | u8 estilo | u8 len | char[len]` (len+5 B).
* **Pago 2 (cupón) → NO envía 560.** Envía **184 CS_REQ_USEITEM**: `u32 sn_cupón | u8 alcance | u8 categoría | u8 estilo | u8 len | char[len]` (len+8 B, R 0x41c3bf–0x41c469).
  `sn_cupón` es el campo `+0xc` de la primera entrada del inventario que coincide (0x7fbce9). Será 25 (servidor) o 21 (canal) (I, por ServerSendSN).
  **Hoy `shop.use_item` descarta los cuerpos de 184 que no miden 4 B, sin responder (lectura del servidor).**
* En los tres casos envía además **182 CS_REQ_ECONOMIC** vacío (0x41c53c–0x41c567, R).
* Antes de enviar marca `CCashShoutProcess+0x10 = 1` (0x41c2ed → 0x66909e, R). Solo lo limpian las respuestas 1/7/8 del 561 (0x40e75d, R).
### Respuesta 561 (receptor `CGameStage_Chat_Renew` 0x40e004, R). Primer byte = código:
* **1 = éxito:** 0x40f415 avisa al popup con `true` (lo cierra, I) y limpia la marca. **Solo al emisor.**
* **7:** errormsg `MSN_CASH_SHOUT_NO_CASH` (si no hay otra ventana de error) y limpia la marca. Solo al emisor.
* **8:** systemmsg 140 "Ocurrió un error." y limpia la marca. Solo al emisor.
* **255 = difusión:** `char[20] nombre | u8 alcance | u8 categoría | u8 estilo | u8 len | char[len]` (R 0x40e07c–0x40e106). Se descarta si el nombre está en la lista 0xd5db90 con indicador 0 (0x40e10b–0x40e12e).
  * Alcance 1:
    * Si la opción 0x81e386 es 1, el flag `[0xd5c648]` es 1 y existe la ventana "Chat": línea en el chat con la etiqueta `SHOUT_FILTER`.
    * Si no: rótulo grande `[+0x25]` 0x40fa0c(categoría, estilo, nombre, texto) (R 0x40e133–0x40e283).
  * Alcance 2: línea en el chat con la etiqueta systemmsg 141+categoría:
    "<Mensaje de anuncio>", "<…Felicitaciones>", "<…apoyo>", "<…simpatía>", "<…Humor>", "<…asistencia>", "<…común>", "<…amor>", "<…confesión>", "<…invitación>".
    El color sale de una tabla `{9,10,11,12,13}` indexada por estilo (R 0x40e288–0x40e60d). **Categoría 0..9 y estilo 0..4**: si no, se lee fuera de la tabla (R).
  * **¡Riesgo!** El búfer del texto (+0x63c) mide 0x7c hasta el nombre (+0x6b8). **len > 120 pisa la pila: el servidor debe recortar a 120** (R 0x40e08d/0x40e0fe).
* Otro código: no hace nada y **la marca queda a 1** (R: salta a 0x40e762).
* **Sin respuesta:** la marca queda en 1 y el popup no recibe el cierre (I: no hay temporizador).
### Comportamiento mínimo del servidor (I)
* **560:**
  1. Validar el alcance (1/2), la categoría (≤9), el estilo (≤4) y len ≤ 120.
  2. Cobrar 880/240 Cash (SN 14/15) si el tipo es 3; si es 4, los corazones que se decidan.
  3. Si falta saldo: 561 `07` (o `08`).
  4. Si va bien: 561 `01` al emisor, la difusión `FF…` a todos los conectados (alcance 1) o a los del canal (alcance 2), **incluido el emisor** (I), y 136 con el saldo nuevo.
  5. El 182 que viene detrás ya tiene respuesta.
* **184 con cupón** (cuerpo > 4 B y SN 25/21):
  1. Gastar una unidad (128 SC_ITEM_DELETE o restar cantidad).
  2. Contestar 561 `01` y la difusión `FF`.
  * El 185 no hace falta: con SN 25/21, el receptor 0x468dd8 no tiene ninguna rama para ellos (R 0x468ec9–0x46948d → 0x468cde).

## 3. 556 CS_MSN_RENAME → 557 / 558 (cambio de apodo forzado)
* La ventana `GameStage_ChangeName` solo se abre si existe `CAccessInfo` con `+8 = 1` (0x5d042b–0x5d0479, R).
  Ese indicador lo pone **181 SC_REQ_RENAME** (cuerpo vacío, receptor 0x5cb858 en `CGameStage_StateManager`, R).
  **Si el servidor nunca envía 181, el 556 nunca llega** (I). Es de baja prioridad.
* Petición (botón OK 0x458d91 → 0x458b12, R): **`char[20]` apodo nuevo** (20 B fijos, 0x458ca7–0x458ce0). Antes, en el cliente:
  * peso del apodo: 0.5 por carácter ASCII y 1.0 por carácter ancho; **mínimo 2.0**. Si no llega: `CCHAR_SHORT` "como mínimo cuatro letras".
  * filtro de palabras (0x81ad08/0x81adf0): `CCHAR_SLANG`.
* Respuesta 557 (`CGameStage_StateManager`, se ignora si el estado `+0x182` es 9; R 0x5cb0f8): `char[20] apodo | u8 código`.
  * 1: quita `CAccessInfo` (0x820484), cierra la ventana y fija el apodo propio (0x44fdd9).
  * 2: `CCHAR_USENAME` "¡Ya existe ese sobrenombre!".
  * 3: `CCHAR_BLANK`.
  * 4: `CCHAR_SLANG`.
  * Otro: nada.
  * Solo al emisor.
* 558 SC_MSN_NOTIFYRENAME (`u32 cuenta | char[20] apodo nuevo`, R 0x4507b1–0x4507d2): actualiza a ese usuario en el mensajero (0xd5cae4), en la lista 0xd5db90 y en la pareja ([0xd5c6d4], 0x81d199). Hay que mandarlo a **sus amigos y a su pareja conectados** (I).
* Sin respuesta, la ventana se queda abierta y no se bloquea nada más (I).

## 4. 562 CS_MSN_VISITUSER → 563 SC_MSN_VISITUSER ("ir donde está mi amigo")
* `Net::Event::NetComponent_RequestMsnVisitUser` (0x5eb0b2, R). Lo usan los escenarios `NetScenario_From{Channel,Lobby,Market,WaitingRoom}ToSomeWhereByVisit` (RTTI 0xaff320/0xaff7a8/0xaffa04/0xaffe88).
* Primero registra el receptor 563 de un solo uso (0x5eb0f7) y luego envía **`char[20]` nombre del amigo** (20 B, R 0x5eb127–0x5eb199).
* Respuesta 563: `char[20] nombre | u16 canal | u8 indicador | u32 sala | char[20] nombre2` (51 B, R 0x5eaf8a–0x5eafe7).
  El cliente descarta los nombres y pasa `{u16, u8, u32}` al escenario (0x5eaff7–0x5eb010).
* Escenario desde el vestíbulo (0x6029d8, R):
  * `canal == 0`: error (componente `+0x32`). Es "no conectado / no encontrado" (I).
  * Si `sala != 303 (0x12f, 0x812d89)` y `indicador == 1`: error `+0x36`. Es algo como "no se puede entrar" (I, ¿`CANNOT_VISIT_FOR_TOGETHER`?).
  * Si el canal es el mío: con `sala < 303` va a la sala (0x6025ad); con `sala == 303` usa 0x609efa (I: 303 = "sin sala", quizá `VISIT_SAME_CHANNEL_USER`).
  * Si es otro canal: busca el canal por id (0x812ed3; si no existe, código 1) y comprueba nivel y estado (códigos 2, 5–9), luego cambia de canal.
* **Solo al emisor.** Sin respuesta: el escenario se queda en "Entrando" (systemmsg 495, componente `+0x56`), es decir, **bloqueo probable** (I).
* Mínimo: amigo desconectado → 563 con `canal = 0`. Conectado → su canal real; `sala` = número de su sala, o 303 si no está en una sala; `indicador` 0 (I).

## 5. 2081 CS_REQ_ITEM_NOTYFY_CAST → 2082 SC_ANS_ITEM_NOTIFY_CAST (objeto raro de una caja)
* Se envía desde el receptor de **185 SC_SEND_USEITEM** (0x468dd8) en la rama de caja aleatoria (`0x468cde(sn)` verdadero, R 0x46948d).
  * Formato de esa rama del 185: `u32 sn | u8 1 | u8 n | n × (u8 tipo, u32 sn_objeto, u8 duración 1..4 = 1/7/30/∞ días)` (R 0x4694bf–0x469531).
  * Para cada premio, 0x69fe0b(tipo, sn, dur) busca una fila de "objeto destacado". Solo si existe, se envía el 2081.
* Cuerpo del 2081 (R 0x469821–0x4698a3): `u8 fila+8 | u8 fila+0xc | u16 len | char[len]` (len ≤ 255).
  El texto ya va **formateado por el emisor**: plantilla `fila+0x38` con %: mi apodo, nombre de la caja, nombre del objeto, duración.
* Respuesta 2082 (`CommonEvent`, siempre activo, R 0x465c2f): `u8 tipo | u16 len | char[len]`.
  * **len ≤ 255**: el búfer mide 0x100 y lo sigue otro búfer (R 0x465c6b–0x465ce3).
  * Solo se muestra si existen `GameStage_StateManager` y `Chat`: tres líneas en el chat con el estilo `RANDOMBOX_GET_%02d` % tipo (0x465d0d–0x465d61).
* Hoy nuestro 185 nunca usa esa rama (no hay cajas aleatorias), así que **el 2081 no aparece** (I).
  Si se implementan: reenviar el texto como 2082 a **todos los conectados**. Usar como `tipo` el primer byte del 2081 (I: no sé cuál de los dos bytes elige el estilo). Recortar len a 255.
* Sin respuesta no se bloquea nada (I: el envío no espera nada).

## 6. Qué es inferido (resumen)
* Que 540 y 561/FF también se devuelvan al emisor. Que los destinatarios sean "todos" (alcance 1) o "canal" (alcance 2).
* El precio en corazones del altavoz. El significado de 303 y del `u8` del 563. Los destinatarios del 558.
* El SN exacto del cupón en el 184 (25/21).
* El uso real de la lista 0xd5db90 (filtro de nombres en 561, renombrada por 558 y llenada por 551).
