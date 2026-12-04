import json,math,re,time
from pathlib import Path

MAX_LOAD_BODY=4*1024*1024
ADDRESS=re.compile(r'^[A-Z]{1,3}[1-9][0-9]{0,4}$')
SCHEMA='''CREATE TABLE IF NOT EXISTS load_calculation(id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, payload TEXT NOT NULL, updated_by INTEGER NOT NULL REFERENCES users, updated_at INTEGER NOT NULL);'''
class CalculationConflict(Exception):
    def __init__(self,revision):self.revision=revision;super().__init__('Общий расчёт уже изменён. Сохраните локальный сценарий и откройте актуальный расчёт.')

def validate_state(state):
    if not isinstance(state,dict) or set(state)!={'book','overrides'}:raise ValueError('Некорректный расчёт')
    book=state['book'];overrides=state['overrides']
    if not isinstance(book,dict) or not 1<=len(book)<=80 or 'Общий свод' not in book:raise ValueError('Нужна книга нового калькулятора с листом Общий свод')
    if not isinstance(overrides,dict) or len(overrides)>3000:raise ValueError('Некорректные изменения расчёта')
    def scalar(value):
        if value is None or isinstance(value,bool):return value
        if isinstance(value,(int,float)) and math.isfinite(value):return value
        if isinstance(value,str) and len(value)<=10000:return value
        raise ValueError('Недопустимое значение ячейки')
    cleaned={};count=0
    for name,cells in book.items():
        if not isinstance(name,str) or not 1<=len(name)<=128 or not isinstance(cells,dict):raise ValueError('Некорректный лист')
        cleaned[name]={}
        for address,cell in cells.items():
            count+=1
            if count>50000 or not isinstance(address,str) or not ADDRESS.fullmatch(address) or not isinstance(cell,dict):raise ValueError('Некорректная ячейка')
            item={'value':scalar(cell.get('value'))}
            if cell.get('formula') is not None:
                if not isinstance(cell['formula'],str) or len(cell['formula'])>8000:raise ValueError('Некорректная формула')
                item['formula']=cell['formula']
            cleaned[name][address]=item
    patch={}
    for address,value in overrides.items():
        if not isinstance(address,str) or not ADDRESS.fullmatch(address):raise ValueError('Некорректный адрес параметра')
        patch[address]=scalar(value)
    return {'book':cleaned,'overrides':patch}

def read_state(db,root,after=None):
    row=db.execute('SELECT revision,payload,updated_by,updated_at FROM load_calculation WHERE id=1').fetchone()
    revision=row['revision'] if row else 0
    if after is not None and str(after)==str(revision):return {'revision':revision,'unchanged':True}
    state=json.loads(row['payload']) if row else {'book':json.loads((root/'calculator/base-model.json').read_text(encoding='utf8')),'overrides':{}}
    return {'revision':revision,'state':state,'updated_at':row['updated_at'] if row else None}

def write_state(db,actor,body):
    revision=body.get('revision')
    if not isinstance(revision,int) or isinstance(revision,bool) or revision<0:raise ValueError('Нужна версия расчёта')
    current=db.execute('SELECT revision FROM load_calculation WHERE id=1').fetchone();actual=current['revision'] if current else 0
    if actual!=revision:raise CalculationConflict(actual)
    state=validate_state(body.get('state'));now=int(time.time())
    db.execute('INSERT INTO load_calculation(id,revision,payload,updated_by,updated_at) VALUES(1,?,?,?,?) ON CONFLICT(id) DO UPDATE SET revision=excluded.revision,payload=excluded.payload,updated_by=excluded.updated_by,updated_at=excluded.updated_at',(actual+1,json.dumps(state,ensure_ascii=False,allow_nan=False),actor['id'],now))
    return {'revision':actual+1,'updated_at':now}
