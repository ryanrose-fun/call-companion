import unittest
from core import classify_turn, same_question


class IntentTests(unittest.TestCase):
    def test_short_technical_questions_and_see_why(self):
        for text in ['What is RAII?', 'Explain thread safety', 'Can you see why this pointer becomes invalid?']:
            self.assertTrue(classify_turn(text).answer, text)

    def test_conversational_question_after_scenario(self):
        self.assertTrue(classify_turn('If the worker is still running, how would you close the window safely?').answer)

    def test_technical_symbols_are_not_discarded_for_reuse(self):
        self.assertFalse(same_question('Explain C++ ownership', 'Explain C ownership'))
        self.assertFalse(same_question('Explain C#', 'Explain C'))
        self.assertTrue(same_question('Explain C++ ownership?', 'explain C++ ownership.'))

    def test_chat_and_reported_questions_do_not_trigger(self):
        examples = [
            'Hi Ryan, how are you?', 'How was your weekend?', 'Can you hear me okay?',
            'Could you share your screen please?', 'Is my microphone working?',
            'Does that make sense?', 'Is that clear?', 'Give me a second please',
            'Thank you that was helpful?', 'Okay great that sounds good.',
            'We can explain how the platform works.', 'I know what you mean.',
            'We discussed how to debug a deadlock yesterday.',
            'What we do is deploy containers into Kubernetes.',
            'How we work is through short iterations.',
            'The previous candidate asked why we use C++.',
            'Let me explain how the system works.',
            'I will ask you about memory leaks shortly.',
            'Can you repeat that please?', 'Are you still there?',
        ]
        for text in examples:
            with self.subTest(text=text):
                self.assertFalse(classify_turn(text).answer)
                self.assertFalse(classify_turn(text, partial=True).answer)

    def test_interview_questions_and_imperatives(self):
        examples = [
            'How would you investigate a deadlock?',
            'Tell me about your Windows experience',
            'Explain how you stop background acquisition',
            'Could you walk us through your last project?',
            'Describe a time you resolved a production incident.',
            'Have you built Kubernetes operators before?',
            'What are your salary expectations?', 'When can you start work?',
            'Tell me about yourself', 'Why do you want this role?',
            'Can you explain how you analyse crash dumps?',
            'Design a rate limiter for an API.',
            'What happens if a worker outlives its parent?',
            'How are you handling errors in this service?',
            'Hi Ryan. How are you? Explain how you diagnose a memory leak.',
        ]
        for text in examples:
            with self.subTest(text=text):
                self.assertTrue(classify_turn(text).answer)

    def test_followups_need_context_and_final_transcript(self):
        for text in ['Why?', 'Why not?', 'What about retries?', 'Can you elaborate?', 'Tell me more']:
            with self.subTest(text=text):
                self.assertFalse(classify_turn(text).answer)
                self.assertTrue(classify_turn(text, 'How would you debug a crash?').answer)
                self.assertFalse(classify_turn(text, 'How would you debug a crash?', partial=True).answer)

    def test_partial_waits_on_dangling_question(self):
        for text in ['Could you explain how you would', 'Tell me about your experience with the']:
            self.assertFalse(classify_turn(text, partial=True).answer)
        self.assertTrue(classify_turn('How would you diagnose a Windows crash', partial=True).answer)


if __name__ == '__main__':
    unittest.main()
