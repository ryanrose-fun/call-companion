import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "vendor"))
import json
import os
import shutil
import time
from PySide6.QtCore import Qt, QProcess, QTimer, QProcessEnvironment
from PySide6.QtGui import QFont, QKeySequence, QShortcut, QIcon
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QTextBrowser, QPlainTextEdit, QComboBox, QCheckBox, QProgressBar,
    QSlider, QMessageBox, QSizeGrip)
from core import is_question, classify_turn, build_prompt, same_question, continues_question
from astra_stream import AstraStream


class Companion(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Underpin · Call Companion")
        self.setWindowIcon(QIcon(str(ROOT / "companion.ico")))
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint)
        self.resize(820, 760)
        self.setMinimumSize(620, 540)
        context_path = ROOT / "context.txt"
        if not context_path.exists():
            context_path = ROOT / "context.example.txt"
        self.context = context_path.read_text(encoding="utf-8")
        self.history, self.transcript, self.recent_questions = [], [], []
        self.audio = None
        self.answer_process = None
        self.pending_question = ""
        self.candidate = ""
        self.last_candidate_time = 0
        self.segment_question = ''
        self.segment_at = 0
        self.answer_started = 0
        self.last_answer = ""
        self.last_answer_question = ""
        self.active_question = ""
        self.answer_buffer = b""
        self.audio_buffer = b""
        self.error_buffer = ""
        self.cancelled = False
        self.codex = shutil.which("codex")
        if not self.codex:
            paths = sorted(Path("C:/Program Files/WindowsApps").glob("OpenAI.Codex_*/app/resources/codex.exe"))
            self.codex = str(paths[-1]) if paths else None
        self.stream = AstraStream(self.codex, ROOT, self)
        self.stream.delta.connect(self.answer_delta)
        self.stream.completed.connect(self.answer_complete)
        self.stream.failed.connect(self.answer_failed)
        self.first_text_seconds = None
        self.render_pending = False
        self.transcription_seconds = None
        self.audio_received_at = None
        self.speech_active = False
        self.provisional = False
        self.speculative_utterance = None
        self.latest_final_utterance = -1
        self.speculative_count = 0
        self.history_recorded = False
        self.suppressed_utterance = None
        self.followup_question = ''
        self.followup_at = 0
        QTimer.singleShot(0, self.stream.start)
        from companion_ui import build_ui
        build_ui(self, ROOT)
        self.render_timer = QTimer(self)
        self.render_timer.timeout.connect(self.render_answer)
        self.render_timer.start(50)
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.answer_now)
        QShortcut(QKeySequence("Ctrl+Space"), self, activated=self.toggle_listening)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(50)
        self.load_devices()

    def toggle_compact(self, checked):
        if checked:
            self.expanded_size = self.size()
            self.answer_panel.hide()
            self.compact.setText("Expand")
            self.resize(self.width(), self.minimumSizeHint().height())
        else:
            self.answer_panel.show()
            self.compact.setText("Collapse")
            if self.expanded_size:
                self.resize(self.expanded_size)

    def process(self, program, args):
        p = QProcess(self)
        p.setWorkingDirectory(str(ROOT))
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONIOENCODING", "utf-8")
        env.insert("PYTHONUTF8", "1")
        p.setProcessEnvironment(env)
        p.setProgram(program)
        p.setArguments(args)
        return p

    def load_devices(self):
        if self.audio is not None:
            self.pause()
        previous = self.devices.currentData()
        p = self.process(sys.executable, [str(ROOT / "audio_worker.py"), "devices"])
        self.device_process = p
        def done(code, status):
            output = bytes(p.readAllStandardOutput()).decode("utf-8", "replace")
            try:
                records = [json.loads(x) for x in output.splitlines()]
                found = next(x["devices"] for x in records if x.get("type") == "devices")
                self.devices.clear()
                for item in found:
                    self.devices.addItem(item["name"], item)
                if previous:
                    for index, item in enumerate(found):
                        if item['id'] == previous['id'] and item['loopback'] == previous['loopback']:
                            self.devices.setCurrentIndex(index)
                            break
                if not found:
                    self.audio_status.setText("No audio devices found. Connect your headset and refresh.")
            except Exception:
                self.audio_status.setText("Audio discovery failed: " + output[-250:])
            p.deleteLater()
        p.finished.connect(done)
        p.start()

    def toggle_pin(self, checked):
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, checked)
        self.show()

    def switch_audio_device(self, index):
        if self.audio is not None:
            self.pause()
            self.toggle_listening()
        else:
            self.audio_status.setText('Paused · ' + self.devices.currentText())

    def toggle_listening(self):
        if self.audio:
            self.pause()
            return
        device = self.devices.currentData()
        if not device:
            self.audio_status.setText("Select an audio device first.")
            return
        self.audio_buffer = b""
        self.latest_final_utterance = -1
        self.speculative_utterance = None
        self.suppressed_utterance = None
        self.audio = self.process(sys.executable, [str(ROOT / "audio_worker.py"), json.dumps(device)])
        current = self.audio
        current.readyReadStandardOutput.connect(lambda: self.read_audio(current))
        current.finished.connect(lambda code, status: self.audio_finished(current, code))
        current.errorOccurred.connect(lambda error: self.audio_start_failed(current) if error == QProcess.FailedToStart else None)
        self.devices.setEnabled(True)
        self.listen.setText("■ Pause")
        self.audio_status.setText("Starting local transcription…")
        current.start()

    def read_audio(self, current):
        if current is not self.audio:
            return
        self.audio_buffer += bytes(current.readAllStandardOutput())
        while b"\n" in self.audio_buffer:
            line, self.audio_buffer = self.audio_buffer.split(b"\n", 1)
            try:
                event = json.loads(line)
            except ValueError:
                continue
            kind = event.get("type")
            if kind == "level":
                self.level.setValue(event["value"])
            elif kind == "speech":
                self.speech_active = event["active"]
            elif kind in ("status", "error", "warning"):
                self.audio_status.setText(event["text"])
                color = "#ff8e91" if kind == "error" else "#f0c674" if kind == "warning" else "#a7efbc"
                self.indicator.setStyleSheet(f"color:{color};font-size:17px;")
            elif kind == "partial":
                self.on_partial(event["text"], event["utterance_id"])
            elif kind == "transcript":
                self.transcription_seconds = event.get("seconds")
                self.audio_received_at = time.monotonic()
                if self.transcription_seconds is not None:
                    self.metrics.setText(f"Transcription {self.transcription_seconds:.2f}s · ready for answer")
                self.latest_final_utterance = event.get("utterance_id", self.latest_final_utterance)
                if event["text"]:
                    self.on_transcript(event["text"])
                elif self.provisional:
                    self.cancel_answer()
                    self.draft_status.setText("Unconfirmed draft · final speech could not be transcribed")

    def audio_start_failed(self, current):
        if current is self.audio:
            self.audio_status.setText("Audio could not start. Refresh devices and try again.")
            self.audio_finished(current, 1)

    def audio_finished(self, current, code):
        if current is self.audio:
            self.audio = None
            self.devices.setEnabled(True)
            self.listen.setText("▶ Listen")
            self.level.setValue(0)
            self.indicator.setStyleSheet("color:#ff8e91;font-size:17px;" if code else "color:#f0c674;font-size:17px;")
            if code:
                err = bytes(current.readAllStandardError()).decode("utf-8", "replace")[-300:]
                self.audio_status.setText("Audio stopped. " + self.audio_status.text() + " " + err)
        current.deleteLater()

    def pause(self):
        self.speech_active = False
        if self.audio:
            p, self.audio = self.audio, None
            p.kill()
            p.waitForFinished(2000)
        self.candidate = ""
        self.pending_question = ""
        self.segment_question = ''
        self.cancel_answer()
        self.devices.setEnabled(True)
        self.listen.setText("▶ Listen")
        self.level.setValue(0)
        self.audio_status.setText("Paused · audio capture stopped")
        self.indicator.setStyleSheet("color:#f0c674;font-size:17px;")

    def on_transcript(self, text):
        self.transcript.append(text)
        self.transcript = self.transcript[-80:]
        now = time.monotonic()
        if self.segment_question and now - self.segment_at < 6 and continues_question(text):
            self.candidate = self.segment_question.rstrip(' .?!') + ' ' + text
        elif self.candidate and now - self.last_candidate_time < 5:
            self.candidate += " " + text
        else:
            self.candidate = text
        self.last_candidate_time = now
        self.segment_question = self.candidate if classify_turn(self.candidate).answer else ''
        self.segment_at = now
        self.question.setPlainText(self.candidate)
        self.refresh_details()

    def on_partial(self, text, utterance_id):
        if utterance_id <= self.latest_final_utterance or utterance_id == self.suppressed_utterance or not text:
            return
        continuation = bool(self.segment_question and time.monotonic() - self.segment_at < 6 and continues_question(text))
        if continuation:
            text = self.segment_question.rstrip(' .?!') + ' ' + text
        self.question.setPlainText(text)
        intent = self.detect_intent(text, partial=True)
        if not (self.auto.isChecked() and self.anticipate.isChecked() and intent.answer
                and len(text.split()) >= 6):
            return
        if self.answer_process:
            if continuation and self.speculative_utterance != utterance_id:
                self.cancel_answer(keep_connection=True)
            else:
                return  # Do not restart on every partial of the same segment.
        if self.speculative_utterance != utterance_id:
            self.speculative_utterance = utterance_id
            self.speculative_count = 0
        if self.speculative_count >= 2:
            return
        if self.speculative_count and (same_question(text, self.active_question)
                or len(text.split()) < len(self.active_question.split()) + 4):
            return
        self.speculative_count += 1
        self.request_answer(text, provisional=True, keep_visible=bool(self.last_answer))

    def detect_intent(self, text, partial=False):
        previous = self.followup_question if time.monotonic() - self.followup_at < 90 else ''
        intent = classify_turn(text, previous_question=previous, partial=partial)
        label = 'Question detected' if intent.answer else 'Still listening' if intent.kind == 'waiting' else 'Call chat · no automatic answer'
        self.intent_status.setText(label + ' · ' + intent.reason)
        return intent

    def final_answer(self, question):
        self.followup_question, self.followup_at = question, time.monotonic()
        if self.provisional:
            if same_question(question, self.active_question) and (self.answer_process or self.last_answer):
                self.provisional = False
                self.draft_status.setText("Full question received · early draft matches the final transcript")
                if not self.answer_process:
                    self.record_history()
                return
            keep_visible = bool(self.last_answer)
            self.cancel_answer(keep_connection=True)
            self.request_answer(question, keep_visible=keep_visible)
        else:
            if self.answer_process:
                if same_question(question, self.active_question):
                    return
                self.cancel_answer(keep_connection=True)
            self.request_answer(question)

    def record_history(self):
        if not self.history_recorded and self.last_answer and not self.provisional:
            self.history = (self.history + [{"question": self.active_question, "answer": self.last_answer}])[-8:]
            self.history_recorded = True

    def tick(self):
        if self.audio and not self.speech_active and self.auto.isChecked() and self.candidate and time.monotonic()-self.last_candidate_time > 0.1:
            candidate, self.candidate = self.candidate, ""
            intent = self.detect_intent(candidate)
            if self.suppressed_utterance is not None and self.latest_final_utterance == self.suppressed_utterance:
                self.draft_status.setText("Cancelled · automatic answer skipped for this question")
            elif intent.answer and (candidate.lower() not in self.recent_questions or self.provisional):
                self.recent_questions = (self.recent_questions + [candidate.lower()])[-20:]
                self.final_answer(candidate)
            elif self.provisional and not intent.answer:
                self.cancel_answer()
                self.draft_status.setText("Unconfirmed draft · no question detected in the final transcript")
        if self.answer_process:
            elapsed = int(time.monotonic()-self.answer_started)
            self.answer_status.setText(f"{'Provisional' if self.provisional else 'Streaming' if self.last_answer else 'Preparing first words'} · {elapsed}s" + (" · next queued" if self.pending_question else ""))
            if elapsed > 90:
                self.cancel_answer()
                self.answer_status.setText("Timed out · retry the question")

    def answer_now(self):
        text = self.question.toPlainText().strip()
        if text:
            self.candidate = ""
            self.final_answer(text)

    def request_answer(self, question, provisional=False, keep_visible=False):
        if self.answer_process:
            self.pending_question = question
            return
        if not self.codex:
            self.answer_status.setText("Codex CLI not found")
            return
        self.last_answer = ""
        self.provisional = provisional
        self.history_recorded = False
        self.active_question = question
        self.answer_started = time.monotonic()
        self.first_text_seconds = None
        self.answer_process = True
        self.model_choice.setEnabled(False)
        self.stop.setEnabled(True)
        self.busy.show()
        self.answer_status.setText("Preparing answer…")
        if not keep_visible:
            self.answer.setPlainText("Preparing an early draft…" if provisional else "Waiting for the first words…")
        self.draft_status.setText("PROVISIONAL · question still in progress; this answer may change" if provisional
                                 else "UPDATING · previous provisional draft below; full-question answer is coming" if keep_visible
                                 else "Answering the full question")
        self.stream.ask(build_prompt(self.context, question, self.history, provisional=provisional))

    def answer_delta(self, text):
        if not self.answer_process:
            return
        if self.first_text_seconds is None:
            self.first_text_seconds = time.monotonic() - self.answer_started
            if not self.provisional:
                self.draft_status.setText("Answering the full question")
        self.last_answer += text
        self.render_pending = True

    def render_answer(self):
        if not self.render_pending:
            return
        self.render_pending = False
        bar = self.answer.verticalScrollBar()
        position = bar.value()
        self.answer.setMarkdown(self.last_answer)
        bar.setValue(position)

    def answer_complete(self):
        if not self.answer_process:
            return
        self.answer_process = None
        self.model_choice.setEnabled(True)
        self.render_answer()
        self.busy.hide()
        self.stop.setEnabled(False)
        if not self.last_answer:
            self.answer_failed("Codex completed without answer text. Retry the question.")
            return
        self.record_history()
        self.answer_status.setText(f"First text {self.first_text_seconds:.1f}s · complete {time.monotonic()-self.answer_started:.1f}s")
        self.metrics.setText((f"Transcription {self.transcription_seconds:.2f}s · " if self.transcription_seconds is not None else "Typed question · ") + self.answer_status.text())
        if self.pending_question:
            question, self.pending_question = self.pending_question, ""
            self.request_answer(question)

    def answer_failed(self, message):
        self.answer_process = None
        self.model_choice.setEnabled(True)
        self.render_pending = False
        self.busy.hide()
        self.stop.setEnabled(False)
        self.pending_question = ""
        self.answer_status.setText("Answer failed · retry")
        self.answer.setPlainText((self.last_answer + "\n\nIncomplete answer: " + message).strip())

    def cancel_answer(self, checked=False, keep_connection=False):
        self.pending_question = ""
        self.suppressed_utterance = self.speculative_utterance
        self.model_choice.setEnabled(True)
        self.render_answer()
        self.busy.hide()
        self.stop.setEnabled(False)
        if self.answer_process:
            self.answer_process = None
            if keep_connection:
                self.stream.cancel_turn()
            else:
                self.stream.stop()
            self.answer_status.setText("Cancelled · partial text is incomplete")

    def toggle_details(self, checked):
        self.extra.setVisible(checked)
        self.refresh_details()

    def refresh_details(self):
        self.extra.setPlainText("LIVE TRANSCRIPT (not saved)\n" + "\n".join(self.transcript) +
                               "\n\nLOADED CONTEXT\n" + self.context)

    def clear_session(self):
        self.pause()
        self.history, self.transcript, self.recent_questions = [], [], []
        self.last_answer = ""
        self.provisional = False
        self.followup_question, self.followup_at = '', 0
        self.intent_status.setText("Listening filter · waiting for a question")
        self.speculative_utterance = None
        self.draft_status.setText("Ready · early drafts will be labelled provisional")
        self.transcription_seconds = None
        self.metrics.setText("Transcription —  ·  First text —  ·  Complete —")
        self.question.clear()
        self.answer.setPlainText("Session cleared. Ready for a new question.")
        self.answer_status.setText("Ready")
        self.refresh_details()

    def closeEvent(self, event):
        self.pause()
        self.stream.stop()
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setFont(QFont("Segoe UI", 10))
    window = Companion()
    window.show()
    sys.exit(app.exec())
