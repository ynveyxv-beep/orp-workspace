import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'transcription'))
import web


class RecognizerProcessTests(unittest.TestCase):
    def test_repeated_recognition_uses_finished_independent_processes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'transcribe.py').write_text('''import json, os, sys
from pathlib import Path
output = Path(sys.argv[sys.argv.index('--output') + 1])
output.write_text(json.dumps({'text':'Тест', 'segments':[], 'processing_seconds':1, 'process':os.getpid()}),encoding='utf-8')
''', encoding='utf-8')
            engine = web.Transcriber(root, root / 'models', 6, 3)
            run = web.subprocess.run
            child_runs = []
            def dispatch(args, **kwargs):
                if args[0] == 'ffmpeg':
                    with wave.open(args[-1], 'wb') as audio:
                        audio.setnchannels(1)
                        audio.setsampwidth(2)
                        audio.setframerate(16000)
                        audio.writeframes(b'\0' * 3200)
                    return
                result = run(args, **kwargs)
                child_runs.append(result)
                return result
            results = []
            with patch.object(web.subprocess, 'run', side_effect=dispatch):
                for index in range(2):
                    job = root / str(index)
                    job.mkdir()
                    results.append(engine(job))
            self.assertEqual([r['text'] for r in results], ['Тест', 'Тест'])
            self.assertTrue(all(r['process'] != os.getpid() for r in results))
            self.assertNotEqual(results[0]['process'], results[1]['process'])
            self.assertEqual([r.returncode for r in child_runs], [0, 0])

    def test_failed_process_is_reported_as_recognition_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            engine = web.Transcriber(root, root, 6, 3)
            with wave.open(str(root / 'audio.wav'), 'wb') as audio:
                audio.setnchannels(1)
                audio.setsampwidth(2)
                audio.setframerate(16000)
                audio.writeframes(b'\0' * 3200)
            with patch.object(web.subprocess, 'run', side_effect=[None, web.subprocess.CalledProcessError(1, 'recognizer')]):
                with self.assertRaisesRegex(web.JobError, 'Не удалось расшифровать'):
                    engine(root)


if __name__ == '__main__':
    unittest.main()
