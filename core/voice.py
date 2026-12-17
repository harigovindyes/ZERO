"""
core/voice.py — Voice Architecture for ZERO.

Handles Speech-to-Text (STT) and Text-to-Speech (TTS).
Abstracts the providers so local (e.g. Whisper, pyttsx3) or cloud (e.g. OpenAI TTS)
can be swapped transparently.
"""

from abc import ABC, abstractmethod
from typing import Optional
from core.config import config
from logger import logger

class STTProvider(ABC):
    @abstractmethod
    def listen_and_transcribe(self, timeout_sec: int = 10) -> Optional[str]:
        """Listens to the microphone and returns transcribed text, or None if failed/timed out."""
        pass


class TTSProvider(ABC):
    @abstractmethod
    def speak(self, text: str) -> bool:
        """Converts text to speech and plays it. Returns True if successful."""
        pass


class DummySTTProvider(STTProvider):
    def listen_and_transcribe(self, timeout_sec: int = 10) -> Optional[str]:
        logger.warning("Voice (STT) is not configured.")
        print("🎙️ (Voice input is not configured. Configure an STT provider in settings.)")
        return None


class DummyTTSProvider(TTSProvider):
    def speak(self, text: str) -> bool:
        logger.warning("Voice (TTS) is not configured.")
        return False


class VoiceManager:
    """Manages voice interactions, pushing to STT/TTS providers based on config."""
    
    def __init__(self):
        self._stt: STTProvider = DummySTTProvider()
        self._tts: TTSProvider = DummyTTSProvider()
        
    def configure_stt(self, provider: STTProvider):
        self._stt = provider
        
    def configure_tts(self, provider: TTSProvider):
        self._tts = provider
        
    def listen(self) -> Optional[str]:
        """Convenience method for STT."""
        return self._stt.listen_and_transcribe()
        
    def speak(self, text: str) -> bool:
        """Convenience method for TTS."""
        if not config.get("voice.tts_enabled", False):
            return False
        return self._tts.speak(text)


# Global singleton
voice_manager = VoiceManager()


def configure_desktop_voice() -> tuple[bool, list[str]]:
    """Configure local voice providers without allowing voice failures to stop ZERO."""
    failures: list[str] = []
    configured = 0
    try:
        from core.providers.local_voice import (
            PyTTSx3Provider,
            SpeechRecognitionSTTProvider,
        )
        try:
            voice_manager.configure_stt(SpeechRecognitionSTTProvider())
            configured += 1
        except Exception as exc:
            failures.append(f"speech recognition unavailable: {exc}")
            logger.warning("Voice: SpeechRecognition initialization failed: %s", exc)
        try:
            voice_manager.configure_tts(PyTTSx3Provider())
            configured += 1
        except Exception as exc:
            failures.append(f"text-to-speech unavailable: {exc}")
            logger.warning("Voice: pyttsx3 initialization failed: %s", exc)
    except Exception as exc:
        failures.append(f"voice providers unavailable: {exc}")
        logger.warning("Voice: local voice initialization failed: %s", exc)
    return configured > 0, failures
