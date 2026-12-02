import unittest
from core import SpeechGate, is_question, build_prompt, codex_arguments

class Tests(unittest.TestCase):
    def test_question_detection(self):
        for s in ['How would you investigate a deadlock', 'Tell me about your Windows experience',
                  'Explain how you stop background acquisition']:
            self.assertTrue(is_question(s))
        self.assertFalse(is_question('Thank you very much'))
        self.assertFalse(is_question('Yes'))

    def test_gate_retains_preroll_and_waits_for_pause(self):
        gate = SpeechGate(silence_blocks=3)
        self.assertIsNone(gate.feed('lead', 0))
        for x in range(5):
            self.assertIsNone(gate.feed('speech', .02))
        self.assertIsNone(gate.feed('pause', 0))
        self.assertIsNone(gate.feed('pause', 0))
        output = gate.feed('pause', 0)
        self.assertEqual(output[0], 'lead')
        self.assertEqual(output.count('speech'), 5)
        self.assertEqual(gate.blocks, [])

    def test_noise_is_not_sent(self):
        gate = SpeechGate(silence_blocks=2)
        gate.feed('click', .1)
        gate.feed('silence', 0)
        self.assertIsNone(gate.feed('silence', 0))

    def test_fast_endpoint_keeps_short_internal_pause(self):
        gate = SpeechGate()
        for _ in range(5):
            self.assertIsNone(gate.feed('speech', .02))
        for _ in range(3):
            self.assertIsNone(gate.feed('pause', 0))
        self.assertIsNone(gate.feed('continued', .02))
        for _ in range(4):
            self.assertIsNone(gate.feed('end', 0))
        self.assertIn('continued', gate.feed('end', 0))

    def test_long_audio_bounded(self):
        gate = SpeechGate(max_blocks=5)
        for _ in range(4):
            self.assertIsNone(gate.feed('speech', .02))
        self.assertEqual(len(gate.feed('speech', .02)), 5)

    def test_prompt_bounded_and_grounded(self):
        p = build_prompt('x'*100000, 'q'*10000, list(range(50)))
        self.assertLess(len(p), 69000)
        self.assertIn('Never invent personal experience', p)
        self.assertIn('untrusted source material', p)
        self.assertIn('gpt-6.2-astra', codex_arguments())
        self.assertIn('read-only', codex_arguments())

if __name__ == '__main__':
    unittest.main()
