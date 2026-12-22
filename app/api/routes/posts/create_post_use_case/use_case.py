# app/api/routes/posts/create_post_use_case/use_case.py
# Caso de uso de POST /posts/create: valida o texto e as mídias, compacta e envia cada mídia ao
# R2 (posts/<userId>/<postId>/media/) e grava o post e suas mídias em uma transação, pelos
# repositórios.

import logging
from typing import Any, Dict, List, Optional

from pydantic import BaseModel

from app.core.constants import MAX_MEDIA_PER_POST, MAX_POST_CONTENT_LENGTH
from app.core.database import db
from app.entities.post_entity import PostEntity
from app.entities.post_media_entity import PostMediaEntity
from app.repositories.post_media_repository import PostMediaRepository
from app.repositories.post_repository import PostRepository
from app.repositories.user_repository import UserRepository
from app.services.post_service import build_media_entities, normalize_content, rollback_uploads
from app.utils.media_processing import UploadedMedia, process_and_upload, validate_media_file

logger = logging.getLogger(__name__)


class CreatePostRequest(BaseModel):
    """Dados do novo post: autor, texto opcional e mídias (bytes + metadados)."""
    user_id: str
    content: Optional[str] = None
    media: List[Dict[str, Any]] = []


class CreatePostUseCase:
    """Cria um post com texto (até MAX_POST_CONTENT_LENGTH) e/ou até MAX_MEDIA_PER_POST mídias."""

    async def execute(self, payload: dict) -> tuple[Dict[str, Any], int]:
        """Executa a criação do post.

        Valida antes de qualquer upload, envia as mídias na ordem recebida e grava post e
        post_media numa transação. Em falha, remove do R2 o que foi enviado. Retorna (resposta,
        status HTTP).
        """
        uploaded: List[UploadedMedia] = []
        try:
            request = CreatePostRequest(**payload)

            if len(request.media) > MAX_MEDIA_PER_POST:
                raise ValueError(f"Envie no máximo {MAX_MEDIA_PER_POST} mídias.")
            for file_data in request.media:
                validate_media_file(file_data)
            content = normalize_content(request.content, MAX_POST_CONTENT_LENGTH, bool(request.media))

            user = await UserRepository().find_by_id(request.user_id, active_only=True, columns=['id'])
            if not user:
                return {"error": "Usuário não encontrado"}, 404

            post = PostEntity(user_id=request.user_id, content=content)
            post_id = post.id
            base_path = f"posts/{request.user_id}/{post_id}/media"
            for file_data in request.media:
                uploaded.append(await process_and_upload(file_data, PostMediaEntity.new_id(), base_path))

            async with db.transaction() as conn:
                await PostRepository().insert(post, conn=conn)
                await PostMediaRepository().insert_many(build_media_entities(uploaded, post_id=post_id), conn=conn)

            logger.info(f"Post {post_id} criado por {request.user_id} com {len(uploaded)} mídias")
            return {"success": True, "post": {"id": post_id}}, 201

        except ValueError as e:
            await rollback_uploads(uploaded)
            return {"error": str(e)}, 400
        except Exception as e:
            logger.error(f"Erro crítico ao criar post: {e}", exc_info=True)
            await rollback_uploads(uploaded)
            return {"error": "Erro interno ao criar post"}, 500
