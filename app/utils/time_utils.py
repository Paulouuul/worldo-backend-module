# app/utils/time_utils.py
# Utilitários de data e hora no formato das colunas timestamp do Prisma.

from datetime import datetime, timezone


def utc_now() -> datetime:
    """Data/hora atual em UTC sem fuso (formato das colunas timestamp do Prisma)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)
