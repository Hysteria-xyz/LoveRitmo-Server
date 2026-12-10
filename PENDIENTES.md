# Lo que falta

Estado a 9 de diciembre de 2026, después del commit `8fa8e87`.

## 1. Hecho pero sin probar en el juego

- [ ] **Cara de la chica en el diario de pareja.** El miembro de 273/5 ya lleva el género.
- [ ] **Nivel de amor.** Usa la tabla acumulada del juego: nivel 2 con 1.575, hasta el nivel 20. Cada canción juntos en la misma sala da 100 + 5 × la experiencia de canción de los dos. Hay que ver si sube a buen ritmo.
- [ ] **Usar paquetes de corazones** desde el inventario: 184 → 185, 128 y 136.
- [ ] **Guardar el diario de pareja**: mensaje y decoraciones (272/6).

## 2. Parejas

- [ ] **Entrega de anillos.** Ahora la compra (239) responde «no disponible» (240 con código 20). Falta:
  - 240 con éxito;
  - 242, 243, 244 y 246;
  - el segundo u64 del accesorio.
- [ ] **Bodas.** Van por 272/273, con los selectores 0x65, 0x66, 0x67, 0x6d, 0x6e, 0x6f y 0x71.
  - Objetos: 355 «Boda feliz» (pide nivel de amor 15), 356 «Gran boda» y 357.
  - 273/5 debe llevar casado = 1 (offset 39) y la fecha de la boda (offsets 97, 101 y 105).
  - Falta saber en qué campo de 273/5 van el nivel de boda y el anillo.
  - Spec: `scratchpad\couple2\spec_couple2.md`.
- [ ] **Tienda de pareja.** Comprar poses, fondos, skins y joyas, y añadirlos al inventario de pareja (273/7).
- [ ] *(Opcional)* Consumir el objeto 124 «Solicitar pareja» al proponer.
- [ ] 243 `CS_REQ_RENEWCOUPLE` y 550 `CS_MSN_COUPLE`.

## 3. Paquetes que el juego manda y siguen sin respuesta

Son los que aparecen como `unimplemented` en los registros de hoy, después de los últimos cambios.

| Paquete | Qué es | Veces | Última vez |
|---|---|---:|---|
| 2024 `CS_REQ_MONSTERHUNT` | Evento de caza de monstruos | 25 | 14:01 |
| 225 `CS_REQ_ALLWOWCOMBO` | Combo «Wow» de toda la sala al jugar | 8 | 19:33 |
| 2011 `CS_REQ_VEHICLES` | Vehículos | 3 | 22:27 |
| 98 `CS_DESC_EVENT` | Descripción de eventos | 1 | 21:53 |
| 2034 `CS_REQ_FLOWERGARDEN` | Jardín de flores | 1 | 20:29 |
| 2038 `CS_REQ_HANDGRIP` | Ir de la mano | 1 | 19:33 |

El 225 es el que más se nota, porque sale en las partidas.

## 4. Otras cosas del juego

- [ ] **Espectadores.** Los detalles de sala (197) mandan la lista vacía, y falta entrar a mirar una partida (36).
- [ ] **Premio del amigo secreto** al llegar al nivel 5.
- [ ] **Música:** canciones que faltan en el catálogo. El 157 se queda sin respuesta (`musicdata_unavailable`).

## 5. Funciones que aún no se han tocado

El juego no las ha mandado en ninguna prueba. Se harán cuando se prueben esas partes.

- **Clanes:** 406–495, 2036.
- **Correo y regalos:** 137, 138, 140, 141, 527–531.
- **Ranking:** 173, 233, 235, 285.
- **MyRoom y tablón:** 102, 306, 308, 311, 312.
- **Lista de deseos:** 123, 125, 126.
- **Vender objetos:** 198. **Comprar partes:** 106.
- **Modos de juego:**
  - batalla: 113, 115, 118;
  - bomba: 149–153;
  - cita: 161–165;
  - partida rápida: 2040;
  - instancias: 2051.
- **Eventos:**
  - palabras y cupones: 211–223;
  - horóscopo: 298;
  - caja aleatoria por SN: 1504;
  - combinación: 2015;
  - historia de Fam: 2083.
- **Mensajería:**
  - notas: 523;
  - opciones: 525;
  - bloquear: 534;
  - gritar: 539 y 560;
  - renombrar: 556;
  - visitar: 562.
- **Sala:**
  - ponerse de pie: 51 y 53;
  - emoción doble y múltiple: 58 y 66;
  - cambiar ropa: 82;
  - expulsar: 108;
  - saltar: 2004.
- **Otros:**
  - cerrar sesión: 610;
  - mapa: 759;
  - tutorial: 194;
  - XIGNCODE y GameGuard: 167 y 267;
  - medidor de tiempo: 2018;
  - aviso de objetos: 2081.

## 6. Preparar la alfa

- [ ] Probar la conexión desde otra PC: puertos, cortafuegos y `server.example.json`.
- [ ] Copias de seguridad de la base de datos de jugadores.
- [ ] Instrucciones para los testers: instalar, crear cuenta y conectar.
- [ ] Icono del ejecutable (falta la imagen).
- [ ] Guardar en el repositorio los scripts de prueba con Sandboxie para varios clientes.

## 7. Pruebas automáticas

- [ ] Algunas pruebas fallan a veces si los juegos están abiertos, por tiempos de espera: `test_master_leaves_and_ownership_moves` y `test_whisper_flood_is_muted`. Con los juegos cerrados pasan las 90.
