from sqlalchemy import Column, String, Integer, BigInteger, DateTime, func,UniqueConstraint,CheckConstraint
from database import Base

class DocumentModel(Base):
    __tablename__ = "documents"

    __table_args__ = (
        UniqueConstraint(
            "checksum",
            name="uq_documents_checksum"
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
    filename = Column(String(255), nullable=False)
    file_path = Column(String(500), nullable=False)
    file_size = Column(BigInteger, nullable=False)
    checksum = Column(String(64), nullable=False)
    total_pages = Column(Integer, nullable=False)
    status = Column(String(30), default="UPLOADED", nullable=False)
    gcs_object_name = Column(String(500), nullable=True)
    uploaded_at = Column(DateTime(timezone=True),server_default=func.now())
    updated_at = Column(DateTime(timezone=True),server_default=func.now(),onupdate=func.now())

