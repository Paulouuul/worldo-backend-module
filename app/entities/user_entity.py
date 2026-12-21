# app/entities/user_entity.py
# Entidade da tabela users com os campos que o backend lê ou altera (perfil e saldo de moedas).

from typing import Optional

from app.interfaces.entity_interface import PrismaEntityInterface


class UserEntity(PrismaEntityInterface):
    """Usuário. O cadastro e a autenticação são feitos pelo Next.js; aqui só há leitura e edição."""

    name: Optional[str] = None
    username: Optional[str] = None
    email: Optional[str] = None
    bio: Optional[str] = None
    location: Optional[str] = None
    website: Optional[str] = None
    avatar: Optional[str] = None
    cover_image: Optional[str] = None
    coins: Optional[int] = None
