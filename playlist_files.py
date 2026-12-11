"""Importa nombres de canciones de TXT/CSV/TSV sin llamar a Spotify."""
import csv
import io
import math
from pathlib import Path
import re
import unicodedata

MAX_BYTES = 512 * 1024
MAX_TRACKS = 500
MAX_QUERY = 200
EXTENSIONS = {".txt", ".csv", ".tsv"}


def normalized_header(value):
    value = unicodedata.normalize("NFKD", value).casefold()
    return "".join(c for c in value if c.isalnum() and not unicodedata.combining(c))


TITLE_HEADERS = {"trackname", "songname", "title", "track", "song", "name", "titulo",
                 "cancion", "nombre", "nombrecancion", "nombredelacancion"}
ARTIST_HEADERS = {"artistnames", "artistname", "artists", "artist", "artista", "artistas",
                  "nombreartista", "nombredelartista"}
METADATA_HEADERS = {"trackuri", "trackurl", "spotifyuri", "albumname", "durationms", "isrc"}



class TrackQuery(str):
    """String-compatible queue entry retaining CSV recording metadata."""
    def __new__(cls, value, *, title="", artist="", album="", duration=None):
        instance = super().__new__(cls, value)
        instance.track_title, instance.track_artist = title, artist
        instance.album, instance.expected_duration = album, duration
        return instance


def duration_seconds(value, milliseconds=False):
    if not value.strip():
        return None
    try:
        if ":" in value:
            parts = [float(part) for part in value.split(":")]
            if len(parts) not in (2, 3) or any(part < 0 for part in parts) or any(part >= 60 for part in parts[1:]):
                raise ValueError
            result = sum(part * 60 ** i for i, part in enumerate(reversed(parts)))
        else:
            result = float(value.replace(",", "."))
            if milliseconds:
                result /= 1000
        if not math.isfinite(result) or not 0 < result <= 86400:
            raise ValueError
        return result
    except ValueError:
        raise ValueError("Duracion invalida en el CSV. Usa milisegundos, segundos o mm:ss segun la columna.") from None


def parse_playlist(raw, filename):
    extension = Path(filename).suffix.casefold()
    if extension not in EXTENSIONS:
        raise ValueError("Adjunta un archivo .txt o .csv con nombres de canciones y artistas.")
    if len(raw) > MAX_BYTES:
        raise ValueError("El archivo supera 512 KB.")
    try:
        if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            text = raw.decode("utf-16")
        else:
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = raw.decode("cp1252")
    except UnicodeError:
        raise ValueError("No se pudo leer el texto. Guarda el archivo en UTF-8.") from None
    if "\x00" in text:
        raise ValueError("El archivo no contiene texto valido.")
    tracks = []

    def add(title, artist="", album="", duration=None):
        query = re.sub(r"\s+", " ", (title + " " + artist).strip())
        if not query:
            return
        if query.startswith("spotify:") or "open.spotify.com/" in query.casefold():
            raise ValueError("El archivo debe contener nombres de canciones y artistas, no enlaces de Spotify.")
        if len(query) > MAX_QUERY:
            raise ValueError(f"La cancion de la fila {len(tracks) + 1} supera {MAX_QUERY} caracteres.")
        tracks.append(TrackQuery(query, title=title.strip(), artist=artist.strip(), album=album.strip(), duration=duration))
        if len(tracks) > MAX_TRACKS:
            raise ValueError("La lista supera 500 canciones. Divide el archivo en listas mas pequenas.")

    if extension == ".txt":
        for line in text.splitlines():
            if line.strip() and not line.lstrip().startswith("#"):
                add(line)
    else:
        try:
            if extension == ".tsv":
                dialect = csv.excel_tab
            else:
                try:
                    dialect = csv.Sniffer().sniff(text[:8192], delimiters=",;\t")
                except csv.Error:
                    dialect = csv.excel
            rows = iter(csv.reader(io.StringIO(text, newline=""), dialect=dialect, strict=True))
            first = next((row for row in rows if any(cell.strip() for cell in row)), None)
            if first:
                headers = [normalized_header(cell) for cell in first]
                title_index = next((i for i, name in enumerate(headers) if name in TITLE_HEADERS), None)
                artist_index = next((i for i, name in enumerate(headers) if name in ARTIST_HEADERS), None)
                album_index = next((i for i, name in enumerate(headers) if name in {"album", "albumname"}), None)
                duration_index = next((i for i, name in enumerate(headers) if name in {
                    "durationms", "durationmilliseconds", "duration", "durationseconds", "durationsec", "duracion"
                }), None)
                milliseconds = duration_index is not None and headers[duration_index] in {"durationms", "durationmilliseconds"}
                if title_index is None and (set(headers) & (ARTIST_HEADERS | METADATA_HEADERS)):
                    raise ValueError("El CSV necesita una columna de titulo: Track Name, Title o Cancion.")
                if title_index is None:
                    title_index, artist_index = 0, (1 if len(first) > 1 else None)
                    if not first[0].strip():
                        raise ValueError("Hay una fila del CSV sin titulo de cancion. Corrigela y vuelve a importar.")
                    add(first[0], first[1] if artist_index is not None else "")
                for row in rows:
                    if not any(cell.strip() for cell in row):
                        continue
                    title = row[title_index].strip() if title_index < len(row) else ""
                    artist = row[artist_index].strip() if artist_index is not None and artist_index < len(row) else ""
                    if not title:
                        raise ValueError("Hay una fila del CSV sin titulo de cancion. Corrigela y vuelve a importar.")
                    album = row[album_index] if album_index is not None and album_index < len(row) else ""
                    duration = duration_seconds(row[duration_index], milliseconds) if duration_index is not None and duration_index < len(row) else None
                    add(title, artist, album, duration)
        except csv.Error:
            raise ValueError("CSV mal formado. Revisa las comillas y los separadores.") from None
    if not tracks:
        raise ValueError("El archivo no contiene canciones.")
    return tracks
