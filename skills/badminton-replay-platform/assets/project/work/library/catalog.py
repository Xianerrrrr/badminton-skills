"""Versioned local match store. Only committed session.json files enter the viewer."""
import json, re, os, datetime, tempfile, threading, pathlib, functools
from pathlib import Path
BASE=Path(__file__).resolve().parent
ROOT=BASE.parents[1]/'outputs'
ARCHIVE=ROOT/'球局库'
WEB=BASE/'web'
JOBS=BASE/'drafts'
LEGACY=''
ID=r'[a-z0-9][a-z0-9_-]{0,47}'
def read(p):
 return json.loads(Path(p).read_text(encoding='utf-8'))
def put(p,obj):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
 with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=p.parent,delete=False)as f:
  json.dump(obj,f,ensure_ascii=False,indent=2,allow_nan=False)
  f.write('\n');f.flush();os.fsync(f.fileno())
 os.replace(f.name,p)
def require(test,why):
 if not test:raise ValueError(why)
def cleanid(s):
 require(isinstance(s,str) and re.fullmatch(ID,s) and s not in ('rank','__proto__','prototype','constructor','null'), '标识不合法 '+str(s))
 return s
def path_in(root,path):
 require(root.is_absolute() and root.resolve()==root and path.resolve()==path and path.is_file() and root in path.parents and path.stat().st_size>0,'资源缺失或路径不安全 '+str(path))
 return path
def media_file(sid,name,archive,legacy):
 if sid==LEGACY and name in legacy:
  return path_in(ROOT,ROOT/name)
 require(re.fullmatch(r'(?:g[1-9]\d*\.mp4|g[1-9]\d*-r\d+[a-z]?\.gif)',name),'无效媒体名称 '+name)
 return path_in(archive/sid,archive/sid/name)
def validate(d,sid,folder=None,legacy=()):
 from key_review import compact,coach_ok
 def need(t,msg):require(t,loc+' '+msg)
 loc=cleanid(sid)
 need(d['version']==1 and d['id']==sid,'版本或编号错误')
 need(datetime.date.fromisoformat(d['date']).isoformat()==d['date'] and sid.startswith(d['date']),'日期不符')
 need(isinstance(d['title'],str) and 0<len(d['title'].strip())<=60,'标题错误')
 names=d['players'];need(len(names)>=4 and len(names)==len(set(names.values())),'至少四名球员，显示名不能相同')
 for pid,name in names.items():
  cleanid(pid);need(isinstance(name,str) and name.strip()==name and 0<len(name)<=22,'球员显示名错误')
 seen=set();used=set();medias=set();total=0
 need(len(d['games']),'没有场次')
 for n,g in enumerate(d['games'],1):
  loc=sid+' G'+str(n);teams=g['teams'];slots=sum(teams,[])
  need(len(teams)==2 and all(len(x)==2 for x in teams) and len(set(slots))==4 and set(slots)<=names.keys(),'双打双方须有四位不同球员')
  used.update(slots);need(g['near'] in (0,1),'近场未确认')
  need(type(g.get('hasAudio',False)) is bool,'原声音轨标记错误')
  need(g['rallies'] and g['duration']>0 and g['video'] not in medias,'无回合、时长或录像重复')
  lazy=g.get('gifOnDemand',False)
  need(type(lazy) is bool and g['video'].endswith('.mp4'),'无效的回放格式')
  medias.add(g['video']);prev=0;nos=set()
  for r in g['rallies']:
   loc=sid+' '+str(n)+'·'+str(r['no'])
   need(re.fullmatch(r'\d{1,5}[A-Z]?',str(r['no'])) and str(r['no']) not in nos,'回合号重复或非法')
   nos.add(str(r['no']));total+=1
   need(cleanid(r['id']) not in seen,'回合标识重复');seen.add(r['id'])
   if lazy:
    need(r['gif']==r['id']+'.gif','导出文件名不匹配')
   else:
    need(r['gif'] not in medias,'动图重复');medias.add(r['gif'])
   need(prev<=r['start']<r['end']<=g['duration']+.12,'剪辑范围错误或重叠');prev=r['end']
   need(r['start']<=r['on']<=r['off']<=r['end'],'发球或死球范围错误')
   need(isinstance(r['tags'],list) and isinstance(r['focus'],str) and r['focus'].strip(),'缺少整球标签或标题')
   need(all(isinstance(v,list) for v in r['teamTags']),'组合标签格式错误')
   need(set(r['people'])==set(slots) and len(r['pairs'])==len(r['teamTags'])==2,'个人或组合缺失')
   need(r['winner'] in (0,1,None) and r['finish'] in ('出界','未过网','落地未接','其他违例','结束待核'),'得分或结束方式不合法')
   es=r['events'];need(es and es[0]['role']=='发球','缺发球')
   last=r['start'];team=None
   for e in es:
    need(e['who'] in slots or (e.get('q') and e['who'] is None),'触球不属于本场球员')
    need(type(e['q']) is bool and e['path'] and isinstance(e['path'],list) and e['tech'] and e['role'] and e['area'],'缺少击球信息')
    need('likelyTouch' not in e or (e['q'] and type(e['likelyTouch']) is bool),'仅疑似触球可用布尔值标记是否计入估算')
    need(last<=e['t']<=r['end'],'击球不在片段内');last=e['t']
    side=None if e['q'] else slots.index(e['who'])//2
    need(side is None or side!=team,'相邻两拍同一方');team=side
   for p,a in r['people'].items():
    need(a['state'] in ('H','E','N','Q') and (a['state']=='H')==any(not e['q'] and e['who']==p for e in es),'参与状态异常')
    need(isinstance(a['byShot'],list) and all(isinstance(a[f],list)for f in ('tags','plus','minus')),'个人点评缺失')
    if compact(g):need(not a['byShot'] and coach_ok(a.get('coach'),len(es)),'关键拍短评缺失')
    else:need(a['byShot'],'个人点评缺失')
    for b in a['byShot']:
     need(b['kind'] in ('hit','off','unclear','general') and isinstance(b['fields'],dict) and any(b['fields'].values()),'点评类型或内容错误')
     k=b.get('order')
     if k:
      need(1<=k<=len(es),'拍号越界')
      if b['kind']=='hit':need(es[k-1]['who']==p and not es[k-1]['q'],'击球点评归属错误')
 for who,v in d.get('profiles',{}).items():
  need(who in names and isinstance(v,dict)and all(isinstance(v[k],list)for k in ('drills','examples'))and all(isinstance(v['focus'][k],list)and isinstance(v[k],str)for k in ('good','risk')),'个人总结格式或归属错误')
 need(used==set(names),'存在未出场人员')
 if folder:
  for name in medias:media_file(sid,name,folder,legacy)
 return {'id':sid,'date':d['date'],'title':d['title'],'games':len(d['games']),'rallies':total,'players':names}
class Library:
 def __init__(self,archive=ARCHIVE,legacy=()):
  self.archive,self.legacy=archive,legacy
  self.cache={};self.lock=threading.RLock()
 def get(self,sid):
  cleanid(sid)
  p=path_in(self.archive,self.archive/sid/'session.json')
  with self.lock:
   st=p.stat();key=(st.st_ino,st.st_mtime_ns,st.st_size)
   if sid not in self.cache or key!=self.cache[sid][0]:
    d=read(p);summary=validate(d,sid,self.archive,self.legacy)
    summary['revision']=str(st.st_mtime_ns)+'-'+str(st.st_ino)+'-'+str(st.st_size)
    allowed={g['video']for g in d['games']}|{r['gif']for g in d['games'] if not g.get('gifOnDemand') for r in g['rallies']}
    self.cache[sid]=(key,summary,allowed)
   return self.cache[sid][1],p,self.cache[sid][2]
 def list(self):
  entries=[]
  for f in self.archive.glob('*/session.json'):
   try:entries.append(self.get(f.parent.name)[0])
   except (OSError,ValueError,TypeError,KeyError,IndexError,AttributeError):continue
  return sorted(entries,key=lambda a:(a['date'],a['id']),reverse=True)
 def resolve(self,rel):
  m=re.fullmatch(r'data/('+ID+r')\.json',rel)
  if m:return self.get(m[1])[1],'application/json; charset=utf-8'
  m=re.fullmatch(r'media/('+ID+r')/([^/]+)',rel)
  if m and m[2] in self.get(m[1])[2]:
   p=media_file(m[1],m[2],self.archive,self.legacy)
   return p,'video/mp4' if p.suffix=='.mp4' else 'image/gif'
