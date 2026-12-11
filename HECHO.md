# Lo que ya funciona

Estado a 10 de diciembre de 2026. Lo que falta está en [PENDIENTES.md](PENDIENTES.md) y los detalles técnicos en [SERVIDOR.md](SERVIDOR.md).

**Probado con el juego** quiere decir que se comprobó con el cliente real. Las 159 pruebas automáticas cubren todo lo de esta lista.

## 1. Cuentas y login

- **Cuentas propias** con contraseña guardada con scrypt y sal, nunca en claro ni en los registros. `Crear_Cuenta.bat` pide el género (chico o chica).
- **Login server y game server separados**, con IP pública configurable (modo `local` o `public`).
- **Login capturado del juego real.** El lanzador pide un ticket de un solo uso y lo escribe como ID. *Probado con el juego.*
- **Mensajes de error del login.** El juego muestra el motivo: contraseña, usuario, cuenta o IP bloqueada, o versión. *Probado con el juego.*
- **Cuenta Eñeños.** El servidor comprueba un pase firmado (Ed25519) y lo cambia por un ticket. Nunca contacta con el portero.
- **Protecciones:**
  - límites de conexiones y de paquetes por segundo;
  - plazos para autenticarse;
  - bloqueo tras intentos fallidos;
  - una sola conexión por cuenta;
  - nombres de personaje únicos;
  - se desconecta a quien deja de leer paquetes.
- **Herramientas de administración:** suspender cuentas e IPs, dar oro o cash (`dar`) y cambiar el género (`genero`).

## 2. Lanzador y cliente

- **Parche del cliente** para conectarse al servidor (`--server-ip`).
- **Alerta de XIGNCODE.** Se pulsa OK automáticamente.
- **Resoluciones:**
  - 16:9 de 1280×720 a 4K, además de 1366×768;
  - 16:10 y 21:9;
  - el lanzador solo ofrece las que caben en la pantalla.
- **FPS** sin límite o sincronizados con el monitor.
- **Pantalla panorámica centrada.** Funciona en:
  - la barra de notas, la onda azul y la cuenta atrás;
  - la pantalla de resultados;
  - el texto de la tele;
  - la pantalla de crear personaje.

  *Probado con el juego.*
- **Ventana correcta al arrancar:** ya no toma la de "Please Wait...".
- **Arreglo de la ventana de propuesta de pareja.** El propio juego la borraba nada más crearla.
- **Catálogo de la tienda** reconstruido desde las tablas del juego. Ahora salen 1.176 objetos que antes se perdían, entre ellos «Solicitar pareja». Se rehace solo al cambiar de versión.

## 3. Lobby

- **Dos canales (Libre 1 y Fam batalla 1)** con su ocupación real; llevan al mismo servidor. Se pueden configurar más.
- **Chat del lobby** entre todos los jugadores, con antispam: más de 5 mensajes en 5 s silencian durante 30 s. *Probado con el juego.*
- **Lista de salas** (91 → 95/96, con cambios y cierres en directo). *Probado con el juego.*
- **Detalles de sala** al elegir una de la lista (196 → 197): quién está, canción, BPM y cuenta atrás. *Probado con el juego.*
- **Comunidad > Canal** (171 → 172): todos los conectados, con su sala o el lobby. *Probado con el juego.*
- **Ficha de otro jugador** por nombre (553 → 554). Sale bien con chicas y con cualquier número de cuenta.
- **Respuestas del lobby:**
  - ping (749 → 750);
  - asistencia, colección y tutoriales;
  - lista de Fam (470/15);
  - avisos que no necesitan respuesta.
- **Personajes:**
  - crear personaje con el género de la cuenta;
  - solo ropa básica de un mismo cuerpo;
  - nombre válido.

  *Probado con el juego.*

## 4. Salas multijugador

- **Crear sala, entrar y salir** (27 → 29, 35), con dueño y traspaso cuando el dueño sale. *Probado con el juego.*
- **Hasta 8 jugadores** por sala (4 parejas en los modos de pareja).
- **Espectadores**: hasta 8 por sala. Se entra a mirar cuando no quedan puestos de jugador, o se cambia con el botón de la sala (o el dueño mueve a alguien); ven la partida y los resultados sin jugar.
- **Puestos abiertos y cerrados:** los 8 abiertos al crear la sala. El dueño puede abrir y cerrar los vacíos (87/88). *Probado con el juego.*
- **Nombrar master** desde el menú del jugador (175 → 86). *Probado con el juego.*
- **Expulsar** desde el menú del dueño (108): al expulsado le sale «Usted fue expulsado» y no puede volver a esa sala.
- **Emociones de dos** (58–61, 66/67): pedirla a otro jugador, aceptar o rechazar, y la animación para toda la sala.
- **Ropa nueva en la sala:** al guardar un conjunto, los demás lo ven (83).
- **Invitar a sala:**
  - lista de quién está en el lobby (131 → 132);
  - invitación, aceptar o rechazar (544–549);
  - el invitado entra solo.

  *Probado con el juego.*
- **Chat de sala** con el bocadillo sobre quien escribe y antispam. *Probado con el juego.*
- **Vestidor** (2009 → 2010). Sin él, la sala se quedaba bloqueada. *Probado con el juego.*
- **Chicas y chicos** con su cuerpo y su cara en la sala, la ficha y el inventario. *Probado con el juego.*
- **Partidas:**
  - canción e inicio solo del dueño;
  - puntuaciones visibles para todos;
  - modos por equipos, y quien entra va al equipo con menos gente;
  - no se puede cambiar de canción mientras alguien sigue tocando;
  - los resultados esperan a quien sigue jugando;
  - una partida abandonada no bloquea la sala;
  - la nota de cada jugador al terminar la canción (225): «All Wow», «All Combo» o ninguna, y el juicio medio de la barra espaciadora. El juego no espera respuesta; el servidor la guarda en el registro como `song_grade`.
- **Experiencia y Beat por canción**, guardados en el personaje y con subida de nivel. *Probado con el juego.*

## 5. Tienda e inventario

- **Comprar objetos** (104 → 105) con cash, bonus, Beat, corazones o puntos, y los saldos correctos.
- **Duración de lo comprado:** lo comprado por 1, 7 o 30 días se ve con su tiempo restante y lo indefinido como indefinido. Antes salía al revés: el juego usa otra numeración en el inventario que en la tienda. Solo se venden las duraciones que ofrece cada objeto.
- **Inventarios grandes:** con 249 objetos o más ya se puede entrar.
- **Ponerse ropa y guardar conjuntos** (109, 228).
- **Corazones:**
  - saldo visible;
  - enviar corazones a otro jugador con el efecto en la sala (226 → 227);
  - paquetes de corazones que se usan desde el inventario (184).

  *Enviar: probado con el juego.*
- **Anillos:** se comprueba a quién se manda (237 → 238). La compra responde «no disponible» en vez de colgarse.

## 6. Mensajero

- **Lista de amigos** con grupos: Bloqueados, Enviadas, Solicitudes, Amigos y hasta 18 propios.
- **Solicitudes, aceptar y borrar amigos**, y bloquear y desbloquear.
- **Susurros y mensajes instantáneos**, con antispam.
- **Gritar** gratis a todos los conectados (539 → 540, uno cada 2 minutos) y **altavoz** de pago (560 → 561): con Cash al precio de la tienda, con corazones (una décima parte) o con cupón.
- **Visitar a un amigo** (562 → 563): dice si está conectado y en qué sala.
- **Perfil del diario:** descripción, cumpleaños y objetos propios.
- **Correo y regalos:** cartas entre jugadores, regalar objetos de la tienda o corazones, deseos, buzón al entrar y aviso en caliente, leer, borrar y recoger el regalo en el inventario.
- **Buzón de notas** (2051/2052): cada mensaje instantáneo deja una nota en la 4.ª pestaña del buzón del destinatario, que puede borrarla. Dura 30 días.

## 7. Parejas

- **Proponer pareja** con el objeto «Solicitar pareja», aceptar o rechazar, y felicitación a los dos. *Probado con el juego.*
- **Inventario de pareja** con joya, pose, fondo y skin básicos.
- **Tienda de pareja** (General → Pareja): poses, fondos, skins y joyas para los dos, y las de boda solo casados.
- **Diario de pareja**: días de enamorados, nivel de amor, decoraciones y mensaje, sin cierres del juego. *Probado con el juego.*
- **Nivel de amor** con la tabla del propio juego, que sube jugando juntos en la misma sala.
- **Juego en pareja** (147 → 148) durante la partida.
- **Fiesta de parejas** (modo 3): parejas de dos en la sala, no se empieza con una pareja incompleta, marcador y corazones de cada pareja durante la canción y resultados con la puntuación real (antes salía 0).
- **Escenario amistoso, Parejas al ataque y Salta salta** (modos 9, 15 y 19): parejas en la sala, puntuación durante la canción (combo de pareja y tiempo de Beat en el 15, saltos sincronizados en el 19) y resultados con la puntuación real. Salta salta se puede jugar solo.
- **Más modos con marcador**: Sin parar (17 y 18), Mucho Beat (13), La rebelión de Rodolfo (20), Escalera del destino (21) y Revientate bomba (4). Batalla Fam (22) ya no se congela y decide las rondas. Arreglado el paquete de Batalla en equipos (2 y 7), que podía cerrar el juego.
- **Bomba siguiente (149):** tras explotar, el juego pide la bomba y el servidor la da al siguiente jugador.
- **Caja de la suerte** (2004/2005) en la sala de espera: aparece de vez en cuando, el primero que la pulsa se la queda y gana Beat, corazones o experiencia.
- **Segunda tanda de modos**: Torneo de batalla (27) con rival simulado, Equipo Pang Pang (25), Capturar WOW (23) con estrellas, Título ¡Arriba! (14) con votos, la bomba de Revientate bomba (4), Fiesta de encuentros (5) con parejas, eliminaciones en Sobrevivencia (8) y los subcomandos 4/5 de Derrota al monstruo (30).
- **Tercera tanda de modos**: duelos de Batalla de puntaje (12) y del Baile 1:1 (16), veredicto de las rondas de Rodolfo (20), la Escalera del destino (21) con peldaños y cajas de premio, y la vida del jefe y las cartas de premio de Derrota al monstruo (30).
- **Derrota al monstruo (30) completo**: ataques del jefe según su vida, racha de WOW de la sala, coste en Beat al empezar y corazones por la segunda carta.
- **Sin paquetes sin respuesta en los registros**: montar juntos e ir de la mano (2011, 2038), texto de las emociones en el chat (98) y desbloqueo del jardín de flores (2034).
- **Jardín de flores**: jardín guardado por personaje con nivel y piel, tienda del jardín, macetas, plantar, regar, cosechar con recompensas de la tabla y visitar el de otro.
- **Ayudantes del jardín**: pedir ayuda en el jardín de otro (gratis 3 veces al día, luego 3 corazones), aceptarla o rechazarla, recompensa para el ayudante y «completar ya» con corazones.
- **Ruptura de pareja.**
- **Anillos de la pestaña Corazón** (237–246): se compran para la pareja, cada uno recibe su anillo al momento y se activa; la lista vuelve al entrar en el juego.
- **Bodas** con «Boda feliz» (pide nivel de amor 15) o «Gran boda»: pedirla, aceptar o rechazar, ceremonia en la sala y casados en el diario.
- **Divorcio** pedido (la pareja lo acepta) o inmediato por 20 corazones.
- **Colgante del destino:** cuestionario de 30 preguntas, guardar y leer (269–271).

## 8. Amigo secreto

- Pareja asignada al azar entre personajes sin pareja (292/293).
- Medidor con puntos por partida jugada en la misma sala, y premio por correo: oro en los niveles 1 a 4 y, en el 5, el accesorio FootHold elegido (chico o chica), por un mes.
- **Extras de boda** (solo casados): historia de amor e historia de boda con sus recompensas (EXP de boda y objetos por correo), nivel de boda que mejora el anillo (1 a 12) y «Recuerdo infinito» (un objeto deja de caducar). El árbol del amor contesta, pero no se puede jugar: no hay agua del amor.
- **Horóscopo** del diario (298 → 299) por 1 corazón, **emoción especial** en la sala de espera (1504 → 1505) y la tienda de eventos contesta sin colgarse (211 → 212).
- **Ranking** (231–236, 285/286): nivel, popular (por amigos), pareja y boda, con páginas y búsqueda por nombre. También Fam (por puntos) y guerra de Fam. **Semana pasada:** foto semanal de todos los tableros, que también da el puesto anterior de cada uno.

## 9. Fam

- **Crear Fam** con el objeto «Crear Fam» (SN 1), con nombre, presentación y marca.
- **Invitar** desde la Comunidad y **pedir unirse** desde el Diario (el líder o sublíder acepta o rechaza y el juego manda el correo).
- **Salir, expulsar y disolver**, **rangos** de líder a miembro con sus nombres, **chat de Fam**, presentación, URL, marca, nombre y **nuevo líder** (estos dos con sus objetos de la tienda).
- **Diario de Fam:** ficha de la Fam y de sus miembros, asistencia diaria (+10 puntos), subir de nivel con los puntos de la tabla del juego, inventario con el skin y **tablón** de mensajes.
- **Puntos de Fam:** 1 por cada canción que juega un miembro. Aviso a los demás al conectarse.
- **Historia de Fam:** las 200 historias del juego; el progreso se guarda y la recompensa da los puntos de Fam de la tabla y pasa a la siguiente.
- **Guerra de Fam:** una Batalla Fam entre dos Fam distintas queda en el historial (ganada, empatada o perdida), da puntos de Fam y cuenta para el ranking de guerra.
- **Partida rápida de la Batalla Fam** (2040/2041): registrar 2, 3 o 4 jugadores de la Fam, emparejar con otra Fam del mismo tamaño, el líder crea la sala en el canal «Fam batalla 1» y los demás entran solos, cada Fam en su equipo.
- **Ganadores de la Batalla Fam** (470/0x18): una temporada por semana (de lunes a domingo); gana la Fam con más puntos de guerra (3 por victoria y 1 por empate). Salen las 20 últimas semanas terminadas.
- **«[Fam]»** junto al nombre en la sala.

## 10. Repositorio

- **Carpetas ordenadas:** `servidor/`, `cliente/`, `herramientas/` y `pruebas/`.
- **Manifiesto de versión y auditoría:** el paquete no incluye el juego, la música ni datos de jugadores.
- **Comprobación en GitHub** sin conversión de finales de línea.
- **159 pruebas automáticas** con varios clientes simulados a la vez. Ya no fallan con el PC cargado: esperan a que llegue cada respuesta en vez de un tiempo fijo.
- **Alfa:** [GUIA_TESTERS.md](GUIA_TESTERS.md) (instalar, entrar y avisar de fallos) y `herramientas/otro_cliente_sandboxie.ps1` para abrir más copias del juego en un PC con Sandboxie.
- **Copias de seguridad** de las bases de personajes y cuentas al arrancar, cada hora y al cerrar el servidor, con las 48 últimas.
