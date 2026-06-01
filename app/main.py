import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.api.routes.test.auth_test import router as auth_test_router
from app.api.routes.cosmetic.marketplace.cart.router import router as cart_router

# Configura logging ANTES de usar
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)

logger = logging.getLogger(__name__)

SEPARATOR = "-" * 60


def _log_registered_routes(app: FastAPI) -> None:
    """Registra no log o método (ou WS) e o caminho de cada rota montada na aplicação."""
    logger.info("API no ar. Rotas registradas:")
    for route in app.routes:
        path = getattr(route, "path", None)
        if path is None:
            continue
        methods = getattr(route, "methods", None)
        label = ", ".join(sorted(methods)) if methods else "WS"
        logger.info("  %-20s %s", label, path)
    logger.info(SEPARATOR)


def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger.info(SEPARATOR)
        _log_registered_routes(app)
        yield
        logger.info("Servidor encerrado")

    app = FastAPI(
        title=settings.app_name,
        debug=settings.debug,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # Em desenvolvimento, permite todos
        allow_credentials=True,
        allow_methods=["*"],  # Permite TODOS os métodos (GET, POST, PUT, DELETE, OPTIONS)
        allow_headers=["*"],  # Permite TODOS os headers
    )

    # 🔥 Registra os routers (adicionar conforme criar)
    app.include_router(auth_test_router)
    # app.include_router(cart_router)  # Descomentar quando o cart estiver pronto

    return app


# Criar a instância da app
app = create_app()


# Opcional: endpoint de health check
@app.get("/health")
async def health_check():
    return {"status": "ok", "service": settings.app_name}