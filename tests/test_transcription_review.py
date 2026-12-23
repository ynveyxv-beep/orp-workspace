import copy, json, sqlite3, sys, tempfile, time, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'transcription'))
import web, review

class ReviewTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.jobs=web.Jobs(Path(self.temp.name),4)
  self.id=self.jobs.reserve('owner','Совещание ОРП.mp3');self.jobs.enqueue(self.id)
  self.jobs.finish(self.id,text='Планирование работы ОРП',segments=[],elapsed=1)
  self.jobs.finish_protocol(self.id,protocol={'summary':'Обсуждение','discussion':[{'title':'Оргструктура'}],'decisions':[{'title':'Сверить модули'}],'tasks':[{'title':'Пересчитать нагрузку','owner':None,'deadline':None}]})
 def tearDown(self):self.temp.cleanup()
 def confirm(self):
  d=review.read(self.jobs,self.id,'owner')
  for k in review.CATEGORIES:d=review.write(self.jobs,self.id,'owner',{'revision':d['revision'],'section':k,'entries':d['sections'][k]['entries'],'confirmed':True})
  return d
 def test_persistence_invalidation_and_concurrency(self):
  d=self.confirm();self.assertTrue(review.confirmed(d))
  entries=copy.deepcopy(d['sections']['tasks']['entries']);entries[0]['title']='Проверить обновлённый расчёт'
  r=review.write(self.jobs,self.id,'owner',{'revision':d['revision'],'section':'tasks','entries':entries,'confirmed':False})
  self.assertFalse(review.confirmed(r));self.assertTrue(r['sections']['discussion']['confirmed'])
  self.assertEqual(review.read(self.jobs,self.id,'owner'),r)
  with self.assertRaises(review.ReviewError) as error:review.write(self.jobs,self.id,'owner',{'revision':d['revision'],'section':'tasks','entries':entries,'confirmed':True})
  self.assertEqual(error.exception.status,409)
 def test_owner_and_expiry(self):
  with self.assertRaises(review.ReviewError) as error:review.read(self.jobs,self.id,'another-owner')
  self.assertEqual(error.exception.status,404)
  with self.jobs.db() as db:db.execute('UPDATE jobs SET updated=? WHERE id=?',(time.time()-86401,self.id))
  self.assertIsNone(self.jobs.get(self.id,'owner'))
  with self.assertRaises(review.ReviewError):review.read(self.jobs,self.id,'owner')
 def test_transcript_timecodes(self):
  self.assertNotIn('timed_text', self.jobs.get(self.id, 'owner'))
  segments = [{'start': 0, 'text': 'Начало'}, {'start': 3723.8, 'text': 'Итоги'}]
  self.jobs.finish(self.id, text='Начало Итоги', segments=segments, elapsed=2)
  job = self.jobs.get(self.id, 'owner')
  self.assertEqual(job['text'], 'Начало Итоги')
  self.assertEqual(job['timed_text'], '[00:00:00] Начало\n[01:02:03] Итоги')
  self.assertNotIn('timed_text', self.jobs.get(self.id, 'owner', protocol_only=True))
 def test_bad_data_and_empty_section(self):
  for entries in [[{'title':''}],[{'title':'A','owner':12}],[{'title':'X'*4001}], [None]]:
   with self.assertRaises(review.ReviewError):review.write(self.jobs,self.id,'owner',{'revision':0,'section':'tasks','entries':entries,'confirmed':False})
  r=review.write(self.jobs,self.id,'owner',{'revision':0,'section':'decisions','entries':[],'confirmed':True});self.assertEqual(r['sections']['decisions']['entries'],[])
 def test_participants_during_processing_and_after_confirmation(self):
  from io import BytesIO
  from pypdf import PdfReader
  job_id = self.jobs.reserve('owner', 'Встреча.mp3')
  self.jobs.enqueue(job_id)
  self.assertEqual(self.jobs.get(job_id, 'owner')['participants'], {'revision': 0, 'entries': []})
  first = {'revision': 0, 'entries': [{'name': '  Алексей   Тестов ', 'position': 'Руководитель',
                                      'department': 'Модуль аналитики', 'organization': '  & ОРП'}]}
  result = review.write_participants(self.jobs, job_id, 'owner', first)
  self.assertIsNone(result['review'])
  self.assertEqual(result['participants']['entries'][0]['name'], 'Алексей Тестов')
  self.assertEqual(review.write_participants(self.jobs, job_id, 'owner', first), result)
  self.assertNotIn('participants', self.jobs.get(job_id, 'owner', protocol_only=True))
  self.jobs.finish(job_id, text='Протокол', elapsed=1)
  self.jobs.finish_protocol(job_id, protocol={'discussion': [{'title': 'Протокол'}],
   'meeting': {'topic': 'Развитие ОРП', 'date': '15 декабря', 'location': 'ВКС'}})
  document = review.read(self.jobs, job_id, 'owner')
  self.assertEqual(document['participants'], result['participants']['entries'])
  for category in review.CATEGORIES:
   document = review.write(self.jobs, job_id, 'owner', {'revision': document['revision'], 'section': category,
                           'entries': document['sections'][category]['entries'], 'confirmed': True})
  extra = [*first['entries'], {'name': 'Мария Тестова'}]
  updated = review.write_participants(self.jobs, job_id, 'owner', {'revision': 1, 'entries': extra})['review']
  self.assertTrue(review.confirmed(updated))
  self.assertEqual(updated['revision'], document['revision'] + 1)
  self.assertEqual(review.read(self.jobs, job_id, 'owner'), updated)
  blob = review.pdf(updated)
  output = ' '.join(PdfReader(BytesIO(blob)).pages[0].extract_text().split())
  for expected in ('Развитие ОРП', 'Дата: 15 декабря', 'Место проведения: ВКС', 'ФИО', 'Алексей Тестов',
                   'Руководитель', 'Модуль аналитики', '& ОРП', 'Мария Тестова'):
   self.assertIn(expected, output)
  artifacts = Path(__file__).with_name('artifacts')
  artifacts.mkdir(exist_ok=True)
  (artifacts / 'participants-protocol.pdf').write_bytes(blob)
  for owner, revision, entries, status in (
   ('other', 2, extra, 404), ('owner', 1, [], 409), ('owner', 2, [{'organization': 'ОРП'}], 400),
   ('owner', 2, [{'name': 'А' * 151}], 400), ('owner', 2, [{'name': 'А'}] * 51, 400),
  ):
   with self.assertRaises(review.ReviewError) as error:
    review.write_participants(self.jobs, job_id, owner, {'revision': revision, 'entries': entries})
   self.assertEqual(error.exception.status, status)
  cleared = review.write_participants(self.jobs, job_id, 'owner', {'revision': 2, 'entries': []})
  self.assertEqual(cleared['review']['participants'], [])
  self.assertTrue(review.confirmed(cleared['review']))
  long_roster = [{'name': f'Участник {index}', 'position': 'Руководитель проекта',
                  'department': 'Модуль аналитики', 'organization': 'ОРП'} for index in range(50)]
  document = review.write_participants(self.jobs, job_id, 'owner', {'revision': 3, 'entries': long_roster})['review']
  pages = [page.extract_text() for page in PdfReader(BytesIO(review.pdf(document))).pages]
  self.assertGreater(len(pages), 1)
  self.assertIn('ФИО', pages[1])
  self.assertIn('Участник 49', '\n'.join(pages))
 def test_meeting_metadata_requires_source_quote(self):
  from protocol import verified_meeting
  self.assertEqual(verified_meeting({
   'topic': {'value': 'Развитие ОРП', 'source': 1},
   'date': {'value': '15 декабря 2026 года', 'source': 1},
   'location': {'value': 'ВКС', 'source': 9},
  }, {1: {'text': 'Тема встречи — развитие ОРП. Сегодня 15 декабря.'}}), {'topic': 'Развитие ОРП'})
 def test_original_ranges_and_details_in_review_and_pdf(self):
  from pypdf import PdfReader
  from io import BytesIO
  transcript = 'Сравнили оба адреса. Переезд на 192.0.2.10 согласовали после проверки.'
  segments = [{'start': 12.4, 'end': 31.7, 'text': transcript}]
  self.jobs.finish(self.id, text=transcript, segments=segments, elapsed=1)
  self.jobs.finish_protocol(self.id, protocol={'discussion': [{
   'title': 'Перенос сервиса', 'description': 'Адрес согласовали после проверки.',
   'evidence': [{'id': 1, 'start': 12.4, 'text': transcript}],
  }]})
  saved = {'title': 'Старый свод', 'revision': 7, 'sections': {
   key: {'entries': [{'title': 'Перенос сервиса', 'description': 'Адрес согласовали после проверки.'}] if key == 'discussion' else [],
         'confirmed': True} for key in review.CATEGORIES}}
  with self.jobs.db() as db:
   db.execute('UPDATE jobs SET review=? WHERE id=?', (json.dumps(saved), self.id))
  document = review.read(self.jobs, self.id, 'owner')
  item = document['sections']['discussion']['entries'][0]
  self.assertEqual(item['sources'], [{'time': '00:00:12 - 00:00:32', 'text': transcript}])
  item['sources'] = [{'time': '02:00:00', 'text': 'Указано пользователем.'}]
  item['title'] = 'Обновление адреса'
  retained = review.write(self.jobs, self.id, 'owner', {'revision': 7, 'section': 'discussion',
                          'confirmed': True, 'entries': [item, {'title': 'Ручной пункт'}]})
  self.assertEqual(retained['sections']['discussion']['entries'][0]['sources'][0]['text'], transcript)
  self.assertEqual(retained['sections']['discussion']['entries'][1]['sources'], [])
  result = ' '.join(PdfReader(BytesIO(review.pdf(retained))).pages[0].extract_text().split())
  self.assertIn('Адрес согласовали после проверки.', result)
  self.assertIn('00:00:12 - 00:00:32', result)
  self.assertIn('192.0.2.10', result)
  self.assertNotIn('02:00:00', result)
 def test_pdf_gate_and_long_content(self):
  from pypdf import PdfReader
  from io import BytesIO
  unconfirmed=review.read(self.jobs,self.id,'owner')
  with self.assertRaises(review.ReviewError):review.pdf(unconfirmed)
  draft=PdfReader(BytesIO(review.pdf(unconfirmed,draft=True)))
  self.assertIn('ЧЕРНОВИК',draft.pages[0].extract_text())
  d=self.confirm();blob=review.pdf(d);self.assertTrue(blob.startswith(b'%PDF'))
  text='\n'.join(p.extract_text() for p in PdfReader(BytesIO(blob)).pages)
  self.assertIn('Пересчитать нагрузку',text);self.assertIn('Не указан',text);self.assertNotIn('ЧЕРНОВИК',text)
  d['sections']['tasks']['entries']=[{'title':'Поручение '+str(i)+': '+'Проверить расчёт нагрузки и согласовать показатели. '*10,'description':'','owner':'Аналитик ОРП','deadline':'11 декабря 2026'} for i in range(36)]
  blob=review.pdf(d);pdf=PdfReader(BytesIO(blob));self.assertGreater(len(pdf.pages),1);self.assertIn('Поручение 35','\n'.join(p.extract_text() for p in pdf.pages))
  artifacts=Path(__file__).with_name('artifacts');artifacts.mkdir(exist_ok=True);(artifacts/'protocol-long.pdf').write_bytes(blob)
  (artifacts/'protocol.pdf').write_bytes(review.pdf(self.confirm()))

if __name__=='__main__':unittest.main()
