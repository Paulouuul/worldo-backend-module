# app/repositories/coin_transaction_repository.py
# Repositório da tabela coin_transaction: histórico de movimentações de moedas.

from app.entities.coin_transaction_entity import CoinTransactionEntity
from app.interfaces.repository_interface import RepositoryInterface


class CoinTransactionRepository(RepositoryInterface):
    """Acesso ao histórico de moedas (a tabela não tem updatedAt)."""

    table = 'coin_transaction'
    entity_reference = CoinTransactionEntity
    skip_fields = ('updated_at',)
