# app/repositories/post_repository.py
# Repositório da tabela post: busca de posts ativos, exclusão lógica e contador de comentários.

from typing import Optional

from asyncpg import Connection

from app.entities.post_entity import PostEntity
from app.interfaces.repository_interface import RepositoryInterface


class PostRepository(RepositoryInterface):
    """Acesso aos posts do feed."""

    table = 'post'
    entity_reference = PostEntity
    has_soft_delete = True

    async def adjust_comments_count(self, post_id: str, delta: int, conn: Optional[Connection] = None) -> None:
        """Soma `delta` (negativo ao excluir) ao commentsCount do post, sem passar de zero."""
        await self._execute(
            'UPDATE post SET "commentsCount" = GREATEST("commentsCount" + $2, 0) WHERE id = $1',
            post_id, delta, conn=conn,
        )
