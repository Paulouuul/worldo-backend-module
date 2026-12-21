# app/repositories/cosmetic_frame_repository.py
# Repositório da tabela cosmetic_frame: molduras cosméticas.

from app.entities.cosmetic_frame_entity import CosmeticFrameEntity
from app.interfaces.repository_interface import RepositoryInterface


class CosmeticFrameRepository(RepositoryInterface):
    """Acesso às molduras cosméticas."""

    table = 'cosmetic_frame'
    entity_reference = CosmeticFrameEntity
