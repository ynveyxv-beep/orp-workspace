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
 def test_bad_data_and_empty_section(self):
  for entries in [[{'title':''}],[{'title':'A','owner':12}],[{'title':'X'*4001}], [None]]:
   with self.assertRaises(review.ReviewError):review.write(self.jobs,self.id,'owner',{'revision':0,'section':'tasks','entries':entries,'confirmed':False})
  r=review.write(self.jobs,self.id,'owner',{'revision':0,'section':'decisions','entries':[],'confirmed':True});self.assertEqual(r['sections']['decisions']['entries'],[])
 def test_pdf_gate_and_long_content(self):
  with self.assertRaises(review.ReviewError):review.pdf(review.read(self.jobs,self.id,'owner'))
  d=self.confirm();blob=review.pdf(d);self.assertTrue(blob.startswith(b'%PDF'))
  from pypdf import PdfReader
  from io import BytesIO
  text='\n'.join(p.extract_text() for p in PdfReader(BytesIO(blob)).pages)
  self.assertIn('Пересчитать нагрузку',text);self.assertIn('Не указан',text)
  d['sections']['tasks']['entries']=[{'title':'Поручение '+str(i)+': '+'Проверить расчёт нагрузки и согласовать показатели. '*10,'description':'','owner':'Аналитик ОРП','deadline':'11 декабря 2026'} for i in range(36)]
  blob=review.pdf(d);pdf=PdfReader(BytesIO(blob));self.assertGreater(len(pdf.pages),1);self.assertIn('Поручение 35','\n'.join(p.extract_text() for p in pdf.pages))
  artifacts=Path(__file__).with_name('artifacts');artifacts.mkdir(exist_ok=True);(artifacts/'protocol-long.pdf').write_bytes(blob)
  (artifacts/'protocol.pdf').write_bytes(review.pdf(self.confirm()))

if __name__=='__main__':unittest.main()
