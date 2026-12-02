"""Separate process: WASAPI capture -> bounded audio queue -> local Whisper.
No audio files are written. Terminating this process closes the capture device.
"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "vendor"))
import json
import queue
import threading
import time
from collections import deque
import numpy as np
from core import SpeechGate


def emit(kind, **data):
    print(json.dumps({"type": kind, **data}), flush=True)


def model():
    from faster_whisper import WhisperModel
    return WhisperModel("base.en", device="cpu", compute_type="int8", cpu_threads=4,
                        download_root=str(ROOT / "models"), local_files_only=True)


def main():
    import soundcard as sc
    if sys.argv[1] == "devices":
        devices = [{"id": x.id, "name": x.name + " (call output)", "loopback": True}
                   for x in sc.all_speakers()]
        devices += [{"id": x.id, "name": x.name + " (microphone)", "loopback": False}
                    for x in sc.all_microphones()]
        emit("devices", devices=devices)
        return
    emit("status", text="Loading local speech model…")
    whisper = model()
    if sys.argv[1] == "transcribe-file":
        import wave
        with wave.open(sys.argv[2], "rb") as wav:
            if wav.getsampwidth() != 2:
                raise ValueError("Test WAV must be 16-bit PCM")
            audio = np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16)
            audio = audio.reshape(-1, wav.getnchannels()).mean(axis=1) / 32768.0
            rate = wav.getframerate()
        if rate != 16000:
            audio = np.interp(np.arange(int(len(audio)*16000/rate))*rate/16000,
                              np.arange(len(audio)), audio)
        segments, _ = whisper.transcribe(audio.astype(np.float32), language="en", beam_size=1,
                                        condition_on_previous_text=False)
        emit("transcript", text=" ".join(x.text.strip() for x in segments))
        return
    device = json.loads(sys.argv[1])
    chunks = queue.Queue(maxsize=3)
    transcription_busy = threading.Event()
    def transcribe():
        while True:
            audio, utterance_id, final = chunks.get()
            transcription_busy.set()
            started = time.monotonic()
            emit("status", text="Transcribing full question…" if final else "Listening · preparing partial transcript…")
            try:
                segments, _ = whisper.transcribe(audio, language="en", beam_size=1,
                    vad_filter=True, condition_on_previous_text=False,
                    temperature=0.0, max_new_tokens=min(160, max(24, int(len(audio) / 16000 * 8))),
                    initial_prompt="C++, MFC, WinDbg, PDB, MVVM, RAII, Azure DevOps.")
                text = " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.75).strip()
                if text or final:
                    emit("transcript" if final else "partial", text=text,
                         utterance_id=utterance_id, seconds=round(time.monotonic()-started, 3))
                emit("status", text="Listening · " + device["name"])
            except Exception as exc:
                emit("error", text="Transcription failed: " + str(exc))
            finally:
                transcription_busy.clear()
    threading.Thread(target=transcribe, daemon=True).start()
    mic = sc.get_microphone(id=device["id"], include_loopback=device["loopback"])
    gate = SpeechGate()
    # Capture all channels: Windows WASAPI single-channel capture can be unreliable.
    with mic.recorder(samplerate=16000, blocksize=1600) as recorder:
        emit("status", text="Listening · " + device["name"])
        n = 0
        utterance_id = 0
        last_partial_blocks = 0
        while True:
            block = recorder.record(numframes=1600).mean(axis=1).astype(np.float32)
            rms = float(np.sqrt(np.mean(block * block)))
            n += 1
            if n % 3 == 0:
                emit("level", value=min(100, int(rms * 1800)))
            was_speaking = bool(gate.blocks)
            utterance = gate.feed(block, rms)
            if bool(gate.blocks) != was_speaking:
                if gate.blocks:
                    utterance_id += 1
                    last_partial_blocks = 0
                emit("speech", active=bool(gate.blocks))
            if gate.blocks and gate.voiced >= 5 and len(gate.blocks) - last_partial_blocks >= 8:
                # One worker, bounded snapshots. Never queue partials behind a final.
                if chunks.empty() and not transcription_busy.is_set():
                    transcription_busy.set()
                    chunks.put_nowait((np.concatenate(gate.blocks), utterance_id, False))
                    last_partial_blocks = len(gate.blocks)
            if utterance is not None:
                # A final snapshot supersedes queued previews of this utterance.
                # Drain only obsolete partials, preserving older final segments.
                with chunks.mutex:
                    chunks.queue = deque(
                        item for item in chunks.queue if item[2] or item[1] != utterance_id)
                try:
                    chunks.put_nowait((np.concatenate(utterance), utterance_id, True))
                except queue.Full:
                    chunks.get_nowait()
                    chunks.put_nowait((np.concatenate(utterance), utterance_id, True))
                    emit("warning", text="Transcription is behind; skipped oldest audio. Ask for repetition if needed.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        emit("error", text=str(exc))
        sys.exit(1)
