import ssl
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from app.config import settings


def ssl_setting(root_cert: str | None, mode: str = "verify-full") -> ssl.SSLContext | bool:
    """asyncpg's ssl argument: off without a CA certificate; with one, the server's certificate
    checked against it, and in verify-full its name against the host connected to, as libpq's
    sslmode does.

    Data Services Manager's certificate names only the DNS names its PostgresCluster lists, so
    verify-full needs the app to connect by one of them; by the address, only verify-ca can pass.
    """
    if root_cert is None:
        return False
    context = ssl.create_default_context(cafile=root_cert)
    context.check_hostname = mode == "verify-full"
    return context


engine = create_async_engine(
    settings.database_url,
    echo=settings.debug,
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=10,
    connect_args={"ssl": ssl_setting(settings.database_ssl_root_cert, settings.database_sslmode)},
)

AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db() -> AsyncSession:
    """Dependency for database sessions."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()
