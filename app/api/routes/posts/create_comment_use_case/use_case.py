# app/api/routes/posts/create_comment_use_case/use_case.py
# Caso de uso de POST /posts/{post_id}/comments: cria um comentário ou uma resposta com texto e/ou
# mídias (enviadas a posts/<autorDoPost>/<postId>/comments/<commentId>/) e atualiza os contadores
# do post e do comentário respondido, tudo pelos repositórios.

import logging
from typing import Any, Dict, List, Optional

from pydantic import BaseModel

from app.core.constants import MAX_COMMENT_CONTENT_LENGTH, MAX_MEDIA_PER_COMMENT
from app.core.database import db
from app.entities.comment_entity import CommentEntity
from app.entities.post_media_entity import PostMediaEntity
from app.repositories.comment_repository import CommentRepository
from app.repositories.post_media_repository import PostMediaRepository
from app.repositories.post_repository import PostRepository
from app.services.post_service import build_media_entities, normalize_content, rollback_uploads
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

            post = await PostRepository().find_by_id(
                request.post_id, active_only=True, columns=['id', 'user_id']
            )
            if not post:
                return {"error": "Post não encontrado"}, 404

            root_id: Optional[str] = None
            reply_to_user_id: Optional[str] = None
            if request.parent_id:
                parent = await CommentRepository().find_active_in_post(request.parent_id, request.post_id)
                if not parent:
                    return {"error": "Comentário não encontrado"}, 404
                if parent['parentId']:
                    root_id = parent['parentId']
                    reply_to_user_id = parent['userId']
                else:
                    root_id = parent['id']

            comment = CommentEntity(
                user_id=request.user_id, post_id=request.post_id, parent_id=root_id,
                reply_to_user_id=reply_to_user_id, content=content,
            )
            comment_id = comment.id
            base_path = f"posts/{post['userId']}/{request.post_id}/comments/{comment_id}"
            for file_data in request.media:
                uploaded.append(await process_and_upload(file_data, PostMediaEntity.new_id(), base_path))

            async with db.transaction() as conn:
                await CommentRepository().insert(comment, conn=conn)
                await PostMediaRepository().insert_many(
                    build_media_entities(uploaded, comment_id=comment_id), conn=conn
                )
                await PostRepository().adjust_comments_count(request.post_id, 1, conn)
                if root_id:
                    await CommentRepository().adjust_replies_count(root_id, 1, conn)

            logger.info(f"Comentário {comment_id} criado no post {request.post_id} por {request.user_id}")
            return {"success": True, "comment": {"id": comment_id, "parentId": root_id}}, 201

        except ValueError as e:
            await rollback_uploads(uploaded)
            return {"error": str(e)}, 400
        except Exception as e:
            logger.error(f"Erro crítico ao criar comentário: {e}", exc_info=True)
            await rollback_uploads(uploaded)
            return {"error": "Erro interno ao criar comentário"}, 500
