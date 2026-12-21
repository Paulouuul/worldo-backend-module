# app/entities/cosmetic_creation_package_entity.py
# Entidade da tabela cosmetic_creation_package: pacote de criação de molduras por raridade.

from app.interfaces.entity_interface import PrismaEntityInterface


class CosmeticCreationPackageEntity(PrismaEntityInterface):
    """Pacote que define raridade, quantidade de unidades e custo em moedas de uma criação."""

    name: str
    rarity: str
    quantity: int
    total_cost: int
    is_active: bool = True
