"""Deterministic checks. Flags ask the video reviewer for evidence, never decide a call."""
from catalog import *
from collections import Counter
import sys
RULES=ROOT/'双打逐回合评审'/'scripts'
sys.path.insert(0,str(RULES))
from rally_rules import action_rules
ZONE={'前场','中场','后场'}
anchored={'收拍及时','及时转防','回球过浅'}
book=read(WEB/'dictionary.json')
cat=book['cat']
def group(key):return set(sum(cat.get(key,{}).values(),[]))
# Only use these earlier categories to verify sealed archives.
legacy_team={'攻转守', '守转攻', '前后轮转', '抢球', '左右防守', '中路漏球', '前后转左右', '前后进攻', '前封后攻', '左右换位', '站位重叠', '左右转前后'}
legacy_rally={'攻防转换', '网前争夺', '发接发争夺', '前后调动', '平抽挡', '攻防对抗', '多拍拉吊', '左右调动'}
legacy_personal={'重心控制好', '冒高', '下网', '动作紧凑', '漏接', '直接得分', '到位', '主动让位', '协防到位', '收拍及时', '发球失误', '站位合理', '迫使对方失误', '封堵到位', '主动抢攻', '击球点靠后', '连续进攻', '原因待核', '收拍慢', '受迫失误', '出界', '拍头下垂', '落地稳定', '变线有效', '及时补位', '及时转防', '退防偏晚', '回球过浅', '接发失误', '主动失误', '下压有效'}
retired=frozenset(read(BASE/'retired-tags.json'))
def inspect_games(data,*,archived=False):
 allowed=group('outcome')
 if archived:allowed=allowed|retired-legacy_team-legacy_rally

 counts=Counter();alerts=[];errors=[]
 def check(v,why):
  if not v:errors.append(loc+' '+why)
 def flag(why):alerts.append({'at':loc,'reason':why})
 for n,g in enumerate(data['games'],1):
  side={p:i for i,a in enumerate(g['teams'])for p in a}
  rs=g['rallies']
  for j,r in enumerate(rs):
   loc=f"{n}·{r['no']}";es=r['events'];counts['rallies']+=1
   action_rules(es,{pid:a['tags'] for pid,a in r['people'].items()},r['winner'],r['finish'],side,check,archived=archived)
   if archived:
    check(set(r['tags'])<=legacy_rally,'历史整球标签')
    for team in r['teamTags']:check(set(team)<=legacy_team,'历史组合标签')
   else:
    check(not r['tags'] and not any(r['teamTags']),'停用的整球或组合标签')
   for pid,a in r['people'].items():
    counts['people']+=1
    check(set(a['tags'])<=allowed,'个人标签混入整球、单拍或双人标签')
    check(len(a['tags'])==len(set(a['tags'])),'同人同回合重复标签')
    targets=anchored.intersection(a['tags'])
    seen=set()
    for b in a['byShot']:
     at=b.get('order') or b.get('eventIndex')
     for kind,cue in b.get('cues',{}).items():
      cited=(legacy_personal if archived else allowed).intersection(cue.get('evidence',[])+[cue.get('label')])
      missing=cited-set(a['tags'])
      if missing and cue.get('field') in ('choice','target'):
       flag(pid+' 核对建议与实际表现 '+','.join(sorted(missing)))
      else:check(not missing,pid+' 逐拍依据未列入个人标签 '+','.join(sorted(missing)))
      tags=anchored.intersection(cited)
      if not tags:continue
      check(tags<=targets and all(('risk' if t=='回球过浅' else 'good')==kind for t in tags),pid+' 逐拍提示与个人标签不一致')
      if not isinstance(at,int) or not 1<=at<=len(es):
       flag(pid+' 核实对应拍次 '+','.join(sorted(tags)));continue
      seen.update(tags)
      e=es[at-1]
      if tags&{'收拍及时','回球过浅'}:
       check(e['who']==pid and not e['q'],pid+' 击后表现需核实本人触球')
      if '及时转防' in tags:
       check(not e['q'] and side.get(e['who'])==side[pid],pid+' 转防需对应本方起球或失去主动的拍次')
      if '回球过浅' in tags:
       check(1<at<len(es) and not es[at]['q'],pid+' 回球过浅需有明确的非发球回球和接球点')
    if targets-seen:flag(pid+' 逐拍补查 '+','.join(sorted(targets-seen)))
    for t in ['下网','出界','发球失误','接发失误','直接得分']:
     if t in a['tags']:
      if t=='接发失误' and len(es)==1 and '漏接' in a['tags']:
       check(r['finish']=='落地未接'and side[pid]!=side[es[0]['who']]and side[pid]!=r['winner'],'接发漏接归属')
       continue
      check(a['state']=='H','个人结果缺少触球 '+pid)
      if t in ['下网','出界']:check(r['finish']=={'下网':'未过网','出界':'出界'}[t],'个人结果与结束方式冲突')
      if t=='发球失误':check(es[0]['who']==pid and len(es)==1,'发球失误归属')
      if t=='接发失误':check(len(es)==2 and es[1]['who']==pid,'接发失误归属')
      if r['winner'] is not None:check((t=='直接得分')==(side[pid]==r['winner']),'个人得失分与得分方冲突')
    for b in a['byShot']:
     check(isinstance(b.get('fields'),dict)and any(b['fields'].values()),'空点评')
   uncertain=False
   for k,e in enumerate(es):
    loc=f"{n}·{r['no']}#{k+1}";terms=set(e['path']);uncertain|=e['q']
    counts['possible' if e['q']else 'confirmed']+=1
    expected='拍序待核' if uncertain else ['发球','接发球','第三拍','相持'][min(k,3)]
    check(e['role']==expected,'拍序错误')
    check(e['tech'] in group('stroke')|{'技术待核'}and e['area'] in ZONE|{'区域待核'},'击球技术或区域')
    check(terms<=group('path')|{'球路待核'}and len(terms)==len(e['path'])and (len(terms)==1 or '球路待核' not in terms),'球路名称')
    check(not {'直线','斜线'}<=terms and not {'变线','重复落点'}<=terms and len(ZONE&terms)<=1,'互斥球路')
    if e.get('effect'):check(e['effect'] in group('effect') and not e['q']and k+1<len(es)and not es[k+1]['q'],'下一拍效果无据')
    if e['q']:continue
    if k and not es[k-1]['q']:
     counts['adjacent']+=1
     check(side[e['who']]!=side[es[k-1]['who']],'相邻两拍归属')
    if k+1<len(es) and not es[k+1]['q']:
     z=es[k+1]['area']
     if z in ZONE and ZONE&terms and z not in terms:flag('去向与接球队员击球区不一致')
     if k and not terms&{'直线','斜线'}:counts['noDirection']+=1
    if terms&{'重复落点','变线'}:
     counts['comparison']+=1
     if k<2 or es[k-2]['q'] or es[k-1]['q']:flag('复看同方上一拍及中间触球')
     else:check(side[es[k-2]['who']]==side[e['who']],'同方比较对象不一致')
   loc=f"{n}·{r['no']}"
   if g.get('reviewFormat')=='key-v1' and (r.get('serveConflict') or r.get('serveReview',{}).get('via')=='结束方式和得分方'):
    flag('确认末拍与落点的独立证据，下一球发球权不能单独确定结束方式')
   last=es[-1]
   if not last['q']and r['winner'] is not None and r['finish']in ['未过网','出界','落地未接']:
    counts['endChecks']+=1
    if (side[last['who']]==r['winner'])!=(r['finish']=='落地未接'):flag('末拍与结果需对照')
   if j+1<len(rs) and r['winner'] is not None:
    server=rs[j+1]['events'][0]
    if not server['q']:
     counts['nextServe']+=1
     if side[server['who']]!=r['winner']:flag('与下一球发球方不同，检查断录或重发')
 return dict(counts=dict(counts),alerts=alerts,errors=errors)
if __name__=='__main__':
 data=read(ARCHIVE/LEGACY/'session.json')
 out=inspect_games(data,archived=True);put(BASE/'before/after-audit.json',out)
 print(out['counts'],Counter(a['reason']for a in out['alerts']),len(out['errors']),out['errors'][:8])
