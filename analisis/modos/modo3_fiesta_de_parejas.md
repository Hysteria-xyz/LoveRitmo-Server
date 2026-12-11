# Modo 3 "Fiesta de parejas" (CoupleMode): especificación desde el cliente

Análisis estático de `LoveRitmo.exe` (LRlab). R = leído en el desensamblado, con dirección. I = inferido.
Scripts y volcados en esta carpeta: `fulldis.py` (desensamblado lineal → `full.asm`), `rtti.py`, `allvt.py` (→ `vtables.txt`), `slk.py`.
Convenciones de paquetes iguales que en `spec_couple.md` (cuerpo desde el cursor 4, little endian).

## 0. Estructuras del cliente usadas abajo
* Información de jugador en sala (`0x806ce4(grupo, slot)`, constructor 0x406efe), R:
  `+8` slot, `+9` grupo (1 = espectador), `+0xa` listo, `+0xb`, **`+0xc` equipo/pareja**, `+0xd` u32.
  En el paquete 34 estos son los bytes 4 (slot), 5 (grupo), **6 (equipo)**, 8 (listo), 9, 7 (R 0x54392d–0x5439ad, 0x543fb2–0x543fc5).
* 112 SC_TOGGLE_TEAM `[u8 slot][u8 equipo]` escribe ese `+0xc` (R 0x5318ad → 0x531902).
* Gestor de equipos de la partida (`0x80739a`, ctor 0x8056a1), R: vector de **5** entradas (índices 0..4, `push 5` en 0x8056f0).
  Recorre los slots 0..7 y crea la entrada del equipo `+0xc` de cada jugador existente (0x805712–0x805766). Una entrada solo existe si al empezar hay al menos un jugador con ese equipo.
  Entrada (0x1c bytes): `+0` u32 puntuación de la pareja, `+4` u16 medidor, `+8` i16 corazones, `+0xc` vector de miembros (setter 0x8057b5).
* Gestor de puntuación por jugador (`0x80732e`): `0x802606(slot, total, combo)` **asigna** el total (R 0x802615).

## 1. Sala de espera: cómo se forman las parejas
* Las parejas son **equipos 1..4** del byte `+0xc` del jugador. No se usa el índice de slot ni el género (R, ver la comprobación de inicio).
* El cliente muestra 4 botones de color (rojo, azul, verde y morado, con equipos 1, 2, 3 y 4) en los modos de la tabla `0xd5d0a8`, que se rellena en 0x808577: **{3, 9, 15, 19}** (R; selector 0x807d51 usado en 0x56997f). Los modos {2,7,8,12,16,21,22,24,25} usan los 2 botones largos (tabla 0xd5d084).
  Botones creados con valores 1..4 en 0x569e89, 0x569f23, 0x569fbd y 0x56a057 (R).
* Al pulsar un botón se envía **111 CS_TOGGLE_TEAM `[u8 equipo]`** (1 byte, emisor 0x5379cb, R 0x537b38).
  No se envía si el jugador está listo (`+0xa==1`, mensaje WAITROOM_READYTEAM) ni si es espectador (`+9==1`, WAITROOM_JOIN) (R 0x537a3d y 0x537aab). El cliente **no** comprueba el género.
  El cliente no cambia su propio equipo: espera **112 `[slot][equipo]`** (I; el único escritor de `+0xc` en sala son 112 y 34).
* Comprobación del dueño antes de empezar (función con WAITROOM_COUPLE_NOT_READY, 0x53fe0f–0x5401ad, R):
  - Cuenta los jugadores de los slots 0..7 y agrupa por `+0xc`. **Los de equipo 0 se ignoran** (0x53fe48).
  - Con menos de 2 jugadores en el modo 3 sale **WAITROOM_CANNOT_SINGLE_PLAY** (tabla de saltos 0x540781, modo 3 → 0x53ffb7).
  - Con 2 o más jugadores, cada equipo distinto de 0 debe tener **exactamente 2 miembros** (0x54006e–0x540081, `cmp [entry],2`). Si no, sale **WAITROOM_COUPLE_NOT_READY**.
  - El modo 5 (Fiesta de encuentros) sí cuenta géneros (0x5400f6). El modo 3 no lo hace.
* Plazas: el cliente maneja 8 slots (bucles `<8`) y 4 parejas como máximo (botones 1..4, gestor de 5 entradas). Para 4 parejas hacen falta **8 plazas** (I, por la descripción "2 a 4 parejas").
* Riesgo: si un jugador tiene equipo **≥5** al empezar, 0x805719 indexa fuera del vector de 5 y corrompe memoria (R). Solo se deben enviar equipos 0..4, y en el modo 3 solo 1..4.

### Lo que hace hoy el servidor (R en el código del servidor)
* `TEAM_MODES = (2, 7, 8)`. En el modo 3 `add_human` pone equipo 0 y `assign_teams` no se llama ni al crear la sala ni al cambiar de modo con 68. El equipo de un modo anterior (1/2) se conserva.
* El 111 se rechaza salvo que el valor sea 1 o 2. Los equipos 3 y 4 no se pueden elegir.
* `CAPACITY = 6`: caben 3 parejas como máximo.
* El 42 no comprueba las parejas. Con todos en equipo 0 el cliente deja empezar (los ignora) y en partida forman un único "equipo 0" con N miembros (I).

## 2. Protocolo durante la canción
* Fábrica del modo 3 (0x85d7e5, R): crea `CGameStage_MainGame_Couple` y registra **solo el 148** (`push 0x884bfe; push 0x94`, 0x85d80f). El clásico registra 73/75 (0x85d73c). En el modo 3 **no se procesan 73 ni 75**.
* El cliente envía **solo el 147** por nota (emisor 0x88481f, R; en la clase Couple no hay emisor de 72):
  `[u16 noteKey][u32 v][u16 carril][u8 juicio][f32 tiempo]`, 13 bytes. No se envía si es espectador (`+9==1`, 0x88483b).
  `v` es el mismo primer argumento que el clásico envía en el 72 (callback del controlador +0x5c: Couple 0x884bd9 y clásico 0x8815f1 → 0x8813b7). Lo calcula 0x9025fb, que suma los puntos de la nota (R). Es el **incremento** de puntos de esa nota (I, igual que el 72).
* **148 SC_BROADCAST_COUPLEJUDGEMENT** (receptor 0x884bfe, R):
  ```
  u16 noteKey                       // 1..N; índice sin comprobar: [tabla + noteKey*4 - 4] (0x884c5a)
  u8  n1; n1 × { u8 equipo, u32 puntosPareja, u16 medidor, i16 corazones }   // 9 bytes
  u8  n2; n2 × { u8 slot, u32 TOTAL, u16 carril, u8 juicio, f32 tiempo }      // 12 bytes
  ```
  - Lista 1 = **estado de la pareja** (no es por slot). La clave es el **equipo**: 0x8057b5 indexa el gestor de equipos y se compara con el `+0xc` propio en 0x884d1c (R).
    `puntosPareja` va al marcador de parejas (0x8fe58d) y a la entrada `+0`. `medidor` se dibuja como medidor/100.0 si es mi equipo (0x753b24, constante 0xac95b0 = 100.0).
    **medidor == 100** lanza el evento de corazón o baile de pareja (0x883c7b, solo efectos visuales; para los miembros de ese equipo, 0x883cbc).
    `corazones` se guarda en la entrada `+8` (0x8057c4).
  - Lista 2 = juicio de cada jugador. 0x802606(slot, **v**, 0) **asigna** `v` como puntuación total del slot y pone el combo a 0 (R 0x884e12). Después se dibujan el efecto del juicio y el carril (0x6d9df8, 0x80d9ed, 0x6da284).
    En la clase Couple el único llamador de 0x802606 es este manejador (R). **La puntuación propia también se actualiza solo con el 148.**
  - Riesgos de cierre (R): un `noteKey` de 0 o fuera de rango lee basura; un `equipo` sin entrada (nadie con ese equipo al empezar) o ≥5 escribe por un puntero nulo o fuera del vector (0x8057c4 y 0x8fe59c); un `slot` en la lista 2 sin jugador probablemente también (I).
* Sincronización: no se encontró ninguna espera del 148 (I). Sin el 148 nadie ve puntos ni juicios, pero el juego no se congela. Una pareja entera en un solo 148 (n2=2) también es válida.
* El "photo time" (callback +0x54 → 0x884577) usa los corazones de **mi** equipo (`min(h,3)`, 0x88466e–0x884680) para elegir la fila de CoupleModeValues. No envía nada (R).

### Lo que hace hoy el servidor
`main.py` reenvía cada 147 a toda la sala como `noteKey, n1=0, n2=1, {slot, v, carril, juicio, f32}` (encode_judgement_relay). Problemas:
1. Envía `v` tal cual: el marcador muestra el incremento de la nota, no el total (R 0x802615 asigna).
2. No suma nada en `session.scores`. Al final el 81 lleva **puntuación 0** para todos, la compatibilidad sale 0 (§3) y `song_rewards(0)` da 0 Exp y 0 Beat (R en rewards.py).
3. Con `n1 = 0` no hay medidor, corazones ni puntos de pareja.

## 3. Resultados
* El cliente envía **80** al entrar en la etapa de resultados, común a todos los modos (0x861468), y espera el **81** (receptor 0x860284). Es el mismo paquete que en el clásico: cabecera de 27 bytes con el número de registros en el byte 26, y registros de 78 bytes.
  Al terminar, la etapa Couple guarda su gestor de equipos en el servicio "CGameResultInfoService_Couple" (0x884f25 → 0x885028, R).
* Pantalla del modo 3: `CRndResult_Couple` (tabla de saltos 0x718eee, modo 3 → 0x718b4d → ctor 0x72970d) con `CRndResult_CoupleInfo` (0x72a4ce, R):
  - **Corazones**: dibuja un icono por cada corazón de `+8` de la entrada de mi equipo (0x72a573–0x72a5e4). El dato es el **último i16 recibido en la lista 1 del 148**.
  - **Compatibilidad (puntuación de amor)**: busca en los registros del 81 los jugadores cuyo `+0xc` es igual a mi equipo y toma su puntuación (`rec@1` → `+0x10`, 0x72a664–0x72a694). Si hay **exactamente 2** y la suma no es 0:
    `compat = round(100 − 100·|a−b|/(a+b))` (0x72a6ae–0x72a6e7; R salvo el valor absoluto de 0x40413e, que es I). Si no, vale 0.
    El servidor **no envía la compatibilidad**: basta con que el 81 lleve las puntuaciones reales y los equipos estén bien.
* Mapa del registro de 78 bytes del 81, según el ctor 0x8066bf llamado desde 0x8068ad (R):
  `0` slot · `1` u32 puntuación · `5` i16 Exp · `7` i16 Beat · `9` i16 · **`11` i16 → `+0x32` Exp de pareja** · **`13` u32 → `+0x36` joya de pareja** · `17` u32 · `21` u32 · `25` u32 · `29` u32 (Exp extra, se suma al nivel en 0x8067dc) · `33..65` u32 · `69` u8 · `70` u32 · `74` u32.
  Si `rec@13 ≠ 0` aparece el panel `CRndResult_NewCoupleInfo` con "joya = rec@13, Exp = rec@11" (0x717710 → 0x734d17, registro "CoupleResult iCoupleJewel…", R).
  Si `rec@37 ≠ 0` aparece otro panel (0x71767a → 0x74186d; I, no identificado). **Hay que dejarlos a 0** salvo que se quiera mostrar el panel.
* Riesgo: el slot de cada registro debe ser un jugador real. 0x86067e desreferencia `[player+0xc]` sin comprobar (R).

## 4. CoupleModeValues.slk
Filas `PhotoTime_Heart_0..3`: Arg1 = 2, 1.7, 1.5, 3.5 y Arg2 = 301, 302, 301, 301.
Uso (R 0x884653–0x8847a7): la clave es `PhotoTime_Heart_%d` con `%d = min(corazones de mi equipo, 3)`.
* Arg2 (301 por defecto, 0x88468f) se pasa a 0x7a6e77: efecto o sonido (I).
* Arg1 (1.5 por defecto, 0xae259c) se pasa como float a 0x91b9de: duración de la foto (I).
Es puramente visual. **El servidor no calcula nada con esta tabla**. Solo influye a través de los corazones que envía en el 148.

### Referencia: la lógica offline del cliente (CMissionCoupleLogic, 0x9352f0…0x9357a8, R)
El modo historia simula al servidor y sirve de modelo para el 148 en línea:
* Por cada jugador: `total += puntos(juicio)` (vfunc +0xc0 = 0x931685, doble con bonus) y `acum += puntosMedidor(juicio)` (vfunc +0xc4 = 0x92facf, tabla por juicio). Después 0x802606(slot, total, acum).
* Por cada equipo: `puntosPareja = Σ total` de sus miembros (0x93551a–0x93554c) y `medidor = min(100, Σ acum)` (0x9354a3–0x9354dd).
  Se llama a 0x8057b5(equipo, puntosPareja, medidor, corazones). Con `medidor == 100` empieza el baile (0x9327c4) y **corazones += 1** (0x933192 → 0x92956d(equipo, 1)).
* La tabla de puntos del medidor por juicio no se encontró (se carga en tiempo de ejecución, I).

## 5. Parejas reales y premios
* El modo 3 no exige que los miembros sean pareja en el sistema de parejas: el cliente solo mira el equipo (R §1).
* `couple_results` (main.py) ya suma Exp de pareja cuando los dos de una pareja real están en la misma sala, en cualquier modo, y la avisa con 273/2008. Es compatible con el modo 3.
  Con la puntuación a 0 de hoy solo suma `EXP_PER_GAME` (100), porque `song_exp` es 0.
* Opcional: escribir la Exp de pareja en `rec@11` del 81 de ambos miembros y una joya distinta de 0 en `rec@13`. Esto muestra el panel de pareja (R §3).
  Las joyas no están modeladas en el servidor, así que se recomienda dejar los dos campos a 0 (I).
* Los textos RESULT_NEWCOUPLE_BONUS_EXP/BEAT se muestran en una lista de bonificaciones de eventos (`[0xd5cae4]+0x50`, 0x727eac). No salen de campos del 81 (I).

## 6. Qué debe hacer el servidor, en orden (I salvo los formatos, que son R)
1. **Sala (modo 3, también 9, 15 y 19):** aceptar 111 con valores 1..4. Rechazar si la pareja ya tiene 2 miembros, si el jugador está listo, y opcionalmente si su compañero es del mismo género. Difundir **112 `[slot][equipo]`** a todos.
   Al entrar un jugador o al cambiar a modo 3 (68), asignar un equipo libre (preferiblemente junto a alguien del otro género) y enviar 112 a todos, y al que entra los 112 de los demás. Opcional: el byte 6 del 34 = equipo.
   Subir las plazas a 8 para 4 parejas.
2. **Inicio (42):** comprobar que hay al menos 2 jugadores, que todos tienen equipo 1..4 y que cada equipo usado tiene exactamente 2. Si no, responder `43 [2]` (como ahora sin canción). Congelar en ese momento `equipos[slot]`.
3. **Cada 147 del slot s** (13 bytes, partida empezada):
   `total[s] += v`. Sea `t = equipo[s]`, `puntosPareja[t] = Σ total` y `acum[s] += g(juicio)`. Proponemos `g` = {4:3, 3:2, 2:1, 1:0, 0:0}, ajustable.
   `medidor[t] = min(100, Σ acum de la pareja)`. Cuando llegue a 100: enviar ese 148 con medidor 100, después `corazones[t] += 1` y `acum` de la pareja a 0.
   Enviar a **toda la sala, incluido el emisor**:
   `148 = u16 noteKey | u8 1 | u8 t, u32 puntosPareja[t], u16 medidor[t], i16 corazones[t] | u8 1 | u8 s, u32 total[s], u16 carril, u8 juicio, f32 tiempo`.
   Nunca enviar un `t` que no existía al empezar, ni un `noteKey` 0.
4. **Fin:** con los 80 de todos, enviar el 81 igual que en el clásico pero con `puntuación = total[s]` (así sale la compatibilidad y Exp/Beat) y el resto a 0. Calcular los premios con ese total.
5. **Después:** `couple_results`, como ahora (273 Exp de pareja y 2008 si sube de nivel).
