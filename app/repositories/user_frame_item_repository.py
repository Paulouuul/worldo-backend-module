# app/repositories/user_frame_item_repository.py
# Repositório da tabela user_frame_item: unidades de moldura nos inventários.

from app.entities.user_frame_item_entity import UserFrameItemEntity
from app.interfaces.repository_interface import RepositoryInterface


class UserFrameItemRepository(RepositoryInterface):
    """Acesso às unidades de moldura do inventário dos usuários."""

    table = 'user_frame_item'
    entity_reference = UserFrameItemEntity
