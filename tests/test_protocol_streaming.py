import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.error import URLError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'transcription'))
import protocol


def stream(*events):
    return io.BytesIO(b'\n'.join(json.dumps(event, ensure_ascii=False).encode() for event in events))


class ProtocolStreamingTests(unittest.TestCase):
    def call(self, response):
        with patch.object(protocol, 'build_opener') as factory:
            factory.return_value.open.return_value = response
            result = protocol.chat('Инструкция', 'Текст встречи', {})
            request = factory.return_value.open.call_args.args[0]
            self.assertTrue(json.loads(request.data)['stream'])
            return result

    def test_collects_split_json_and_waits_for_completion(self):
        result = self.call(stream(
            {'message': {'content': '{"summary":"Гото'}},
            {'message': {'content': 'во"}'}, 'done': False},
            {'message': {'content': ''}, 'done': True, 'done_reason': 'stop'},
        ))
        self.assertEqual(result, {'summary': 'Готово'})

    def test_keeps_last_content_in_completion_event(self):
        self.assertEqual(self.call(stream(
            {'message': {'content': '{"tasks":[]}'}, 'done': True},
        )), {'tasks': []})

    def test_unfinished_stream_is_not_accepted_as_ready(self):
        with self.assertRaisesRegex(protocol.ProtocolError, 'прервался'):
            self.call(stream({'message': {'content': '{"tasks":[]}'}}))

    def test_length_limit_still_triggers_smaller_chunk_fallback(self):
        with self.assertRaises(protocol.IncompleteReply):
            self.call(stream({'message': {'content': '{'}, 'done': True, 'done_reason': 'length'}))

    def test_model_error_is_not_a_successful_empty_result(self):
        with self.assertRaisesRegex(protocol.ProtocolError, 'не смогла'):
            self.call(stream({'error': 'runner stopped'}))

    def test_invalid_stream_message_returns_format_error(self):
        with self.assertRaisesRegex(protocol.ProtocolError, 'неверном формате'):
            self.call(stream({'message': None, 'done': True}))

    def test_timeout_does_not_claim_model_is_offline(self):
        for error in (TimeoutError(), URLError(TimeoutError())):
            with self.subTest(error=type(error).__name__):
                with patch.object(protocol, 'build_opener') as factory:
                    factory.return_value.open.side_effect = error
                    with self.assertRaisesRegex(protocol.ProtocolError, 'слишком много времени'):
                        protocol.chat('Инструкция', 'Текст', {})

    def test_connection_refusal_keeps_unavailable_message(self):
        with patch.object(protocol, 'build_opener') as factory:
            factory.return_value.open.side_effect = URLError(ConnectionRefusedError())
            with self.assertRaisesRegex(protocol.ProtocolError, 'сейчас недоступна'):
                protocol.chat('Инструкция', 'Текст', {})


if __name__ == '__main__':
    unittest.main()
