from sqlalchemy import Column, String, Integer, BigInteger, DateTime, func,UniqueConstraint,CheckConstraint
from sqlalchemy import inspect, text
from database import Base, engine

class DocumentModel(Base):
    __tablename__ = "documents"

    __table_args__ = (
        UniqueConstraint(
            "owner_user_id",
            "checksum",
            name="uq_documents_owner_checksum"
        ),
        CheckConstraint(
            "file_size > 0",
            name="ck_documents_file_size"
        ),
        CheckConstraint(
            "total_pages > 0",
            name="ck_documents_total_pages"
        ),
    )
    document_id = Column(String(36), primary_key=True)
    owner_user_id = Column(String(255), nullable=False, default="")
    tenant_id = Column(String(255), nullable=False, default="")
    filename = Column(String(255), nullable=False)
    file_path = Column(String(500), nullable=False)
    file_size = Column(BigInteger, nullable=False)
    checksum = Column(String(64), nullable=False)
    total_pages = Column(Integer, nullable=False)
    status = Column(String(30), default="UPLOADED", nullable=False)
    gcs_object_name = Column(String(500), nullable=True)
    uploaded_at = Column(DateTime(timezone=True),server_default=func.now())
    updated_at = Column(DateTime(timezone=True),server_default=func.now(),onupdate=func.now())


def _ensure_owner_migration() -> None:
    inspector = inspect(engine)
    if "documents" not in inspector.get_table_names():
        return

    columns = {column["name"] for column in inspector.get_columns("documents")}
    if "owner_user_id" not in columns:
        with engine.begin() as connection:
            connection.execute(text(
                "ALTER TABLE documents "
                "ADD COLUMN owner_user_id VARCHAR(255) NULL"
            ))
            connection.execute(text(
                "UPDATE documents "
                "SET owner_user_id = 'legacy-owner' "
                "WHERE owner_user_id IS NULL"
            ))
            connection.execute(text(
                "ALTER TABLE documents "
                "MODIFY COLUMN owner_user_id VARCHAR(255) NOT NULL"
            ))

    constraints = {
        constraint["name"]
        for constraint in inspector.get_unique_constraints("documents")
    }
    with engine.begin() as connection:
        if "uq_documents_checksum" in constraints:
            connection.execute(text(
                "ALTER TABLE documents "
                "DROP INDEX uq_documents_checksum"
            ))
        if "uq_documents_owner_checksum" not in constraints:
            connection.execute(text(
                "ALTER TABLE documents "
                "ADD CONSTRAINT uq_documents_owner_checksum "
                "UNIQUE (owner_user_id, checksum)"
            ))


_ensure_owner_migration()

