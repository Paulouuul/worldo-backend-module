# app/api/routes/cosmetics/creation/create_cosmetic_frame_use_case/use_case.py
# Caso de uso de POST /cosmetics/creation/create: valida a moldura, cobra o pacote de criação em
# moedas, converte as imagens para WebP, envia ao R2 e grava moldura, itens de inventário e
# transação de moedas (pelos repositórios) em uma única transação do PostgreSQL.

import logging
import time
from typing import Dict, Any, Optional
from pydantic import BaseModel

from app.core.database import db
from app.core.r2 import r2_client
from app.core.constants import ALLOWED_IMAGE_EXTENSIONS, ALLOWED_IMAGE_MIME_TYPES, MB, WEBP_MIME_TYPE
from app.entities.coin_transaction_entity import CoinTransactionEntity
from app.entities.cosmetic_frame_entity import CosmeticFrameEntity
from app.entities.user_frame_item_entity import UserFrameItemEntity
from app.repositories.coin_transaction_repository import CoinTransactionRepository
from app.repositories.cosmetic_creation_package_repository import CosmeticCreationPackageRepository
from app.repositories.cosmetic_frame_repository import CosmeticFrameRepository
from app.repositories.user_frame_item_repository import UserFrameItemRepository
from app.repositories.user_repository import UserRepository
from app.utils.image_utils import convert_to_webp, add_animated_suffix, ConvertOptions

logger = logging.getLogger(__name__)

class CreateCosmeticFrameRequest(BaseModel):
    """Dados validados da criação: usuário, nome, descrição, pacote e imagens (bytes + metadados)."""
    user_id: str
    name: str
    description: Optional[str] = None
    package_id: str
    image: Dict[str, Any]
    thumbnail: Optional[Dict[str, Any]] = None

class CreateCosmeticFrameUseCase:
    """Cria uma moldura cosmética paga com moedas.

    Limites: moldura até 5MB (GIF 3MB), miniatura até 2MB (GIF 1MB), nome de 3 a 50 caracteres,
    descrição até 500. Formatos aceitos: JPG, PNG, GIF e JFIF.
    """
    MAX_FRAME_SIZE = 5 * MB
    MAX_FRAME_GIF = 3 * MB
    MAX_THUMB_SIZE = 2 * MB
    MAX_THUMB_GIF = 1 * MB
    MAX_NAME_SIZE = 50
    MAX_DESCRIPTION_SIZE = 500
    
    # Conversão para WebP: lado máximo (px) e qualidade para GIF animado / imagem estática
    IMAGE_SIZE = 512
    WEBP_QUALITY_GIF = 70
    WEBP_QUALITY = 75
    
    def __init__(self):
        """Inicializa os caminhos enviados ao R2 (usados no rollback)."""
        self._uploaded_image_path = None
        self._uploaded_thumbnail_path = None

    async def execute(self, payload: dict) -> tuple[Dict[str, Any], int]:
        """Executa a criação completa da moldura.

        Valida campos e arquivos, confere pacote e saldo, envia as imagens ao R2 e, em
        transação, debita as moedas, cria a moldura, adiciona ao inventário a quantidade do
        pacote e registra a coin_transaction. Em qualquer falha, remove do R2 os arquivos já
        enviados. Retorna (resposta, status HTTP).
        """
        try:
            logger.info(f"Iniciando criação de cosmético para o usuário: {payload.get('user_id')}")
            
            # Campos obrigatórios
            if not payload.get('name') or not payload.get('package_id'):
                raise ValueError("Campos obrigatórios inválidos ou faltando (name, package_id)")
            
            # Nome normalizado (espaços colapsados) entre 3 e 50 caracteres
            name = " ".join(payload.get('name', '').strip().split())
            if len(name) > self.MAX_NAME_SIZE:
                raise ValueError(f"Nome deve ter no máximo {self.MAX_NAME_SIZE} caracteres")
            if len(name) < 3:
                raise ValueError("Nome deve ter pelo menos 3 caracteres")
                
            # Descrição opcional de até 500 caracteres
            description = payload.get('description')
            if description is not None:
                description = str(description).strip()
                if len(description) > self.MAX_DESCRIPTION_SIZE:
                    raise ValueError(f"Descrição deve ter no máximo {self.MAX_DESCRIPTION_SIZE} caracteres")
            else:
                description = None
                
                    
            if not payload.get('image'):
                raise ValueError("Imagem principal é obrigatória")

            request = CreateCosmeticFrameRequest(**payload)
            
            # Formato e tamanho das imagens
            self._validate_file(request.image, "moldura", self.MAX_FRAME_SIZE, self.MAX_FRAME_GIF)
            if request.thumbnail:
                self._validate_file(request.thumbnail, "miniatura", self.MAX_THUMB_SIZE, self.MAX_THUMB_GIF)
                
            # Pacote existente e saldo suficiente
            package = await self._get_package(request.package_id)
            if not package:
                return {"error": "Pacote inválido"}, 400
                
            user_coins = await self._get_user_coins(request.user_id)
            total_cost = int(package['totalCost']) 
            if user_coins < total_cost:
                return {
                    "error": f"Moedas insuficientes. Você precisa de {total_cost} moedas."
                }, 400

            # Converte para WebP e envia ao R2; sem miniatura, usa a imagem principal
            frame_id = CosmeticFrameEntity.new_id()  # Pasta frames/<frameId>/ no bucket
            timestamp = int(time.time() * 1000)  # Milissegundos no nome dos arquivos (cache)
            new_image_url, self._uploaded_image_path = await self._process_frame(request, frame_id, timestamp)
            
            if request.thumbnail:
                new_thumb_url, self._uploaded_thumbnail_path = await self._process_thumbnail(request, frame_id, timestamp)
            else:
                new_thumb_url = new_image_url

            # Débito, moldura, inventário e histórico na mesma transação (rollback total em erro)
            quantity = int(package['quantity'])
            async with db.transaction() as conn:
                # Debita as moedas; saldo negativo aborta a transação
                new_balance = await UserRepository().debit_coins(request.user_id, total_cost, conn)
                if new_balance is None or new_balance < 0:
                    raise RuntimeError("INSUFFICIENT_FUNDS")

                # Moldura com estoque igual à quantidade do pacote
                frame_entity = CosmeticFrameEntity(
                    id=frame_id, name=name, description=description, image_url=new_image_url,
                    thumbnail_url=new_thumb_url, rarity=package['rarity'], stock=quantity,
                    created_by=request.user_id,
                )
                await CosmeticFrameRepository().insert(frame_entity, conn=conn)

                # Uma unidade no inventário do criador para cada item do pacote
                await UserFrameItemRepository().insert_many(
                    [UserFrameItemEntity(frame_id=frame_entity.id, owner_id=request.user_id) for _ in range(quantity)],
                    conn=conn,
                )

                # Histórico do gasto de moedas
                await CoinTransactionRepository().insert(
                    CoinTransactionEntity(
                        user_id=request.user_id, amount=-total_cost, balance=new_balance, type='spend',
                        description=f"Criação de moldura: {name} ({package['rarity']}) - Pacote {package['name']}",
                    ),
                    conn=conn,
                )
                frame = await CosmeticFrameRepository().find_by_id(frame_entity.id, conn)

            return {
                "success": True,
                "frame": dict(frame),
                "message": f"Moldura criada! {quantity} unidade(s) do pacote {package['name']} adicionadas ao seu inventário."
            }, 201

        except ValueError as e:
            await self._rollback()
            return {"error": str(e)}, 400
        except RuntimeError as e:
            await self._rollback()
            if str(e) == "INSUFFICIENT_FUNDS":
                return {"error": "Moedas insuficientes"}, 400
            return {"error": "Erro interno de processamento"}, 500
        except Exception as e:
            logger.error(f"Erro crítico ao criar moldura: {e}")
            await self._rollback()
            return {"error": "Erro interno ao criar moldura", "details": str(e)}, 500

    # Validação e consultas

    def _validate_file(self, file_data: Dict, file_type: str, max_size: int, max_gif_size: int):
        """Valida formato (MIME e extensão) e tamanho do arquivo, com limite menor para GIF."""
        filename = file_data.get('filename', '')
        content_type = file_data.get('content_type', '')
        size = file_data.get('size', 0)
        extension = filename.split('.')[-1].lower() if filename else ''
        
        if content_type not in ALLOWED_IMAGE_MIME_TYPES or extension not in ALLOWED_IMAGE_EXTENSIONS:
            raise ValueError(f"Formato da {file_type} não suportado. Use JPG, PNG, GIF ou JFIF.")
        
        if content_type == 'image/gif' and size > max_gif_size:
            raise ValueError(f"GIF para {file_type} deve ter no máximo {max_gif_size // 1024 // 1024}MB.")
            
        if size > max_size:
            raise ValueError(f"{file_type.capitalize()} deve ter no máximo {max_size // 1024 // 1024}MB.")

    async def _get_package(self, package_id: str):
        """Busca o pacote de criação (cosmetic_creation_package) pelo id."""
        return await CosmeticCreationPackageRepository().find_by_id(package_id)

    async def _get_user_coins(self, user_id: str) -> int:
        """Saldo de moedas do usuário (0 se não encontrado)."""
        return await UserRepository().get_coins(user_id)

    # Processamento e upload de imagens

    async def _process_frame(self, request: CreateCosmeticFrameRequest, frame_id: str, timestamp: int):
        """Converte a imagem principal para WebP (até 512x512, animado se GIF), envia ao R2 e
        retorna (url, caminho).
        """
        is_gif = request.image['content_type'] == 'image/gif'
        image_bytes = request.image['data']
        
        converted = convert_to_webp(
            image_bytes,
            request.image['content_type'],
            ConvertOptions(
                format='webp-animated' if is_gif else 'webp', 
                quality=self.WEBP_QUALITY_GIF if is_gif else self.WEBP_QUALITY, 
                width=self.IMAGE_SIZE, 
                height=self.IMAGE_SIZE, 
                fit='inside'
            )
        )
        
        filename = f"image-{timestamp}.webp"
        final_filename = add_animated_suffix(filename, is_gif)
        path = f"frames/{frame_id}/{final_filename}"
        
        url = await r2_client.upload_public(converted.buffer, path, WEBP_MIME_TYPE)
        return url, path

    async def _process_thumbnail(self, request: CreateCosmeticFrameRequest, frame_id: str, timestamp: int):
        """Converte a miniatura para WebP 512x512 recortada (cover), envia ao R2 e retorna (url,
        caminho).
        """
        is_gif = request.thumbnail['content_type'] == 'image/gif'
        thumb_bytes = request.thumbnail['data']
        
        converted = convert_to_webp(
            thumb_bytes,
            request.thumbnail['content_type'],
            ConvertOptions(
                format='webp-animated' if is_gif else 'webp', 
                quality=self.WEBP_QUALITY_GIF if is_gif else self.WEBP_QUALITY, 
                width=self.IMAGE_SIZE, 
                height=self.IMAGE_SIZE, 
                fit='cover'
            )
        )
        
        filename = f"thumbnail-{timestamp}.webp"
        final_filename = add_animated_suffix(filename, is_gif)
        path = f"frames/{frame_id}/{final_filename}"
        
        url = await r2_client.upload_public(converted.buffer, path, WEBP_MIME_TYPE)
        return url, path

    # Limpeza do R2 em caso de falha

    async def _rollback(self):
        """Remove do R2 a imagem e a miniatura já enviadas quando a criação falha."""
        if self._uploaded_image_path:
            await r2_client.delete_file(self._uploaded_image_path, is_public=True)
            logger.info(f"Rollback executado: moldura deletada -> {self._uploaded_image_path}")
            
        if self._uploaded_thumbnail_path and self._uploaded_thumbnail_path != self._uploaded_image_path:
            await r2_client.delete_file(self._uploaded_thumbnail_path, is_public=True)
            logger.info(f"Rollback executado: thumbnail deletada -> {self._uploaded_thumbnail_path}")
