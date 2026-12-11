# LoveRitmo Server

Servidor privado de LoveRitmo, con fines  de preservación. Los servidores oficiales del juego cerraron, y este proyecto los reemplaza a partir del protocolo leído del propio cliente. Así se puede volver a jugar en línea entre amigos.

El repositorio solo contiene código. No incluye el juego, la música, las imágenes, las tablas extraídas ni datos de jugadores: cada persona usa **su propia instalación original** de LoveRitmo.

## Qué funciona

- **Login server y game server** en el mismo programa o por separado, abiertos a Internet con cuentas propias (contraseñas con scrypt) o con **Cuenta Eñeños**.
- **Entrada al juego con ticket de un solo uso**: el lanzador pide el ticket y abre el juego, que entra solo. La alerta de XIGNCODE se acepta automáticamente.
- **Lobby compartido**: chat con antispam, ocupación de canales y ficha de otros jugadores.
- **Salas multijugador**: hasta 8 jugadores, dueño de la sala, chat, elección de canción y resultados conjuntos.
- **Personaje e inventario**: ropa, conjuntos guardados, tienda y monedas (oro, cash, puntos y corazones).
- **Mensajero**:
  - amigos con grupos, solicitudes y aviso de conexión;
  - bloqueos;
  - susurros y mensajes instantáneos;
  - perfil del diario.
- **Parejas**:
  - proponer, aceptar y romper;
  - diario de pareja;
  - nivel de pareja que sube jugando juntos;
  - juego en pareja.
- **Colgante del destino**: el cuestionario de afinidad.
- **Amigo secreto**: medidor que se llena jugando en la misma sala y premio en oro.
- **Modo local**: jugar solo en tu PC con bots y autoplay.
- **Pantalla y FPS** (pestaña de opciones del lanzador):
  - Resoluciones 4:3 original, 16:9 (de 1280 × 720 a 4K), 16:10 y 21:9, con el HUD recolocado a lo ancho. Solo aparecen las que caben en tu monitor y este admite, porque en pantalla completa el juego no arranca con un modo que el monitor no tiene.
  - FPS sin límite (el juego original ya no los limita) o sincronizados con el monitor (vsync), que consume menos. En ventana, Windows los limita a la frecuencia del monitor.

El detalle de cada función, lo que falta y cómo administrar el servidor está en **[SERVIDOR.md](SERVIDOR.md)**.

## Requisitos

- Windows de 64 bits y Python 3.11 o superior con Tkinter y el comando `py`.
- Una instalación propia de LoveRitmo. Ejecutable admitido (SHA-256):
  `c9d6f39b0cd6d41cafea6f6cac479cdd3bc38b706c915c68a2adfa165e788803`
- FFmpeg, para verificar la música que se reconstruye desde tu instalación.

## Inicio rápido

Extrae el proyecto en una carpeta escribible, fuera del juego y de Archivos de programa. Luego abre `Launcher.bat` una vez: crea el entorno de Python, te pide la carpeta del juego y `ffmpeg.exe`, y prepara las tablas y la música en tu PC. No descarga contenido del juego.

| Quiero… | Abre |
|---|---|
| Montar el servidor para mis amigos | `Iniciar_Servidor.bat` (la primera vez crea `server.json`: pon tu IP pública) y `Crear_Cuenta.bat` |
| Conectarme a un servidor con usuario y contraseña | `Conectar_a_Servidor.bat` |
| Conectarme con mi Cuenta Eñeños | `Conectar_con_Cuenta_Enenos.bat` |
| Jugar solo en mi PC (bots, autoplay) | `Launcher.bat` → Lanzar juego |
| Probar con varios jugadores en un PC | `herramientas\otro_cliente_sandboxie.ps1` (con Sandboxie-Plus; ver [GUIA_TESTERS.md](GUIA_TESTERS.md)) |

Para abrir el servidor a Internet tienes que abrir los puertos 16101, 16102 y 16103 en el firewall y en el router. Los pasos están en [SERVIDOR.md](SERVIDOR.md#montar-el-servidor-pc-anfitrión). El juego original nunca se modifica: se trabaja sobre una copia en `client\`.

## Carpetas

```
├─ *.bat               lo que se abre con doble clic
├─ servidor/
│  ├─ main.py          arranca el login server y el game server
│  ├─ login/           cuentas, tickets, Cuenta Eñeños, lista de servidores
│  ├─ juego/           lobby, salas, mensajero, parejas, amigo secreto, tienda
│  └─ comun/           protocolo, cifrado, configuración
├─ cliente/            lanzador, preparación y parches de la copia del juego
├─ herramientas/       consola en vivo, informes, auditoría, firewall
├─ pruebas/            pruebas automáticas
├─ data/               tablas generadas y bases de datos locales (no se suben)
└─ evidence/           registros y diagnósticos locales (no se suben)
```

## Desarrollo

- **Pruebas** (no necesitan el juego): `py -3 -m unittest pruebas.test_private_server pruebas.test_distribution`.
- **Consola en vivo**: `.venv\Scripts\python.exe herramientas\live_console.py` muestra cada paquete mientras juegas. Las peticiones que el servidor aún no conoce aparecen como `!!`, y son el punto de partida para implementarlas.
- **Formatos de los paquetes**: están documentados en el código de cada módulo, con la dirección del ejecutable donde se leyó cada campo.
- **GitHub Actions**: valida cada push, con la auditoría del paquete, las pruebas y la compilación.

## Límites conocidos

- **Funciones sin implementar**: caja aleatoria, combinación «Lala Jackpot», agua del árbol del amor, eventos de sellos y palabras, y los modos que el juego no ha enviado nunca (batalla, bomba, cita, partida rápida e instancias). Lista completa en [PENDIENTES.md](PENDIENTES.md).
- **Sin probar en el juego**: mucho de lo programado solo ha pasado las pruebas automáticas; lo que falta probar está en [PROBAR.md](PROBAR.md). Para la alfa, ver [GUIA_TESTERS.md](GUIA_TESTERS.md).
- **Música**: solo se recupera el audio cuya cabecera puede reconstruirse con los recursos de tu instalación y que FFmpeg valida. Algunas canciones y el tutorial pueden no funcionar.
- **Bots, autoplay y HUD**: los bots simulan puntuaciones sin todas las reglas y el autoplay no cubre todos los modos. El HUD panorámico es experimental (4:3 por defecto): algún elemento puede quedar descolocado, sobre todo en 21:9.
- **Errores de preparación**: se guardan en `evidence/setup-error.log`. Los diagnósticos exportados pueden contener nombres y rutas locales; revísalos antes de compartirlos.

## Publicar el código

Sube solo el contenido limpio del repositorio. `python herramientas/audit_release.py` comprueba que no se hayan colado recursos del juego ni datos personales. No subas `client`, `local-media`, `evidence`, `.venv`, `local_settings.json`, `server.json` ni las bases de datos de `data/`.

El proyecto no descarga ni redistribuye el ejecutable original. Las dependencias de terceros conservan sus licencias.

## Licencia

El código de este repositorio se publica con la **GNU Affero General Public License v3.0** ([LICENSE](LICENSE)). Copyright © 2026 Hysteria-xyz y colaboradores.

- Puedes usarlo, copiarlo, cambiarlo y compartirlo, también para montar tu propio servidor.
- Si cambias el código y lo repartes, o **montas con él un servidor al que se conectan otras personas**, tienes que ofrecer a esos jugadores el código fuente de tu versión con la misma licencia (sección 13).
- Se ofrece sin ninguna garantía.

La licencia cubre solo el código del proyecto. LoveRitmo, su ejecutable, su música, sus imágenes y sus tablas son de sus dueños y no forman parte del repositorio ni de esta licencia.
