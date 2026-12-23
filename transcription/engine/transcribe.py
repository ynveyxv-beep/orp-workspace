"""Transcribe a local recording on CPU with GigaAM-v4."""

import argparse
from contextlib import redirect_stdout
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import NamedTemporaryFile
from time import perf_counter


MODEL = "v4_rnnt"
DEFAULT_MODEL_DIR = Path(__file__).resolve().with_name("models")


def load_models(model_dir, threads):
    import gigaam
    import torch

    torch.set_num_threads(threads)
    torch.set_num_interop_threads(1)
    options = {"device": "cpu", "fp16_encoder": False, "download_root": str(model_dir)}
    model = gigaam.load_model(MODEL, **options)
    gigaam.load_model("vad", **options)
    return model, model_dir / "vad.ckpt"


def transcribe_recording(audio, model, vad_path, batch_size):
    started = perf_counter()
    result = model.transcribe_longform(
        str(audio), fr_batch_size=batch_size, vad_model_path=str(vad_path)
    )["e2e"]
    segments = []
    for segment in result.segments:
        text = segment.text.strip()
        if text:
            segments.append({
                "start": round(segment.start, 3),
                "end": round(segment.end, 3),
                "text": text,
            })
    return {
        "model": "GigaAM-v4 RNN-T",
        "text": " ".join(segment["text"] for segment in segments),
        "segments": segments,
        "processing_seconds": round(perf_counter() - started, 3),
    }


def positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("Значение должно быть положительным")
    return number


def write_result(data, output):
    if output is None:
        sys.stdout.buffer.write(data)
        return
    handle = NamedTemporaryFile(dir=output.parent, delete=False)
    temporary_path = Path(handle.name)
    try:
        with handle:
            handle.write(data)
        temporary_path.replace(output)
    finally:
        temporary_path.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Офлайн-расшифровка аудио на CPU с GigaAM-v4")
    parser.add_argument("--model-dir", type=Path, default=DEFAULT_MODEL_DIR, help="Папка весов модели")
    parser.add_argument("--threads", type=positive_int, default=min(8, os.cpu_count() or 1), help="Число потоков CPU")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("warmup", help="Скачать и загрузить веса ASR и VAD")
    transcribe = commands.add_parser("transcribe", help="Расшифровать локальную запись")
    transcribe.add_argument("audio", type=Path, help="Локальный аудиофайл")
    transcribe.add_argument("-o", "--output", type=Path, help="Файл результата, по умолчанию stdout")
    transcribe.add_argument("--format", choices=("json", "txt"), default="json")
    transcribe.add_argument("--batch-size", type=positive_int, default=8, help="Фрагментов в пакете")
    args = parser.parse_args(argv)

    try:
        if args.command == "transcribe":
            audio = args.audio.resolve()
            if not audio.is_file() or audio.stat().st_size == 0:
                raise ValueError(f"Нужен существующий непустой аудиофайл: {audio}")
            if args.output and args.output.resolve() == audio:
                raise ValueError("Укажите для результата путь, отличный от пути записи")
            if shutil.which("ffmpeg") is None:
                raise RuntimeError("Добавьте FFmpeg в PATH")

        with redirect_stdout(sys.stderr):
            model, vad_path = load_models(args.model_dir.resolve(), args.threads)
            if args.command == "warmup":
                print(f"Модель готова. Веса в {vad_path.parent}")
                return 0
            result = transcribe_recording(audio, model, vad_path, args.batch_size)

        output = result["text"] if args.format == "txt" else json.dumps(result, ensure_ascii=False, indent=2)
        write_result((output + "\n").encode("utf-8"), args.output)
        return 0
    except ModuleNotFoundError as error:
        print(f"Зависимость не установлена ({error.name}). См. README.md.", file=sys.stderr)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Ошибка: {error}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
