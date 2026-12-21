# app/repositories/user_repository.py
# Repositório da tabela users: busca de usuários ativos, edição de perfil e débito de moedas.

from typing import Optional

from asyncpg import Connection

from app.entities.user_entity import UserEntity
from app.interfaces.repository_interface import RepositoryInterface


class UserRepository(RepositoryInterface):
    """Acesso aos usuários (cadastro e login ficam no Next.js)."""

    table = 'users'
    entity_reference = UserEntity
    has_soft_delete = True

    async def username_taken(self, username: str, exclude_user_id: str, conn: Optional[Connection] = None) -> bool:
        """True se outro usuário ativo já usa o username."""
        row = await self._fetch_one(
            'SELECT id FROM users WHERE username = $1 AND id != $2 AND "deletedAt" IS NULL',
            username, exclude_user_id, conn=conn,
        )
        return row is not None

    async def get_coins(self, user_id: str, conn: Optional[Connection] = None) -> int:
        """Saldo de moedas do usuário (0 se não existir)."""
        row = await self.find_by_id(user_id, conn, columns=['coins'])
        return int(row['coins']) if row else 0

    async def debit_coins(self, user_id: str, amount: int, conn: Optional[Connection] = None) -> Optional[int]:
        """Subtrai as moedas do saldo e retorna o novo saldo (negativo se faltou; None se o
        usuário não existir). Use a conexão de uma transação para poder desfazer o débito.
        """
        row = await self._fetch_one(
            'UPDATE users SET coins = coins - $1 WHERE id = $2 RETURNING coins',
            amount, user_id, conn=conn,
        )
        return int(row['coins']) if row else None
