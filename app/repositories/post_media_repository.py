# app/repositories/post_media_repository.py
# Repositório da tabela post_media: mídias de posts e comentários.

from app.entities.post_media_entity import PostMediaEntity
from app.interfaces.repository_interface import RepositoryInterface


class PostMediaRepository(RepositoryInterface):
    """Acesso às mídias de posts e comentários (a tabela não tem updatedAt)."""

    table = 'post_media'
    entity_reference = PostMediaEntity
    skip_fields = ('updated_at',)
