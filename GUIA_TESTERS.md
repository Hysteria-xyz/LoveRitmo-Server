# Guía para testers de la alfa

Gracias por probar el servidor. Esta guía explica cómo instalarlo, entrar y avisar de los fallos. Lo que hay que probar está en [PROBAR.md](PROBAR.md).

## 1. Qué necesitas

- Windows de 64 bits.
- **Tu propia instalación de LoveRitmo** (el juego no viene con el servidor). El ejecutable tiene que ser la versión admitida; el lanzador lo comprueba.
- **Python 3.11 o superior** desde python.org, con la casilla «Add python.exe to PATH» marcada. El instalador de python.org ya trae el comando `py` y Tkinter, que hacen falta.
- **FFmpeg** (`ffmpeg.exe`), para preparar la música desde tu instalación.
- Lo que te pase quien monta el servidor:
  - la **IP del servidor**;
  - tu **usuario**;
  - tu **contraseña**.

  La cuenta la crea quien monta el servidor; tú no tienes que crearla. Pídele que la cree como chico o como chica, porque el juego solo deja crear un personaje del género de la cuenta.

**Usa una contraseña que no uses en ningún otro sitio.** Viaja sin cifrar hasta el servidor (ver «Seguridad» en [SERVIDOR.md](SERVIDOR.md)).

## 2. Instalar (una sola vez)

1. Descomprime el proyecto en una carpeta tuya que no sea la del juego ni esté en Archivos de programa (por ejemplo `D:\LoveRitmoServer`).
2. Abre `Launcher.bat`:
   - La primera vez crea el entorno de Python, que tarda unos minutos.
   - Te pide la carpeta del juego y `ffmpeg.exe`.
   - Prepara las tablas y la música en tu PC.

   No descarga nada del juego y no cambia tu instalación: trabaja sobre una copia en `client\`.

## 3. Entrar

1. Abre `Conectar_a_Servidor.bat`.
2. Escribe la IP del servidor, tu usuario y tu contraseña (la contraseña no se ve al escribirla).
3. El juego se abre y entra solo; no tiene pantalla de login. La primera vez te toca crear el personaje.

Al arrancar sale una alerta de XIGNCODE (`SECURITY ALERT`): el lanzador la acepta solo. Es normal.

**Si no entra:**
- «No responde la puerta de tickets»: la IP está mal, el servidor está apagado o el puerto 16103 está cerrado.
- «Revise su contraseña» o «cuenta bloqueada»: pide a quien monta el servidor que lo revise. Tras varios intentos fallidos, la cuenta se bloquea un rato.
- El ticket de entrada sirve una sola vez y dura 5 minutos. Si tardas, vuelve a abrir `Conectar_a_Servidor.bat`.

## 4. Varios jugadores en el mismo PC (opcional)

Para probar cosas de dos o más jugadores tú solo, puedes abrir más copias del juego con [Sandboxie-Plus](https://sandboxie-plus.com/):

1. Abre la primera copia con `Conectar_a_Servidor.bat`, como siempre.
2. Para cada copia extra, abre PowerShell en la carpeta del proyecto y ejecuta:

   ```powershell
   powershell -ExecutionPolicy Bypass -File herramientas\otro_cliente_sandboxie.ps1 -Usuario OTRA_CUENTA -Servidor IP_DEL_SERVIDOR -Caja DefaultBox
   ```

   - Cada copia necesita **otra cuenta** y **otra caja de Sandboxie** (`-Caja Caja2`, `-Caja Caja3`…). Las cajas se crean antes en Sandboxie-Plus.
   - Si el servidor está en tu mismo PC, quita `-Servidor`.

**Entrad de uno en uno.** Todas las copias de un PC (o de una misma casa) salen por la misma IP, y el servidor solo las distingue si cada una llega al lobby antes de que entre la siguiente.

## 5. Avisar de un fallo

Cuéntalo con:
- **Qué hacías:** pantalla, botón y paso a paso.
- **Qué esperabas** y **qué pasó** (una captura ayuda mucho).
- **Cuándo** (día y hora aproximada) y con qué cuenta. Así se encuentra en el registro del servidor.
- Si el juego se cerró o se colgó: la carpeta más reciente `evidence\diagnostico-…` de tu proyecto (comprímela y envíala). Lleva los registros del juego y no incluye tu contraseña, pero puede llevar tu nombre de usuario de Windows y rutas de tu PC: míralo antes de enviarlo.

Si algo de [PROBAR.md](PROBAR.md) funciona bien, dilo también, para tacharlo de la lista.

## 6. Lo que todavía no funciona

- Algunas canciones no se pueden jugar porque falta su música. La partida se queda esperando a ese jugador.
- Las cajas aleatorias, la combinación «Lala Jackpot», el agua del árbol del amor y los eventos de sellos y palabras todavía no dan nada.
- Los modos batalla, bomba y cita, la partida rápida y las instancias no se han probado nunca y pueden no responder.

La lista completa está en [PENDIENTES.md](PENDIENTES.md).
