from __future__ import annotations

from typing import Any

from sqlalchemy import select

from app.models import DocumentModel
from app.repositories.base import BaseRepository


class DocumentRepository(BaseRepository[DocumentModel]):
    """Repository over the existing ``documents`` table (owned by member A).

    It exposes the same queries the current document service performs so later
    sprints can move business logic onto the repository layer without changing
    the API contract.
    """

    model = DocumentModel

    def list_all(self) -> list[DocumentModel]:
        with self.session_factory() as db:
            return list(db.scalars(select(DocumentModel).order_by(DocumentModel.created_at.desc())).all())

    def get_document_id_list(self) -> list[str]:
        with self.session_factory() as db:
            return list(db.scalars(select(DocumentModel.document_id)).all())

    def update_fields(self, document_id: str, values: dict[str, Any]) -> DocumentModel | None:
        return self.update(document_id, values)