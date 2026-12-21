# app/repositories/cosmetic_creation_package_repository.py
# Repositório da tabela cosmetic_creation_package: pacotes de criação de molduras.

from app.entities.cosmetic_creation_package_entity import CosmeticCreationPackageEntity
from app.interfaces.repository_interface import RepositoryInterface


class CosmeticCreationPackageRepository(RepositoryInterface):
    """Acesso aos pacotes de criação de molduras (somente leitura no backend)."""

    table = 'cosmetic_creation_package'
    entity_reference = CosmeticCreationPackageEntity
