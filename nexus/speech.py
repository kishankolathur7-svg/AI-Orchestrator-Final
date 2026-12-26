"""Opt-in on-device speech transcription. Audio is never sent to a remote API."""
import base64
import binascii
import os
import pathlib
import tempfile
import threading

MAX_AUDIO=1_500_000
MIME={"audio/webm":".webm","audio/ogg":".ogg","audio/wav":".wav","audio/mp4":".m4a"}
class SpeechInput:
    def __init__(self,app):
        self.app=app;self.lock=threading.Lock()
    def transcribe(self,d):
        cfg=self.app.db.settings()
        model_path=cfg.get("asr_model_path","")
        if not model_path:raise ValueError("Configure a local speech model directory in Settings first.")
        model=pathlib.Path(model_path).expanduser()
        if not model.is_dir():raise ValueError("Speech model directory does not exist.")
        # A full CTranslate2 model with tokenizer avoids remote asset lookups.
        if not all((model/f).is_file() for f in ("model.bin","config.json","tokenizer.json","preprocessor_config.json")):
            raise ValueError("Speech model directory needs model.bin, config.json, tokenizer.json and preprocessor_config.json.")
        raw=d.get("audio");mime=str(d.get("mime","")).split(";")[0].lower()
        if not isinstance(raw,str) or not raw or len(raw)>2_100_000 or mime not in MIME:raise ValueError("Unsupported or oversized microphone recording.")
        try:audio=base64.b64decode(raw,validate=True)
        except (ValueError,binascii.Error) as e:raise ValueError("Invalid audio data.") from e
        if not audio or len(audio)>MAX_AUDIO:raise ValueError("Record at most 30 seconds; audio exceeds limit.")
        if not self.lock.acquire(blocking=False):raise ValueError("A transcription is already running.")
        gate=getattr(self.app.gateway,"lock",None)
        acquired=False
        try:
            # Keep on-device LLM and speech inference serialized on modest hardware.
            if gate is not None:
                acquired=gate.acquire(timeout=3)
                if not acquired:raise ValueError("The model is busy. Wait for the active AI job before dictating.")
            os.environ.setdefault("HF_HUB_OFFLINE","1")
            os.environ.setdefault("TRANSFORMERS_OFFLINE","1")
            try:
                from faster_whisper import WhisperModel
                from faster_whisper.audio import decode_audio
            except ImportError as e:raise ValueError("Install faster-whisper in your Nexus Python environment first.") from e
            with tempfile.TemporaryDirectory(prefix="nexus-voice-") as tmp:
                path=pathlib.Path(tmp)/("recording"+MIME[mime]);path.write_bytes(audio)
                try:
                    samples=decode_audio(str(path),sampling_rate=16000)
                    if len(samples)>45*16000:raise ValueError("Recording is too long.")
                    if len(samples)<3200:raise ValueError("Recording is too short.")
                    engine=WhisperModel(str(model.resolve()),device="cpu",compute_type="int8",cpu_threads=4,num_workers=1,local_files_only=True)
                    language=cfg.get("voice_language","en")
                    segments,_=engine.transcribe(samples,language=None if language=="auto" else language,beam_size=1,vad_filter=True)
                    text=" ".join(s.text.strip() for s in segments).strip()[:5000]
                    del engine
                except ValueError:raise
                except Exception as e:raise ValueError("Local speech transcription failed: "+str(e)[:500]) from e
            return {"text":text,"source":"local speech model"}
        finally:
            if acquired:gate.release()
            self.lock.release()
