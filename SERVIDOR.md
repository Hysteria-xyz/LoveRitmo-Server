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

## Cuenta Eñeños (login con el portero de r2beatlatino/coordinador)

En lugar de crear cuentas en este servidor, los jugadores pueden entrar con su **Cuenta Eñeños**. El juego no habla HTTP, así que el login va en dos pasos:

```
lanzador ── POST /entrar, /pase {juego: loveritmo} ──▶ portero de Eñeños (HTTPS)  → pase firmado (5 min)
lanzador ── POST /canje {pase} ──────────────────────▶ este servidor (canje_port) → usuario e<ID> + ticket
juego    ── login con usuario e<ID> y el ticket como clave ──▶ login server
```

- El servidor **solo comprueba la firma** del pase (Ed25519) con la clave pública del portero. No se conecta nunca al portero y no ve la clave de Eñeños.
- El ticket sirve **una vez**, desde la misma IP que hizo el canje y durante `ticket_ttl_s` segundos (120). Cada pase también se acepta una sola vez.
- La primera vez se crea una cuenta local `e<Eñeños ID>` sin contraseña; las siguientes veces se vuelve a la misma. Se puede suspender con `accounts.py suspender e10000231`, y `accounts.py enenos` lista los vínculos.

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
Abre también `canje_port` en el router/firewall (`abrir_firewall.ps1` lo incluye).

**Jugadores:** `Conectar_con_Cuenta_Enenos.bat` → IP del servidor → usuario y clave de Eñeños. El lanzador muestra el usuario `e…` y el ticket (copiado al portapapeles) para pegarlos en la pantalla de login del juego.

Límites conocidos:
- El canje va por HTTP simple. Quien pueda espiar la red podría adelantarse y canjear tu pase. En Internet abierto conviene poner `canje_port` detrás de HTTPS (Caddy, por ejemplo) o usar VPN.
- Falta confirmar con el juego instalado cuántos caracteres admite el campo de contraseña y si se envía en MD5. El ticket mide 10 caracteres (`ticket_length`, de 6 a 16), y se aceptan tanto el ticket tal cual como su MD5.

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
- Fase 3 (salas multijugador, preparada): hasta 6 jugadores por sala, dueño y traspaso, chat, canción e inicio solo del dueño, puntuaciones visibles para todos y resultados conjuntos (o tras 15 s si alguien se cuelga). Sin bots en modo público. **Faltan los identificadores** de lista de salas, entrar en sala y aviso de salida: constantes `None` al principio de `rooms.py`.
- Cuenta Eñeños: pase firmado → ticket de un solo uso (sección anterior).
- 45 pruebas automáticas (`test_private_server.py` y `test_distribution.py`), con varios clientes simulados a la vez.

**Pendiente de confirmar con el juego instalado:**
- El formato exacto del paquete de login (1/601/603) y de entrada al game server (5). Ahora se leen las dos primeras cadenas de texto del paquete como usuario y contraseña. Para confirmarlo, en un servidor de prueba con `bind_address: 127.0.0.1` activa `"capture_login_layout": true`: se guarda en `evidence/login-layout.ndjson` la forma del paquete (posiciones y largos, nunca el contenido).
- Si el cliente envía la contraseña como MD5, cambia `password_transform` a `"md5"` **antes** de crear cuentas.
- El código que el cliente espera cuando el login falla (ahora se envía 0 y se cierra).
- Que la música reconstruida produzca las mismas cabeceras en todas las PCs (mismo juego, misma versión). Si una canción no suena en otra PC, comparad `data/music-catalog.json`.

Fases siguientes: completar el lobby (lista de jugadores, canales separados) y salas multijugador (lista de salas, entrar, inicio sincronizado, puntuaciones de todos). Requieren descubrir sus paquetes con el juego instalado:

1. Inicia el servidor en tu PC con una cuenta de prueba y abre la consola en vivo (`live_console.py`).
2. En el juego, entra al lobby, abre la lista de jugadores, la lista de salas e intenta entrar en una sala.
3. Cada petición que el servidor aún no conoce aparece como `!!` (`unimplemented`) con su identificador y su contenido. Esa es la información para implementarla.
