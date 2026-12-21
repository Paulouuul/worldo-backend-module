# app/api/routes/posts/create_comment_use_case/use_case.py
# Caso de uso de POST /posts/{post_id}/comments: cria um comentário ou uma resposta com texto e/ou
# mídias (enviadas a posts/<autorDoPost>/<postId>/comments/<commentId>/) e atualiza os contadores
# do post e do comentário respondido.

import logging
from typing import Any, Dict, List, Optional

import cuid
from pydantic import BaseModel

from app.core.constants import MAX_COMMENT_CONTENT_LENGTH, MAX_MEDIA_PER_COMMENT
from app.core.database import db
from app.services.post_service import insert_media, normalize_content, rollback_uploads, utc_now
from app.utils.media_processing import UploadedMedia, process_and_upload, validate_media_file

logger = logging.getLogger(__name__)


class CreateCommentRequest(BaseModel):
    """Dados do comentário: autor, post, comentário respondido (opcional), texto e mídias."""
    user_id: str
    post_id: str
    parent_id: Optional[str] = None
    content: Optional[str] = None
    media: List[Dict[str, Any]] = []


class CreateCommentUseCase:
    """Cria um comentário (sem parent_id) ou uma resposta.

    As respostas têm um nível: responder uma resposta cria outra resposta no mesmo comentário de
    primeiro nível, guardando em replyToUserId o autor da resposta respondida. Texto até
    MAX_COMMENT_CONTENT_LENGTH e até MAX_MEDIA_PER_COMMENT mídias.
    """

    async def execute(self, payload: dict) -> tuple[Dict[str, Any], int]:
        """Executa a criação do comentário.

        Confere o post e o comentário respondido, envia as mídias e, em transação, grava o
        comentário e as mídias e incrementa commentsCount do post (e repliesCount do comentário
        de primeiro nível). Em falha, remove do R2 o que foi enviado. Retorna (resposta, status
        HTTP).
        """
        uploaded: List[UploadedMedia] = []
        try:
            request = CreateCommentRequest(**payload)

            if len(request.media) > MAX_MEDIA_PER_COMMENT:
                raise ValueError(f"Envie no máximo {MAX_MEDIA_PER_COMMENT} mídias.")
            for file_data in request.media:
                validate_media_file(file_data)
            content = normalize_content(request.content, MAX_COMMENT_CONTENT_LENGTH, bool(request.media))

            post = await db.fetch_one(
                'SELECT id, "userId" FROM post WHERE id = $1 AND "deletedAt" IS NULL', request.post_id
            )
            if not post:
                return {"error": "Post não encontrado"}, 404

            root_id: Optional[str] = None
            reply_to_user_id: Optional[str] = None
            if request.parent_id:
                parent = await db.fetch_one(
                    """
                    SELECT id, "userId", "parentId" FROM comment
                    WHERE id = $1 AND "postId" = $2 AND "deletedAt" IS NULL
                    """,
                    request.parent_id, request.post_id,
                )
                if not parent:
                    return {"error": "Comentário não encontrado"}, 404
                if parent['parentId']:
                    root_id = parent['parentId']
                    reply_to_user_id = parent['userId']
                else:
                    root_id = parent['id']

            comment_id = cuid.cuid()
            base_path = f"posts/{post['userId']}/{request.post_id}/comments/{comment_id}"
            for file_data in request.media:
                uploaded.append(await process_and_upload(file_data, cuid.cuid(), base_path))

            now = utc_now()
            async with db.transaction() as conn:
                await conn.execute(
                    """
                    INSERT INTO comment
                        (id, "userId", "postId", "parentId", "replyToUserId", content, "createdAt", "updatedAt")
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $7)
                    """,
                    comment_id, request.user_id, request.post_id, root_id, reply_to_user_id, content, now,
                )
                await insert_media(conn, uploaded, now, comment_id=comment_id)
                await conn.execute(
                    'UPDATE post SET "commentsCount" = "commentsCount" + 1 WHERE id = $1',
                    request.post_id,
                )
                if root_id:
                    await conn.execute(
                        'UPDATE comment SET "repliesCount" = "repliesCount" + 1 WHERE id = $1',
                        root_id,
                    )

            logger.info(f"Comentário {comment_id} criado no post {request.post_id} por {request.user_id}")
            return {"success": True, "comment": {"id": comment_id, "parentId": root_id}}, 201

        except ValueError as e:
            await rollback_uploads(uploaded)
            return {"error": str(e)}, 400
        except Exception as e:
            logger.error(f"Erro crítico ao criar comentário: {e}", exc_info=True)
            await rollback_uploads(uploaded)
            return {"error": "Erro interno ao criar comentário"}, 500
