# app/repositories/cosmetic_listing_repository.py
# Repositório da tabela cosmetic_listing: consultas de anúncios ativos (com moldura e vendedor)
# usadas pelo carrinho e atualização da quantidade.

from typing import Any, Dict, List, Optional

from asyncpg import Connection

from app.entities.cosmetic_listing_entity import CosmeticListingEntity
from app.interfaces.repository_interface import RepositoryInterface

# Anúncio com os dados da moldura e do vendedor (id interno e publicId) usados pelo carrinho
_ACTIVE_LISTING_SELECT = """
    SELECT
        cl.id,
        cl."frameId",
        cl."sellerId",
        cl.quantity,
        cl."priceCoins",
        cf.name AS frame_name,
        cf."imageUrl",
        cf."thumbnailUrl",
        cf.rarity,
        u.name AS seller_name,
        u."publicId" AS seller_public_id
    FROM cosmetic_listing cl
    JOIN cosmetic_frame cf ON cf.id = cl."frameId"
    JOIN users u ON u.id = cl."sellerId"
"""


class CosmeticListingRepository(RepositoryInterface):
    """Acesso aos anúncios do marketplace."""

    table = 'cosmetic_listing'
    entity_reference = CosmeticListingEntity

    async def find_active(self, listing_id: str, conn: Optional[Connection] = None) -> Optional[Dict[str, Any]]:
        """Anúncio ativo com moldura e vendedor, ou None."""
        return await self._fetch_one(
            f'{_ACTIVE_LISTING_SELECT} WHERE cl.id = $1 AND cl."isActive" = true',
            listing_id, conn=conn,
        )

    async def find_active_batch(
        self, listing_ids: List[str], conn: Optional[Connection] = None
    ) -> Dict[str, Dict[str, Any]]:
        """Anúncios ativos de uma lista de ids em uma só consulta, indexados pelo id."""
        if not listing_ids:
            return {}
        rows = await self._fetch_all(
            f'{_ACTIVE_LISTING_SELECT} WHERE cl.id = ANY($1::text[]) AND cl."isActive" = true',
            listing_ids, conn=conn,
        )
        return {row['id']: row for row in rows}

    async def find_active_for_update(self, listing_id: str, conn: Connection) -> Optional[Dict[str, Any]]:
        """Anúncio ativo bloqueado com FOR UPDATE até o fim da transação da conexão `conn`."""
        return await self._fetch_one(
            f'{_ACTIVE_LISTING_SELECT} WHERE cl.id = $1 AND cl."isActive" = true FOR UPDATE OF cl',
            listing_id, conn=conn,
        )

    async def update_quantity(self, listing_id: str, quantity: int, conn: Optional[Connection] = None) -> bool:
        """Define a quantidade disponível do anúncio. Retorna False se ele não existir."""
        return await self.update(listing_id, {'quantity': quantity}, conn)
