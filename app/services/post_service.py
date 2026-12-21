# app/services/post_service.py
# Regras compartilhadas pelos casos de uso de posts e comentários: normalização do texto,
# montagem das entidades de mídia (post_media) e remoção de arquivos do R2 em rollback.

import logging
from typing import List, Optional

from app.core.r2 import r2_client
from app.entities.post_media_entity import PostMediaEntity
from app.utils.media_processing import UploadedMedia

logger = logging.getLogger(__name__)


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


def build_media_entities(
    media: List[UploadedMedia],
    post_id: Optional[str] = None,
    comment_id: Optional[str] = None,
) -> List[PostMediaEntity]:
    """Monta as entidades post_media ligadas ao post ou ao comentário, na ordem recebida."""
    return [
        PostMediaEntity(
            id=m.id, post_id=post_id, comment_id=comment_id, type=m.type, url=m.url,
            poster_url=m.poster_url, width=m.width, height=m.height, duration_ms=m.duration_ms,
            size_bytes=m.size_bytes, position=position,
        )
        for position, m in enumerate(media)
    ]


async def rollback_uploads(media: List[UploadedMedia]) -> None:
    """Remove do R2 os arquivos das mídias enviadas, registrando falhas sem interromper."""
    for item in media:
        for path in item.paths:
            try:
                await r2_client.delete_file(path, is_public=True)
            except Exception as e:
                logger.error(f"Erro ao deletar arquivo no rollback ({path}): {e}")
