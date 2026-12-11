# Servidor privado (login server + game server)

Proyecto educativo y de preservación: LoveRitmo cerró sus servidores oficiales. Cada jugador usa **su propia instalación** original; este servidor no reparte el juego, la música ni el ejecutable.

## Qué hay

| Pieza | Puerto | Quién lo abre |
|---|---|---|
| Login server: recibe el ticket del juego, entrega la lista de canales | 16101 | Servidor (abierto a Internet) |
| Game server: personaje, inventario, tienda, salas | 16102 | Servidor (abierto a Internet) |
| Puerta de tickets (HTTP): usuario y contraseña, o Cuenta Eñeños → ticket | 16103 | Servidor (abierto a Internet) |
| Música (`.snb`) | 16180 | Cada PC, **solo 127.0.0.1**; nunca se abre |

Ambos servidores corren en el mismo proceso por defecto (`--role both`). También pueden ir separados (`--role login` / `--role game`) compartiendo `data/accounts.sqlite`.

## Carpetas

| Carpeta | Contenido |
|---|---|
| (raíz) | Los `.bat` de doble clic, la documentación y `server.example.json` |
| `servidor/` | `main.py` arranca el login server y el game server; `packet_contracts.json` es el registro de paquetes |
| `servidor/login/` | Cuentas y su administración (`accounts.py`), tickets, Cuenta Eñeños y lista de servidores (`bkg_http.py`) |
| `servidor/juego/` | Lobby, salas, mensajero, parejas, amigo secreto, personajes, inventario, tienda y bots |
| `servidor/comun/` | Protocolo, cifrado, configuración y lectura de las tablas del juego |
| `cliente/` | Lanzador, preparación y parches de la copia del juego, alerta de XIGNCODE y scripts `.ps1` |
| `herramientas/` | Consola en vivo, informes, auditoría del paquete, firewall y `otro_cliente_sandboxie.ps1` (más copias del juego con Sandboxie) |
| `pruebas/` | Pruebas automáticas |
| `data/` | Tablas del juego y bases de datos locales (cuentas, personajes, perfiles); las bases no se suben |
| `evidence/` | Registros y diagnósticos locales; no se sube |

Los `.py` se pueden ejecutar por su ruta desde cualquier carpeta (`.venv\Scripts\python.exe servidor\main.py ...`).

## Montar el servidor (PC anfitrión)

1. Abre `Launcher.bat` una vez para preparar tu instalación (tablas y música).
2. Abre `Iniciar_Servidor.bat`. La primera vez crea `server.json`: pon tu IP pública en `public_address` (o la IP de la VPN si usáis una).
3. Crea las cuentas con `Crear_Cuenta.bat` (la contraseña se pide sin mostrarse y se guarda con scrypt). También pregunta chico o chica: el juego solo ofrece en «Armar personaje» el género de la cuenta. Para cambiarlo en una cuenta que aún no tiene personaje: `.venv\Scripts\python.exe servidor\login\accounts.py --config server.json genero USUARIO chica`.
4. Abre los puertos:
   - Firewall de Windows: ejecuta `herramientas\abrir_firewall.ps1` **como administrador** (abre 16101, 16102 y 16103).
   - Router: redirige TCP 16101, 16102 y 16103 a la IP local de este PC.
5. Vuelve a abrir `Iniciar_Servidor.bat`. El registro queda en `evidence/server-public.ndjson`.

Si cambias el código del servidor y otras personas se conectan a él, la licencia (AGPL-3.0, ver [LICENSE](LICENSE)) te obliga a ofrecerles el código de tu versión, por ejemplo con un enlace a tu repositorio.

Administración (`.venv\Scripts\python.exe servidor\login\accounts.py --config server.json ...`):

```
accounts.py listar
accounts.py crear <usuario>
accounts.py clave <usuario>
accounts.py suspender <usuario> --horas 24 --motivo "..."
accounts.py reactivar <usuario>
accounts.py bloquear-ip <ip> --horas 0
accounts.py desbloquear-ip <ip>
accounts.py dar <usuario> --oro 100000 --cash 5000
```

`dar` suma monedas al personaje (`--oro`, `--cash`, `--cash-extra`, `--puntos`, `--corazones`; con negativos resta). El jugador lo ve al volver a entrar.

## Conectarse (cada jugador)

1. Instala el juego original y abre `Launcher.bat` una vez (prepara tu música local).
2. Abre `Conectar_a_Servidor.bat`, escribe la IP del servidor, tu usuario y tu contraseña.
3. El juego se abre y entra solo: no tiene pantalla de login.

La guía para los testers de la alfa está en [GUIA_TESTERS.md](GUIA_TESTERS.md).

Cómo funciona (capturado con el juego real): la copia de laboratorio usa el login directo y solo envía el `ID` de `NetSetup.ini`, nunca una contraseña. Por eso el lanzador pide antes un **ticket** a la puerta de tickets (`POST /entrar`), lo escribe como `ID` y abre el juego. El ticket sirve una vez, solo desde tu IP y durante `ticket_ttl_s` segundos (300).

Al arrancar, XIGNCODE intenta actualizarse desde servidores que ya no existen y muestra `SECURITY ALERT` (0xE0191009). El lanzador pulsa **OK** solo (`cliente/xigncode_alert.py`) y el juego sigue; no se modifica ningún archivo de XIGNCODE.

Tu copia de laboratorio (`client\`) se parchea con la IP del servidor; el juego original no se modifica. Para volver a jugar en local, usa el launcher normal.

## Cuenta Eñeños (login con el portero de r2beatlatino/coordinador)

En lugar de crear cuentas en este servidor, los jugadores pueden entrar con su **Cuenta Eñeños**. El juego no habla HTTP, así que el login va en dos pasos:

```
lanzador ── POST /entrar, /pase {juego: loveritmo} ──▶ portero de Eñeños (HTTPS)  → pase firmado (5 min)
lanzador ── POST /canje {pase} ──────────────────────▶ este servidor (canje_port) → usuario e<ID> + ticket
juego    ── login directo con el ticket como ID (lo escribe el lanzador) ──▶ login server
```

- El servidor **solo comprueba la firma** del pase (Ed25519) con la clave pública del portero. No se conecta nunca al portero y no ve la clave de Eñeños.
- El ticket sirve **una vez**, desde la misma IP que hizo el canje y durante `ticket_ttl_s` segundos (300). Cada pase también se acepta una sola vez.
- La primera vez se crea una cuenta local `e<Eñeños ID>` sin contraseña; las siguientes veces se vuelve a la misma. Se puede suspender con `servidor\login\accounts.py suspender e10000231`, y `accounts.py enenos` lista los vínculos.

**Lo que tiene que hacer el equipo de Eñeños** (es su servicio, no se puede hacer desde aquí):
1. Añadir el juego `loveritmo` a `JUEGOS_DUENA` en `servidor/portero.py` (su `social.py` ya conoce el nombre «Love Ritmo»), abierto o con aprobación por cuenta.
2. Pasar la clave pública: `GET <portero>/clave-publica` (o `python -m servidor.portero clave`). Ese JSON se guarda como `data/enenos-jwks.json`.

**En `server.json`:**
```json
"auth": "enenos",
"enenos_portero_url": "https://<dirección del portero>/cuentas",
"enenos_jwks": "data/enenos-jwks.json",
"canje_port": 16103
```
**Jugadores:** `Conectar_con_Cuenta_Enenos.bat` → IP del servidor → usuario y clave de Eñeños. El lanzador canjea el pase y abre el juego con el ticket.

Límite conocido: el canje va por HTTP simple. Quien pueda espiar la red podría adelantarse y canjear tu pase. En Internet abierto conviene poner `canje_port` detrás de HTTPS (Caddy, por ejemplo) o usar VPN.

## Seguridad: leer antes de abrir a Internet

- **La contraseña viaja por HTTP simple** hasta la puerta de tickets (16103), y el cifrado del propio juego es débil (intercambio de claves de 31 bits + RC4, fijado en el cliente). Cualquiera que intercepte el tráfico puede leerla. **Usa una contraseña exclusiva para este servidor.** Una VPN (Tailscale, ZeroTier, Radmin) o un proxy HTTPS delante de 16103 protege mucho mejor.
- El servidor guarda las contraseñas con scrypt y sal; nunca en claro ni en los registros.
- Protecciones activas en `mode: public`:
  - Antes de iniciar sesión solo se aceptan el intercambio de claves y el login; cualquier otro paquete cierra la conexión.
  - Límite de conexiones total y por IP; hasta 15 s entre paquetes antes del login, 60 s en total para autenticarse e inactividad máxima de 120 s.
  - El login server solo atiende lo que pide el juego real (claves, login, listas de servidores y canales). El chat, las salas y el mensajero solo existen en el game server.
  - Un segundo login en una conexión ya autenticada se ignora: no cambia la cuenta ni reinicia el antispam.
  - Un cliente que deja de leer sus paquetes (10 s o 1 MiB pendiente) se desconecta para que no frene a los demás jugadores.
  - Si el login falla, el juego muestra el motivo (contraseña, cuenta o IP bloqueada, usuario no válido): primer byte de SC_LOGIN de 2 a 12, comprobado con el juego (5 = «Revise su contraseña»).
  - Antispam del chat (más de 5 mensajes en 5 s silencia 30 s) en el lobby, en las salas y en los susurros y mensajes instantáneos.
  - Un personaje nuevo solo puede llevar la ropa básica de la pantalla de creación, de un mismo cuerpo, y un nombre que el resto del servidor acepte (1-19 caracteres occidentales, sin caracteres de control).
  - Los nombres de personaje se buscan en un índice en memoria: los mensajes a nombres inexistentes no pueden frenar el servidor.
  - Solo se guardan los tutoriales que existen; los objetos sin fecha solo se venden en su primera opción de precio.
  - En las salas no se puede reiniciar ni cambiar de canción mientras otro jugador sigue tocando notas, y los resultados esperan a quien sigue jugando. Las partidas de menos de 30 s no dan experiencia, Beat, experiencia de pareja ni puntos de amigo secreto.
  - Cada canción terminada da experiencia y Beat (`servidor/juego/rewards.py`): 20 + puntuación/1000 de experiencia y 100 + puntuación/200 de Beat, +20 % al primer puesto si hay dos o más personas. El juego los muestra en los resultados, sube de nivel solo y el servidor lo guarda en el personaje.
  - El perfil del diario solo guarda objetos que el jugador tiene, porque los dibuja el juego de quien abre la ficha.
  - Límite de paquetes por segundo por conexión.
  - Bloqueo temporal tras intentos fallidos por cuenta y por IP; bloqueo de la IP ante fuerza bruta evidente.
  - Una cuenta solo puede estar conectada una vez al game server.
  - **Varios jugadores detrás de la misma IP:** la entrada al game server (paquete 5) no identifica la cuenta, así que el servidor la reconoce por la IP. Funciona, pero deben **entrar de uno en uno** (esperar a que el anterior llegue al lobby). Por la misma razón, alguien detrás de esa IP que se conecte justo entonces podría quedarse con la sesión: comparte la IP solo con gente de confianza. Elegir la cuenta por su nombre en el paquete 5 solo se admite desde el propio PC (pruebas y herramientas).
  - Nombres de personaje únicos entre cuentas.
- La música nunca se sirve a otras PCs.
- Mantén el PC actualizado y no ejecutes el servidor como administrador.

## Estado y pendientes

Hecho:
- Fase 1: cuentas reales, login server y game server separados, IP pública configurable, modo cliente remoto, protecciones básicas.
- Fase 2 (lobby compartido, parcial):
  - Chat del lobby entre todos los jugadores conectados que no están en una sala, con antispam (más de 5 mensajes en 5 s silencia 30 s).
  - Listas de jugadores: «Comunidad» > Canal (171 → 172, todos los conectados con su sala o el lobby; el juego la pide cada 3 s) e «Invitar» en la sala de espera (131 → 132, quien está en el lobby). Al marcar a alguien y pulsar Invitar (544) le sale el aviso (545); si acepta (546 → 547 a quien invita, 548 → 549 con la contraseña) entra solo en la sala. Si rechaza o no se puede, quien invita lo ve en el chat de la sala (`servidor/juego/invites.py`).
  - Puestos de la sala (88): del 1 al 6 abiertos y el 7 y el 8 cerrados; el dueño puede abrir y cerrar puestos vacíos (87). El juego cuenta con eso cuántos se pueden invitar.
  - Nombrar master (175 → 86 a toda la sala) desde el menú del jugador.
  - Corazones: el saldo va en el cuarto campo del 136 y de la 105 (antes salía 0). «❤ Enviar» (226 → 227) pasa corazones a otro jugador con el efecto en la sala. Los paquetes «Corazón x10/x50/x100» de la tienda van al inventario y suman al pulsar «Usar» (184 → 185, 128 y 136).
  - Tienda, duración: la compra (104) manda la opción de la tienda (1 día, 2 semana, 3 mes, 4 indefinido), pero en el objeto (105, inventario 17/18/24 y regalos 139) ese byte es el tipo de periodo: 1 = sin caducidad y 2 = tiempo restante, como hace el propio juego al renovar una prenda (0x00466c8d: opción 4 → 1, otra → 2). En los objetos generales 0 es «Período indefinido» y 1 «%d vez(s)» (0x004ccceb). Con 3 la ropa mostraba bien el tiempo pero el juego no dejaba ponérsela. El servidor guarda la opción y manda el tipo con `shop.period`. Solo se aceptan las duraciones de `strBuyDate` (`D` solo indefinido, `A|B|C` sin indefinido).
  - Tienda: el lector de tablas del juego (`servidor/comun/sylk.py`) perdía filas que empezaban con un registro de formato; ahora salen 1.176 objetos más, entre ellos «Solicitar pareja». El lanzador rehace el catálogo solo si es de una versión anterior.
  - Anillos de la pestaña Corazón (`servidor/juego/rings.py`): se comprueba a quién se manda (237 → 238), la compra (239) cobra el precio de la duración elegida y da a cada uno su anillo (el juego manda primero el de quien compra y luego el de la pareja), que llega al momento con 2006. Los dos reciben la pareja de anillo (242) y la lista al entrar (245 → 246). Cuando el juego recibe el anillo manda 243 y se activa con 244, solo para los miembros.
  - Detalles de sala (196 → 197): al elegir una sala en la lista del lobby sale quién está (nivel, chico o chica, dueño), la canción con su BPM, el tiempo que le queda si están jugando y los puestos cerrados.
  - En la sala: el bocadillo del chat sale sobre quien escribe y el vestidor (2009 → 2010) responde; sin esa respuesta la sala se quedaba bloqueada.
  - Chicas y chicos: cada personaje se manda con su género e índice de cuerpo (1 chico, 2 chica), en la sala, en la ficha y en el inventario; antes todas las chicas salían con el esqueleto de chico (hombros, codos y manos deformados) y sin cara en la ficha.
  - Ocupación real de los canales (todos los canales comparten un único lobby por ahora).
  - Ver la ficha de otro jugador por su nombre.
  - El hash de contraseñas se calcula en otro hilo: un login no congela al resto.
- Fase 3 (salas multijugador, preparada): hasta 8 jugadores por sala, dueño y traspaso, chat, canción e inicio solo del dueño, puntuaciones visibles para todos y resultados conjuntos (o 15 s después de que el último jugador que falta deje de tocar notas). En los modos por equipos, quien entra va al equipo con menos gente. Sin bots en modo público.
- Espectadores (grupo 1, análisis en `analisis/paquetes/espectadores.md`): la sala del juego son 3 grupos × 8 puestos; el grupo 1 son 8 puestos para mirar.
  - Quien entra en una sala sin puesto de jugador libre entra a mirar (34 con el byte 5 = 1); con los 8 de espectador ocupados, sala llena. No se entra a mitad de partida.
  - 36 (uno mismo) o 175 sub 2 (el dueño, a otro): pasar a mirar o volver a jugar, solo en la sala de espera. El 37 `(1, puesto viejo, grupo viejo, puesto nuevo, grupo nuevo)` llega a toda la sala; sin sitio, o si el dueño intenta pasar a mirar, 37 con ceros (WAITROOM_NOSLOT) solo a quien pidió.
  - Los espectadores reciben todo lo de la sala y la partida, pero no juegan: fuera de las puntuaciones, los equipos, la espera del final, los resultados (81) y los premios. Su chat, movimiento, emoción y estado de carga llevan el grupo 1.
  - Si salen todos los jugadores, el primer espectador pasa a jugar y es el nuevo dueño.
  - Los detalles de sala (197) listan a los espectadores.
  - Arreglado de paso: el movimiento en la sala (50) iba con puesto y grupo al revés; con el puesto 3 o más el juego leía fuera de su tabla.
- Lista de salas del lobby (`servidor/juego/rooms.py`, recuperada del cliente y probada con el juego): al entrar en el lobby el cliente pide la lista (91 → 95 la vacía y un 96 por sala) y el servidor le avisa de cada cambio (96 al crear, entrar, salir, empezar o terminar; 97 al cerrarse). El filtro por modo y las páginas los hace el propio juego. Entrar en una sala (27 → 29) desde la lista, con contraseña, por número o con «Ingreso rápido», con los mensajes de sala llena, contraseña incorrecta, partida en curso o sala inexistente. Los demás ven quién sale (35). Las salas 301 y 302 nunca se asignan: el juego las trata como salas especiales.
- Cuenta Eñeños: pase firmado → ticket de un solo uso (sección anterior).
- Login capturado con el juego real (9-dic-2026): paquete 1 de 24 bytes (uint32 + ID de 20 bytes, sin contraseña) y paquete 5 de 48 bytes (siete constantes y la IP local del PC en texto, sin cuenta). El cliente vuelve a entrar al game server al cambiar de canal: la sesión de su IP sigue válida mientras se use.
- Respuestas del lobby leídas del ejecutable y probadas con el juego: ping del lobby (749 → 750 con latencia de referencia 0: el cliente muestra cinco barras verdes). Avisos que no esperan respuesta y se aceptan en silencio: 183 (`CS_REQ_SAVEITEM`), 774 (`CheckTimeGauge`), 1500 (`CheckRandBox`), 170 (resultado del ping) y 292 selector 5 (inicio de partida). Ver `NOTICES` en `servidor/juego/lobby_replies.py`.
- Extras de boda (`servidor/juego/wedding.py`, `analisis/paquetes/eventos_y_boda.md`), todo por 272/273: historia de amor 0x97/0x98 y de boda 0xaa/0xab (progreso de la pareja; recompensas de `wedding_tables.json`: tipo 101 = EXP de boda, objetos por correo y los de pareja al inventario de pareja). Nivel de boda 1..25 por EXP de boda; el anillo del diario (byte 40) es el máximo del nivel. Árbol del amor: 0xa1 inventario vacío, 0xa2/0xa3 «no», 0xa4 = 3 (no hay agua del amor). «Recuerdo infinito» 0xa5: gasta el 357 (128) y quita la caducidad al objeto elegido.
- Eventos: horóscopo 298 → 299 (1 corazón, regla propia; el texto lo elige el cliente), emoción especial 1504 → 1505 (gasta el objeto de tipo 8 y la sala ve el efecto), tienda de eventos 211 → 212 `01` (no hay eventos activos); la historia Fam 2083 está con la Fam.
- Gritos y visitas (`servidor/juego/shout.py`, `analisis/paquetes/mensajero_gritos.md`): 539 → 540 a todos (también a quien grita, que si no no lo ve), con espera de 120 s y el antispam del chat. Altavoz 560 → 561 `01`/`07`/`08` a quien paga y 561 `FF` a todos, con el texto recortado a 120 bytes (más pisa la pila del cliente). Cash: precio de 8:14 (servidor) u 8:15 (canal); corazones: regla propia, la décima parte. Con cupón llega por 184 (`sn` 25/14 servidor, 21/15 canal): se borra el cupón con 128. Visitar 562 → 563: canal 0 si no es amigo o no está conectado; sala 303 = en el lobby.
- Sala, segunda parte (`analisis/paquetes/sala_expulsar_emociones.md`): expulsar (108 → 31 `02` al expulsado, 35 y 88 a los demás; no vuelve a entrar, 29 = 6), emociones de dos (58 → 59 a B, 60 → 61 a A; 66 → 67 a toda la sala; si B no está, 61 con 3, y con un espectador, 4), ropa nueva (tras el 109, 83 a los demás) y la barra de tiempo de eventos (2018 → 2019 «no es tiempo del evento»).
- Venta de objetos (`shop.sell`, 198 → 199, `analisis/paquetes/venta_y_deseos.md`): ropa, accesorios y conjuntos comprados, sin llevarlos puestos ni ser anillos de pareja. Se devuelve lo que muestra el juego en el aviso: un cuarto del precio permanente si es en Beat y ×8 si es en Cash. Siempre hay 199 (sin él la papelera deja de responder).
- Fam (`servidor/juego/fam.py`, `analisis/paquetes/fam_guild.md` y `fam_nueva.md`). El cliente usa a la vez la guild antigua y la Fam nueva sobre los mismos datos (tablas `fams`, `fam_members`, `fam_requests`, `fam_board`):
  - Al entrar: 404 → 405 (`02` sin Fam o 1182 bytes) y a cada 406 un 407 (sin él la carga del lobby se cuelga); 486 a los demás miembros al conectarse (1) o salir (2).
  - Antigua: crear 408 → 409 (gasta el SN 1 y responde 128), invitar 410 → 412 al invitado y 411, unirse 413 → 415 a todos, salir o expulsar 418 → 419, disolver 421 → 422 (solo el líder y solo), rango 423 → 424, y 429/431, 432/434, 437/438, 487/488 a todos. Nuevo líder 489 (SN 23), marca 492 (SN 707 si lo tiene) y nombre 495 (SN 709).
  - Nueva (470 → 471): 1 ficha por nombre (1127 + 38 por miembro), 2 opción de admitir, 3 asistencia, 4 subir de nivel, 9/0xa/0xb/0xc/0xd solicitudes (el correo de respuesta lo redacta el cliente), 0xf inventario con el skin y la página vacía final, 0x10 skin; 6, 7 y 0x13 contestan vacío; 0x18 es la lista de ganadores de la Batalla Fam (una temporada por semana, la Fam con más puntos de guerra). Partida rápida (2040 → 2041, `servidor/juego/fam_quickmatch.py` y `analisis/paquetes/fam_quickmatch.md`): cola en memoria, se emparejan dos Fam con el mismo número de jugadores, el primero en registrarse crea la sala (modo 22 con clave) en el canal «Fam batalla 1», que ahora viene por defecto, y los demás reciben la sala y entran con el 27; cada Fam va a su equipo. Tablón 2036 → 2037 (páginas de 50, máximo 100 mensajes).
  - Etiqueta: el 34 lleva la marca en 73 y el nombre de la Fam en 77. La ficha 554 lleva marca y nombre en 28 y 32 (sin confirmar que el cliente lo lea).
  - Historia (`fam_story.json`, de famstory_info): 2083 suma el valor (el cliente ya comprobó la condición) y responde 2084 con el progreso; 470/0x13 cobra la recompensa (puntos de Fam), pasa a la siguiente historia y manda 471/0x12 a los demás miembros.
  - Guerra: al terminar una Batalla Fam (modo 22) con cada equipo de una Fam distinta (la de la mayoría) se guarda en `fam_wars`. 470/6 devuelve el historial (29 bytes por guerra, las 30 últimas) y 470/7 el recuento.
  - Reglas propias: asistencia +10 puntos al día; +1 punto por canción de cada miembro; guerra 30/10/5 puntos (gana/empata/pierde).
- Ranking (`servidor/juego/ranking.py`, `analisis/paquetes/ranking.md`): 231 → dos 232 (totales y semana), 233 → 234 páginas de 7, 235 → 236 búsqueda, 285 → 286. Reglas propias: nivel por nivel y experiencia, popular por amigos, pareja por nivel de amor, boda solo casadas; Fam por puntos y nivel, guerra de Fam por 3 × victorias + empates (solo Fam con guerras); esta semana = total. Semana pasada: la primera consulta de cada semana (ISO, lunes) guarda en `ranking_snapshot` la foto de todos los tableros; el 285 da sus 10 primeros y el puesto anterior de cada registro sale de ella (0 si no estaba).
- Amigo secreto, premio por correo (`analisis/paquetes/amigo_secreto_premio.md`): el aviso del juego dice que se mire el buzón. Nivel 5: accesorio SN 1452 + elección (chico) o 1462 + elección (chica), un mes; niveles 1–4: oro.
- Correo y regalos (`servidor/juego/mail.py`, análisis en `analisis/paquetes/correo_y_regalos.md`):
  - El juego no pide el buzón: al entrar en el mensajero el servidor manda un 526 por correo, y cuando llega uno nuevo, otro en caliente (es el aviso de correo nuevo). Los correos caducan a los 30 días; buzón de 100 como máximo.
  - 527: cartas (tipo 1, hasta 200 letras), regalos de la tienda (tipo 3, con las mismas comprobaciones que la compra pero para quien lo recibe; se cobra a quien lo envía y se le manda el 136), corazones (tipo 3, adjunto 10, pago 4) y deseos (tipo 4: se ve el objeto, sin cobrar ni poder recogerlo). 528: 1 enviado, 2 no existe, 3 bloqueado, 4 buzón lleno, 5 no se puede.
  - 530 marca leído, 529 borra, 531 → 532 datos del adjunto (siempre responde, aunque no haya), 138 → 139 recoger: objetos con el registro largo de 37 bytes (el juego lo mete en el inventario él solo); Beat y corazones con el total nuevo.
  - Cupones de descuento y 140/141 (el juego no los usa) no están.
- Mensajero (`servidor/juego/messenger.py`, paquetes 500-569): lista de amigos con grupos (Bloqueados, Enviadas, Solicitudes, Amigos y hasta 18 propios), solicitudes por nombre, aceptar y borrar, aviso de conexión y desconexión a los amigos, bloqueos, susurros (536-538) y mensajes instantáneos (541-543). Cada mensaje instantáneo deja además una nota en el buzón del destinatario (2052 sub 2, al momento o al entrar; se guarda en la tabla del correo con el tipo 9 y dura 30 días) y 2051 <3, id> la borra. El u32 del 541 es la decoración del mensaje y pasa tal cual al 543 y a la nota. El remitente de un susurro es siempre el personaje de la conexión. El perfil del diario (555: descripción, cumpleaños, fondo, piel y pose) se guarda y aparece en la ficha (554). Máximo 100 amigos. Sin implementar: correo (526-532), gritos y visitar amigo.
- Parejas (`servidor/juego/couple.py`): proponer desde la sala de espera (272/1 → 273/1 al otro jugador), aceptar o rechazar (272/2: **1 acepta, 2 rechaza**; 273/2 de éxito lleva además el índice de la pareja). La ventana de aceptar la borraba el propio juego al instante (no marcaba el popup como activo): se arregla con un parche del cliente en `cliente/apply_lab_patch.py`, diario de pareja con mensaje (272/5 y 272/6), ruptura normal e inmediata (272/9 y 272/0xb), nivel de amor (2007 → 2008; tabla de experiencia acumulada del propio juego, hasta 20; cada canción juntos en la misma sala da 100 + 5 × la experiencia de canción de los dos) y juego en pareja (cada nota 147 se reenvía a la sala como 148). Bodas: pedirla (272/0x65 → 273/0x65 a la pareja) con «Boda feliz» (355, nivel de amor 15) o «Gran boda» (356); al aceptar (272/0x66: **1 sí, 2 no**) se gasta el objeto, sale la ceremonia en la sala (273/0x67) y los dos reciben el diario (273/5) con casado = 1 (byte 39), anillo de boda 1 (byte 40) y la fecha (97/101/105): es lo único que marca casado al propio personaje. Divorcio: 0x6d lo pide (la pareja lo ve en el diario, u32 en 121, y lo acepta con 0x6e) y 0x6f es inmediato por 20 corazones que cobra el servidor; los dos acaban también con la pareja (273/0x71 y 0xd). Para proponer hace falta el objeto «Solicitar pareja» (tienda, General); al formarse la pareja los dos reciben la joya, pose, fondo y skin básicos (inventario de pareja 273/7), sin los cuales el juego cree que no hay pareja. En el diario (273/5) la pose debe existir en la tabla del juego y el offset 61 es el nivel del árbol del amor (con otro valor el juego se cerraba). Objetos de pareja (pose, fondo, skin y joya): se venden en la tienda, pestaña General → Pareja, con el 104 normal de tipo 11. Son de la pareja (los dos los ven en 272/7), se pagan en Cash o Beat según la tabla del juego, con las duraciones que ofrece cada uno, y los de boda solo casados. El 105 lleva el SN también en el tercer u32: el juego lo busca en su tabla y con otro valor se cierra. Después el propio juego vuelve a pedir el inventario de pareja. Una decoración del diario que la pareja ya no tiene (caducada) vuelve a la básica. El catálogo pasa a la versión 3: el lanzador lo rehace solo.
- Colgante del destino (`servidor/juego/couple.py`): el cuestionario de 30 preguntas que el cliente envía con 269 (mis respuestas y lo que busco) se guarda y se devuelve con 270 → 271; el cliente calcula los corazones de afinidad en la sala.
- Amigo secreto (`servidor/juego/manito.py`, 292/293): pareja asignada al azar entre los personajes sin pareja, medidor con puntos por partida jugada en la misma sala y premio en oro (1000 × nivel) al llenarlo.
- Copias de seguridad (`servidor/comun/backups.py`): el servidor copia la base de personajes (y la de cuentas en modo público) al arrancar, cada `backup_interval_s` (por defecto una hora) y al cerrarse, en `data/backups/servidor-<base>-<fecha>.sqlite`, y guarda las `backup_keep` más recientes de cada una (por defecto 48). Usa la copia en caliente de SQLite, así que no hace falta parar el servidor. Para restaurar: cerrar el servidor, copiar la copia encima de `characters.sqlite` (o `accounts.sqlite`) y borrar los `-wal` y `-shm` que queden.
- Fiesta de parejas (modo 3; también forma parejas en 9, 15 y 19, que el juego muestra con los mismos botones de color): cada pareja es un «equipo» 1..4 de dos jugadores (112 `[puesto][pareja]`). Quien crea la sala va a la pareja 1 y quien entra completa la primera pareja a medias; con 111 se cambia a otra que no esté llena. El servidor no deja empezar (43 `[2]`, solo al dueño) si alguna pareja no tiene exactamente dos jugadores. Cada nota (147) suma al total del jugador y llega a toda la sala como 148 con el marcador de su pareja (suma de los dos), el medidor de corazón (0..100: 3, 2 o 1 por juicio, propuesta porque el cliente no trae la tabla; al llegar a 100 la pareja gana un corazón) y el total del jugador. Los resultados (81) llevan esos totales, y la compatibilidad la calcula el propio juego con las puntuaciones de los dos. Con 8 plazas por sala caben las 4 parejas que admite el juego.
- Escenario amistoso (modo 9): igual que Fiesta de parejas (147 → 148), pero la pareja puede ser de cualquier género y los corazones son de amistad.
- Parejas al ataque (modo 15): el cliente envía 186 (20 bytes) y el servidor junta a los dos de la pareja en un 187 por nota (o envía la jugada sola si el compañero no responde en 0,3 s), con los puntos de la pareja, su estado (0 normal, 1 tiempo de Beat, 2 tiempo de Beat especial) y el total y el Beat acumulado de cada jugador; el combo de WOW de pareja del juego solo sube si los dos van en el mismo 187. El tiempo de Beat empieza con 7 WOW de la pareja y dura 16 notas, y pasa a especial con 3 WOW de los dos seguidos (regla propia: el juego no la trae). El Beat ganado en esos tiempos (que calcula el cliente, como mucho 20 por nota y 500 por canción) se suma al Beat del 81.
- Salta salta (modo 19): se puede jugar solo o en parejas (el juego exige chico y chica). Cada salto (186 de 13 bytes) se junta con el del compañero en un 187 con cuántos saltaron bien (2 = salto sincronizado), los puntos del equipo (100 por salto bien hecho, el doble desde 6 saltos seguidos: regla propia) y el movimiento de cada uno.
- Más modos (análisis en `analisis/modos/`):
  - Batalla en equipos (2) y Trampas en equipo (7): el 135 ya no sale corrido un byte (el 134 lleva un byte de combo que el 135 no tiene; antes el carril y el juicio llegaban con basura y podía cerrar el juego) y en el 7 lleva la marca de trampa.
  - Equipos rojo y azul también en Batalla de puntaje (12), Baile 1:1 (16), Escalera del destino (21, como mucho 4 por equipo), Batalla Fam (22) y Equipo Pang Pang (25).
  - Marcador (el 187 con el puesto y el total) en Sin parar (17 y 18), Mucho Beat (13, con el Beat que gana el jugador sumado al 81), La rebelión de Rodolfo (20: las rondas siempre se superan, regla propia), Escalera del destino (21, sin la escalera) y Revientate bomba (4: 153 → 154, sin la bomba).
  - Batalla Fam (22): ya no se congela al empezar (la canción solo arranca con el 187 sub 2 cuando todos están listos). Cada ronda la gana el equipo con más puntos y la partida quien llega a 2 victorias (regla propia).
  - Segunda tanda (las reglas marcadas como propias no vienen en el juego y se ajustan en `room_runtime.py`):
    - Torneo de batalla (27): un rival simulado por el servidor saca un juicio por nota (WOW 40 %, Cool 30 %, Normal 18 %, Bad 8 %, Miss 4 %) y suma una parte de la media del jugador; la barra de 0 a 100 se mueve según la diferencia de juicios, sin KO.
    - Equipo Pang Pang (25): puntos de rojo y azul, tiempo de Beat por equipo como en Parejas al ataque y Beat ganado sumado al 81.
    - Capturar WOW (23): cada uno empieza con 3 estrellas; 10 WOW seguidos le quitan una al rival que más tiene.
    - Título ¡Arriba! (14): un título al azar de los 189 de la tabla, votos (uno por jugador, solo a puestos con jugador) y el más votado antes del 81 (255 si nadie o empate). El título no se guarda en el personaje.
    - Revientate bomba (4): la bomba empieza en el primer jugador, pasa al siguiente con un WOW o tras 8 s sin nota del portador, y si el portador falla explota, pierde el 20 % de la puntuación y la bomba vuelve a salir a los 2 s, o antes si el juego la pide con el 149 (CBombEvent_ReqBombMission, 0x0087d8a9).
    - Caja de la suerte (2004/2005, solo en la sala de espera): cada 4 a 10 minutos sale una caja (servidor/juego/lucky_box.py) que dura 60 s. El primero que la pulsa (2004 <3>) gana, todos ven la animación (2005 sub 3 con su cuenta) y él la abre (2004 <4, caja>): 300 Beat o 3 corazones (136), o 100 de EXP (254 SC_ANS_GENERICINFO sub 5, que la sala de espera suma y con la que recalcula el nivel, 0x00533c02), y la grande 10 corazones (reglas propias).
    - Fiesta de encuentros (5): orden de chicos y chicas (161 → 162), juicios (163 → 164) y, cuando todos han elegido (165), las parejas mutuas (166). No se comprueba en el servidor que haya 4–8 jugadores mitad y mitad.
    - Sobrevivencia en equipo (8): 10 Miss seguidos eliminan al jugador (estado 1 en el 180).
    - Derrota al monstruo (30): los subcomandos 4 y 5 ya tienen respuesta (el jefe sigue sin recibir daño).
  - Tercera tanda (reglas propias, en `room_runtime.py`):
    - Batalla de puntaje (12): duelos del 1.º rojo contra el 1.º azul, luego los 2.º… Cada duelo dura 40 notas de los dos duelistas y lo gana quien más puntos hizo en él.
    - Baile en equipos 1:1 (16): cada pelea dura 30 notas y la gana el equipo que más puntos hizo en ella. El servidor cierra también la intro cuando alguien la salta.
    - En el 12 y el 16 no se puede empezar sin al menos un jugador en cada equipo.
    - Rodolfo (20): una ronda se supera si al menos la mitad de las notas desde la anterior fueron WOW.
    - Escalera del destino (21): rojo a la izquierda y azul a la derecha, en casillas al azar; las libres son cajas con 10, 30, 50 o 100 de Beat. Cada WOW permite poner o quitar un peldaño en tu mitad. Al final, quien llega a una caja gana su Beat.
    - Derrota al monstruo (30): el dueño elige jefe y nivel (2024 → 2025). Vida = 250 000 × nivel × jugadores; el daño es la suma de puntuaciones. Si el jefe muere, cada carta de premio vale entre 50 y 300 de Beat y siempre lleva un número de carta válido (antes iba 0, que podía cerrar el juego).
    - Coste (MonsterInfo.slk): 100, 500 o 1000 de Beat por jugador según el nivel, cobrados al empezar; si a alguien no le alcanza no se empieza y el juego muestra quién es. La segunda carta cuesta 5 corazones salvo al 1.º.
    - Ataques del jefe: cada 40 notas de la sala con la vida por encima del 70 %, cada 25 entre el 70 y el 30 % y cada 15 por debajo. Ataca a un jugador al azar (a todos por debajo del 30 %) con el ataque de su tipo: bomba, notas, caos u oso polar. Esquivarlo con un WOW lo resuelve el juego; el servidor no quita puntos. La racha de WOW de la sala va en cada registro (cada 5, ataque combinado contra el jefe).
- Paquetes sueltos de la sala y el chat:
  - Montar juntos o ir de la mano (2011 → 2012 y 2038 → 2039): se reenvían a toda la sala. El 2012 solo si los dos jugadores siguen en ella, porque si falta uno el juego se cierra.
  - Texto de las emociones y felicitaciones (98 → 99): se escribe en el chat de la sala o del lobby, también al que lo envía.
- Jardín de flores (`servidor/juego/garden.py`, tabla en `garden_table.json` sacada de GardenItemTable.slk y GardenLevel.slk):
  - Se guarda por personaje: experiencia y nivel del jardín, piel y las 56 macetas. Los huecos abiertos son 4 por cada 5 niveles.
  - El inventario del jardín (2033) cierra la respuesta al inventario y lleva siempre la piel básica: sin ella el juego se cierra al abrir el jardín propio.
  - Tienda (104 y 198 de tipo 0x11): pieles por día, semana, mes o para siempre; macetas y semillas con precio único y nivel de jardín mínimo. Al vender lo guardado se devuelve la mitad de lo pagado en Beat; lo de Cash no devuelve nada.
  - Acciones: poner y guardar maceta, plantar, regar, quitar la semilla, cosechar o limpiar, y cambiar la piel. Se puede visitar el jardín de otro.
  - Reglas propias: la flor crece desde que se riega, con los minutos de la tabla. Al cosecharla da la experiencia de personaje, la del jardín, el Beat y (si tiene pareja) la experiencia de pareja de la tabla, más el bonus de la maceta. Algunas semillas de Cash pueden dar además un objeto por correo (Bonus_Random de la semilla más el de la maceta, como porcentaje: regla propia); las que dan cupones no, porque aún no hay cupones. El 199 de tipo 0x11 quita la semilla cosechada del almacén del juego. «Conservar semillas» (sub 5) devuelve la semilla al almacén. Si se pudre, solo se limpia.
  - Ayudantes (reglas propias): quien visita un jardín puede pedir ayudar en una maceta que está creciendo (3 ayudas gratis al día; después cuesta 3 corazones). El dueño recibe la petición al momento y la acepta o la rechaza. Con el ayudante aceptado, la cosecha suma el extra de ayudante de la maceta y el ayudante gana la experiencia y el Beat de ayudante de la semilla.
  - «Completar ya» en el jardín propio: la flor termina de crecer al momento por 1 corazón por hora que falta (mínimo 1).
  - Toda petición tiene respuesta: lo no válido solo desbloquea el jardín, sin mensaje. Sin respuesta, el jardín y su tienda dejaban de responder toda la sesión.
- 159 pruebas automáticas (`pruebas/`: `py -3 -m unittest pruebas.test_private_server pruebas.test_distribution`), con varios clientes simulados a la vez.

**Pendiente de confirmar con el juego instalado:**
- Mensajero, parejas y juego en pareja entre dos jugadores reales: probado con un cliente real (entra al lobby con la lista, el diario de pareja y los bloqueados) y con clientes simulados, no con dos juegos a la vez. El significado del icono de cada amigo (se envía 0) y de la primera lista del 148 (se envía vacía) no se ha descifrado.
- Que la música reconstruida produzca las mismas cabeceras en todas las PCs (mismo juego, misma versión). Si una canción no suena en otra PC, comparad `data/music-catalog.json`.

Fases siguientes: invitaciones a sala; por ahora hay dos canales («Libre 1» y «Fam batalla 1», que hace falta para la partida rápida de Fam) que llevan al mismo servidor, para que todos se vean (separar canales exigiría un puerto por canal: el juego no dice en cuál está; `--layout` permite más) y probar las salas con varias personas en distintas PCs (inicio sincronizado y puntuaciones de todos). Lo que falte se descubre con el juego instalado:

1. Inicia el servidor en tu PC con una cuenta de prueba y abre la consola en vivo (`herramientas\live_console.py`).
2. En el juego, entra al lobby, abre la lista de jugadores, la lista de salas e intenta entrar en una sala.
3. Cada petición que el servidor aún no conoce aparece como `!!` (`unimplemented`) con su identificador y su contenido. Esa es la información para implementarla.
