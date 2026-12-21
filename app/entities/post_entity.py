# app/entities/post_entity.py
# Entidade da tabela post (post do feed): autor, texto opcional, contadores e exclusão lógica.

from datetime import datetime
from typing import Optional

from app.interfaces.entity_interface import PrismaEntityInterface


class PostEntity(PrismaEntityInterface):
    """Post de um usuário. commentsCount soma comentários e respostas."""

    user_id: str
    content: Optional[str] = None
    likes: int = 0
    comments_count: int = 0
    deleted_at: Optional[datetime] = None
