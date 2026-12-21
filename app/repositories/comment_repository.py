# app/repositories/comment_repository.py
# Repositório da tabela comment: busca de comentários ativos, exclusão de um comentário com as
# respostas dele e contador de respostas.

from typing import Any, Dict, List, Optional

from asyncpg import Connection

from app.entities.comment_entity import CommentEntity
from app.interfaces.repository_interface import RepositoryInterface
from app.utils.time_utils import utc_now


class CommentRepository(RepositoryInterface):
    """Acesso aos comentários e respostas dos posts."""

    table = 'comment'
    entity_reference = CommentEntity
    has_soft_delete = True

    async def find_active_in_post(
        self, comment_id: str, post_id: str, conn: Optional[Connection] = None
    ) -> Optional[Dict[str, Any]]:
        """Comentário ativo (id, userId, parentId) que pertence ao post, ou None."""
        return await self._fetch_one(
            'SELECT id, "userId", "parentId" FROM comment '
            'WHERE id = $1 AND "postId" = $2 AND "deletedAt" IS NULL',
            comment_id, post_id, conn=conn,
        )

    async def find_active_with_post_author(
        self, comment_id: str, conn: Optional[Connection] = None
    ) -> Optional[Dict[str, Any]]:
        """Comentário ativo de um post ativo, com o autor do post (`postAuthorId`), ou None."""
        return await self._fetch_one(
            """
            SELECT c.id, c."userId", c."postId", c."parentId", p."userId" AS "postAuthorId"
            FROM comment c JOIN post p ON p.id = c."postId"
            WHERE c.id = $1 AND c."deletedAt" IS NULL AND p."deletedAt" IS NULL
            """,
            comment_id, conn=conn,
        )

    async def soft_delete_with_replies(self, comment_id: str, conn: Optional[Connection] = None) -> List[str]:
        """Exclui o comentário e as respostas ativas dele. Retorna os ids excluídos."""
        now = utc_now()
        rows = await self._fetch_all(
            """
            UPDATE comment SET "deletedAt" = $2, "updatedAt" = $2
            WHERE "deletedAt" IS NULL AND (id = $1 OR "parentId" = $1)
            RETURNING id
            """,
            comment_id, now, conn=conn,
        )
        return [row['id'] for row in rows]

    async def adjust_replies_count(self, comment_id: str, delta: int, conn: Optional[Connection] = None) -> None:
        """Soma `delta` (negativo ao excluir) ao repliesCount do comentário, sem passar de zero."""
        await self._execute(
            'UPDATE comment SET "repliesCount" = GREATEST("repliesCount" + $2, 0) WHERE id = $1',
            comment_id, delta, conn=conn,
        )
