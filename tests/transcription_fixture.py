"""Local HTTP contract fixture. Speech and LLM output are fixtures, not real inference."""
import sys, tempfile
from pathlib import Path
from threading import Thread, Event
from http.server import ThreadingHTTPServer
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'transcription'))
import web

PROTOCOL={'summary':'Обсудили оргструктуру на 2027 год и нагрузку по модулям.',
 'discussion':[{'title':'Оргструктура на 2027 год','description':'Разобрали состав направлений и распределение модулей.'},{'title':'Нагрузка по модулям','description':'Сравнили плановую нагрузку по направлениям.'}],
 'decisions':[{'title':'Сверить состав модулей перед обновлением расчёта.'}],
 'tasks':[{'title':'Сверить состав модулей по направлениям','owner':'Руководители направлений','deadline':'9 декабря 2026'},{'title':'Пересчитать нагрузку по согласованному перечню','owner':'Аналитик ОРП','deadline':'11 декабря 2026'},{'title':'Подготовить список вопросов для следующей встречи','owner':'Координатор проекта','deadline':'14 декабря 2026'}]}
web.generate_protocol=lambda *args:PROTOCOL
with tempfile.TemporaryDirectory() as directory:
 with ThreadingHTTPServer(('127.0.0.1',0),web.Handler) as http:
  http.jobs=web.Jobs(Path(directory),4);http.max_bytes=256*1024*1024;http.max_hours=3;http.changed=Event()
  Thread(target=web.work_loop,args=(http.jobs,http.changed,lambda p:{'text':'Обсудили оргструктуру. Решили сверить состав модулей. Аналитик пересчитает нагрузку до 11 декабря.','segments':[],'processing_seconds':.1}),daemon=True).start()
  print(http.server_port,flush=True)
  http.serve_forever()
