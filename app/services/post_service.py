# app/services/post_service.py
# Regras compartilhadas pelos casos de uso de posts e comentários: normalização do texto,
# gravação das mídias em post_media e remoção de arquivos do R2 em rollback.

import logging
from datetime import datetime, timezone
from typing import List, Optional

from asyncpg import Connection

from app.core.r2 import r2_client
from app.utils.media_processing import UploadedMedia

logger = logging.getLogger(__name__)


def utc_now() -> datetime:
    """Data/hora atual em UTC sem fuso (formato das colunas timestamp do Prisma)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def normalize_content(content: Optional[str], max_length: int, has_media: bool) -> Optional[str]:
    """Remove espaços nas pontas e valida o texto de um post/comentário.

    Texto vazio vira None. Exige texto ou mídia e no máximo `max_length` caracteres. Lança
    ValueError.
    """
    text = (content or '').strip() or None
    if not text and not has_media:
        raise ValueError("Escreva algo ou adicione uma mídia.")
    if text and len(text) > max_length:
        raise ValueError(f"O texto deve ter no máximo {max_length} caracteres.")
    return text


async def insert_media(
    conn: Connection,
    media: List[UploadedMedia],
    now: datetime,
    post_id: Optional[str] = None,
    comment_id: Optional[str] = None,
) -> None:
    """Grava as mídias em post_media ligadas ao post ou ao comentário, na ordem recebida."""
    if not media:
        return
    await conn.executemany(
        """
        INSERT INTO post_media
            (id, "postId", "commentId", type, url, "posterUrl", width, height, "durationMs",
             "sizeBytes", position, "createdAt")
        VALUES ($1, $2, $3, $4::"MediaType", $5, $6, $7, $8, $9, $10, $11, $12)
        """,
        [
            (
                m.id, post_id, comment_id, m.type, m.url, m.poster_url, m.width, m.height,
                m.duration_ms, m.size_bytes, position, now,
            )
            for position, m in enumerate(media)
        ],
    )


async def rollback_uploads(media: List[UploadedMedia]) -> None:
    """Remove do R2 os arquivos das mídias enviadas, registrando falhas sem interromper."""
    for item in media:
        for path in item.paths:
            try:
                await r2_client.delete_file(path, is_public=True)
            except Exception as e:
                logger.error(f"Erro ao deletar arquivo no rollback ({path}): {e}")
