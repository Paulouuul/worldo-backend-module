# app/api/routes/cosmetics/marketplace/cart/add_item_use_case/use_case.py
# Caso de uso de POST /cosmetics/marketplace/cart/add/: confere o anúncio no banco e o adiciona
# ao carrinho. Só `listing_id` e `quantity` do cliente são usados; nome, preço, vendedor, imagens e
# estoque vêm do banco.

from app.repositories.cosmetic_listing_repository import CosmeticListingRepository
from app.services.redis_cart_service import RedisCartService
from typing import Dict, Any
import logging

logger = logging.getLogger(__name__)

class AddItemRequest:
    """Parâmetros: id e publicId do usuário e `item_data` (apenas `listing_id` e `quantity` valem)."""
    def __init__(self, user_id: str, public_id: str, item_data: Dict[str, Any]):
        """Guarda os parâmetros da requisição."""
        self.user_id = user_id
        self.public_id = public_id
        self.item_data = item_data

class AddItemUseCase:
    """Adiciona um anúncio ao carrinho do usuário."""
    def __init__(self):
        """Cria o serviço de carrinho usado pelo caso de uso."""
        self.cart_service = RedisCartService()
        self.listing_repository = CosmeticListingRepository()
    
    async def execute(self, request: AddItemRequest) -> tuple[Dict[str, Any], int]:
        """Valida `listing_id` e quantidade, confere o anúncio no banco e adiciona ao carrinho.

        404 se o anúncio não existir ou estiver inativo; 400 se estiver sem estoque ou for do
        próprio usuário. Os dados do item vêm do anúncio, não do cliente. Quando o serviço recusa,
        identifica o motivo (estoque, limite de anúncios ou de unidades) para a mensagem de erro.
        Retorna (resposta, status HTTP).
        """
        try:
            listing_id = request.item_data.get("listing_id")
            if not listing_id:
                return {"error": "Campo 'listing_id' é obrigatório"}, 400

            quantity = request.item_data.get("quantity", 1)
            if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity <= 0:
                return {"error": "Quantidade deve ser maior que zero"}, 400

            # Anúncio ativo no banco: fonte de nome, preço, vendedor, imagens e estoque
            listing = await self.listing_repository.find_active(listing_id)
            if not listing:
                return {"error": "Anúncio não encontrado ou indisponível"}, 404
            if listing["quantity"] <= 0:
                return {"error": "Anúncio sem estoque disponível"}, 400

            if listing["sellerId"] == request.user_id:
                return {"error": "Você não pode comprar seus próprios itens"}, 400

            item_data = {
                "listing_id": listing["id"],
                "frame_id": listing["frameId"],
                "name": listing["frame_name"],
                "price": listing["priceCoins"],
                "seller_id": listing["seller_public_id"],
                "seller_name": listing["seller_name"],
                "image_url": listing["imageUrl"] or "",
                "thumbnail_url": listing["thumbnailUrl"] or "",
                "max_quantity": listing["quantity"],
                "quantity": quantity,
            }

            # O serviço aplica limites de carrinho, quantidade e estoque
            cart = self.cart_service.add_item(request.user_id, item_data)
            
            # None indica recusa: descobre o motivo para a mensagem de erro
            if cart is None:
                
                current_cart = self.cart_service.get_cart(request.user_id)
                
                # Estoque insuficiente
                current_quantity = self.cart_service.get_item_quantity(request.user_id, listing_id)
                requested_quantity = quantity
                max_quantity = item_data["max_quantity"]
                
                if max_quantity > 0 and (current_quantity + requested_quantity) > max_quantity:
                    available = max_quantity - current_quantity
                    return {
                        "error": f"Você já tem {current_quantity} no carrinho. Disponível para adicionar: {available} unidades"
                    }, 400
                
                # Limite de anúncios distintos
                if current_cart and current_cart.unique_items_count >= RedisCartService.MAX_ITEMS_PER_CART:
                    return {
                        "error": f"Limite de {RedisCartService.MAX_ITEMS_PER_CART} itens diferentes no carrinho excedido"
                    }, 400
                
                # Limite de unidades por item
                if requested_quantity > RedisCartService.MAX_QUANTITY_PER_ITEM:
                    return {
                        "error": f"Quantidade máxima por item é {RedisCartService.MAX_QUANTITY_PER_ITEM}"
                    }, 400
                
                # Erro genérico
                return {
                    "error": "Erro ao adicionar item ao carrinho"
                }, 400
            
            return {
                "success": True,
                "data": self.cart_service.get_cart_summary(request.user_id),
            }, 200
            
        except Exception as e:
            logger.error(f"Erro no AddItemUseCase: {e}", exc_info=True)
            return {
                "error": "Erro interno ao processar solicitação",
            }, 500
