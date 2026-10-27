"""
core/vision.py — Vision Architecture for ZERO.

Allows ZERO to ingest images (e.g. screenshots, user-provided files)
and pass them to vision-capable LLMs safely.
"""

from abc import ABC, abstractmethod
from typing import List, Optional
from pathlib import Path
from core.config import config
from logger import logger

class ImageContext:
    """Represents an image passed into the agent's context."""
    def __init__(self, path: Path, description: str = ""):
        self.path = path
        self.description = description
        
    def to_base64(self) -> Optional[str]:
        """Returns the base64 string of the image, or None if not found/readable."""
        import base64
        try:
            with open(self.path, "rb") as f:
                return base64.b64encode(f.read()).decode('utf-8')
        except Exception as e:
            logger.error(f"Failed to read image {self.path}: {e}")
            return None


class VisionManager:
    """Manages images attached to the current context."""
    
    def __init__(self):
        self._active_images: List[ImageContext] = []
        
    def attach_image(self, path: Path, description: str = "") -> bool:
        """Attaches an image to the next LLM request."""
        if not config.get("ai.vision_enabled", False):
            logger.warning("Attempted to attach image, but vision is disabled in config.")
            return False
            
        if not path.exists() or not path.is_file():
            logger.error(f"Cannot attach missing image: {path}")
            return False
            
        self._active_images.append(ImageContext(path, description))
        return True
        
    def get_and_clear_images(self) -> List[ImageContext]:
        """Returns the currently attached images and clears them from context."""
        images = list(self._active_images)
        self._active_images.clear()
        return images
        
    @property
    def has_images(self) -> bool:
        return len(self._active_images) > 0


# Global singleton
vision_manager = VisionManager()
