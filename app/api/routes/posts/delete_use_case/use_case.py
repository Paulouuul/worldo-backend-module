# app/api/routes/posts/delete_use_case/use_case.py
# Caso de uso de DELETE /posts/{post_id}: o autor marca o post como excluído e as mídias do post e
# de seus comentários são removidas do R2.

import logging
from typing import Any, Dict

from app.core.database import db
from app.core.r2 import r2_client
from app.services.post_service import utc_now

logger = logging.getLogger(__name__)


class DeletePostUseCase:
    """Exclui (soft delete) um post do próprio usuário e apaga a pasta dele no R2."""

    async def execute(self, user_id: str, post_id: str) -> tuple[Dict[str, Any], int]:
        """Marca deletedAt no post e remove posts/<userId>/<postId>/ do R2.

        404 se o post não existir ou já estiver excluído, 403 se for de outro usuário. A remoção
        no R2 acontece depois da gravação; falhas nela são registradas sem desfazer a exclusão.
        Retorna (resposta, status HTTP).
        """
        try:
            post = await db.fetch_one(
                'SELECT id, "userId" FROM post WHERE id = $1 AND "deletedAt" IS NULL', post_id
            )
            if not post:
                return {"error": "Post não encontrado"}, 404
            if post['userId'] != user_id:
                return {"error": "Você só pode excluir os seus posts"}, 403

            now = utc_now()
            await db.execute(
                'UPDATE post SET "deletedAt" = $2, "updatedAt" = $2 WHERE id = $1', post_id, now
            )
            await r2_client.delete_prefix(f"posts/{user_id}/{post_id}/")

            logger.info(f"Post {post_id} excluído por {user_id}")
            return {"success": True}, 200
        except Exception as e:
            logger.error(f"Erro crítico ao excluir post: {e}", exc_info=True)
            return {"error": "Erro interno ao excluir post"}, 500
