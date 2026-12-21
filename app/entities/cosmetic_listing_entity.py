# app/entities/cosmetic_listing_entity.py
# Entidade da tabela cosmetic_listing: anúncio de moldura no marketplace.

from app.interfaces.entity_interface import PrismaEntityInterface


class CosmeticListingEntity(PrismaEntityInterface):
    """Anúncio de um vendedor com preço em moedas e quantidade disponível."""

    frame_id: str
    seller_id: str
    price_coins: int
    quantity: int
    is_active: bool = True
