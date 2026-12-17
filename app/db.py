"""SQLite-backed activity history using SQLAlchemy 2."""

from contextvars import ContextVar
from datetime import datetime
from pathlib import Path

from sqlalchemy import DateTime, Integer, LargeBinary, String, create_engine, delete, func, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from app.config import get_settings

owner = ContextVar("owner", default="local")


class Base(DeclarativeBase):
    pass


class Access(Base):
    __tablename__ = "workspace_access"
    uid: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(48), nullable=False)
    digest: Mapped[str] = mapped_column(String(64), unique=True)


def scoped(name: str) -> str:
    return name if owner.get() == "local" else f"{owner.get()}:{name}"


class Credential(Base):
    __tablename__ = "provider_credentials"
    provider: Mapped[str] = mapped_column(String(90), primary_key=True)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)


class Inspection(Base):
    __tablename__ = "workspace_activity"
    workspace: Mapped[str] = mapped_column(String(48), index=True)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    subject: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def _build_engine():
    url = get_settings().database_url
    if url.startswith("sqlite:///"):
        path = url.removeprefix("sqlite:///")
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        return create_engine(url, connect_args={"check_same_thread": False})
    return create_engine(url, pool_pre_ping=True)


engine = _build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db() -> None:
    Base.metadata.create_all(bind=engine)


def record_inspection(kind: str, subject: str) -> None:
    from app.repository import SECRET

    if SECRET.search(subject):
        subject = "[Sensitive text omitted]"
    with SessionLocal() as session:
        session.add(Inspection(workspace=owner.get(), kind=kind, subject=subject[:500]))
        session.flush()
        cutoff = session.scalar(
            select(Inspection.id)
            .where(Inspection.workspace == owner.get())
            .order_by(Inspection.id.desc())
            .offset(get_settings().history_limit)
            .limit(1)
        )
        if cutoff is not None:
            session.execute(
                delete(Inspection)
                .where(Inspection.workspace == owner.get())
                .where(Inspection.id <= cutoff)
            )
        session.commit()


def clear_history() -> None:
    with SessionLocal() as session:
        session.execute(delete(Inspection).where(Inspection.workspace == owner.get()))
        session.commit()


def recent_inspections(limit: int = 10) -> list[Inspection]:
    with SessionLocal() as session:
        return list(
            session.scalars(
                select(Inspection)
                .where(Inspection.workspace == owner.get())
                .order_by(Inspection.id.desc())
                .limit(limit)
            )
        )
