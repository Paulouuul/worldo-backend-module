# app/interfaces/repository_interface.py
# Base dos repositórios do PostgreSQL: inserção, busca por id e atualização de uma tabela a partir
# da entidade que a descreve. Todos os métodos aceitam a conexão de uma transação aberta pelo caso
# de uso (`async with db.transaction() as conn`); sem ela, usam uma conexão própria do pool.

from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Dict, List, Optional, Sequence, Type

from asyncpg import Connection

from app.core.database import db
from app.interfaces.entity_interface import EntityInterface
from app.utils.time_utils import utc_now


def to_column(field: str) -> str:
    """Converte o campo da entidade (snake_case) no nome da coluna do Prisma (camelCase)."""
    first, *rest = field.split('_')
    return first + ''.join(part.title() for part in rest)


class RepositoryInterface:
    """Acesso a uma tabela do PostgreSQL.

    Cada repositório define `table`, `entity_reference` (campos da tabela, em snake_case),
    `has_soft_delete` (coluna deletedAt) e `skip_fields` (campos da entidade sem coluna na
    tabela, como updated_at em post_media). Consultas específicas do domínio ficam em métodos do
    próprio repositório, que usam `_fetch_one`, `_fetch_all` e `_execute`.
    """

    table: Optional[str] = None
    entity_reference: Optional[Type[EntityInterface]] = None
    has_soft_delete: bool = False
    skip_fields: tuple = ()

    def __init__(self):
        """Exige `table` e `entity_reference` definidos pela subclasse."""
        if not self.table or not self.entity_reference:
            raise TypeError(f"{type(self).__name__} precisa definir table e entity_reference")

    # Conexão e execução

    @asynccontextmanager
    async def _connection(self, conn: Optional[Connection]) -> AsyncIterator[Connection]:
        """Usa a conexão informada (transação do caso de uso) ou empresta uma do pool."""
        if conn is not None:
            yield conn
        else:
            async with db.acquire() as acquired:
                yield acquired

    async def _fetch_one(self, query: str, *args, conn: Optional[Connection] = None) -> Optional[Dict[str, Any]]:
        """Executa a consulta e retorna a primeira linha como dict (ou None)."""
        async with self._connection(conn) as connection:
            row = await connection.fetchrow(query, *args)
            return dict(row) if row else None

    async def _fetch_all(self, query: str, *args, conn: Optional[Connection] = None) -> List[Dict[str, Any]]:
        """Executa a consulta e retorna todas as linhas como lista de dicts."""
        async with self._connection(conn) as connection:
            return [dict(row) for row in await connection.fetch(query, *args)]

    async def _execute(self, query: str, *args, conn: Optional[Connection] = None) -> int:
        """Executa o comando e retorna quantas linhas foram afetadas."""
        async with self._connection(conn) as connection:
            status = await connection.execute(query, *args)
            return int(status.split()[-1])

    # Campos e colunas

    def _persisted_fields(self) -> List[str]:
        """Campos da entidade que têm coluna na tabela."""
        return [f for f in self.entity_reference.model_fields if f not in self.skip_fields]

    def _check_fields(self, fields: Sequence[str]) -> None:
        """Lança ValueError se algum campo não existir na tabela (evita nomes arbitrários no SQL)."""
        unknown = set(fields) - set(self._persisted_fields())
        if unknown:
            raise ValueError(f"Campos inexistentes em {self.table}: {sorted(unknown)}")

    def _active_filter(self, active_only: bool) -> str:
        """Trecho SQL que ignora registros excluídos (vazio se não filtrar)."""
        if not active_only:
            return ''
        if not self.has_soft_delete:
            raise ValueError(f"{self.table} não tem exclusão lógica")
        return ' AND "deletedAt" IS NULL'

    # Operações

    async def insert(self, entity: EntityInterface, conn: Optional[Connection] = None) -> None:
        """Grava a entidade como uma linha da tabela."""
        await self.insert_many([entity], conn=conn)

    async def insert_many(self, entities: Sequence[EntityInterface], conn: Optional[Connection] = None) -> None:
        """Grava várias entidades da mesma tabela em uma única chamada."""
        if not entities:
            return
        fields = self._persisted_fields()
        columns = ', '.join(f'"{to_column(f)}"' for f in fields)
        placeholders = ', '.join(f'${i + 1}' for i in range(len(fields)))
        query = f'INSERT INTO "{self.table}" ({columns}) VALUES ({placeholders})'
        rows = [tuple(getattr(entity, f) for f in fields) for entity in entities]
        async with self._connection(conn) as connection:
            await connection.executemany(query, rows)

    async def find_by_id(
        self,
        entity_id: str,
        conn: Optional[Connection] = None,
        *,
        active_only: bool = False,
        columns: Optional[Sequence[str]] = None,
    ) -> Optional[Dict[str, Any]]:
        """Busca a linha pelo id. `columns` (campos snake_case) restringe o que é lido; sem ele
        lê todas. `active_only` ignora registros excluídos. Retorna None se não existir.
        """
        if columns:
            self._check_fields(columns)
            select = ', '.join(f'"{to_column(f)}"' for f in columns)
        else:
            select = '*'
        query = f'SELECT {select} FROM "{self.table}" WHERE id = $1{self._active_filter(active_only)}'
        return await self._fetch_one(query, entity_id, conn=conn)

    async def update(
        self,
        entity_id: str,
        data: Dict[str, Any],
        conn: Optional[Connection] = None,
        *,
        active_only: bool = False,
        returning: bool = False,
    ):
        """Atualiza os campos de `data` (snake_case) da linha e renova updatedAt.

        Lança ValueError com campo inexistente ou protegido (id e created_at). Retorna True se a
        linha foi alterada; com `returning`, retorna a linha atualizada (ou None).
        """
        if not data:
            raise ValueError("Nenhum campo para atualizar")
        self._check_fields(data.keys())
        protected = set(self.entity_reference.list_fields_to_not_update()) & set(data)
        if protected:
            raise ValueError(f"Campos protegidos: {sorted(protected)}")

        assignments = [f'"{to_column(field)}" = ${i + 1}' for i, field in enumerate(data)]
        values = list(data.values())
        if 'updated_at' in self._persisted_fields():
            values.append(utc_now())
            assignments.append(f'"updatedAt" = ${len(values)}')
        values.append(entity_id)

        query = (
            f'UPDATE "{self.table}" SET {", ".join(assignments)} '
            f'WHERE id = ${len(values)}{self._active_filter(active_only)}'
        )
        if returning:
            return await self._fetch_one(query + ' RETURNING *', *values, conn=conn)
        return await self._execute(query, *values, conn=conn) > 0

    async def soft_delete(self, entity_id: str, conn: Optional[Connection] = None) -> bool:
        """Marca deletedAt (e updatedAt) da linha ainda ativa. Retorna False se não existir."""
        if not self.has_soft_delete:
            raise ValueError(f"{self.table} não tem exclusão lógica")
        now = utc_now()
        query = f'UPDATE "{self.table}" SET "deletedAt" = $2, "updatedAt" = $2 WHERE id = $1 AND "deletedAt" IS NULL'
        return await self._execute(query, entity_id, now, conn=conn) > 0
