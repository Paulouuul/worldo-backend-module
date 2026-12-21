# app/entities/user_frame_item_entity.py
# Entidade da tabela user_frame_item: uma unidade de moldura no inventário de um usuário.

from app.interfaces.entity_interface import PrismaEntityInterface


class UserFrameItemEntity(PrismaEntityInterface):
    """Unidade de uma moldura pertencente a um usuário."""

    frame_id: str
    owner_id: str
