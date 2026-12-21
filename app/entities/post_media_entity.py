# app/entities/post_media_entity.py
# Entidade da tabela post_media: mídia de um post ou de um comentário (exatamente um dos dois).

from typing import Optional

from app.interfaces.entity_interface import PrismaEntityInterface


class PostMediaEntity(PrismaEntityInterface):
    """Mídia já enviada ao R2 (imagem, imagem animada ou vídeo), na ordem de `position`."""

    post_id: Optional[str] = None
    comment_id: Optional[str] = None
    type: str
    url: str
    poster_url: Optional[str] = None
    width: int
    height: int
    duration_ms: Optional[int] = None
    size_bytes: int
    position: int
