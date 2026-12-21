# app/utils/media_processing.py
# Mídias de posts e comentários: leitura dos arquivos enviados, validação de formato e tamanho,
# compactação (imagem → WebP, GIF → WebP animado, vídeo → MP4 com capa WebP) e envio ao R2.

import asyncio
import io
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from fastapi import UploadFile
from PIL import Image

from app.core.constants import (
    ALLOWED_IMAGE_EXTENSIONS,
    ALLOWED_IMAGE_MIME_TYPES,
    ALLOWED_VIDEO_EXTENSIONS,
    ALLOWED_VIDEO_MIME_TYPES,
    MAX_POST_GIF_SIZE,
    MAX_POST_IMAGE_SIZE,
    MAX_POST_VIDEO_SIZE,
    MAX_VIDEO_DURATION_SECONDS,
    MEDIA_MAX_SIDE,
    MB,
    MP4_MIME_TYPE,
    WEBP_MIME_TYPE,
)
from app.core.r2 import r2_client
from app.utils.image_utils import ConvertOptions, add_animated_suffix, convert_to_webp
from app.utils.video_utils import transcode_video

# Qualidade WebP para GIF animado / imagem estática / capa de vídeo
WEBP_QUALITY_GIF = 75
WEBP_QUALITY = 80

# Valores do enum MediaType do Prisma
MEDIA_IMAGE = 'IMAGE'
MEDIA_ANIMATED_IMAGE = 'ANIMATED_IMAGE'
MEDIA_VIDEO = 'VIDEO'


@dataclass
class UploadedMedia:
    """Mídia já enviada ao R2: dados para gravar em post_media e chaves enviadas (para rollback)."""
    id: str
    type: str
    url: str
    poster_url: Optional[str]
    width: int
    height: int
    duration_ms: Optional[int]
    size_bytes: int
    paths: List[str]


def _extension(filename: str) -> str:
    """Extensão do arquivo em minúsculas, sem o ponto."""
    return filename.rsplit('.', 1)[-1].lower() if filename and '.' in filename else ''


def _is_video(file_data: Dict[str, Any]) -> bool:
    """True se o arquivo foi enviado como vídeo (pelo MIME)."""
    return file_data.get('content_type', '') in ALLOWED_VIDEO_MIME_TYPES


def validate_media_file(file_data: Dict[str, Any]) -> None:
    """Valida formato (MIME e extensão) e tamanho de uma mídia de post/comentário.

    Limites: MAX_POST_IMAGE_SIZE, MAX_POST_GIF_SIZE e MAX_POST_VIDEO_SIZE. Lança ValueError.
    """
    content_type = file_data.get('content_type', '')
    extension = _extension(file_data.get('filename', ''))
    size = file_data.get('size', 0) or 0

    if _is_video(file_data):
        if extension not in ALLOWED_VIDEO_EXTENSIONS:
            raise ValueError("Formato de vídeo não suportado. Use MP4, WEBM ou MOV.")
        if size > MAX_POST_VIDEO_SIZE:
            raise ValueError(f"Vídeo muito grande. Máximo: {MAX_POST_VIDEO_SIZE // MB}MB.")
        return

    if content_type not in ALLOWED_IMAGE_MIME_TYPES or extension not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError("Formato não suportado. Use JPG, PNG, GIF, JFIF, MP4, WEBM ou MOV.")
    if content_type == 'image/gif' and size > MAX_POST_GIF_SIZE:
        raise ValueError(f"GIF muito grande. Máximo: {MAX_POST_GIF_SIZE // MB}MB.")
    if size > MAX_POST_IMAGE_SIZE:
        raise ValueError(f"Imagem muito grande. Máximo: {MAX_POST_IMAGE_SIZE // MB}MB.")


async def read_media_uploads(files: Optional[List[UploadFile]], max_count: int) -> List[Dict[str, Any]]:
    """Valida quantidade, formato e tamanho dos arquivos antes de lê-los e retorna seus dados.

    Arquivos vazios são ignorados. Lança ValueError acima de `max_count` mídias ou com arquivo
    inválido, sem carregar nenhum arquivo em memória.
    """
    uploads = [f for f in (files or []) if f and f.size]
    if len(uploads) > max_count:
        raise ValueError(f"Envie no máximo {max_count} mídias.")

    metadata = [
        {'filename': f.filename, 'content_type': f.content_type, 'size': f.size} for f in uploads
    ]
    for item in metadata:
        validate_media_file(item)

    for item, upload in zip(metadata, uploads):
        item['data'] = await upload.read()
    return metadata


def _image_size(buffer: bytes) -> tuple[int, int]:
    """Largura e altura (px) de uma imagem em memória."""
    with Image.open(io.BytesIO(buffer)) as img:
        return img.size


def _to_webp(data: bytes, content_type: str, animated: bool) -> bytes:
    """Converte a imagem para WebP com lado maior até MEDIA_MAX_SIDE, sem cortar nem ampliar.

    Lança ValueError se o arquivo não puder ser lido como imagem.
    """
    try:
        return convert_to_webp(
            data,
            content_type,
            ConvertOptions(
                format='webp-animated' if animated else 'webp',
                quality=WEBP_QUALITY_GIF if animated else WEBP_QUALITY,
                width=MEDIA_MAX_SIDE,
                height=MEDIA_MAX_SIDE,
                fit='inside',
            ),
        ).buffer
    except (OSError, Image.DecompressionBombError) as e:
        raise ValueError("Não foi possível ler a imagem enviada.") from e


async def process_and_upload(file_data: Dict[str, Any], media_id: str, base_path: str) -> UploadedMedia:
    """Compacta a mídia e envia ao R2 em `<base_path>/<media_id>...`.

    Imagem → `<id>.webp`; GIF → `<id>-animated.webp`; vídeo → `<id>.mp4` e capa
    `<id>-poster.webp`. A conversão de imagens roda em uma thread. Em falha no meio do envio, os
    arquivos já enviados desta mídia são removidos antes de relançar o erro.
    """
    paths: List[str] = []
    try:
        if _is_video(file_data):
            video = await transcode_video(file_data['data'], MAX_VIDEO_DURATION_SECONDS)
            poster = await asyncio.to_thread(_to_webp, video.poster_png, 'image/png', False)

            video_path = f"{base_path}/{media_id}.mp4"
            url = await r2_client.upload_public(video.buffer, video_path, MP4_MIME_TYPE)
            paths.append(video_path)

            poster_path = f"{base_path}/{media_id}-poster.webp"
            poster_url = await r2_client.upload_public(poster, poster_path, WEBP_MIME_TYPE)
            paths.append(poster_path)

            return UploadedMedia(
                id=media_id, type=MEDIA_VIDEO, url=url, poster_url=poster_url,
                width=video.info.width, height=video.info.height,
                duration_ms=video.info.duration_ms, size_bytes=len(video.buffer), paths=paths,
            )

        is_gif = file_data['content_type'] == 'image/gif'
        buffer = await asyncio.to_thread(_to_webp, file_data['data'], file_data['content_type'], is_gif)
        width, height = await asyncio.to_thread(_image_size, buffer)

        image_path = f"{base_path}/{add_animated_suffix(f'{media_id}.webp', is_gif)}"
        url = await r2_client.upload_public(buffer, image_path, WEBP_MIME_TYPE)
        paths.append(image_path)

        return UploadedMedia(
            id=media_id, type=MEDIA_ANIMATED_IMAGE if is_gif else MEDIA_IMAGE, url=url,
            poster_url=None, width=width, height=height, duration_ms=None,
            size_bytes=len(buffer), paths=paths,
        )
    except Exception:
        for path in paths:
            await r2_client.delete_file(path, is_public=True)
        raise
