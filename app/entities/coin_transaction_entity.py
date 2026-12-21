# app/entities/coin_transaction_entity.py
# Entidade da tabela coin_transaction: histórico de movimentações de moedas.

from app.interfaces.entity_interface import PrismaEntityInterface


class CoinTransactionEntity(PrismaEntityInterface):
    """Movimentação de moedas: valor (negativo ao gastar), saldo resultante e descrição."""

    user_id: str
    amount: int
    balance: int
    type: str
    description: str
