# Lo que falta

Estado a 11 de diciembre de 2026. Aquí solo está lo que falta programar o decidir. Lo que ya está hecho y falta probar en el juego está en [PROBAR.md](PROBAR.md).

## 1. Hace falta decidir

El juego no trae estos datos; hay que elegirlos antes de programarlos.

- [ ] **Caja aleatoria** (184 → 185): qué da cada una de las 394 cajas y con qué probabilidad.
- [ ] **Combinación «Lala Jackpot»** (2015 → 2016): qué sale al combinar.
- [ ] **Árbol del amor**: cómo se consigue el agua del amor (60 aguas en la tabla, 10.000 Beat cada una). Sin agua no se puede jugar.
- [ ] **Eventos de sellos y de palabras** (208, 210 y 220): cuándo se activan y qué premios dan.
- [ ] *(Opcional)* Gastar el objeto 124 «Solicitar pareja» al proponer pareja.

## 2. Falta programar

- **Música:** `tutorial_mission.snb` (la música del tutorial) no se puede reconstruir: ningún audio del juego tiene una cabecera compatible.
- **Paquetes que el juego no ha mandado en ninguna prueba;** se harán cuando se prueben esas partes:
  - bomba: 149 (`CBombEvent_ReqBombMission`, una petición con temporizador). La puntuación (153) y la bomba (151) ya están hechas;
  - partida rápida de Fam: 2040 (`GameStage_FamQuickMatch`, buscar rival para la Batalla Fam automáticamente);
  - instancias: 2051.

  La batalla (113, 115 y 118) no tiene envío en el juego: solo aparece en la tabla de nombres.
- **Sala:** caja de la suerte (2004/2005), solo si el servidor la hace aparecer.
- **Otros:**
  - XIGNCODE y GameGuard: 167 y 267;
  - aviso de objetos raros en el chat: 2081 → 2082 (depende de la caja aleatoria).

No existen en este juego (no tienen ni envío ni receptor): ponerse de pie (51/53), cambiar ropa 82, MyRoom y tablón (102, 300–317), ranking 173, lista de deseos (123–126; los deseos van por correo), comprar partes 106, cerrar sesión 610, mapa 759, tutorial 194, notas del mensajero 523, 140/141 del correo, opciones 525, bloqueo antiguo 534 (el actual es 566) y pareja del mensajero 550. Renombrar (556) solo se abre si el servidor manda 181, y no hace falta.

## 3. Preparar la alfa

- [ ] Icono del ejecutable (falta la imagen).
