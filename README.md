# Bot de musica de salamencio

Copia de [santolv/mibotmusica](https://github.com/santolv/mibotmusica).
Se conservan los archivos originales `bot.py`, `index.html` y `requirements.txt`.
Bot para un servidor de Discord, con comandos y panel web privado.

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
