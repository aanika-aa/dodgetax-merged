from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class GeneratedDocument(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A generated PDF or document for a deal."""

    __tablename__ = "generated_documents"

    deal_id: Mapped[str] = mapped_column(String(36), ForeignKey("deals.id"), index=True)
    document_type: Mapped[str] = mapped_column(String(50))  # buyer_summary, dealer_breakdown
    file_path: Mapped[str] = mapped_column(String(500))
    file_name: Mapped[str] = mapped_column(String(200))
