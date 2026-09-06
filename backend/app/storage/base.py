from abc import ABC, abstractmethod
from typing import BinaryIO

class StorageBackend(ABC):
    """Base abstraction for storage backends."""
    
    @abstractmethod
    def upload_file(self, file: BinaryIO, filename: str, content_type: str) -> str:
        """Uploads a file and returns its identifier/path."""
        pass

    @abstractmethod
    def get_file_url(self, filename: str) -> str:
        """Returns the public or presigned URL for a file."""
        pass

    @abstractmethod
    def delete_file(self, filename: str) -> bool:
        """Deletes a file and returns True on success."""
        pass
