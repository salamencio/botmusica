# Bot de musica de salamencio

Copia de [santolv/mibotmusica](https://github.com/santolv/mibotmusica).
El bot mantiene la base original y añade autorizacion de usuario de Spotify con renovacion automatica.
Bot para un servidor de Discord, con comandos y panel web privado.

## Importar listas sin Spotify Premium

Entra en un canal de voz y ejecuta **/importar**, adjuntando un archivo TXT o CSV en el campo **archivo**.
Por defecto, el bot sustituye la cola, detiene la cancion anterior y empieza por la primera del archivo. Se conserva el orden y los duplicados. Usa reemplazar=False para anadir al final.
Maximo 500 canciones en la cola y 512 KB por archivo. Si el archivo es incorrecto o la cola no tiene espacio, no se anade ninguna cancion del archivo.

TXT: una cancion y artista por linea. Ejemplo:

```text
Evanescence - Going Under
My Chemical Romance - Helena
Pink Floyd - Time
```

CSV: acepta columnas `Title,Artist`, `Titulo,Artista` o `Track Name,Artist Name(s)`.
Tambien acepta CSV sin cabecera (primera columna titulo, segunda artista), separadores coma/punto y coma, TSV y archivos UTF-8/UTF-16 o Windows-1252.
Hay archivos de ejemplo en [ejemplos/lista.txt](ejemplos/lista.txt) y [ejemplos/lista.csv](ejemplos/lista.csv).

El archivo contiene nombres de canciones, no enlaces de Spotify. Esta funcion no consulta la API de Spotify.
La busqueda y el acceso a audio siguen dependiendo de los proveedores.
Para importar directamente un enlace con `/playlist`, la aplicacion de Spotify necesita una cuenta propietaria Premium y autorizacion de usuario.

## Desplegar en FadeHost

1. Crea una aplicacion y su bot en https://discord.com/developers/applications .
2. Copia el ID del servidor: Discord > Ajustes > Avanzado > Modo desarrollador; despues, clic derecho sobre el servidor > Copiar ID.
3. En FadeHost, pulsa **Host a bot**, selecciona Discord y conecta este repositorio:
   https://github.com/salamencio/botmusica ; rama `main`.
4. Usa Python 3.11 o 3.12. Dependencias: `python -m pip install -r requirements.txt`.
   Comando de inicio: `python start.py`.
5. Introduce las variables de la tabla en los ajustes privados de FadeHost. No subas tokens al repositorio.
6. Habilita la direccion web HTTPS del alojamiento. El programa utiliza el `PORT` asignado por FadeHost.
7. Abre esa direccion: usuario `admin`, contrasena igual a `PANEL_PASSWORD`.
8. Pulsa **Invitar bot a Discord**, elige tu servidor y autoriza Ver canal, Conectar y Hablar. No necesita Administrador ni intents privilegiados.
9. Entra en un canal de voz y ejecuta `/join`, despues `/testaudio` y finalmente `/play cancion: nombre artista`.

| Variable | Valor |
| --- | --- |
| DISCORD_TOKEN | Token privado de tu bot de Discord, sin comillas |
| DISCORD_GUILD_ID | ID numerico de tu servidor |
| PANEL_PASSWORD | Contrasena propia, de al menos 16 caracteres |
| SPOTIFY_CLIENT_ID | Opcional, ID de tu aplicacion de Spotify |
| SPOTIFY_CLIENT_SECRET | Opcional, secreto de esa aplicacion |
| PORT | Asignado por FadeHost; normalmente no debes configurarlo manualmente |

`.env.example` es una plantilla de nombres. El programa lee las variables del entorno, no carga ese archivo.

## Comprobar el despliegue

- `python check_config.py`: comprueba variables y FFmpeg sin mostrar secretos.
- `python -m unittest -v test_config.py`: pruebas de esa validacion.
- En la consola debe aparecer **Discord connected** y el registro de comandos.
- `/testaudio`: debe escucharse un tono durante cinco segundos. `/queue` muestra los diagnosticos.
- Si falta FFmpeg, solicita a FadeHost un entorno con FFmpeg y libopus.
- Si el tono no suena, revisa Ver canal, Conectar y Hablar, silenciamiento y salida UDP del alojamiento.
- Si el tono funciona y una cancion falla, revisa el proveedor de audio y los registros.
- `/health` confirma que responde el servidor web; no demuestra que Discord o la reproduccion funcionen.

## Comandos

`/join`, `/play`, `/playlist`, `/pause`, `/resume`, `/skip`, `/leave`,
`/retry`, `/queue` y `/testaudio`.
El panel permite conectar, importar playlists, gestionar la cola y cambiar el volumen.
Con la salida Opus, el volumen se aplica a la siguiente cancion.

## Limites

GitHub guarda el codigo; FadeHost ejecuta el proceso. La voz, DAVE, FFmpeg y el acceso a proveedores deben probarse en el alojamiento real. No se garantiza compatibilidad con el plan gratuito.
La cola esta en memoria y se pierde al reiniciar. Spotify aporta metadatos: no reproduce audio de Spotify y la importacion depende de los permisos de su API.
La busqueda usa SoundCloud y YouTube y puede fallar por disponibilidad o restricciones del proveedor. Utiliza fuentes autorizadas.
El panel usa HTTP Basic: exponlo exclusivamente mediante HTTPS.

Documentacion del alojamiento: https://fadehost.com/docs/discord-bot-hosting/

## Conectar Spotify una vez

El Client ID y el Client Secret identifican la app. Para leer playlists hace falta ademas autorizar una cuenta de Spotify.

1. Activa temporalmente la direccion web HTTPS en Settings de FadeHost.
2. En la app del Developer Dashboard de Spotify, registra esa direccion seguida de `/spotify/callback` como Redirect URI exacta.
3. En Discord, un administrador del servidor debe ejecutar `/spotify` y abrir el boton **Conectar Spotify**.
4. Revisa y acepta los permisos de lectura de playlists en Spotify.
5. Tras el mensaje **Spotify conectado**, puedes desactivar la direccion web de FadeHost para evitar la suspension del plan gratuito.
6. Ejecuta `/playlist` con el enlace de Spotify. Se admiten tambien enlaces con `intl-es` y URIs `spotify:playlist:...`.

Solo se solicitan permisos de lectura (`playlist-read-private` y `playlist-read-collaborative`).
Se conecta una cuenta para el servidor configurado: los usuarios que importen listas utilizaran los permisos de esa cuenta.
El refresh token se guarda con permisos de archivo privados en `/data/spotify-tokens.json` cuando existe `/data`.
Fuera del alojamiento se guarda en `.spotify_tokens.json`, excluido de Git.
Se puede configurar `SPOTIFY_TOKEN_FILE` para usar un volumen persistente.
Si el alojamiento borra ese archivo al reconstruir o mover la app, vuelve a conectar con `/spotify`.
Opcionalmente, `SPOTIFY_REDIRECT_URI` fija la URL exacta del callback y `SPOTIFY_REFRESH_TOKEN` permite suministrar la autorizacion mediante una variable privada.
No publiques estos archivos ni valores. Las pruebas no utilizan credenciales reales.

Errores 403 tambien pueden deberse a restricciones de la cuenta/app, acceso a la lista, falta de Premium o usuarios no autorizados.
El cambio añade el flujo de autorizacion; no evita las restricciones de la API de Spotify.

## Limpiar la cola y calidad de audio

- `/limpiar`: elimina las canciones pendientes sin detener la actual. Debes estar en el canal de voz del bot.
- Si una cancion se estaba preparando al limpiar, se descarta para que no arranque despues.
- Opus a 192 kb/s, 48 kHz y dos canales; VBR y modo musica, sin efectos de realce.
- La busqueda prioriza YouTube y usa SoundCloud como alternativa. Penaliza covers, directos y remixes cuando no se piden.
- Los formatos marcados como preview o fragmento se excluyen antes de seleccionar el audio.
- Un enlace directo respeta la version que has elegido, siempre que sea una fuente publica completa y accesible.
- La salida sigue siendo con compresion. Una grabacion de baja calidad o el canal de Discord pueden limitar el resultado.

## Coincidencia de grabaciones y orden estricto

- El CSV conserva titulo, artista, album y duracion de cada pista. La columna `Duration (ms)` se interpreta en milisegundos.
- La busqueda elimina del texto de consulta los sufijos de remasterizacion, por ejemplo `Run to the Hills - 2015 Remaster`, para buscar el titulo y artista correctos.
- Los directos, covers, remixes y otras versiones se rechazan cuando no se piden. Se comprueban titulo y artista, ademas de la duracion cuando el archivo la aporta.
- Una grabacion de 75 segundos no se acepta para una pista de 238 segundos.
- Si no encuentra una grabacion valida, la cola se detiene y conserva esa pista al principio. No salta automaticamente las canciones que fallan. `/retry` reintenta; `/skip` descarta solo la primera pista pendiente cuando no hay ninguna sonando.
- En HLS se solicita comenzar por el primer segmento. Esto no convierte una subida recortada en la grabacion original.
- YouTube puede rechazar peticiones desde el alojamiento. Esta correccion no elude sus verificaciones ni garantiza que haya una fuente completa accesible de cada cancion.
