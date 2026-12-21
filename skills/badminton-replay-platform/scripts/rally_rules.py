"""Shared factual checks for the local replay library and Chinese worksheets."""
from collections import defaultdict

SERVES={'发短球','发后场','偷后场'}
MANUAL=frozenset(('漏接','主动失误','受迫失误'))
PASSES=('方向','深浅','同方前一拍','四人归属与配合','末拍与下一球')
STATES={'有依据','未出现','看不清','不适用'}
def written(v):
    return isinstance(v,str) and v.strip() not in {'','未检查','待填写','待填','?','-','…','同上','待核','填本场依据','未解决','待裁决','未裁决','未完成','通过','已核','OK'}

def shot_rules(shots,need):
    for i,e in enumerate(shots):
        tech=e['tech']
        need(tech=='技术待核' or ((tech in SERVES)==(i==0)),f'第{i+1}拍 发球与击球技术冲突')
        if i<2:need(not set(e['path'])&{'变线','重复落点'},f'第{i+1}拍 没有同方前一次击球')

def outcomes(shots,manual,winner,finish,sides,need):
    """Resolve factual outcomes only from confirmed facts, plus one optional miss."""
    shot_rules(shots,need)
    return contact_outcomes(shots,manual,winner,finish,sides,need)

def contact_outcomes(shots,manual,winner,finish,sides,need):
    """Apply the same finish and attribution checks to an independent touch sequence."""
    result={p:[] for p in sides}
    last=shots[-1]
    end=last['who']
    known=not last['q'] and end in sides
    owners=[p for p,items in manual.items() if items]
    need(len(owners)<=1,'同次失误责任不清时不分摊到个人')
    for p,items in manual.items():
        need(p in sides and isinstance(items,list) and len(set(items))==len(items)
             and set(items)<=MANUAL,'末拍只填主动失误、受迫失误、漏接')
        if not items or p not in sides:continue
        need(not {'主动失误','受迫失误'}<=set(items),'主动失误和受迫失误互斥')
        need(winner is not None and winner!=sides[p],p+' 失误须有明确失分方')
        if '漏接' in items:
            need(known and sides[end]!=sides[p] and finish=='落地未接',p+' 漏接须有对方末拍、落地未接和明确分工')
            if len(shots)==1 and last.get('reliable',True):result[p].append('接发失误')
        else:
            need(known and end==p and finish!='落地未接',p+' 失误需本人末拍或确认漏接')
        result[p].extend(items)
    if known and winner is not None:
        if finish in ('落地未接','未过网','出界'):
            need((sides[end]==winner)==(finish=='落地未接'),'末拍与得分方或结束方式冲突，先核实结局')
        if sides[end]==winner:
            if finish=='落地未接':result[end].append('直接得分')
        else:
            if finish in ('未过网','出界'):
                result[end].append('下网' if finish=='未过网' else '出界')
            if finish in ('未过网','出界','其他违例') and len(shots)==1 and last.get('reliable',True):
                result[end].append('发球失误')
            if len(shots)==2 and last.get('reliable',True) and not any(e['q'] for e in shots) and (
                    finish in ('未过网','出界') or (finish=='结束待核' and manual.get(end))):
                result[end].append('接发失误')
    return {p:sorted(ts) for p,ts in result.items()}

def action_rules(shots,personal,winner,finish,sides,need,archived=False):
    if archived:
        # Retain the checks used to validate legacy annotations without regenerating them.
        shot_rules(shots,need)
        return legacy_rules(shots,personal,winner,finish,sides,need)
    expected=outcomes(shots,{p:[t for t in ts if t in MANUAL] for p,ts in personal.items()},winner,finish,sides,need)
    for p,tags in expected.items():
        need(sorted(personal.get(p,[]))==tags,p+' 末拍得失分标签与事实不符')

def legacy_rules(shots,personal,winner,finish,sides,need):
    last=shots[-1]
    end=last['who']
    certain=not last['q'] and end in sides
    for p,tags in personal.items():
        tags=set(tags)
        for tag,expected in [('下网','未过网'),('出界','出界'),('漏接','落地未接')]:
            if tag in tags:need(finish==expected,p+' '+tag+' 与结束方式冲突')
        if '发球失误' in tags:
            need(len(shots)==1 and certain and sides[p]!=winner,p+' 发球失误须为发球直接结束')
        if '接发失误' in tags:
            need((len(shots)==2 and certain and p==end and not shots[0]['q']) or
                 (len(shots)==1 and '漏接' in tags and certain and sides[p]!=sides[end]),p+' 接发失误需核实拍次和接发人')
        if '迫使对方失误' in tags:need(sides[p]==winner,p+' 迫使对方失误与得分方冲突')
        if set(tags)&{'下网','出界','发球失误'}:
            need(certain and end==p,p+' 结束动作需核实末拍本人')
        if '直接得分' in tags:
            need(certain and end==p and finish=='落地未接' and sides[p]==winner,p+' 直接得分与末拍或结果不符')
        if set(tags)&{'主动失误','受迫失误','漏接'}:
            need(winner is None or winner!=sides[p],p+' 失误归给了得分方')
        need(len(set(tags)&{'主动失误','受迫失误','原因待核'})<=1,p+' 失误原因互斥')
    if not certain or winner is None or sides[end]==winner:
        return
    required=set()
    if finish in ('出界','未过网'):
        required.add('出界' if finish=='出界' else '下网')
        if not any(e['q'] for e in shots) and len(shots)<=2:
            required.add('发球失误' if len(shots)==1 else '接发失误')
    if len(shots)==1 and finish=='其他违例' and sides[end]!=winner:
        required.add('发球失误')
    for tag in sorted(required-set(personal[end])):
        need(False,end+' 末拍结果漏标 '+tag)

def differences(first,second):
    """Compare the same ordinal and the same actor. Do not compare free-form wording."""
    diff={}
    def add(key,a,b):
        if a!=b:diff[key]=[a,b]
    for k in ('winner','finish'):
        add(k,first[k],second[k])
    a,b=first['events'],second['events']
    add('触球记录数',len(a),len(b))
    for i in range(max(len(a),len(b))):
        prefix=f'第{i+1}拍 '
        if i>=min(len(a),len(b)):
            add(prefix+'记录',a[i] if i<len(a) else None,b[i] if i<len(b) else None)
            continue
        x,y=a[i],b[i]
        for k in ('who','q','reliable','likelyTouch','tech','path','area','height','press'):
            add(prefix+k,x.get(k),y.get(k))
        for p in sorted(set(x['marks'])|set(y['marks'])):
            add(prefix+p+' 标签',x['marks'].get(p,[]),y['marks'].get(p,[]))
    return diff

def worksheet_snapshot(row,people,teams):
    s=row['整球']
    ev=[]
    for a in row['逐拍']:
        ev.append(dict(who=a['人'],q=a['触球']=='疑似',tech=a['技术'],path=sorted(a['球路']),
                       area=a['击球区'],reliable=a['拍序可靠']=='是',height=a['触球高度'],press=a['下压'],
                       likelyTouch=a.get('计入估算') if a['触球']=='疑似' else None,
                       marks=defaultdict(list)))
    for p in people:
        for j,t,_ in row['个人'][p].get('明细',[]):
            ev[j-1]['marks'][p].append(t)
    for e in ev:
        for tags in e['marks'].values():tags.sort()
    return dict(events=ev,winner=s['得分方'],finish=s['结束方式'])
