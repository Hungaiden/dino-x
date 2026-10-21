from abc import ABC, abstractmethod
from typing import BinaryIO


class StorageBackend(ABC):
    """Base abstraction for storage backends."""
    
    @abstractmethod
    def upload_file(self, file: BinaryIO, filename: str, content_type: str) -> str:
        """Uploads a file and returns its identifier/path."""

    @abstractmethod
    def get_file_url(self, filename: str) -> str:
        """Returns the public or presigned URL for a file."""

    @abstractmethod
    def get_file_bytes(self, filename_or_url: str) -> bytes:
        """Downloads/gets raw bytes of a file."""

    @abstractmethod
    def upload_bytes(self, data: bytes, filename: str, content_type: str = "image/jpeg") -> str:
        """Uploads raw bytes to storage and returns file identifier."""

    @abstractmethod
    def delete_file(self, filename: str) -> bool:
        """Deletes a file and returns True on success."""

