# Lo que falta probar en el juego

Estado a 10 de diciembre de 2026. Todo esto ya está programado y pasa las pruebas automáticas, pero no se ha probado con el juego. Lo que falta programar o decidir está en [PENDIENTES.md](PENDIENTES.md).

**Cómo probar:**
- Deja abierta la consola en vivo (`herramientas\live_console.py`). Cualquier petición que el servidor no conoce sale como `!!` con su número. Apúntalo.
- Si el juego se cierra o se queda esperando, anota qué pulsaste justo antes y la hora.
- Para dar Cash o Beat a una cuenta de prueba, usa `dar` (ver [SERVIDOR.md](SERVIDOR.md)).

Marca cada punto con `[x]` cuando funcione. Si no funciona, escribe debajo qué pasó.

---

## 1. Con un solo jugador

### Tienda e inventario
- [ ] **Duración de lo comprado:** comprar una prenda, un accesorio y un conjunto por 1 día y otro indefinido.
  - El de 1 día muestra el tiempo que le queda («0 día(s) 23 hora(s)»); el indefinido, «Período indefinido» o «Ilimitado».
  - Las dos prendas se pueden poner y guardar en el armario (con el primer arreglo, la de 1 día no se dejaba poner).
  - Igual al volver a entrar y con un regalo recibido por correo.
  - Se cobra el precio de la opción elegida.
- [ ] **Vender** una prenda, un accesorio y un conjunto desde la papelera del inventario.
  - El Beat que recibes debe coincidir con el que muestra el aviso de venta.
  - No deja vender lo que llevas puesto ni los anillos de pareja.
- [ ] **Usar un paquete de corazones** desde el inventario. Debe desaparecer y sumar los corazones.

### Diario
- [ ] **Horóscopo:** elegir sangre y signo. Gasta 1 corazón y sale el texto. Sin corazones, sale el aviso de error.
- [ ] **Ranking:**
  - Abre la ventana: deben salir los tres primeros de cada pestaña (nivel, popular, pareja y boda).
  - Cambia de página y de pestaña.
  - Busca a un jugador por nombre.
  - Pestaña Fam: las Fam por puntos. Pestaña de guerra: solo las Fam que han jugado alguna guerra. «Semana pasada» sale vacía la primera semana; desde la segunda, muestra la clasificación del lunes.
  - En la fila de Fam salen dos números: comprobar cuál es los puntos y cuál el nivel.
  - Desde la segunda semana, la flecha o el número de puesto anterior: comprobar que sale bien (el servidor manda el puesto de la foto del lunes, o 0 si no estaba).

### Mensajero
- [ ] **Gritar** gratis. Lo ve todo el mundo conectado, también quien grita, y el segundo grito antes de 2 minutos no sale.
- [ ] **Altavoz**, una vez con cada forma de pago:
  - Cash: 880 Cash para el servidor y 240 para el canal.
  - Corazones: 88 y 24, una regla propia.
  - Cupón.

  En los tres casos el mensaje sale para todos y se descuenta el saldo o el cupón. Sin saldo, sale el aviso de «sin Cash».

### Jardín de flores
- [ ] Comprar, plantar, regar y cosechar.
- [ ] Al cosechar, la semilla desaparece del almacén al momento.
- [ ] «Conservar semillas» la devuelve al almacén.
- [ ] El premio aleatorio llega por correo y se recoge. Hay que ver si sale demasiado o demasiado poco.
- [ ] «Completar ya» cuesta 1 corazón por hora que falta.

### Correo
- [ ] El buzón al entrar, «recibir todo» y borrar.

### Sala (solo)
- [ ] **Barra de tiempo de un evento:** sale «No es tiempo del evento» y el botón no se queda bloqueado.

### Música
- [ ] Probar canciones del grupo que se use. La consola avisa con `musicdata_unavailable` de las que faltan en el catálogo.
- [ ] **Canciones recuperadas:** al abrir `Launcher.bat` sale una vez «Reintentando las canciones que no se recuperaron...». Después suenan Let Me Go (STEEP), SIGNAL (Phrenia), Reach the Stars y Five O Clock (JEKK) y Tree Of Life (Kellee Maize), también como música del lobby.

---

## 2. Con dos jugadores

Hacen falta dos clientes, por ejemplo con Sandboxie.

### Mensajero y correo
- [ ] **Visitar a un amigo:**
  - Si está en el lobby, te lleva a su canal.
  - Si está en una sala, a esa sala.
  - Si no es tu amigo o no está conectado, no te lleva a ningún sitio.
- [ ] **Correo:** una carta, un regalo de la tienda, enviar corazones y un deseo. Al otro le llega el aviso en el momento.
- [ ] **Buzón de notas** (4.ª pestaña del buzón): un mensaje instantáneo deja una nota al destinatario, también si no estaba conectado (le sale al entrar).
  - Abrir el buzón: la nota sale con el remitente, el texto y los días que le quedan (30).
  - Marcarla y Eliminar: desaparece y no vuelve al entrar otra vez.
  - Si la nota no sale con el buzón abierto, cerrarlo y abrirlo.

### Sala
- [ ] **Expulsar:**
  - El dueño expulsa al otro desde su menú y al expulsado le sale «Usted fue expulsado».
  - Si intenta volver a esa sala, no puede.
  - Un jugador que no es el dueño no puede expulsar.
- [ ] **Emociones de dos:**
  - Pedírsela al otro: debe salirle la ventana para aceptar o rechazar.
  - Si acepta, la animación de los dos la ve toda la sala. Si rechaza, sale el aviso.
- [ ] **Ropa nueva en la sala:** uno guarda otro conjunto y el otro lo ve cambiado sin salir.
- [ ] **Espectadores:**
  - Pasar a mirar y volver.
  - Jugar una partida con un espectador: no juega, pero ve la partida y los resultados.
  - El chat del espectador (el grupo del 48 no está comprobado en el cliente).
  - El dueño no puede pasar a mirar.
- [ ] **Emoción especial** (objeto de la sala de espera): se gasta el objeto y los dos ven el efecto.
- [ ] **Caja de la suerte** (2004/2005): esperar en la sala de espera (sale cada 4 a 10 minutos y se va al minuto).
  - Los dos la ven; la grande dice «Ya llegué~~!!!» en el chat.
  - El primero que la pulsa se la queda: los dos ven la animación y al ganador le sale «Recibiste Beats~~!», «Recibiste corazones~~!» o «Recibiste EXP~~!» y le suben (la experiencia, también el nivel si toca).
  - Si nadie la pulsa, se va; si se empieza la partida, también. Al volver a la sala no reaparece.

### Parejas
- [ ] **Diario de pareja:** la cara de la chica sale bien. Guardar el mensaje y las decoraciones.
- [ ] **Nivel de amor:** jugar juntos en la misma sala y ver que sube a buen ritmo.
- [ ] **Tienda de pareja** (General → Pareja):
  - Comprar una pose o un fondo; la ventana se cierra sin que el juego se cierre.
  - Lo tienen los dos y se puede poner en el diario.
- [ ] **Anillos de la pestaña Corazón:** comprar uno para la pareja. A los dos les llega y se activa. Hay que comprobar también la duración (día, semana, mes o permanente).
- [ ] **Bodas:**
  - Pedirla con «Gran boda» y aceptar.
  - La ceremonia sale en la sala y después aparece el diario de casados.
- [ ] **Extras de boda** (casados):
  - **Historia de amor y de boda:** avanzan jugando, se cobra la recompensa y llega el correo con los objetos.
  - **Anillo de boda:** mejora al subir de nivel de boda. Se ve al volver a abrir el diario. El nivel de boda solo se ve en el anillo: en el diario sigue saliendo el nivel de pareja.
  - **«Recuerdo infinito»:** el objeto elegido deja de caducar y el 357 se gasta.
  - **Árbol del amor:** debe contestar sin colgarse, aunque no se puede jugar (no hay agua del amor).
- [ ] **Divorcio:** pedido (el otro lo acepta) e inmediato.
- [ ] **Montar juntos e ir de la mano.** Las emociones salen escritas en el chat del otro.

### Amigo secreto
- [ ] Jugar en la misma sala hasta llenar el medidor.
- [ ] El premio llega por correo: Beat en los niveles 1 a 4 y, en el 5, el accesorio elegido (distinto para chico y chica), por un mes.

### Jardín
- [ ] **Ayudantes:** ayudar en el jardín del otro (3 veces gratis al día, después 3 corazones), aceptar o rechazar la ayuda y recoger la recompensa.

### Fam
- [ ] **Crear Fam** con el objeto «Crear Fam» (SN 1) desde la tienda. Sale «Una Fam fue creada» y el lobby la muestra.
- [ ] **Invitar** desde la Comunidad: al otro le sale la invitación. Si acepta, los dos lo ven en la lista de miembros.
- [ ] **Pedir unirse** desde el Diario y que el líder lo acepte; al nuevo le llega el correo.
- [ ] **Rangos, chat de Fam, presentación y URL:** los cambios llegan a los dos al momento.
- [ ] **«[Fam]»** junto al nombre en la sala.
- [ ] **Diario de Fam:** la pestaña de la Fam aparece, la asistencia funciona una vez al día y el tablón deja escribir y borrar.
  - Si la pestaña de la Fam nueva no aparece: el nombre de la Fam va en la ficha (554) en un sitio sin confirmar. Avísame.
- [ ] **Historia de Fam:** jugar con miembros de la Fam hasta cumplir la primera historia (crear la Fam y 10 de lo que pida). Al recoger la recompensa suben los puntos de Fam y pasa a la siguiente historia, también en la pantalla de los demás miembros.
- [ ] **Salir y expulsar**, y **disolver** cuando solo queda el líder.
- [ ] **Cambiar líder, marca y nombre** con sus objetos de la tienda (SN 23, 707 y 709).
- [ ] Al cambiar de canal, al otro le sale «Acaba de conectarse…» (puede salir en cada cambio de canal).

---

## 3. Con varios jugadores (4 a 8)

- [ ] **Salas de 8 plazas:** entrar 7 u 8 jugadores. Con la sala llena, el siguiente entra a mirar.
- [ ] **Fiesta de parejas** (modo 3) con 2 y con 4 parejas:
  - Cambiar de pareja con los botones de color.
  - No deja empezar con una pareja incompleta.
  - El marcador y el medidor de corazón se mueven.
  - En los resultados sale la compatibilidad.
  - Ajustar el medidor de corazón si se llena demasiado rápido o demasiado lento.
- [ ] **Escenario amistoso, Parejas al ataque y Salta salta** (9, 15 y 19):
  - Suben las puntuaciones y el medidor.
  - En Parejas al ataque llega el tiempo de Beat.
  - En Salta salta saltan juntos.
- [ ] **Modos de la primera tanda** (2, 4, 7, 13, 17, 18, 20, 21 y 22): la puntuación sube durante la canción y llega a los resultados.
- [ ] **Segunda tanda de modos** (4, 5, 8, 14, 23, 25, 27 y 30): ajustar el rival del torneo, las estrellas, la bomba y la eliminación tras 10 Miss. En Fiesta de encuentros, ver cuándo salen las parejas (166).
  - En Revientate bomba, tras cada explosión el juego pide la bomba siguiente (149): debe salir una sola vez, en el siguiente jugador.
- [ ] **Tercera tanda de modos** (12, 16, 20, 21 y 30):
  - Ajustar la duración de duelos y peleas, la vida del jefe y los premios.
  - En la escalera, comprobar el sentido de los carriles.
- [ ] **Derrota al monstruo** (30):
  - Los ataques se ven y se esquivan con WOW.
  - El Beat y los corazones no se descuentan dos veces.
- [ ] **Batalla Fam** (22):
  - Pasa de ronda.
  - Todas las canciones del grupo deben estar en el catálogo; si no, ese jugador se queda esperando.
  - **Guerra de Fam:** si cada equipo es de una Fam distinta, al terminar sale en el historial de guerras del Diario (ganada, empatada o perdida) y en el ranking de guerra.
  - **Partida rápida** (2040, botón de «Mi Fam», dos Fam con dos jugadores conectados cada una): cada Fam se registra con «2 vs 2»; al registrarse la segunda, al líder de la primera le sale el aviso de 10 s y pasa solo al canal «Fam batalla 1» a crear la sala; a los demás, el aviso y entran en ella. Cada Fam queda en un equipo y al acabar cuenta como guerra de Fam.
    - Cancelar antes de emparejar: sale el aviso de cancelación a los de esa Fam.
    - Mientras está registrado, el dueño de otra sala no puede empezar la partida (lo bloquea el propio juego).
    - Si el cambio de canal falla o se queda parado, avísame: es lo que menos se ha podido comprobar.
  - **Ganadores de la Batalla Fam** (470/0x18): la semana después de una guerra, la lista de ganadores muestra la temporada 1 con el nombre de la Fam y las fechas de lunes a domingo. La semana en curso no sale.

---

## 4. Desde otra PC (antes de la alfa)

- [ ] Conectar desde otra PC: puertos abiertos, cortafuegos y `server.example.json`.
- [ ] Crear una cuenta nueva siguiendo las instrucciones para testers.
- [ ] Las canciones suenan igual en las dos PC (misma versión del juego).

---

## Reglas propias que hay que ajustar jugando

Estos valores no salen del juego; los decidimos nosotros:

| Qué | Valor actual |
|---|---|
| Altavoz pagado con corazones | la décima parte del precio en Cash (88 y 24) |
| Horóscopo | 1 corazón |
| Ayudas gratis en el jardín | 3 al día; después, 3 corazones |
| Premio aleatorio del jardín | el valor de la tabla como porcentaje |
| Popularidad en el ranking | número de amigos |
| Experiencia de pareja por canción | 100 + 5 × la experiencia de canción de los dos |
| Puntos de Fam | +10 por asistencia al día y +1 por canción de cada miembro |
| Guerra de Fam | 30 puntos de Fam si gana, 10 si empata y 5 si pierde |
| Ranking de guerra | 3 por victoria y 1 por empate |
| Caja de la suerte | cada 4 a 10 min en la sala de espera, dura 60 s; 300 Beat, 3 corazones o 100 de EXP; la grande (10 %), 10 corazones |
