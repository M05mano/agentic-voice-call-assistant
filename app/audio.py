from __future__ import annotations

import hashlib
import os
import subprocess
import tempfile
from pathlib import Path

import requests
from faster_whisper import WhisperModel


class Transcriber:
    def __init__(self, model_size: str) -> None:
        self.model = WhisperModel(model_size, device="cpu", compute_type="int8")

    def transcribe_file(self, wav_path: Path) -> str:
        # First pass keeps VAD off because phone audio can be short/quiet and VAD may drop content.
        segments, _ = self.model.transcribe(
            str(wav_path),
            vad_filter=False,
            beam_size=1,
            best_of=1,
            language="en",
            condition_on_previous_text=False,
        )
        transcript = " ".join(seg.text.strip() for seg in segments).strip()
        if transcript:
            return transcript

        # Fallback pass with VAD enabled for noisy recordings.
        segments, _ = self.model.transcribe(
            str(wav_path),
            vad_filter=True,
            beam_size=1,
            best_of=1,
            language="en",
            condition_on_previous_text=False,
        )
        return " ".join(seg.text.strip() for seg in segments).strip()


def download_recording(recording_url: str, out_dir: Path, auth: tuple[str, str]) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    if not recording_url.endswith(".wav"):
        recording_url = f"{recording_url}.wav"
    output_path = out_dir / f"{hashlib.sha1(recording_url.encode('utf-8')).hexdigest()}.wav"
    resp = requests.get(recording_url, auth=auth, timeout=60)
    resp.raise_for_status()
    output_path.write_bytes(resp.content)
    return output_path


class PiperSynthesizer:
    def __init__(self, model_path: str, audio_dir: str = "./audio") -> None:
        self.model_path = model_path
        self.audio_dir = Path(audio_dir)
        self.audio_dir.mkdir(parents=True, exist_ok=True)

    def synthesize(self, text: str, cache_key: str) -> Path:
        digest = hashlib.sha1(cache_key.encode("utf-8")).hexdigest()
        output_path = self.audio_dir / f"{digest}.wav"
        if output_path.exists():
            return output_path
        if not self.model_path:
            raise RuntimeError("PIPER_MODEL_PATH is not configured")

        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False) as handle:
            handle.write(text.strip())
            temp_text_path = handle.name
        try:
            cmd = [
                "bash",
                "-lc",
                f'cat "{temp_text_path}" | piper --model "{self.model_path}" --output_file "{output_path}"',
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
            if proc.returncode != 0:
                raise RuntimeError(f"Piper synthesis failed: {proc.stderr.strip()}")
        finally:
            try:
                os.remove(temp_text_path)
            except OSError:
                pass
        return output_path
