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

- **Caja de la suerte:** solo da Beat y corazones. Falta el premio de objeto (ITEM_GET, depende de la caja aleatoria) y el de experiencia (EXP_GET, habría que mandar también la subida de nivel).
- **Música:** `tutorial_mission.snb` (la música del tutorial) no se puede reconstruir: ningún audio del juego tiene una cabecera compatible.
- La batalla (113, 115 y 118) no tiene envío en el juego: solo aparece en la tabla de nombres.
- **Otros:**
  - XIGNCODE y GameGuard: 167 y 267;
  - aviso de objetos raros en el chat: 2081 → 2082 (depende de la caja aleatoria).

No existen en este juego (no tienen ni envío ni receptor): ponerse de pie (51/53), cambiar ropa 82, MyRoom y tablón (102, 300–317), ranking 173, lista de deseos (123–126; los deseos van por correo), comprar partes 106, cerrar sesión 610, mapa 759, tutorial 194, notas del mensajero 523, 140/141 del correo, opciones 525, bloqueo antiguo 534 (el actual es 566) y pareja del mensajero 550. Renombrar (556) solo se abre si el servidor manda 181, y no hace falta.

## 3. Preparar la alfa

- [ ] Icono del ejecutable (falta la imagen).
