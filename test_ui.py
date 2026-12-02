"""Offline UI lifecycle checks; no audio capture or model requests."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent / 'vendor'))
import unittest
from unittest.mock import patch, Mock
from PySide6.QtWidgets import QApplication
from app import Companion
from astra_stream import AstraStream

class InterfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.patches = [patch.object(AstraStream, 'start'), patch.object(Companion, 'load_devices')]
        for p in self.patches:
            p.start()
        self.w = Companion()

    def tearDown(self):
        self.w.close()
        self.app.processEvents()
        import shiboken6
        shiboken6.delete(self.w)
        for p in self.patches:
            p.stop()

    def test_partial_stream_is_preserved_on_cancel_and_late_text_ignored(self):
        self.w.answer_process = True
        self.w.answer_delta('Useful first sentence.')
        self.w.cancel_answer()
        self.w.answer_delta('unwanted late text')
        self.assertEqual(self.w.answer.toPlainText(), 'Useful first sentence.')
        self.assertFalse(self.w.stop.isEnabled())
        self.assertFalse(self.w.busy.isVisible())

    def test_audio_start_failure_restores_controls(self):
        process = Mock()
        process.readAllStandardError.return_value = b''
        self.w.audio = process
        self.w.devices.setEnabled(False)
        self.w.audio_start_failed(process)
        self.assertIsNone(self.w.audio)
        self.assertTrue(self.w.devices.isEnabled())
        self.assertIn('could not start', self.w.audio_status.text())

    def test_clear_removes_copyable_answer_and_transcript(self):
        self.w.last_answer = 'old response'
        self.w.transcript = ['old speech']
        self.w.clear_session()
        self.assertEqual(self.w.last_answer, '')
        self.assertEqual(self.w.transcript, [])

    def test_failure_cannot_be_overwritten_by_pending_render(self):
        self.w.answer_process = True
        self.w.answer_delta('partial')
        self.w.answer_failed('connection lost')
        self.w.render_answer()
        self.assertIn('connection lost', self.w.answer.toPlainText())

    def test_resumed_speech_defers_auto_answer(self):
        self.w.audio = object()
        self.w.candidate = 'How would you debug this?'
        self.w.last_candidate_time = 0
        self.w.speech_active = True
        with patch.object(self.w, 'request_answer') as request:
            self.w.tick()
            request.assert_not_called()
            self.w.speech_active = False
            self.w.tick()
            request.assert_called_once_with('How would you debug this?')
        self.w.audio = None

    def test_partial_starts_early_and_final_changed_question_replaces_it(self):
        self.w.codex = 'mock'
        with patch.object(self.w.stream, 'ask') as ask, patch.object(self.w.stream, 'cancel_turn') as cancel:
            self.w.on_partial('How would you diagnose a Windows crash', 1)
            self.assertTrue(self.w.provisional)
            self.w.answer_delta('A provisional approach')
            self.w.render_answer()
            self.w.final_answer('How would you diagnose a Windows crash without a dump?')
            cancel.assert_called_once()
            self.assertEqual(ask.call_count, 2)
            self.assertFalse(self.w.provisional)
            self.assertIn('UPDATING', self.w.draft_status.text())
            self.assertEqual(self.w.answer.toPlainText(), 'A provisional approach')
            self.w.answer_delta('Use logging and a controlled reproduction.')
            self.w.render_answer()
            self.assertNotIn('provisional approach', self.w.answer.toPlainText())

    def test_identical_final_reuses_draft_without_another_request(self):
        self.w.codex = 'mock'
        with patch.object(self.w.stream, 'ask') as ask:
            self.w.on_partial('How would you diagnose a Windows crash', 1)
            self.w.answer_delta('Check the exception context.')
            self.w.answer_complete()
            self.assertEqual(self.w.history, [])
            self.w.final_answer('How would you diagnose a Windows crash?')
            self.assertEqual(ask.call_count, 1)
            self.assertEqual(len(self.w.history), 1)
            self.assertFalse(self.w.provisional)

    def test_cancel_blocks_more_partial_requests_for_same_question(self):
        self.w.codex = 'mock'
        with patch.object(self.w.stream, 'ask') as ask:
            self.w.on_partial('How would you diagnose a Windows crash', 1)
            self.w.cancel_answer()
            self.w.on_partial('How would you diagnose a Windows crash without a dump file', 1)
            self.assertEqual(ask.call_count, 1)

    def test_stale_partial_after_final_is_ignored(self):
        self.w.latest_final_utterance = 3
        self.w.question.setPlainText('Final question')
        with patch.object(self.w.stream, 'ask') as ask:
            self.w.on_partial('How would you diagnose a Windows crash', 3)
            ask.assert_not_called()
        self.assertEqual(self.w.question.toPlainText(), 'Final question')

    def test_disable_prepare_does_not_send_partial(self):
        self.w.anticipate.setChecked(False)
        with patch.object(self.w.stream, 'ask') as ask:
            self.w.on_partial('How would you diagnose a Windows crash', 1)
            ask.assert_not_called()

    def test_cancel_also_skips_final_automatic_request(self):
        self.w.audio = object()
        self.w.suppressed_utterance = self.w.latest_final_utterance = 1
        self.w.candidate = 'How would you diagnose a Windows crash?'
        self.w.last_candidate_time = 0
        with patch.object(self.w, 'final_answer') as final:
            self.w.tick()
            final.assert_not_called()
        self.w.audio = None

    def test_chat_does_not_send_but_interview_prompt_does(self):
        self.w.audio = object()
        with patch.object(self.w, 'final_answer') as final:
            for text in ['How are you today?', 'Can you hear me okay?', 'We discussed how the system works.']:
                self.w.candidate, self.w.last_candidate_time = text, 0
                self.w.tick()
            final.assert_not_called()
            self.assertIn('Call chat', self.w.intent_status.text())
            self.w.candidate, self.w.last_candidate_time = 'Explain how you diagnose a deadlock', 0
            self.w.tick()
            final.assert_called_once_with('Explain how you diagnose a deadlock')
        self.w.audio = None

    def test_followup_context_expires(self):
        self.w.followup_question, self.w.followup_at = 'How would you debug a crash?', 0
        self.assertFalse(self.w.detect_intent('Why?').answer)

    def test_continuation_after_pause_keeps_original_question(self):
        self.w.on_transcript('How would you debug this crash')
        self.w.candidate = ''  # The first speech segment was already dispatched.
        self.w.on_transcript('without a crash dump available?')
        self.assertEqual(self.w.candidate, 'How would you debug this crash without a crash dump available?')

    def test_partial_qualifier_replaces_outdated_answer_before_final(self):
        self.w.codex = 'mock'
        self.w.on_transcript('How would you debug this crash')
        self.w.candidate = ''
        self.w.answer_process = True
        self.w.active_question = 'How would you debug this crash'
        self.w.speculative_utterance = 1
        with patch.object(self.w.stream, 'cancel_turn') as cancel, patch.object(self.w.stream, 'ask') as ask:
            self.w.on_partial('without a crash dump available', 2)
            cancel.assert_called_once()
            ask.assert_called_once()
            self.assertIn('without a crash dump', self.w.active_question)
            self.assertTrue(self.w.provisional)

    def test_new_final_question_does_not_wait_for_old_answer(self):
        self.w.codex = 'mock'
        self.w.answer_process = True
        self.w.active_question = 'How do you debug a crash?'
        self.w.provisional = False
        with patch.object(self.w.stream, 'cancel_turn') as cancel, patch.object(self.w.stream, 'ask') as ask:
            self.w.final_answer('How do you debug a crash without symbols?')
            cancel.assert_called_once()
            ask.assert_called_once()
            self.assertEqual(self.w.pending_question, '')

    def test_changing_device_restarts_active_capture(self):
        self.w.audio = object()
        with patch.object(self.w, 'pause') as pause, patch.object(self.w, 'toggle_listening') as listen:
            self.w.switch_audio_device(1)
            pause.assert_called_once()
            listen.assert_called_once()
        self.w.audio = None

    def test_changing_device_while_paused_does_not_capture(self):
        self.w.devices.addItem('Headphones (call output)', {'id':'test','loopback':True})
        with patch.object(self.w, 'toggle_listening') as listen:
            self.w.switch_audio_device(0)
            listen.assert_not_called()
        self.assertIn('Headphones', self.w.audio_status.text())

    def test_compact_mode_keeps_stream_and_restores_answer(self):
        self.w.show()
        self.app.processEvents()
        original = self.w.size()
        self.w.answer_process = True
        self.w.compact.setChecked(True)
        self.assertTrue(self.w.answer_panel.isHidden())
        self.assertTrue(self.w.answer_process)
        self.w.answer_delta('An answer while collapsed.')
        self.w.render_answer()
        self.w.compact.setChecked(False)
        self.assertFalse(self.w.answer_panel.isHidden())
        self.assertEqual(self.w.size(), original)
        self.assertEqual(self.w.answer.toPlainText(), 'An answer while collapsed.')

    def test_settings_close_keeps_main_window_and_selection(self):
        self.w.show()
        self.w.settings.show()
        self.w.model_choice.setCurrentIndex(0)
        self.w.settings.close()
        self.assertTrue(self.w.isVisible())
        self.assertEqual(self.w.stream.model, 'gpt-6.2-astra')

if __name__ == '__main__':
    unittest.main()
