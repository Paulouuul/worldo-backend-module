# app/entities/comment_entity.py
# Entidade da tabela comment: comentário (parent_id nulo) ou resposta a um comentário de primeiro
# nível.

from datetime import datetime
from typing import Optional

from app.interfaces.entity_interface import PrismaEntityInterface


class CommentEntity(PrismaEntityInterface):
    """Comentário ou resposta de um post; reply_to_user_id guarda a quem uma resposta responde."""

    user_id: str
    post_id: str
    parent_id: Optional[str] = None
    reply_to_user_id: Optional[str] = None
    content: Optional[str] = None
    replies_count: int = 0
    deleted_at: Optional[datetime] = None
