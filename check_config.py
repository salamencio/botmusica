"""Comprueba la configuracion sin conectarse a Discord ni mostrar secretos."""
import os
import shutil
import sys


def configuration_errors(env, ffmpeg_available):
    errors = []
    token = env.get("DISCORD_TOKEN", "")
    if not token or token != token.strip() or token.startswith(('"', "'")):
        errors.append("DISCORD_TOKEN: introduce el token sin comillas ni espacios exteriores.")
    guild = env.get("DISCORD_GUILD_ID", "")
    if not guild.isascii() or not guild.isdecimal() or int(guild) <= 0:
        errors.append("DISCORD_GUILD_ID: introduce el ID numerico de tu servidor de Discord.")
    password = env.get("PANEL_PASSWORD", "")
    if len(password) < 16 or not password.strip():
        errors.append("PANEL_PASSWORD: usa una contrasena privada de al menos 16 caracteres.")
    try:
        port = int(env.get("PORT", env.get("SERVER_PORT", "8080")))
        if not 1 <= port <= 65535:
            raise ValueError
    except (ValueError, TypeError):
        errors.append("PORT: el puerto debe ser un numero entre 1 y 65535.")
    if bool(env.get("SPOTIFY_CLIENT_ID")) != bool(env.get("SPOTIFY_CLIENT_SECRET")):
        errors.append("Spotify: configura tanto CLIENT_ID como CLIENT_SECRET, o deja ambos vacios.")
    if not ffmpeg_available:
        errors.append("FFmpeg no esta en PATH. Solicita un entorno con FFmpeg en FadeHost.")
    return errors


def main():
    errors = configuration_errors(os.environ, shutil.which("ffmpeg") is not None)
    if errors:
        print("Configuracion incompleta:", file=sys.stderr)
        for error in errors:
            print("- " + error, file=sys.stderr)
        return 1
    print("Configuracion basica correcta. Falta comprobar login, voz y proveedores en el alojamiento.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
