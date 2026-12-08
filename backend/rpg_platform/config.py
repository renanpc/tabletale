from dataclasses import dataclass
import os
from pathlib import Path
import tomllib
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]

def default_speech_python():
    dedicated = ROOT / '.speech-venv' / 'Scripts' / 'python.exe'
    existing = ROOT.parent / 'gundren-qwen-voice-npc' / '.venv' / 'Scripts' / 'python.exe'
    return dedicated if dedicated.is_file() else existing if existing.is_file() else dedicated


@dataclass(frozen=True)
class Settings:
    settings_path: Path = ROOT / 'settings.toml'
    data_dir: Path = ROOT / "data"
    frontend_dir: Path = ROOT / "frontend" / "dist"
    host: str = "127.0.0.1"
    port: int = 3002
    lm_studio_url: str = "http://127.0.0.1:1234"
    lm_studio_model: str = "qwen/qwen3.8-27b"
    probe_timeout: float = 4.0
    speech_python: Path = default_speech_python()
    speech_device: str = "cuda"
    qwen_backend: str = 'fast'
    qwen_streaming: bool = True
    speech_timeout: float = 240
    speech_cache_entries: int = 4
    speech_queue_limit: int = 4
    transcription_model: str = "distil-large-v3"
    transcription_device: str = "cpu"
    turn_queue_limit: int = 4
    retention_days: int = 30
    speaker_python: Path = ROOT / '.speaker-venv/Scripts/python.exe'
    speaker_model: str = 'resnet34'
    speaker_threads: int = 2
    speaker_timeout: float = 60
    speaker_queue_limit: int = 4

    def __post_init__(self):
        if self.qwen_backend not in {'fast','upstream'}:raise ValueError('Qwen backend must be fast or upstream.')
        if type(self.qwen_streaming) is not bool:raise ValueError('Qwen streaming must be true or false.')
        object.__setattr__(self, "data_dir", Path(self.data_dir).resolve())
        object.__setattr__(self, "frontend_dir", Path(self.frontend_dir).resolve())
        object.__setattr__(self, "speech_python", Path(self.speech_python).resolve())
        object.__setattr__(self, "settings_path", Path(self.settings_path).resolve())
        object.__setattr__(self, 'speaker_python', Path(self.speaker_python).resolve())
        if self.speaker_model not in {'resnet34','campp','ecapa'} or not 1<=self.speaker_threads<=8 or not 5<=self.speaker_timeout<=120 or not 1<=self.speaker_queue_limit<=16:
            raise ValueError('Invalid CPU speaker model, threads, timeout or queue limit.')
        if not 1<=self.retention_days<=3650:raise ValueError('Retention must be between 1 and 3650 days.')
        if self.speech_device not in {'cuda', 'cpu'} or not 30 <= self.speech_timeout <= 600 or not 1 <= self.speech_cache_entries <= 8 or not 1 <= self.speech_queue_limit <= 16:
            raise ValueError('Invalid speech device, timeout, conditioning cache, or queue limit.')
        if self.transcription_device not in {'cpu','cuda'} or not 1<=self.turn_queue_limit<=16:
            raise ValueError('Invalid transcription device or turn queue limit.')
        if self.host not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("Milestone 00 supports loopback binding only.")
        if not 1 <= self.port <= 65535:
            raise ValueError("Port must be between 1 and 65535.")
        parsed = urlparse(self.lm_studio_url)
        if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("LM Studio must be an HTTP service on this computer.")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("Do not put credentials or query parameters in the LM Studio URL.")
        if not 0 < self.probe_timeout <= 30:
            raise ValueError("Probe timeout must be between 0 and 30 seconds.")

    @classmethod
    def load(cls, root: Path = ROOT):
        config_path = root / "settings.toml"
        config = tomllib.loads(config_path.read_text("utf-8")) if config_path.exists() else {}
        app = config.get("app", {})
        lm = config.get("lm_studio", {})
        speech = config.get("speech", {})
        conversation = config.get("conversation", {})
        retention = config.get('retention',{})
        speaker = config.get('speaker',{})
        speaker_python=Path(os.getenv('RPG_SPEAKER_PYTHON',speaker.get('python',str(ROOT/'.speaker-venv/Scripts/python.exe'))))
        interpreter = Path(os.getenv("RPG_SPEECH_PYTHON", speech.get("python", str(default_speech_python()))))
        data_dir = Path(os.getenv("RPG_DATA_DIR", app.get("data_dir", "data")))
        return cls(
            settings_path=config_path,
            data_dir=data_dir if data_dir.is_absolute() else root / data_dir,
            frontend_dir=root / "frontend" / "dist",
            host=os.getenv("RPG_HOST", app.get("host", "127.0.0.1")),
            port=int(os.getenv("RPG_PORT", app.get("port", 3002))),
            lm_studio_url=os.getenv("RPG_LM_STUDIO_URL", lm.get("base_url", "http://127.0.0.1:1234")).rstrip("/"),
            lm_studio_model=os.getenv("RPG_LM_STUDIO_MODEL", lm.get("model", "qwen/qwen3.8-27b")),
            probe_timeout=float(lm.get("timeout_seconds", 4)),
            speech_python=interpreter if interpreter.is_absolute() else root / interpreter,
            speech_device=os.getenv("RPG_SPEECH_DEVICE", speech.get("device", "cuda")),
            qwen_backend=os.getenv('RPG_QWEN_BACKEND',speech.get('qwen_backend','fast')),
            qwen_streaming=speech.get('qwen_streaming',True),
            speech_timeout=float(speech.get("timeout_seconds", 240)),
            speech_cache_entries=int(speech.get("cache_entries", 4)),
            speech_queue_limit=int(speech.get("queue_limit", 4)),
            transcription_model=conversation.get("transcription_model","distil-large-v3"),
            transcription_device=conversation.get("transcription_device","cpu"),
            turn_queue_limit=int(conversation.get("queue_limit",4)),
            retention_days=int(retention.get('generated_audio_days',30)),
            speaker_python=speaker_python if speaker_python.is_absolute() else root/speaker_python,
            speaker_model=speaker.get('model','resnet34'),speaker_threads=int(speaker.get('threads',2)),
            speaker_timeout=float(speaker.get('timeout_seconds',60)),speaker_queue_limit=int(speaker.get('queue_limit',4)),
        )

