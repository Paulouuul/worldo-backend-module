# app/api/routes/posts/router.py
# Rotas de posts e comentários (/posts/*, sob WORLDO_API_PREFIX): criar post, comentar/responder
# e excluir. Exige JWT. A leitura (feed, post, comentários) fica nas rotas do Next.js.

import logging
from typing import Annotated, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from app.auth.dependencies import get_current_user
from app.auth.schemas import UserInfo
from app.core.constants import MAX_MEDIA_PER_COMMENT, MAX_MEDIA_PER_POST
from app.utils.media_processing import read_media_uploads
from app.utils.response import error_response, success_response
from .create_comment_use_case.use_case import CreateCommentUseCase
from .create_post_use_case.use_case import CreatePostUseCase
from .delete_comment_use_case.use_case import DeleteCommentUseCase
from .delete_post_use_case.use_case import DeletePostUseCase

logger = logging.getLogger(__name__)
router = APIRouter()


def _respond(response_data: dict, status_code: int):
    """Converte o resultado do caso de uso em resposta de sucesso ou HTTPException."""
    if "error" in response_data:
        error_response(response_data["error"], status_code)
    return success_response(response_data, status_code)


@router.post("/create", summary="Criar post", status_code=201)
async def create_post(
    user: Annotated[UserInfo, Depends(get_current_user)],
    content: str = Form(""),
    media: Optional[List[UploadFile]] = File(None),
):
    """POST /posts/create — cria um post com texto e/ou mídias (campo `media` repetido).

    Recebe FormData do Next.js. Até MAX_MEDIA_PER_POST mídias; os arquivos são validados antes de
    serem lidos. Retorna 201 com o id do post.
    """
    try:
        files = await read_media_uploads(media, MAX_MEDIA_PER_POST)
        response_data, status_code = await CreatePostUseCase().execute(
            {"user_id": user.id, "content": content, "media": files}
        )
        return _respond(response_data, status_code)
    except HTTPException:
        raise
    except ValueError as e:
        error_response(str(e), 400)
    except Exception as e:
        logger.error(f"Erro inesperado ao criar post: {e}")
        error_response("Erro interno ao processar requisição", 500)


@router.post("/{post_id}/comments", summary="Comentar ou responder", status_code=201)
async def create_comment(
    post_id: str,
    user: Annotated[UserInfo, Depends(get_current_user)],
    content: str = Form(""),
    parentId: Optional[str] = Form(None),
    media: Optional[List[UploadFile]] = File(None),
):
    """POST /posts/{post_id}/comments — cria um comentário ou, com `parentId`, uma resposta.

    Recebe FormData com texto e/ou até MAX_MEDIA_PER_COMMENT mídias. Retorna 201 com o id do
    comentário e o id do comentário de primeiro nível (parentId) quando for resposta.
    """
    try:
        files = await read_media_uploads(media, MAX_MEDIA_PER_COMMENT)
        response_data, status_code = await CreateCommentUseCase().execute(
            {
                "user_id": user.id,
                "post_id": post_id,
                "parent_id": parentId or None,
                "content": content,
                "media": files,
            }
        )
        return _respond(response_data, status_code)
    except HTTPException:
        raise
    except ValueError as e:
        error_response(str(e), 400)
    except Exception as e:
        logger.error(f"Erro inesperado ao criar comentário: {e}")
        error_response("Erro interno ao processar requisição", 500)


@router.delete("/comments/{comment_id}", summary="Excluir comentário ou resposta")
async def delete_comment(comment_id: str, user: Annotated[UserInfo, Depends(get_current_user)]):
    """DELETE /posts/comments/{comment_id} — exclui um comentário próprio (com as respostas dele)
    ou uma resposta própria.
    """
    response_data, status_code = await DeleteCommentUseCase().execute(user.id, comment_id)
    return _respond(response_data, status_code)


@router.delete("/{post_id}", summary="Excluir post")
async def delete_post(post_id: str, user: Annotated[UserInfo, Depends(get_current_user)]):
    """DELETE /posts/{post_id} — exclui um post próprio e as mídias dele e dos comentários."""
    response_data, status_code = await DeletePostUseCase().execute(user.id, post_id)
    return _respond(response_data, status_code)
