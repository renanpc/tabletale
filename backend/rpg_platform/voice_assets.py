"""Content-addressed, retained originals and validated 24 kHz mono PCM references."""
import hashlib
import io
import json
import math
from pathlib import Path
import re
import os
from uuid import uuid4
import numpy as np
from scipy.signal import resample_poly
import soundfile as sf

from .library import LibraryError, SQLiteLibrary, identifier, timestamp

MAX_UPLOAD = 25 * 1024 * 1024
MIME = {"WAV": "audio/wav", "WAVEX": "audio/wav", "FLAC": "audio/flac", "OGG": "audio/ogg", "MPEG-1/2 Audio": "audio/mpeg", "MP3": "audio/mpeg"}

class VoiceAssets:
    def __init__(self, library: SQLiteLibrary, root: Path):
        self.library, self.root = library, root.resolve()

    def path(self, relative):
        path = (self.root / relative).resolve()
        if not path.is_relative_to(self.root / "assets"):
            raise LibraryError(500, "Invalid stored asset path.")
        if not path.is_file(): raise LibraryError(410, "The reference file is missing. Upload the recording again.")
        return path

    def _store(self, folder, sha, suffix, data):
        path = self.root / "assets" / folder / (sha + suffix)
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != sha:
            temp = path.with_name(str(uuid4()) + ".tmp")
            try:
                temp.write_bytes(data)
                os.replace(temp, path)
            finally:
                temp.unlink(missing_ok=True)
        return path.relative_to(self.root).as_posix()

    def _public(self, row):
        result = dict(row)
        result["source"] = json.loads(result.pop("source_json"))
        result["normalized"] = json.loads(result.pop("normalized_json"))
        result.pop("original_path"); result.pop("normalized_path")
        result["original_url"] = f"/api/voice-assets/{row['id']}/audio?original=true"
        result["normalized_url"] = f"/api/voice-assets/{row['id']}/audio"
        return result

    def get(self, asset_id, public=True):
        with self.library.db.connect() as db:
            row = db.execute("SELECT * FROM voice_assets WHERE id=?", (asset_id,)).fetchone()
            if not row: raise LibraryError(404, "Voice reference not found.")
            return self._public(row) if public else dict(row)

    def list(self, campaign_id):
        with self.library.db.connect() as db:
            self.library._campaign(db, campaign_id)
            return [self._public(row) for row in db.execute("SELECT * FROM voice_assets WHERE campaign_id=? ORDER BY created_at DESC,id", (campaign_id,))]

    def upload(self, campaign_id, raw, filename, start=0, end=None):
        if not raw or len(raw) > MAX_UPLOAD: raise LibraryError(413, "Choose an audio recording smaller than 25 MiB.")
        try:
            with sf.SoundFile(io.BytesIO(raw)) as source:
                if source.format not in MIME: raise ValueError("Use WAV, FLAC, Ogg or MP3 audio.")
                duration = source.frames / source.samplerate
                if source.channels > 2 or not 8000 <= source.samplerate <= 96000:
                    raise ValueError("Use mono/stereo audio between 8 and 96 kHz.")
                if not 5.1 <= duration <= 120:
                    raise ValueError("The original recording must be between 5.1 and 120 seconds.")
                end = min(duration, 30.0) if end is None else end
                if not 0 <= start < end <= duration + 0.001 or not 5.1 <= end-start <= 30:
                    raise ValueError("Select a reference window between 5.1 and 30 seconds within the original recording.")
                source_info = {"duration_seconds": duration, "sample_rate": source.samplerate, "channels": source.channels, "format": source.format, "bytes": len(raw)}
                source.seek(round(start * source.samplerate))
                audio = source.read(round((end-start) * source.samplerate), dtype="float32", always_2d=True).mean(axis=1)
                sample_rate = source.samplerate
            if not len(audio) or not np.isfinite(audio).all(): raise ValueError("Audio contains invalid/non-finite samples.")
            clipped = float(np.mean(np.abs(audio) >= 0.999))
            if clipped > .005: raise ValueError("The selection is clipped. Use a quieter, undistorted recording.")
            audio = audio - audio.mean()
            rms = float(np.sqrt(np.mean(audio**2)))
            windows = [float(np.sqrt(np.mean(a*a))) for a in np.array_split(audio, max(1, len(audio)//max(1, sample_rate//50)))]
            silence = float(np.mean(np.array(windows) < .005))
            if rms < .002 or silence > .8: raise ValueError("The selection is silent or too quiet. Choose a clear spoken reference.")
            if sample_rate != 24000:
                divisor = math.gcd(sample_rate, 24000)
                audio = resample_poly(audio, 24000//divisor, sample_rate//divisor)
            peak = float(np.max(np.abs(audio)))
            if peak > 0: audio = audio * min(0.9 / peak, 4)
            output = io.BytesIO(); sf.write(output, audio, 24000, format="WAV", subtype="PCM_16")
            normalized = output.getvalue()
        except (ValueError, RuntimeError, sf.LibsndfileError) as exc:
            raise LibraryError(422, f"Invalid reference: {exc}") from exc
        original_sha, normalized_sha = hashlib.sha256(raw).hexdigest(), hashlib.sha256(normalized).hexdigest()
        warnings = []
        if end-start < 10: warnings.append("A clean 10–20 second spoken reference is recommended.")
        if silence > .35: warnings.append("This selection includes substantial silence; consider trimming it.")
        metadata = {"duration_seconds": len(audio)/24000, "sample_rate": 24000, "channels": 1, "encoding": "PCM_16", "trim_start": start, "trim_end": end, "source_rms": rms, "source_clipped_fraction": clipped, "silence_fraction": silence, "warnings": warnings}
        safe_name = re.sub(r"[\x00-\x1f]", "", filename.replace("\\", "/").split("/")[-1])[:200] or "reference"
        with self.library.transaction() as db:
            if self.library._campaign(db, campaign_id)["archived"]: raise LibraryError(409, "Restore the campaign before adding voice references.")
            original_path = self._store("voice-originals", original_sha, ".source", raw)
            normalized_path = self._store("voice-references", normalized_sha, ".wav", normalized)
            asset_id = identifier()
            db.execute("INSERT INTO voice_assets(id,campaign_id,name,original_path,normalized_path,original_sha256,normalized_sha256,source_json,normalized_json,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (asset_id, campaign_id, safe_name, original_path, normalized_path, original_sha, normalized_sha, json.dumps(source_info), json.dumps(metadata), timestamp()))
        return self.get(asset_id)

    def trim(self, asset_id, start, end):
        asset = self.get(asset_id, public=False)
        return self.upload(asset["campaign_id"], self.path(asset["original_path"]).read_bytes(), asset["name"], start, end)

