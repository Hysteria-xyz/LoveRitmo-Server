# Servidor privado (login server + game server)

Proyecto educativo y de preservación: LoveRitmo cerró sus servidores oficiales. Cada jugador usa **su propia instalación** original; este servidor no reparte el juego, la música ni el ejecutable.

## Qué hay

| Pieza | Puerto | Quién lo abre |
|---|---|---|
| Login server: comprueba usuario y contraseña, entrega la lista de canales | 16101 | Servidor (abierto a Internet) |
| Game server: personaje, inventario, tienda, salas | 16102 | Servidor (abierto a Internet) |
| Música (`.snb`) | 16180 | Cada PC, **solo 127.0.0.1**; nunca se abre |

Ambos servidores corren en el mismo proceso por defecto (`--role both`). También pueden ir separados (`--role login` / `--role game`) compartiendo `data/accounts.sqlite`.

## Montar el servidor (PC anfitrión)

1. Abre `Launcher.bat` una vez para preparar tu instalación (tablas y música).
2. Abre `Iniciar_Servidor.bat`. La primera vez crea `server.json`: pon tu IP pública en `public_address` (o la IP de la VPN si usáis una).
3. Crea las cuentas con `Crear_Cuenta.bat` (la contraseña se pide sin mostrarse y se guarda con scrypt).
4. Abre los puertos:
   - Firewall de Windows: ejecuta `abrir_firewall.ps1` **como administrador** (solo abre 16101 y 16102).
   - Router: redirige TCP 16101 y 16102 a la IP local de este PC.
5. Vuelve a abrir `Iniciar_Servidor.bat`. El registro queda en `evidence/server-public.ndjson`.

Administración (`.venv\Scripts\python.exe accounts.py --config server.json ...`):

```
accounts.py listar
accounts.py crear <usuario>
accounts.py clave <usuario>
accounts.py suspender <usuario> --horas 24 --motivo "..."
accounts.py reactivar <usuario>
accounts.py bloquear-ip <ip> --horas 0
accounts.py desbloquear-ip <ip>
```

## Conectarse (cada jugador)

1. Instala el juego original y abre `Launcher.bat` una vez (prepara tu música local).
2. Abre `Conectar_a_Servidor.bat`, escribe la IP del servidor y tu usuario.
3. Escribe tu contraseña en la pantalla de login del juego.

Tu copia de laboratorio (`client\`) se parchea con la IP del servidor; el juego original no se modifica. Para volver a jugar en local, usa el launcher normal.

## Seguridad: leer antes de abrir a Internet

- **El cifrado del juego es débil** (intercambio de claves de 31 bits + RC4, fijado en el cliente). Cualquiera que intercepte el tráfico puede leer la contraseña. **Usa una contraseña exclusiva para este servidor.** Una VPN (Tailscale, ZeroTier, Radmin) protege mucho mejor que abrir puertos.
- El servidor guarda las contraseñas con scrypt y sal; nunca en claro ni en los registros.
- Protecciones activas en `mode: public`:
  - Antes de iniciar sesión solo se aceptan el intercambio de claves y el login; cualquier otro paquete cierra la conexión.
  - Límite de conexiones total y por IP; tiempo máximo para completar el login (15 s) y de inactividad (120 s).
  - Límite de paquetes por segundo por conexión.
  - Bloqueo temporal tras intentos fallidos por cuenta y por IP; bloqueo de la IP ante fuerza bruta evidente.
  - Una cuenta solo puede estar conectada una vez al game server.
  - Nombres de personaje únicos entre cuentas.
- La música nunca se sirve a otras PCs.
- Mantén el PC actualizado y no ejecutes el servidor como administrador.

## Estado y pendientes

Hecho:
- Fase 1: cuentas reales, login server y game server separados, IP pública configurable, modo cliente remoto, protecciones básicas.
- Fase 2 (lobby compartido, parcial):
  - Chat del lobby entre todos los jugadores conectados que no están en una sala, con antispam (más de 5 mensajes en 5 s silencia 30 s).
  - Ocupación real de los canales (todos los canales comparten un único lobby por ahora).
  - Ver la ficha de otro jugador por su nombre.
  - El hash de contraseñas se calcula en otro hilo: un login no congela al resto.
- 29 pruebas automáticas en `test_private_server.py`, con varios clientes simulados a la vez.

**Pendiente de confirmar con el juego instalado:**
- El formato exacto del paquete de login (1/601/603) y de entrada al game server (5). Ahora se leen las dos primeras cadenas de texto del paquete como usuario y contraseña. Para confirmarlo, en un servidor de prueba con `bind_address: 127.0.0.1` activa `"capture_login_layout": true`: se guarda en `evidence/login-layout.ndjson` la forma del paquete (posiciones y largos, nunca el contenido).
- Si el cliente envía la contraseña como MD5, cambia `password_transform` a `"md5"` **antes** de crear cuentas.
- El código que el cliente espera cuando el login falla (ahora se envía 0 y se cierra).
- Que la música reconstruida produzca las mismas cabeceras en todas las PCs (mismo juego, misma versión). Si una canción no suena en otra PC, comparad `data/music-catalog.json`.

Fases siguientes: completar el lobby (lista de jugadores, canales separados) y salas multijugador (lista de salas, entrar, inicio sincronizado, puntuaciones de todos). Requieren descubrir sus paquetes con el juego instalado:

1. Inicia el servidor en tu PC con una cuenta de prueba y abre la consola en vivo (`live_console.py`).
2. En el juego, entra al lobby, abre la lista de jugadores, la lista de salas e intenta entrar en una sala.
3. Cada petición que el servidor aún no conoce aparece como `!!` (`unimplemented`) con su identificador y su contenido. Esa es la información para implementarla.
