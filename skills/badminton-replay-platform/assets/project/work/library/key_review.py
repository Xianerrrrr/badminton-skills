"""Small per-rally input for new reviews. The independent job never opens a primary draft."""
import json
import sys
import math
from catalog import JOBS, ARCHIVE, cleanid, put, read, require

FORMAT = 'key-v1'
MODES = ('改进','保持','受限')

def compact(game):
    return game.get('reviewFormat') == FORMAT

def coach_ok(c, count):
    return (isinstance(c,dict) and set(c)=={'eventIndex','mode','point'} and
            type(c['eventIndex']) is int and 1<=c['eventIndex']<=count and c['mode'] in MODES and
            isinstance(c['point'],str) and c['point'].strip() not in
            ('','无','?','-','？','看不清','待核','同上','不适用','未检查','待填写','待填','未出现','无机会','保持','改进','受限','通过','OK'))

def actor(code,ids):
    def who(n):
        require(type(n) is int and 1<=n<=4,'球员序号须为1到4')
        return ids[n-1]
    if type(code) is int:
        return dict(who=who(code),q=False)
    require(isinstance(code,list) and len(code)==2 and type(code[1]) is bool,'疑似触球用 [球员序号或null,是否倾向计拍]')
    return dict(who=None if code[0] is None else who(code[0]),q=True,likelyTouch=code[1])

def unpack(raw,ids,blind):
    allowed={'winner','finish','basis','fault'} | ({'touches','key'} if blind else {'shots','tips','focus','infer'})
    require(isinstance(raw,dict) and not raw.keys()-allowed,'请检查提交字段')
    r={k:raw[k] for k in ('winner','finish','basis')}
    fault=raw.get('fault',[])
    require(isinstance(fault,list) and (not fault or (len(fault)>1 and type(fault[0]) is int)),'失误填[球员序号,标签...]或省略')
    if blind:
        require(isinstance(raw['touches'],list) and raw['touches'],'缺独立触球顺序')
        r.update(key=raw['key'],touches=[actor(x,ids) for x in raw['touches']])
        events=r['touches']
    else:
        events=[]
        require(isinstance(raw['shots'],list) and raw['shots'],'缺逐拍事实')
        for t,num,tech,area,path,height,press in raw['shots']:
            require(type(t) in (float,int) and math.isfinite(t) and isinstance(path,str),'检查击球秒数和空格分隔的球路')
            events.append(dict(actor(num,ids),t=t,tech=tech,area=area,path=path.split(),height=height,press=press))
        require(isinstance(raw['tips'],list) and len(raw['tips'])==4,'四人各交一条重点意见')
        people={}
        for p,(index,mode,point) in zip(ids,raw['tips']):
            people[p]=dict(coach=dict(eventIndex=index,mode=mode,point=point))
        r.update(focus=raw['focus'],events=events,people=people)
        if 'infer' in raw:r['infer']=raw['infer']
    if fault:events[-1]['marks']={actor(fault[0],ids)['who']:fault[1:]}
    return r

def blind_snapshot(r,teams,loc):
    from rally_rules import written,MANUAL,contact_outcomes
    from audit import cat
    def need(ok,msg):require(ok,loc+' '+msg)
    side={p:i for i,a in enumerate(teams) for p in a}
    need(set(r)=={'winner','finish','basis','key','touches'},'盲审仅交关键判断')
    need((r['winner'] is None or type(r['winner']) is int and r['winner'] in (0,1))
         and r['finish'] in cat['rally']['结束方式'],'结局不合法')
    seq=r['touches']
    need(isinstance(seq,list) and seq and type(r['key']) is int and 1<=r['key']<=len(seq)
         and written(r['basis']) and r['basis'].strip() not in ('无','看不清','不适用','未出现'),'缺关键拍、依据或具体限制')
    contacts=[]
    for i,e in enumerate(seq):
        q=e['q']
        need(type(q) is bool and (i or not q) and (e['who'] in side or (q and e['who'] is None)),'触球人或发球存疑')
        expected={'who','q'}|({'likelyTouch'} if q else set())
        if q:need(type(e['likelyTouch']) is bool,'需明确疑似触球计拍倾向')
        if i==len(seq)-1:expected.add('marks')
        need(set(e)<=expected,'盲审不重录逐拍分析，责任只记末拍')
        if i and not q and not seq[i-1]['q']:
            need(side[seq[i-1]['who']]!=side[e['who']],'相邻两拍同队')
        contacts.append(dict(e,marks={}))
    last=seq[-1]
    marks=last.get('marks',{})
    need(isinstance(marks,dict) and len(marks)<=1,'失误归属不清')
    for p,labels in marks.items():
        need(p in side and type(labels) is list and labels and len(labels)==len(set(labels))
             and set(labels)<=MANUAL and not {'主动失误','受迫失误'}<=set(labels),'失误标签无效')
        contacts[-1]['marks'][p]=sorted(labels)
    # Validate responsibility with the canonical rules. A blind review has no
    # independent stroke or path labels, so don't compare any of those fields.
    contact_outcomes(contacts, contacts[-1]['marks'], r['winner'], r['finish'], side, need)
    return dict(winner=r['winner'],finish=r['finish'],events=contacts)

def compare(first,second):
    from rally_rules import differences
    projected=[{k:v for k,v in e.items() if k in ('who','q','likelyTouch','marks')} for e in first['events']]
    return differences(dict(first,events=projected),second)

def submit(sid,n,role,author,rows,version):
    from intake import signature,packet
    from quality import snapshot
    root=JOBS/cleanid(sid)
    require(root.resolve()==root and not (ARCHIVE/sid).exists() and not (root/'published.json').exists(),'只允许未发布草稿')
    require(role in ('primary','blind') and author.strip() and type(n) is int and n>=1,'角色、署名或场号缺失')
    req=read(root/f'g{n}.request.json')
    require(req['request']==version==signature({k:v for k,v in req.items() if k!='request'})
            and compact(req) and req['id']==sid and req['game']==n,'清单变更，重新派工')
    blind=role=='blind'
    path=root/(f'g{n}.blind.json' if blind else f'g{n}.json')
    doc=read(path) if path.exists() else {}
    teams=req['teams']
    ids=sum(teams,[])
    keys={a['no']:a for a in req['rallies']}
    require(isinstance(rows,dict) and rows and rows.keys()<=keys.keys(),'回合号与清单不符')
    if blind:
        if not doc:doc=dict(game=n,request=version,mode='独立',reviewer=author,rallies={})
        require(doc['request']==version and doc['reviewer']==author and doc['game']==n and doc['mode']=='独立','保留原盲审，请核对来源')
        dest=doc['rallies']
    else:
        require(doc['game']==n and packet(req,doc,n)==packet(req,req,n) and doc.get('author',author)==author,'先核对初审清单、署名')
        doc.update(author=author,independentOnly=True)
        dest={str(r.get('no',j)).zfill(2):r for j,r in enumerate(doc['rallies'],1)}
    for k,raw in rows.items():
        parsed=unpack(raw,ids,blind)
        if blind:
            blind_snapshot(parsed,teams,k)
        else:
            parsed.update(keys[k])
            snapshot(parsed,teams,k,compact=True)
        if k in dest and (blind or dest[k].get('events')) and dest[k]!=parsed:
            try:
                if blind:blind_snapshot(dest[k],teams,k)
                else:snapshot(dest[k],teams,k,compact=True)
            except (KeyError,ValueError,TypeError,AttributeError,IndexError):pass
            else:raise ValueError(k+' 已交有效记录，修订由主任务保留原稿后处理')
        dest[k]=parsed
    if not blind:doc['rallies']=[dest[k] for k in keys]
    put(path,doc)
    print(role,'已校验并交卷',','.join(rows))

def unique(items):
    obj=dict(items)
    require(len(obj)==len(items),'字段或回合号重复')
    return obj

if __name__=='__main__':
    sid,n,role,author,version=sys.argv[1:]
    submit(sid,int(n),role,author,json.load(sys.stdin,object_pairs_hook=unique),version)
