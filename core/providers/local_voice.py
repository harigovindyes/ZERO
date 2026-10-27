import pyttsx3
import speech_recognition as sr
from core.voice import TTSProvider, STTProvider
from logger import logger
from typing import Optional

class PyTTSx3Provider(TTSProvider):
    def __init__(self):
        try:
            self.engine = pyttsx3.init()
            # Try to get a decent voice
            voices = self.engine.getProperty('voices')
            if voices:
                # Prefer female voices, or just the first one
                self.engine.setProperty('voice', voices[0].id)
            self.engine.setProperty('rate', 170)
        except Exception as e:
            logger.error(f"Failed to init pyttsx3: {e}")
            self.engine = None

    def speak(self, text: str) -> bool:
        if not self.engine:
            return False
        try:
            self.engine.say(text)
            self.engine.runAndWait()
            return True
        except Exception as e:
            logger.error(f"pyttsx3 failed to speak: {e}")
            return False

class SpeechRecognitionSTTProvider(STTProvider):
    def __init__(self):
        self.recognizer = sr.Recognizer()
    
    def listen_and_transcribe(self, timeout_sec: int = 10) -> Optional[str]:
        try:
            with sr.Microphone() as source:
                print("🎙️ Listening...")
                self.recognizer.adjust_for_ambient_noise(source, duration=0.5)
                audio = self.recognizer.listen(source, timeout=timeout_sec, phrase_time_limit=15)
                
            print("🎙️ Processing speech...")
            # Use Google's free API, or sphinx if offline is strictly required.
            # SpeechRecognition's recognize_google is quick and works out of the box.
            text = self.recognizer.recognize_google(audio)
            return text
        except sr.WaitTimeoutError:
            print("🎙️ (Timed out waiting for speech)")
            return None
        except sr.UnknownValueError:
            print("🎙️ (Could not understand audio)")
            return None
        except sr.RequestError as e:
            logger.error(f"Speech recognition request failed: {e}")
            print("🎙️ (Speech service unavailable)")
            return None
        except Exception as e:
            logger.error(f"STT error: {e}")
            return None
