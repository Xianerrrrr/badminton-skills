"""Checks for new reviews only. No private observations are served by the viewer."""
import key_review as key
from audit import RULES, book, group, cat, retired
from catalog import require
from rally_rules import MANUAL, STATES, outcomes, differences, written

INDIVIDUAL=group('outcome')
HEIGHT={'低于网带','网带附近','高点','其他','待核'}
def packet(game,doc,n):
    """An independent reviewer gets locations and identities, never an answer key."""
    return dict(**({'reviewFormat':key.FORMAT} if key.compact(game) else {}),game=n,video=game['video'],teams=game['teams'],near=game['near'],looks=game.get('looks',{}),
                rallies=[dict(no=str(r.get('no',i)).zfill(2),on=r['on'],off=r['off'])
                         for i,r in enumerate(doc['rallies'],1)],
                excluded=[dict(start=v['start'],end=v['end']) for v in doc['excluded']])

def snapshot(row,teams,loc,blind=False,compact=False):
    def need(ok,msg):require(ok,loc+' '+msg)
    def tags(seq,allowed,why):
        need(isinstance(seq,list) and len(seq)==len(set(seq)) and set(seq)<=allowed,why)
        return sorted(seq)
    side={p:i for i,a in enumerate(teams) for p in a}
    people=row.get('people',{})
    if not blind or people:need(set(people)==set(side),'四人记录缺失或串场')
    need(written(row.get('basis')),'缺整球结局或待核依据')
    es=row['events']
    need(isinstance(es,list) and es and es[0]['q'] is False,'缺确认发球')
    if compact:
        need(type(row['winner']) is int or row['winner'] is None,'得分方必须是队号或 null')
        need(written(row.get('focus')),'缺本球转折短标题')
        need(set(row)<={'no','on','off','basis','focus','events','people','winner','finish','infer'},'请勿另录逐拍点评或标签')
        need(all(isinstance(a,dict) and set(a)=={'coach'} and key.coach_ok(a['coach'],len(es))
                 for a in people.values()),'每人只交一个关键拍和对应短评')
        need(len({a['coach']['point'].strip() for a in people.values()})==4,'四人短评请分别核对本人机会')
        need('infer' not in row or row['infer'] in ('得分方','结束方式和得分方','冲突'),'推断字段有误')
        times=[e['t'] for e in es]
        need(all(type(t) in (int,float) for t in times) and row['on']<=times[0]<=row['on']+.25 and
             times[-1]<=row['off'] and all(a<b for a,b in zip(times,times[1:])),'触球时间或边界有误')
    result={'winner':row['winner'],'finish':row['finish'],'events':[]}
    need(row.get('tags',[])==[] and row.get('teamTags',[[],[]])==[[],[]] and row.get('pairs',[None,None])==[None,None],'不再填写回合战术和组合标签')
    need(row['winner'] in (0,1,None) and row['finish'] in cat['rally']['结束方式'],'得分或结局不合法')
    for j,e in enumerate(es,1):
        prefix=f'第{j}拍 '
        q=e['q']
        need(type(q) is bool and (e['who'] in side or (q and e['who'] is None)),prefix+'触球人或状态错误')
        need((type(e.get('likelyTouch')) is bool if q else 'likelyTouch' not in e),prefix+'疑似触球须单独判断是否计入估算')
        need(e.get('height') in HEIGHT and e.get('press') in ('是','否','待核'),prefix+'未核对触球高度和下压')
        need(e['tech'] in group('stroke')|{'技术待核'} and e['area'] in {'前场','中场','后场','区域待核'},prefix+'技术或触点不合法')
        path=tags(e['path'],group('path')|{'球路待核'},prefix+'球路名称')
        need(path and not {'直线','斜线'}<=set(path) and not {'变线','重复落点'}<=set(path)
             and len({'前场','中场','后场'}&set(path))<=1 and ('球路待核' not in path or len(path)==1),prefix+'球路缺失或互斥')
        obs=e.get('observations',{})
        if compact:
            need(set(e)<={'who','t','q','tech','area','height','press','path','likelyTouch','marks'},prefix+'只记录共享事实')
            if j>1 and not q and not es[j-2]['q']:
                need(side[e['who']]!=side[es[j-2]['who']],prefix+'相邻两拍同队')
        else:
            need(set(obs)==set(side) and all(written(x) and x not in STATES for x in obs.values()),prefix+'四人逐拍观察不全，遮挡须说明原因')
        marks=e.get('marks',{})
        need(isinstance(marks,dict) and set(marks)<=set(side),prefix+'个人表现归属错误')
        f={k:e[k] for k in ('who','q','tech','area','height','press')}
        f.update(path=path,marks={})
        if q:f['likelyTouch']=e['likelyTouch']
        need(e.get('pairMarks',[[],[]])==[[],[]],prefix+'组合标签已停用')
        for p,ts in marks.items():
            ts=tags(ts,MANUAL,prefix+p+' 个人表现标签只允许主动失误、受迫失误、漏接')
            if ts:
                need(j==len(es),prefix+'失误只记末拍')
                f['marks'][p]=ts
        result['events'].append(f)
    assigned=outcomes(es,result['events'][-1]['marks'],row['winner'],row['finish'],side,need)
    result['outcomes']=assigned
    for p,a in people.items():
        need(not a.get('checks'),p+' 已停用逐人打标检查表')
        if 'tags' in a:
            need(tags(a['tags'],INDIVIDUAL,p+' 个人标签非法或重复')==assigned[p],p+' 无需重复填写个人标签，按末拍生成')
        if compact or blind:continue
        for b in a['byShot']:
            for tone,cue in b.get('cues',{}).items():
                terms=set(cue.get('evidence',[])+[cue.get('label')])
                need(not terms.intersection(retired),p+' 点评引用已停用标签')
                cited=INDIVIDUAL.intersection(terms)
                if not cited:continue
                k=b.get('order') or b.get('eventIndex')
                need(k==len(es) and cited<=set(assigned[p]),p+' 点评依据与末拍事实不符')
                need(all(book['tags'][t][2] in ('',tone) for t in cited),p+' 优缺点与标签方向冲突')
    return result

def public_fields(row):
    """Derive effects from the next adjacent, reliable opponent contact. Keep evidence private."""
    row.pop('basis')
    for p in row['people'].values():
        for k in ('checks','limit'):p.pop(k,None)
    es=row['events']
    uncertain=False
    for j,e in enumerate(es):
        uncertain|=e['q']
        effect=None
        if not uncertain and j+1<len(es) and not es[j+1]['q']:
            nxt=es[j+1]
            if nxt['height']=='低于网带':effect='对手低点接球'
            elif nxt['height']=='高点' and nxt['press']=='是':effect='对手高点下压'
        require(not e.get('effect') or e['effect']==effect,'下一拍效果与相邻触球不符')
        if effect:e['effect']=effect
        for k in ('observations','marks','pairMarks','height','press'):e.pop(k,None)

def compare_game(doc,second,game,request_hash):
    require(written(doc.get('author')),'缺主审标识')
    require(second.get('game')==doc['game'] and second.get('request')==request_hash,'盲审场次、名单或回合边界已变，请重核')
    mode=second.get('mode')
    who=second.get('reviewer')
    require(written(who) and mode in ('独立','二看') and (mode=='独立')==(who.strip()!=doc['author'].strip()),'主审、复核人或复核方式不符')
    if mode=='二看':require(not doc.get('independentOnly') and written(second.get('reason')),'本场要求独立复核，或缺少二看原因')
    short=key.compact(game)
    if short:require(mode=='独立','新批次需独立复核')
    rows=second['rallies']
    require(set(rows)=={r['no'] for r in game['rallies']},'独立复看编号不完整')
    delta={}
    for r,raw in zip(game['rallies'],doc['rallies']):
        k=r['no']
        a=snapshot(raw,game['teams'],k,compact=short)
        if short:
            b=key.blind_snapshot(rows[k],game['teams'],k+' 复核')
            issues=key.compare(a,b)
        else:
            b=snapshot(rows[k],game['teams'],k+' 复核',True)
            issues=differences(a,b)
        for field,values in issues.items():delta[k+' '+field]=values
    return delta
