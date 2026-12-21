# app/utils/video_utils.py
# Compactação de vídeos com o ffmpeg do pacote imageio-ffmpeg: converte para MP4 H.264 com
# reprodução progressiva, limita a resolução e extrai um quadro de capa em PNG.

import asyncio
import logging
import os
import re
import tempfile
from dataclasses import dataclass
from typing import Optional

import imageio_ffmpeg

from app.core.constants import MEDIA_MAX_SIDE

logger = logging.getLogger(__name__)

# Qualidade do H.264 (CRF: menor = melhor e maior); 28 equilibra tamanho e nitidez em telas de celular
VIDEO_CRF = 28
VIDEO_PRESET = 'veryfast'
AUDIO_BITRATE = '128k'
# Segundo do vídeo usado como capa (ou o início, em vídeos mais curtos)
POSTER_AT_SECONDS = 1.0
# Tempo máximo de cada execução do ffmpeg
FFMPEG_TIMEOUT_SECONDS = 300

_DURATION_RE = re.compile(r'Duration:\s*(\d+):(\d{2}):(\d{2}(?:\.\d+)?)')
_VIDEO_SIZE_RE = re.compile(r'Stream #\S+.*?Video:.*?\b(\d{2,5})x(\d{2,5})\b')


@dataclass
class VideoInfo:
    """Duração (ms) e dimensões (px) lidas do vídeo."""
    duration_ms: int
    width: int
    height: int


@dataclass
class TranscodedVideo:
    """Vídeo convertido (MP4), quadro de capa (PNG) e dimensões/duração do resultado."""
    buffer: bytes
    poster_png: bytes
    info: VideoInfo


def _ffmpeg() -> str:
    """Caminho do executável do ffmpeg distribuído pelo imageio-ffmpeg."""
    return imageio_ffmpeg.get_ffmpeg_exe()


async def _run(args: list[str]) -> tuple[int, str]:
    """Executa o ffmpeg com os argumentos e retorna (código de saída, stderr).

    Encerra o processo e lança ValueError se passar de FFMPEG_TIMEOUT_SECONDS.
    """
    process = await asyncio.create_subprocess_exec(
        _ffmpeg(), '-hide_banner', '-nostdin', *args,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        _, stderr = await asyncio.wait_for(process.communicate(), timeout=FFMPEG_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()
        raise ValueError("O processamento do vídeo demorou demais. Envie um vídeo menor.")
    return process.returncode, stderr.decode('utf-8', errors='replace')


async def probe_video(path: str) -> Optional[VideoInfo]:
    """Lê duração e dimensões do vídeo pela saída do ffmpeg. Retorna None se não for um vídeo."""
    # Sem arquivo de saída o ffmpeg só descreve a entrada (e termina com erro, o que é esperado)
    _, stderr = await _run(['-i', path])
    duration = _DURATION_RE.search(stderr)
    size = _VIDEO_SIZE_RE.search(stderr)
    if not duration or not size:
        return None
    hours, minutes, seconds = duration.groups()
    duration_ms = int((int(hours) * 3600 + int(minutes) * 60 + float(seconds)) * 1000)
    return VideoInfo(duration_ms=duration_ms, width=int(size.group(1)), height=int(size.group(2)))


async def transcode_video(data: bytes, max_duration_seconds: int) -> TranscodedVideo:
    """Converte o vídeo para MP4 H.264/AAC com lado maior até MEDIA_MAX_SIDE e extrai a capa.

    Recusa (ValueError) arquivos que não sejam vídeo ou que passem de `max_duration_seconds`.
    Os arquivos temporários são apagados ao final.
    """
    with tempfile.TemporaryDirectory(prefix='worldo-video-') as tmp:
        source = os.path.join(tmp, 'source')
        output = os.path.join(tmp, 'output.mp4')
        poster = os.path.join(tmp, 'poster.png')
        with open(source, 'wb') as f:
            f.write(data)

        source_info = await probe_video(source)
        if not source_info:
            raise ValueError("Não foi possível ler o vídeo enviado.")
        if source_info.duration_ms > max_duration_seconds * 1000:
            limit = (
                f"{max_duration_seconds // 60} minutos" if max_duration_seconds % 60 == 0
                else f"{max_duration_seconds} segundos"
            )
            raise ValueError(f"Vídeo muito longo. Máximo: {limit}.")

        # Reduz o lado maior até MEDIA_MAX_SIDE sem ampliar; -2 e trunc mantêm dimensões pares (exigência do H.264)
        side = MEDIA_MAX_SIDE
        scale = (
            f"scale='if(gte(iw,ih),trunc(min({side},iw)/2)*2,-2)':"
            f"'if(gte(iw,ih),-2,trunc(min({side},ih)/2)*2)'"
        )
        code, stderr = await _run([
            '-y', '-i', source,
            '-map', '0:v:0', '-map', '0:a:0?',
            '-vf', scale,
            '-c:v', 'libx264', '-preset', VIDEO_PRESET, '-crf', str(VIDEO_CRF),
            '-pix_fmt', 'yuv420p',
            '-c:a', 'aac', '-b:a', AUDIO_BITRATE, '-ac', '2',
            '-movflags', '+faststart',
            '-map_metadata', '-1',
            output,
        ])
        if code != 0 or not os.path.exists(output):
            logger.error(f"ffmpeg falhou ao converter vídeo: {stderr[-1000:]}")
            raise ValueError("Não foi possível processar o vídeo enviado.")

        info = await probe_video(output)
        if not info:
            raise ValueError("Não foi possível processar o vídeo enviado.")

        poster_at = POSTER_AT_SECONDS if info.duration_ms > POSTER_AT_SECONDS * 1000 else 0
        code, stderr = await _run([
            '-y', '-ss', str(poster_at), '-i', output, '-frames:v', '1', poster,
        ])
        if code != 0 or not os.path.exists(poster):
            logger.error(f"ffmpeg falhou ao extrair a capa: {stderr[-1000:]}")
            raise ValueError("Não foi possível processar o vídeo enviado.")

        with open(output, 'rb') as f:
            buffer = f.read()
        with open(poster, 'rb') as f:
            poster_png = f.read()

        return TranscodedVideo(buffer=buffer, poster_png=poster_png, info=info)
