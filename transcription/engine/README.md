# Транскрибатор записей на GigaAM-v4

Консольная программа распознаёт русскую и английскую речь из локального аудиофайла. JSON содержит полный текст и фрагменты с началом и концом в секундах от начала записи. Программа использует CPU и встроенное выделение участков речи GigaAM.

## Установка на Debian или Ubuntu

Нужны FFmpeg и Python 3.11 или 3.12. Для системного Python установите соответствующий пакет `venv`. Выполните команды в папке транскрибатора.

```bash
sudo apt-get install ffmpeg python3-venv
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install --index-url https://download.pytorch.org/whl/cpu 'torch==2.8.0' 'torchaudio==2.8.0'
python -m pip install -r requirements.txt
python transcribe.py warmup
```

Для установки и первого скачивания весов нужен интернет. Веса загружаются в `models/` рядом со скриптом. Дальше распознавание выполняется локально. Папку весов можно задать аргументом `--model-dir /path/to/models` перед командой `warmup` или `transcribe`.

## Расшифровка

```bash
python transcribe.py --threads 8 transcribe "совещание.m4a" -o transcript.json
python transcribe.py transcribe "совещание.mp3" --format txt -o transcript.txt
```

Подходят распространённые форматы, которые читает FFmpeg, включая WAV, MP3, M4A, Ogg и FLAC. Если убрать `-o`, результат пишется в stdout, сообщения о ходе работы — в stderr. Для автоматического вызова используйте JSON и проверяйте код возврата процесса.

| Поле JSON | Содержимое |
|---|---|
| `text` | Полный распознанный текст |
| `segments` | Фрагменты речи с полями `start`, `end` и `text` |
| `processing_seconds` | Время обработки файла в секундах после загрузки модели |

Для сервера с 8 vCPU и 16 ГиБ RAM начните с одной записи одновременно, 8 потоков и размера пакета 8. Если сервер одновременно обслуживает другие задачи, попробуйте `--threads 6`. Размер пакета можно снизить, например `transcribe "совещание.m4a" --batch-size 4`.

Исходный проект и лицензия модели доступны в [репозитории GigaAM](https://github.com/salute-developers/GigaAM).
