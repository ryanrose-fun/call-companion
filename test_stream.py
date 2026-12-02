import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent / "vendor"))
import unittest
from unittest.mock import Mock
from astra_stream import AstraStream


class StreamTests(unittest.TestCase):
    def test_initialization_error_resets_connection_for_retry(self):
        s = AstraStream(None, '.')
        connection = Mock()
        s.p, s.active = connection, True
        s.requests[1] = 'init'
        errors = []
        s.failed.connect(errors.append)
        s.handle({'id': 1, 'error': 'initialization failed'})
        self.assertIsNone(s.p)
        self.assertFalse(s.ready)
        connection.kill.assert_called_once()
        self.assertEqual(errors, ['initialization failed'])

    def test_only_active_thread_streams_and_late_chunks_are_ignored(self):
        s = AstraStream(None, ".")
        s.active, s.thread_id = True, "current"
        chunks, finished = [], []
        s.delta.connect(chunks.append)
        s.completed.connect(lambda: finished.append(True))
        for thread, text in (("old", "wrong"), ("current", "Hello"), ("current", " world")):
            s.handle({"method": "item/agentMessage/delta", "params": {"threadId": thread, "delta": text}})
        s.handle({"method": "turn/completed", "params": {"threadId": "current", "turn": {"status": "completed"}}})
        s.handle({"method": "item/agentMessage/delta", "params": {"threadId": "current", "delta": "late"}})
        self.assertEqual(chunks, ["Hello", " world"])
        self.assertEqual(finished, [True])

    def test_failed_turn_does_not_report_success(self):
        s = AstraStream(None, ".")
        s.active, s.thread_id = True, "current"
        errors = []
        s.failed.connect(errors.append)
        s.handle({"method": "turn/completed", "params": {"threadId": "current", "turn": {"status": "failed", "error": "limit"}}})
        self.assertEqual(errors, ["limit"])
        self.assertFalse(s.active)

    def test_stop_clears_pending_initialization(self):
        s = AstraStream(None, ".")
        s.active, s.prompt = True, "private question"
        s.requests[1] = "thread"
        s.stop()
        self.assertFalse(s.active)
        self.assertIsNone(s.prompt)
        self.assertEqual(s.requests, {})

    def test_interrupt_preserves_connection_and_rejects_old_thread(self):
        s = AstraStream(None, '.')
        s.p, s.ready, s.active = Mock(), True, True
        s.thread_id, s.turn_id = 'old', 'turn-1'
        connection = s.p
        chunks = []
        s.delta.connect(chunks.append)
        s.cancel_turn()
        self.assertIs(s.p, connection)
        self.assertTrue(s.ready)
        self.assertIn(b'turn/interrupt', connection.write.call_args.args[0])
        s.active, s.thread_id = True, 'new'
        s.handle({'method':'item/agentMessage/delta','params':{'threadId':'old','delta':'stale'}})
        self.assertEqual(chunks, [])

if __name__ == "__main__":
    unittest.main()
