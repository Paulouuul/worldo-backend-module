# app/api/routes/posts/delete_comment_use_case/use_case.py
# Caso de uso de DELETE /posts/comments/{comment_id}: o autor exclui um comentário (junto com as
# respostas dele) ou uma resposta, atualiza os contadores e remove as mídias do R2.

import logging
from typing import Any, Dict

from app.core.database import db
from app.core.r2 import r2_client
from app.repositories.comment_repository import CommentRepository
from app.repositories.post_repository import PostRepository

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
            comments = CommentRepository()
            comment = await comments.find_active_with_post_author(comment_id)
            if not comment:
                return {"error": "Comentário não encontrado"}, 404
            if comment['userId'] != user_id:
                return {"error": "Você só pode excluir os seus comentários"}, 403

            async with db.transaction() as conn:
                # Comentário de primeiro nível leva junto as respostas ativas
                deleted_ids = await comments.soft_delete_with_replies(comment_id, conn)
                await PostRepository().adjust_comments_count(comment['postId'], -len(deleted_ids), conn)
                if comment['parentId']:
                    await comments.adjust_replies_count(comment['parentId'], -1, conn)

            base = f"posts/{comment['postAuthorId']}/{comment['postId']}/comments"
            for deleted_id in deleted_ids:
                await r2_client.delete_prefix(f"{base}/{deleted_id}/")

            logger.info(f"Comentário {comment_id} excluído por {user_id} ({len(deleted_ids)} itens)")
            return {"success": True, "deleted": len(deleted_ids)}, 200
        except Exception as e:
            logger.error(f"Erro crítico ao excluir comentário: {e}", exc_info=True)
            return {"error": "Erro interno ao excluir comentário"}, 500
