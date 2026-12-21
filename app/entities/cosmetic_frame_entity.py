# app/entities/cosmetic_frame_entity.py
# Entidade da tabela cosmetic_frame: moldura cosmética criada por um usuário.

from typing import Optional

from app.interfaces.entity_interface import PrismaEntityInterface


class CosmeticFrameEntity(PrismaEntityInterface):
    """Moldura com imagem, miniatura, raridade e estoque (quantidade criada)."""

    name: str
    description: Optional[str] = None
    image_url: str
    thumbnail_url: str
    rarity: str
    stock: int
    created_by: str
