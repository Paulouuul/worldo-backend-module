# app/api/routes/posts/delete_comment_use_case/use_case.py
# Caso de uso de DELETE /posts/comments/{comment_id}: o autor exclui um comentário (junto com as
# respostas dele) ou uma resposta, atualiza os contadores e remove as mídias do R2.

import logging
from typing import Any, Dict

from app.core.database import db
from app.core.r2 import r2_client
from app.services.post_service import utc_now

logger = logging.getLogger(__name__)


class DeleteCommentUseCase:
    """Exclui (soft delete) um comentário ou resposta do próprio usuário."""

    async def execute(self, user_id: str, comment_id: str) -> tuple[Dict[str, Any], int]:
        """Marca deletedAt no comentário e, se for de primeiro nível, nas respostas ativas dele.

        Em transação, desconta do post os itens excluídos e, para resposta, o repliesCount do
        comentário. Depois remove do R2 a pasta de cada item excluído. 404 se não existir, 403 se
        for de outro usuário. Retorna (resposta, status HTTP).
        """
        try:
            comment = await db.fetch_one(
                """
                SELECT c.id, c."userId", c."postId", c."parentId", p."userId" AS "postAuthorId"
                FROM comment c JOIN post p ON p.id = c."postId"
                WHERE c.id = $1 AND c."deletedAt" IS NULL AND p."deletedAt" IS NULL
                """,
                comment_id,
            )
            if not comment:
                return {"error": "Comentário não encontrado"}, 404
            if comment['userId'] != user_id:
                return {"error": "Você só pode excluir os seus comentários"}, 403

            now = utc_now()
            async with db.transaction() as conn:
                # Comentário de primeiro nível leva junto as respostas ativas
                rows = await conn.fetch(
                    """
                    UPDATE comment SET "deletedAt" = $2, "updatedAt" = $2
                    WHERE "deletedAt" IS NULL AND (id = $1 OR "parentId" = $1)
                    RETURNING id
                    """,
                    comment_id, now,
                )
                deleted_ids = [row['id'] for row in rows]

                await conn.execute(
                    'UPDATE post SET "commentsCount" = GREATEST("commentsCount" - $2, 0) WHERE id = $1',
                    comment['postId'], len(deleted_ids),
                )
                if comment['parentId']:
                    await conn.execute(
                        'UPDATE comment SET "repliesCount" = GREATEST("repliesCount" - 1, 0) WHERE id = $1',
                        comment['parentId'],
                    )

            base = f"posts/{comment['postAuthorId']}/{comment['postId']}/comments"
            for deleted_id in deleted_ids:
                await r2_client.delete_prefix(f"{base}/{deleted_id}/")

            logger.info(f"Comentário {comment_id} excluído por {user_id} ({len(deleted_ids)} itens)")
            return {"success": True, "deleted": len(deleted_ids)}, 200
        except Exception as e:
            logger.error(f"Erro crítico ao excluir comentário: {e}", exc_info=True)
            return {"error": "Erro interno ao excluir comentário"}, 500
