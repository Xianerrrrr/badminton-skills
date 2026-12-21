"""Manual intake. The reviewer supplies visual judgments. No background watcher."""
import argparse, uuid, copy, hashlib, shutil, sys
from local_lock import exclusive
from catalog import *
from key_review import compact,FORMAT
from media import probe,digest,sample,standardize,sheets,check_audio
from audit import inspect_games,book
from quality import packet,snapshot,public_fields,compare_game,RULES,written
from rally_rules import PASSES
def review_rules():
 files=[BASE/f for f in ('audit.py','key_review.py','quality.py','intake.py','catalog.py','web/dictionary.json','retired-tags.json')]
 files+=[RULES/'rally_rules.py',*sorted((RULES.parent/'references').glob('*.md'))]
 return signature([p.read_text() for p in files])
def signature(data):
 return hashlib.sha256(json.dumps(data,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
def registry():
 pool={};seen=set(read(BASE/'legacy-sources.json').values())
 for p in ARCHIVE.glob('*/session.json'):
  s=read(p)
  for pid,name in s['players'].items():
   require(pid not in pool or pool[pid]==name,'同一球员有多个显示名')
   pool[pid]=name
  if (p.parent/'sources.sha.json').exists():seen.update(read(p.parent/'sources.sha.json'))
 return pool,seen
def scan(day,paths,title='双打',suffix=''):
 require(datetime.date.fromisoformat(day).isoformat()==day,'日期格式应为 YYYY-MM-DD')
 sid=cleanid(day+('-'+suffix if suffix else ''))
 dest=JOBS/sid;pool,seen=registry()
 require(not (ARCHIVE/sid).exists()and not dest.exists(),'本批已存在。续做原任务，或用 --suffix 区分同日另一批')
 files=set()
 for raw in paths:
  p=Path(raw).expanduser().resolve(strict=True)
  files.update(f.resolve() for f in (p.iterdir() if p.is_dir() else [p]) if f.is_file()and not f.name.startswith('.')and f.suffix.lower()in {'.mov','.qt','.mp4','.m4v','.mkv','.webm','.avi'})
 sources=[]
 for f in sorted(files):
  h=digest(f)
  if h in seen:print('跳过已收录或重复文件',f.name);continue
  seen.add(h);sources.append(dict(path=str(f),sha=h,**probe(f)))
 require(sources,'没有新增的可读录像')
 sources.sort(key=lambda m:(m['created'],m['path']))
 dest.mkdir(parents=True)
 put(dest/'sources.json',sources)
 put(dest/'lineup.json',dict(id=sid,date=day,title=title,known=pool,games=[dict(source=i,teams=[['',''],['','']],near=0,looks={})for i in range(1,len(sources)+1)]))
 previews(sid)
 print('等待选择人名',dest/'lineup.json');return sid
def previews(sid):
 d=JOBS/cleanid(sid)
 for i,m in enumerate(read(d/'sources.json'),1):
  for j,part in enumerate((.2,.54,.82),1):
   p=d/f'faces/g{i}-{j}.jpg'
   if not p.exists():sample(m,p,part)
def namemap(plan):
 pool,_=registry();out={}
 for g in plan['games']:
  names=sum(g['teams'],[])
  require(len(g['teams'])==2 and all(len(x)==2 for x in g['teams'])and len(set(names))==4 and type(g['near']) is int and g['near']in(0,1),'每场需分别确认双方两人')
  for name in names:
   require(isinstance(name,str)and name.strip()==name and 0<len(name)<=22 and not set(name)&set(',/<>\\\r\n\t'),'姓名未选完或格式不对。重名时请给出不同昵称')
   if name in out:continue
   found=[pid for pid,n in pool.items()if n==name]
   require(len(found)<2,'重名需区分昵称')
   out[name]=found[0]if found else 'p'+hashlib.sha256(name.encode()).hexdigest()[:15]
   require(pool.get(out[name],name)==name,'姓名冲突')
 return out
def shared_frames(src,dest,start,end,fps):
 """Both reviewers get exactly the same source frames. Do not cache judgments."""
 dest.mkdir(parents=True,exist_ok=True)
 with (dest/'.extract.lock').open('a') as lock:
  exclusive(lock)
  stat=src.stat()
  key=[src.name,stat.st_size,stat.st_mtime_ns,start,end,fps,digest(BASE/'media.py')]
  index=dest/'frames.json';cached=dest/'.source.json'
  if cached.is_file() and index.is_file():
   try:
    info=read(cached);frames=read(index)
    if (info['key']==key and frames and info['index']==digest(index)
        and all((dest/f).stat().st_size==info['sizes'][f]>0 for f in frames)):
     return len(frames)
   except (OSError,KeyError,ValueError,TypeError,AttributeError):pass
  with tempfile.TemporaryDirectory(dir=dest) as name:
   fresh=Path(name)
   n=sheets(src,fresh,start,end,fps)
   frames=read(fresh/'frames.json')
   for f in frames:(fresh/f).replace(dest/f)
   (fresh/'frames.json').replace(index)
   put(cached,dict(key=key,index=digest(index),sizes={f:(dest/f).stat().st_size for f in frames}))
   return n

def confirm(sid,make_sheets=True):
 folder=JOBS/cleanid(sid);plan=read(folder/'lineup.json');sources=read(folder/'sources.json')
 require(plan['id']==sid and not (ARCHIVE/sid).exists(),'记录已存在或标识变化')
 require(sorted(g['source']for g in plan['games'])==list(range(1,len(sources)+1)),'请检查视频顺序，禁止漏场或重复')
 index=namemap(plan)
 d=dict(version=1,id=sid,date=plan['date'],title=plan['title'],players={v:k for k,v in index.items()},games=[])
 for n,g in enumerate(plan['games'],1):
  meta=sources[g['source']-1]
  has_audio=bool(meta['audio'] if 'audio' in meta else probe(meta['path'])['audio'])
  d['games'].append(dict(video=f'g{n}.mp4',hasAudio=has_audio,duration=meta['duration'],teams=[[index[p] for p in team]for team in g['teams']],near=g['near'],looks={index[p]:desc for p,desc in g.get('looks',{}).items()}))
 private=folder/'confirmed.json'
 marker=folder/'coaching-v1.required'
 if marker.is_file() and marker.stat().st_size and compact(read(marker)):
  for g in d['games']:g['reviewFormat']=FORMAT
 require(not private.exists()or read(private)==d,'名单已锁定，不能用新名单覆盖在审内容')
 put(private,d)
 for n,(src,g)in enumerate(zip(plan['games'],d['games']),1):
  meta=sources[src['source']-1];out=folder/'stage'/sid/g['video']
  if not out.exists():
   require(digest(Path(meta['path']))==meta['sha'],'原片内容改变')
   standardize(meta,out)
  else:check_audio(out,g['hasAudio'])
  game=folder/f'g{n}.json'
  if not game.exists():put(game,dict(game=n,excluded=[],rallies=[]))
  contacts=folder/f'frames/g{n}/overview'
  if make_sheets:shared_frames(out,contacts,0,g['duration'],2)
 put(folder/'queue.json',[dict(game=n,participants=sum(g['teams'],[]),file=f'g{n}.json',overview=f'frames/g{n}/overview',audit=f'g{n}.qa.json')for n,g in enumerate(d['games'],1)])
 return d
def compile_game(game,doc,n,names):
 require(doc['game']==n and doc['rallies'],'未完成第 '+str(n)+' 场')
 require(written(doc.get('author')),'缺少主审标识 author，按 README.md 的逐拍复核要求补齐本场')
 require(all(isinstance(x,dict)and 0<=x['start']<x['end']<=game['duration'] and x['reason']for x in doc['excluded']),'排除片段缺依据')
 rs=game['rallies']=copy.deepcopy(doc['rallies']);ids=sum(game['teams'],[])
 for i,r in enumerate(rs):
  no=str(r.get('no',i+1)).zfill(2);r['no']=no
  require(re.fullmatch(r'\d{1,5}[A-Z]?',no),'回合号格式错误')
  key=f'g{n}-r'+no.lower()
  short=compact(game)
  facts=snapshot(r,game['teams'],key,compact=short)
  r.update(tags=[],teamTags=[[],[]],pairs=[None,None])
  for pid,ts in facts['outcomes'].items():r['people'][pid]['tags']=ts
  public_fields(r)
  r.update(id=key,gif=key+'.gif')
  a,b=r['on'],r['off'];es=r['events']
  require(r['focus'] and es and a<=es[0]['t']<=a+.25 and es[-1]['t']<=b<=game['duration'],'核对发球和死球 '+key)
  require(all(x['end']<=a or x['start']>=b for x in doc['excluded']),'排除片段与正赛重叠 '+key)
  left=0 if not i else (rs[i-1]['off']+a)/2
  right=game['duration']if i+1==len(rs)else(b+rs[i+1]['on'])/2
  r.update(start=round(max(0,a-2,left),3),end=round(min(b+2,right,game['duration']),3))
  require(r['start']<=a<b<=r['end'],'相邻回合重叠 '+key)
  q=False
  for j,e in enumerate(es):
   if e['q']:require(type(e.get('likelyTouch')) is bool,key+' 第'+str(j+1)+'个触球记录须判断是否计入估算')
   q|=e['q']
   e['role']='拍序待核' if q else ['发球','接发球','第三拍','相持'][min(j,3)]
  for p in ids:
   v=r['people'][p]
   hit={j for j,e in enumerate(es,1)if e['who']==p and not e['q']}
   maybe=any(e['who']==p and e['q']for e in es)
   v['state']='H'if hit else 'E' if maybe else 'Q' if v.get('state')=='Q'else 'N'
   v['plus'],v['minus']=([t for t in v['tags']if book['tags'].get(t,['','',''])[2]==tone] for tone in ['good','risk'])
   if short:
    v['byShot']=[]
    continue
   notes=v['byShot']
   require(notes and all(x['kind'] in ['hit','off','general','unclear'] for x in notes),'点评类型缺失')
   require(sorted(b['order'] for b in notes if b['kind']=='hit')==sorted(hit),'击球点评遗漏、重复或归属不符 '+key+' '+names[p])
   for note in notes:
    k=note.get('order')
    if k and 0<k<=len(es) and es[k-1]['role']=='拍序待核':
     note['eventIndex']=k
     note['order']=None
   for kind,fields in [('obs',('prep','quality')),('tip',('target','choice'))]:
    v[kind]=''.join(z['fields'].get(f,'')for z in notes for f in fields)
   require(v['obs'] and v['tip'],'缺观察或建议 '+key+' '+names[p])
  if 'infer' in r:
   via=r.pop('infer')
   require(i+1<len(rs) and via in ('得分方','结束方式和得分方','冲突'),'推断只可引用同场下一球')
   nex=rs[i+1];e=nex['events'][0];name=e['who']
   require(not e['q']and name in ids,'下一球发球人不清楚')
   no2=str(nex.get('no',i+2)).zfill(2)
   if via!='冲突':require(r['winner']==ids.index(name)//2,'推断与发球方冲突')
   r['serveConflict' if via=='冲突'else 'serveReview']=dict(id=f'g{n}-r'+no2.lower(),next=f'{n}·'+no2,server=names[name],via=via,end=r['finish'] if '结束'in via else '')
def request_review(sid,n):
 folder=JOBS/cleanid(sid);d=read(folder/'confirmed.json');doc=read(folder/f'g{n}.json')
 require(1<=n<=len(d['games']) and doc['game']==n and doc['rallies'],'本场尚无回合清单')
 g=d['games'][n-1];request=packet(g,doc,n)
 request['players']={p:d['players'][p] for p in sum(g['teams'],[])}
 request['id']=sid
 request['request']=signature(request)
 put(folder/f'g{n}.request.json',request)
 return request
def review(sid,n):
 folder=JOBS/cleanid(sid);d=read(folder/'confirmed.json');f=folder/f'g{n}.json'
 req=request_review(sid,n)
 doc=read(f);g=d['games'][n-1]
 require(packet(g,doc,n)==packet(g,req,n),'边界已变化，重新 review')
 compile_game(g,doc,n,d['players'])
 subset={**d,'players':{p:d['players'][p]for p in sum(g['teams'],[])},'games':[g]}
 validate(subset,sid)
 audit=inspect_games(subset)
 for a in audit['alerts']:a['at']=str(n)+a['at'][1:]
 path=folder/f'g{n}.blind.json'
 second=read(path) if path.exists() else None
 audit.update(game=n,blind='待独立复核',differences={})
 checkfile=folder/f'g{n}.check.json'
 if audit['errors']:put(checkfile,audit)
 require(not audit['errors'],str(audit['errors'][:5]))
 if second is not None:
  audit['differences']=compare_game(doc,second,g,req['request'])
  audit.update(blind=second['mode'],reviewer=second['reviewer'])
 audit['fingerprint']=signature([review_rules(),read(folder/'confirmed.json'),doc,second])
 put(checkfile,audit)
 if second is None:return g,audit
 target=folder/f'g{n}.qa.json'
 history=folder/'history'/f'g{n}'/audit['fingerprint']
 if not (history/'check.json').exists():
  put(history/'first.json',doc);put(history/'blind.json',second);put(history/'check.json',audit)
 if target.exists() and read(target).get('fingerprint')!=audit['fingerprint']:
  target=folder/f'g{n}.qa.next.json'
 if not target.exists() or read(target).get('fingerprint')!=audit['fingerprint']:
  put(target,dict(fingerprint=audit['fingerprint'],reviewer=second['reviewer'],mode=second['mode'],
      checked={r['no']:''for r in g['rallies']},passes=dict.fromkeys(PASSES,''),
      rulings=dict.fromkeys(audit['differences'],''),flags={a['at']+' '+a['reason']:''for a in audit['alerts']},
      exclusions=[''for x in doc['excluded']],summary=''))
 return g,audit
def publish(sid):
 folder=JOBS/cleanid(sid);stage=folder/'stage';dest=stage/sid
 d=read(folder/'confirmed.json');index=read(folder/'queue.json')
 require(not (ARCHIVE/sid).exists()and len(d['games'])==len(index),'已发布或队列不完整')
 for n in range(1,len(index)+1):
  g,audit=review(sid,n)
  require(audit['blind'] in ('独立','二看'),f'复核缺失 G{n}，请独立看录像后写 g{n}.blind.json')
  qa=read(folder/f'g{n}.qa.json')
  require(qa['fingerprint']==audit['fingerprint'] and qa['reviewer']==audit['reviewer'] and qa['mode']==audit['blind'] and written(qa['summary']),'复核缺失或已过期 G'+str(n))
  require(set(qa.get('passes',{}))==set(PASSES) and all(map(written,qa['passes'].values())),'五项复核缺失')
  require(set(qa.get('rulings',{}))==set(audit['differences']) and all(map(written,qa['rulings'].values())),'逐项裁决缺失')
  require(set(qa['checked'])=={r['no']for r in g['rallies']} and set(qa['flags'])=={a['at']+' '+a['reason']for a in audit['alerts']},'复核范围不完整')
  require(len(qa['exclusions'])==len(read(folder/f'g{n}.json')['excluded']) and all(map(written,[*qa['checked'].values(),*qa['flags'].values(),*qa['exclusions']])),'复看缺项')
  put(folder/'history'/f'g{n}'/audit['fingerprint']/'qa.json',qa)
  d['games'][n-1]=g
 profiles=folder/'profiles.json'
 if profiles.exists():
  d['profiles']=read(profiles)
  require(set(d['profiles'])==set(d['players']),'总结名单不全')
  for profile in d['profiles'].values():
   for tone in ('good','risk'):
    require(all(t in book['tags'] for t in profile['focus'][tone]),'个人总结含停用或未知标签')
 validate(d,sid)
 put(folder/'audit.json',inspect_games(d))
 # Only the authorized MP4 is published. The viewer exports individual rallies locally.
 for g in d['games']:
  check_audio(dest/g['video'],g['hasAudio'])
  g['gifOnDemand']=True
 summary=validate(d,sid,stage)
 put(dest/'session.json',d)
 hashes=[m['sha']for m in read(folder/'sources.json')]
 put(dest/'sources.sha.json',hashes)
 ARCHIVE.mkdir(parents=True,exist_ok=True)
 with (JOBS/'.publish.lock').open('a')as lock:
  exclusive(lock)
  pool,seen=registry()
  require(not set(hashes)&seen and not (ARCHIVE/sid).exists(),'本次有重复视频或已发布')
  require(all(pool.get(pid,name)==name and not any(v==name and k!=pid for k,v in pool.items())for pid,name in d['players'].items()),'姓名映射已变更')
  dest.rename(ARCHIVE/sid)
 put(folder/'published.json',summary)
 return summary
def main():
 cli=argparse.ArgumentParser(description=__doc__)
 sub=cli.add_subparsers(dest='action',required=True)
 s=sub.add_parser('scan');s.add_argument('--date',required=True);s.add_argument('--suffix',default='');s.add_argument('--title',default='双打');s.add_argument('paths',nargs='+')
 for action in ['previews','confirm','frames','request','review','publish']:
  s=sub.add_parser(action);s.add_argument('id')
  if action in ['frames','request','review']:s.add_argument('n',type=int)
  if action=='frames':
   s.add_argument('start',type=float);s.add_argument('end',type=float);s.add_argument('--fps',type=int,default=10)
 a=cli.parse_args()
 if a.action=='scan':return scan(a.date,a.paths,a.title,a.suffix)
 d=JOBS/cleanid(a.id)
 if a.action=='previews':previews(a.id)
 if a.action=='confirm':confirm(a.id);print(d/'queue.json')
 if a.action=='request':request_review(a.id,a.n);print(d/f'g{a.n}.request.json')
 if a.action=='review':
  report=review(a.id,a.n)[1]
  print(report['counts'],report['blind'],'分歧',len(report['differences']),'需复看',len(report['alerts']))
  if report['blind']=='待独立复核':print('仅初审，复核者只读原片和',d/f'g{a.n}.request.json')
 if a.action=='frames':
  name='g'+str(a.n);print(shared_frames(d/'stage'/a.id/(name+'.mp4'),d/'frames'/name/f'{a.start}-{a.end}-{a.fps}',a.start,a.end,a.fps))
 if a.action=='publish':print(publish(a.id))
if __name__=='__main__':main()
