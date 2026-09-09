from typing import Dict, Literal, Optional

from pydantic import BaseModel


class Document(BaseModel):
    document_id: str
    filename: str
    file_type: str
    file_size: int
    status: Literal["uploaded", "processing", "processed", "failed"]
    chunk_count: int
    created_at: str


class Chunk(BaseModel):
    chunk_id: str
    document_id: str
    filename: str
    page: Optional[int] = None
    chunk_index: int
    content: str
    metadata: Dict[str, Optional[str]]


class Task(BaseModel):
    task_id: str
    document_id: Optional[str] = None
    task_type: str
    status: str
    current_step: str
    progress: float
    retry_count: int
    result: Optional[str] = None
    error: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
