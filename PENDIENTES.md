# Lo que falta

Estado a 10 de diciembre de 2026.

## 1. Hecho pero sin probar en el juego

La lista completa para probar, por número de jugadores, está en [PROBAR.md](PROBAR.md).

- [ ] **Cara de la chica en el diario de pareja.** El miembro de 273/5 ya lleva el género.
- [ ] **Nivel de amor.** Usa la tabla acumulada del juego: nivel 2 con 1.575, hasta el nivel 20. Cada canción juntos en la misma sala da 100 + 5 × la experiencia de canción de los dos. Hay que ver si sube a buen ritmo.
- [ ] **Usar paquetes de corazones** desde el inventario: 184 → 185, 128 y 136.
- [ ] **Guardar el diario de pareja**: mensaje y decoraciones (272/6).
- [ ] **Anillos de la pestaña Corazón**: comprar uno para la pareja y ver que a los dos les llega y se activa. La duración (byte 80 del 239: día, semana, mes o permanente) sale del análisis, no de una prueba.
- [ ] **Bodas**: pedirla con «Gran boda», aceptar, ver la ceremonia en la sala y el diario de casados. Y el divorcio, pedido e inmediato.
- [ ] **Fiesta de parejas** (modo 3): con 2 o 4 jugadores, cambiar de pareja con los botones de color, ver que no deja empezar con una pareja incompleta, que el marcador de pareja y el medidor de corazón se mueven durante la canción y que los resultados muestran la compatibilidad. Ajustar el medidor si se llena demasiado rápido o lento.
- [ ] **Escenario amistoso, Parejas al ataque y Salta salta** (modos 9, 15 y 19): ver que suben las puntuaciones y el medidor, que en Parejas al ataque llega el tiempo de Beat y se gana Beat, y que en Salta salta los personajes saltan juntos. Las reglas del tiempo de Beat y los puntos del salto son propias: ajustarlas jugando.
- [ ] **Modos de la primera tanda** (4, 13, 17, 18, 20, 21 y 22, y el arreglo de 2 y 7): ver que la puntuación sube durante la canción y llega a los resultados. En Batalla Fam, comprobar que pasa de ronda (el juego pide la siguiente canción y no sabemos con qué paquete).
- [ ] **Segunda tanda de modos** (27, 25, 23, 14, 4, 5, 8 y 30): probarlos y ajustar las reglas propias (rival del torneo, estrellas, bomba, eliminación tras 10 Miss). En Fiesta de encuentros, ver cuándo enviaba el juego original las parejas (166).
- [ ] **Tercera tanda de modos** (12, 16, 20, 21 y 30): probarlos y ajustar duración de duelos y peleas, vida del jefe y premios. En la escalera, comprobar el sentido de los carriles y si el resultado coincide con lo que dibuja el juego.
- [ ] **Derrota al monstruo (30)**: comprobar en el juego que los ataques se ven y se esquivan con WOW, y que el saldo de Beat y corazones no se descuenta dos veces (el juego también lo resta por su cuenta; el servidor manda el saldo final).
- [ ] **Batalla Fam (22)**: entre rondas el juego pide los datos de la siguiente canción (157). Si no están en el catálogo del servidor, ese jugador se queda esperando: hay que tener todas las canciones del grupo.
- [ ] **Tienda de pareja**: comprar una pose o un fondo en General → Pareja, ver que la ventana se cierra sin cierres del juego, que los dos lo tienen y ponerlo en el diario.

## 2. Parejas

- [ ] **Extras de boda, horóscopo y emoción especial**: probarlos en el juego. El nivel de boda solo se ve en el anillo; los bytes 34/35 del diario siguen con el nivel de pareja.
- [ ] **Árbol del amor**: hace falta decidir cómo se consigue el agua del amor (60 aguas en la tabla, 10.000 Beat cada una) para poder jugarlo.
- [ ] *(Opcional)* Consumir el objeto 124 «Solicitar pareja» al proponer.

## 3. Paquetes que el juego manda y siguen sin respuesta

Ya no queda ninguno de los que salían como `unimplemented` en los registros. Los últimos (2024, 2011, 98, 2034 y 2038) se resolvieron el 10 de diciembre: ver [HECHO.md](HECHO.md).

- [ ] **Jardín de flores**: probarlo en el juego (comprar, plantar, regar, cosechar, visitar). Falta:
  - Ayudantes y «completar ya»: probarlos con dos jugadores y ajustar las ayudas diarias y el precio en corazones.
  - Premio aleatorio por correo: comprobar que llega y se recoge, y ajustar la probabilidad (ahora el valor de la tabla como %). Los premios de cupón faltan (no hay cupones). La experiencia de Fam tampoco (no hay Fam).
  - Comprobar que la semilla cosechada desaparece del almacén al momento y que «Conservar semillas» la devuelve.
- [ ] Probar en el juego montar juntos o ir de la mano (2011 y 2038) y que las emociones salgan escritas en el chat de los demás (98).

## 4. Otras cosas del juego

- [ ] **Salas de 8 plazas**: probar en el juego una sala con 7 u 8 jugadores (antes eran 6) y una Fiesta de parejas con 4 parejas.
- [ ] **Correo y regalos**: probar en el juego una carta, un regalo de la tienda, enviar corazones, un deseo y «recibir todo» del buzón.
- [ ] **Espectadores**: probar en el juego pasar a mirar y volver, una partida con espectadores y el chat de un espectador (el grupo del 48 no está comprobado en el cliente).
- [ ] **Premio del amigo secreto**: probar en el juego que llega el correo y se recoge el accesorio.
- [ ] **Gritar, altavoz y visitar a un amigo**: probarlos en el juego (el precio en corazones del altavoz es una regla propia).
- [ ] **Expulsar, emociones de dos, ropa nueva en la sala, vender objetos y ranking**: probarlos en el juego.
- [ ] **Música:** canciones que faltan en el catálogo. El 157 se queda sin respuesta (`musicdata_unavailable`).

## 5. Funciones que aún no se han tocado

El juego no las ha mandado en ninguna prueba. Se harán cuando se prueben esas partes.

- **Clanes:** 406–495, 2036.
- **Modos de juego:**
  - batalla: 113, 115, 118;
  - bomba: 149–153;
  - cita: 161–165;
  - partida rápida: 2040;
  - instancias: 2051.
- **Eventos (hace falta decidir qué dan, el juego no lo trae):**
  - caja aleatoria: 184 → 185 con la lista de premios (394 cajas, sin probabilidades);
  - combinación «Lala Jackpot»: 2015 → 2016;
  - eventos de sellos y de palabras: 208/210/220 para activarlos.
- **Sala:** caja de la suerte (2004/2005, solo si el servidor la hace aparecer).
- **Otros:**
  - XIGNCODE y GameGuard: 167 y 267;
  - aviso de objetos raros en el chat: 2081 → 2082.

No existen en este juego (no tienen ni envío ni receptor): ponerse de pie (51/53), cambiar ropa 82, MyRoom y tablón (102, 300–317), ranking 173, lista de deseos (123–126; los deseos van por correo), comprar partes 106, cerrar sesión 610, mapa 759, tutorial 194, notas del mensajero 523, 140/141 del correo, opciones 525, bloqueo antiguo 534 (el actual es 566) y pareja del mensajero 550. Renombrar (556) solo se abre si el servidor manda 181, y no hace falta.

## 6. Preparar la alfa

- [ ] Probar la conexión desde otra PC: puertos, cortafuegos y `server.example.json`.
- [ ] Instrucciones para los testers: instalar, crear cuenta y conectar.
- [ ] Icono del ejecutable (falta la imagen).
- [ ] Guardar en el repositorio los scripts de prueba con Sandboxie para varios clientes.
