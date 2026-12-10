# Modos 4 (Revientate bomba) y 5 (Fiesta de encuentros)
R = leído en full.asm (dirección). I = inferido. Cuerpos desde el cursor 4, little endian.

## Modo 4 — CGameStage_MainGame_Bomb (fábrica 0x85d849, ctor 0x87cba9)
* Sala: con <2 jugadores, CANNOT_SINGLE_PLAY. Con ≥2 deja empezar sin comprobar equipos (R, tablas 0x540781/0x5407a9 → 0x5403a1).
* Registra solo **151** → 0x87e1dc y **154** → 0x87dcaa (R 0x85d849). No hay 73/75/187.
* Envía solo el **153** (15 bytes), uno por nota, salvo los espectadores (R 0x87d671, 0x87dff6). No hay emisores de 149, 150 ni 152 en la clase.
  - Nota tocada (0x87e0f0): `u32 v | u16 A | u16 carril | u16 noteKey(idx+1) | u8 juicio | f32 tiempo` (R 0x87e10d–0x87e184).
  - Variante sin nota (0x87d6d0): `u32 v | u16 A | u16 0xFFFF | u16 0 | u8 juicio | f32` (R). Es el mismo formato que el 72 sin los 3 bytes finales.
* **154** (receptor 0x87dcaa, 16 bytes): `u8 slot | u32 TOTAL | u16 A | u16 carril | u16 noteKey | u8 juicio | f32 tiempo` (R 0x87dcb5–0x87dd35).
  0x802606(slot, TOTAL, 0) **asigna** el total (R 0x87dd43). Es el único llamador en la clase: la puntuación propia solo cambia con el 154 (R).
  Juicio 0xFF salta los efectos. Con carril −1 no hay efecto de carril (R 0x87dd54, 0x87dd6f).
  **Explosión**: si `slot == portador` (+0x114), la cámara de la bomba está activa (0x5475c1 de +0xaf) y `juicio ≠ 4`, explota en el cliente (0x87d9a0, R 0x87ddc6–0x87ddfc).
  La explosión apaga la cámara (0x7a9ef0(0), R 0x87da79) y no vuelve a explotar hasta el siguiente 151. Si el portador soy yo, efecto de "game over" local (0x7581f9(1)). **No envía nada al servidor.**
* **151** (receptor 0x87e1dc, 8 bytes): `u8 portador | u8 b | u8 c | 5 bytes sin uso` (R 0x87e1ed–0x87e21f). Guarda +0x114/+0x115/+0x116.
  Se ignora si +0x117 == 1 (fin de canción, puesto en 0x87d48b, vtable +0x2c).
  - `portador` (0x755688) marca al personaje con la bomba, enfoca la cámara y la activa.
  - `b` (0x755639) es una segunda marca (I: el portador anterior). Si el id no existe, ninguno de los dos hace nada (bucle, R).
  - Si soy el portador, arranca una cuenta atrás visual (0x757388, R 0x87e46a). `c` va al evento 0xd(portador, c) (I: no identificado → 0).
  - WOW del portador (si soy yo): efecto de "pasar" 0x757bd5 (R 0x87c886). **Quién recibe la bomba lo decide el servidor (I).**
* Esperas y congelación: ninguna espera encontrada (I). Sin 151 no hay bomba. Sin 154 no hay puntuaciones (todo a 0) pero no se congela.
* Riesgos de cierre: `carril` → `[[+0xc3]+0x14][carril*4]` sin comprobar (R 0x87dd95). `noteKey` → `[...+0x9e][key*4−4]` sin comprobar (R 0x87df82). Hay que reenviar los valores del 153.
  `portador` → `[[0xd5b76c]+0x10][slot*8]` (con comprobación de nulo) y 0x8ffda9(slot) (I: sin comprobar). Usar solo slots reales.
* Resultados: 80/81 común. Sin campos especiales encontrados (I).
* **Servidor hoy**: el 153 no está en la lista de main.py:1064 → evento `unimplemented`, sin respuesta. Los bots no juegan (tick_bots excluye el 4). **Roto**: todos a 0 y sin bomba.
* **Esfuerzo M.** Paquetes:
  1. `153` (15 B, partida empezada) → `total[s] += v` → 154 a **toda la sala**: `bytes([s]) + u32 total[s] + body[4:15]`. Es igual que el 72→73, con 2 bytes menos.
  2. Bomba (I, propuesta): ~3 s después del primer 153, `portador` = primer jugador vivo por orden de slot. Enviar a todos `151 = [portador, anterior, 0] + 5×0`.
     En el siguiente 153 del portador con carril ≠ 0xFFFF y juicio ≠ 255:
     - WOW (4): pasar al siguiente slot vivo → 154 y luego 151.
     - Otro juicio: el cliente ya ve la explosión. Penalizar (p. ej. `total −= 20%`, o eliminado y fuera del turno) y, tras ~2 s, 151 al siguiente.
     Un temporizador del servidor (p. ej. 8 s sin nota del portador) también pasa la bomba.
  3. Fin: 81 normal con `total[s]`.

## Modo 5 — CGameStage_MainGame_Meeting (fábrica 0x85d8be, ctor 0x8a0bf5)
* Sala (R 0x5400f6–0x540152): con <2 jugadores, CANNOT_SINGLE_PLAY. Con ≥2, para cada equipo ≠ 0 cuenta género 0 (n0) y 1 (n1) (`[jugador+0x10]+8`).
  Exige `n0 ≥ 2 && n0 == n1`. Si no, sale WAITROOM_COUPLE_NOT_READY (0xac9d60). Los de equipo 0 se ignoran: con todos en equipo 0 (el servidor hoy) **pasa siempre**.
  El "4 a 8 jugadores, mitad y mitad" debe comprobarlo el servidor (I).
* Registra **162** → 0x89cdb8, **164** → 0x89fae5, **166** → 0x89e3c7 y **551** → 0x89c28f (R 0x85d8be).
* Envía (no los espectadores):
  - **161** vacío al cargar, junto a 70 y 89 (R 0x89cb4a–0x89cbc8).
  - **163** (17 B) por nota: `u32 v | u16 A | u16 carril(−1) | u16 noteKey(0) | u8 juicio | f32 | u8 tipo | u8 pareja`. Lo envían 0x89d088 (sin nota) y 0x89e090 (con nota).
    `tipo`/`pareja` según la fase `[+0x108]` (1 o 2), que fija el **guion de la canción** (callback del controlador +0x5c → 0x89d30b, R tabla 0xb7485c).
    Valores: `tipo = 1` si es mi turno de elegir (fase 1 chico / fase 2 chica) y `pareja` = el slot elegido (0x9010ce). `tipo = 3` si me eligen. `tipo = 2` fuera de fase (R 0x89cfe0–0x89d032).
  - **165** `[u8 slotElegido]` (1 B) al pulsar una tecla de función: 0x89d438(tecla) → 0x901037 busca el slot del **otro género** con ese índice. Si no hay, 0xFF (R 0x89d47b–0x89d4f3).
* **162** (respuesta al 161): `u8 n | n × {u8 slot, u8 índice}`. `índice` es el orden del jugador dentro de su género, 0..3 (0x901050 y 0x8ffd5b, R 0x89cde5–0x89ce4f).
  Las tablas +0x20 (género 0) y +0x24 (género 1) relacionan índice y slot (R 0x901037, 0x9010ce). Un slot sin jugador se salta (R 0x89ce24).
* **164** (22 B): `u8 slot | u32 TOTAL | u16 A | u16 carril | u16 noteKey | u8 juicio | f32 | u8 tipo | u8 pareja | u32 bonus` (R 0x89faf4–0x89fba7).
  - `tipo == 2`: asigna TOTAL al slot.
  - `tipo == 1` con `pareja ≠ 0xFF`: asigna TOTAL al slot, y a `pareja` le asigna su puntuación actual + `bonus` (R 0x89fbbe–0x89fbfb).
  - `tipo == 3`: no asigna nada (R). La puntuación solo cambia con el 164 (los tres 0x802606 están aquí).
* **166**: `u8 n | n × {u8 slotA, u8 slotB(0xFF = solo)}`. Son las parejas finales: 0x901326 y la animación de unión. Pasa la UI a la fase 2 (0x8ff1cf(2), R 0x89e3c7–0x89e4ac).
* **551** (29 B): `u32 id | 20 B nombre | u8 | 4 B` → aviso de tipo 3 (R 0x89c28f–0x89c33b). Es opcional (I).
* Congelación: ninguna espera encontrada (I). Sin 162 las teclas eligen 0xFF y nadie forma pareja. Sin 164 todos quedan a 0. Sin 166 no hay final de parejas.
* Riesgos: en el 164, `carril` → `[[+0xdc]+0x14][carril*4]` sin comprobar (R 0x89fc8c–0x89fca2).
  Con `tipo 1`, `pareja` → `[[+0xf4]+0xc][pareja*4]` sin comprobar (R 0x89fbe6): debe ser un slot real o 0xFF.
* **Servidor hoy**: 161, 163 y 165 → `unimplemented` (no están en main.py:1064). Todos en equipo 0, sin comprobar géneros. **Roto**: 0 puntos, sin orden ni parejas.
* **Esfuerzo M** para que se pueda jugar (162 + 164) y **L** para las parejas fieles al original (no se sabe cuándo se enviaba el 166 ni la regla del bonus).
  1. `161` → 162 a todos: chicos y chicas, cada grupo ordenado por slot con índices 0..n−1.
  2. `163` → `total[s] += v` → 164 a todos: `[s] + u32 total[s] + body[4:15] + [tipo', pareja'] + u32 bonus`.
     Usar `tipo' = 2`, `pareja' = 0xFF` y `bonus = 0` (seguro). Opcional (I): con tipo 1 y WOW, `tipo' = 1`, `pareja` real y un bonus pequeño.
  3. `165 [t]` → guardar la elección `elige[s] = t` (validar que t es un slot del otro género o 0xFF). Sin respuesta (I).
  4. Cuando todos hayan elegido en la fase 2 (o tras ~N s sin 165), enviar 166 con las parejas mutuas (`elige[a] == b && elige[b] == a`) y los demás `(slot, 0xFF)`.
  5. Fin: 81 con `total[s]`. Opcional: `couple_results` para las parejas mutuas.
