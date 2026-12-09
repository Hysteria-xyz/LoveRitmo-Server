# LoveRitmoLab — demo local experimental

Código del launcher y servidor local emulado. No incluye el juego, música, imágenes, tablas extraídas, perfiles ni archivos de otros usuarios. No ofrece multijugador ni es un cliente oficial.

## Requisitos

- Windows de 64 bits y Python 3.11 o superior con Tkinter y el comando `py`.
- Una instalación propia compatible de LoveRitmo, con sus dependencias gráficas originales.
- FFmpeg instalado localmente, para verificar la reconstrucción de audio.
- Espacio suficiente para una copia del ejecutable y música preparada. El resto de recursos se enlaza localmente.

Ejecutable original admitido (SHA-256):
`c9d6f39b0cd6d41cafea6f6cac479cdd3bc38b706c915c68a2adfa165e788803`

## Uso

1. Extraer el proyecto en una carpeta escribible fuera del directorio del juego. No ejecutarlo dentro del ZIP ni en Archivos de programa.
2. Abrir `Launcher.bat`. La primera ejecución crea un entorno Python y obtiene las dependencias de `requirements.txt` mediante pip.
3. Seleccionar la instalación original y `ffmpeg.exe`. La preparación genera tablas y música en esta PC; no descarga contenido del juego.
4. Crear o editar un perfil y pulsar Lanzar juego. El servidor escucha solamente en 127.0.0.1.

Conservar las rutas originales después de preparar los recursos: los enlaces locales dependen de ellas. No hace falta abrir puertos. Si ya hay otro laboratorio usando 16101, 16102 o 16180, cerrarlo antes de iniciar esta copia.

## Servidor privado

Para jugar con otras personas, cada una con su propia instalación, consulta [SERVIDOR.md](SERVIDOR.md): login server, game server, cuentas y seguridad.

## Límites conocidos

Esta publicación es una vista previa experimental del código, no una demo garantizada sin errores. La recuperación automática solo acepta audio cuyo encabezado pueda reconstruirse con recursos de la propia instalación y que FFmpeg valide. Algunas canciones y el tutorial pueden no recuperarse. Los archivos de audio recuperados manualmente en el laboratorio de desarrollo NO están incluidos. No se promete la misma cobertura musical.

El servidor aún tiene funciones incompletas de tienda, eventos y modos especiales. Los bots simulan puntuaciones; no reproducen todas las reglas. El autoplay no cubre todos los modos. El HUD 16:9 es experimental; 4:3 es el valor predeterminado. No se han probado todas las versiones de Windows ni otras computadoras físicas.

Los errores de preparación se muestran y se guardan en `evidence/setup-error.log`. El panel permite exportar diagnósticos; revisarlos antes de publicarlos porque pueden contener nombres y rutas locales.

## Publicar el código

Subir únicamente el contenido limpio de este paquete. No subir una carpeta después de usarla sin revisar los archivos ignorados. `python herramientas/audit_release.py` comprueba que no se hayan añadido recursos ni datos personales. No incluir `client`, `local-media`, `evidence`, `.venv`, `local_settings.json` ni los catálogos generados.

El proyecto no descarga ni redistribuye el ejecutable original. Cada participante aporta su instalación compatible. Las dependencias de terceros conservan sus propias licencias. No se ha asignado una licencia de distribución al código del proyecto; el titular debe decidirla antes de presentarlo como software de código abierto.
