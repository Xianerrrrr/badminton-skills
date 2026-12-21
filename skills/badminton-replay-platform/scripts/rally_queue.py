#!/usr/bin/env python3
"""按场给出下一批任务，检查本地交付，生成合并文件。不会启动代理或发布。"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
sys.dont_write_bytecode=True
from rally_review import PEOPLE, TEAMS, VERSION, BOOK, check, text
from rally_rules import PASSES, differences, worksheet_snapshot, written

def read(path):
    return json.loads(path.read_text(encoding='utf-8'))
def dump(obj):
    return json.dumps(obj,ensure_ascii=False,indent=2)
def insist(value, reason):
    if not value:
        raise ValueError(reason)
def valid_ids(ids):
    return isinstance(ids,list) and all(isinstance(x,str) and re.fullmatch(r'[0-9]+[A-Za-z]?',x) for x in ids) and len(ids)==len(set(ids))
def validate_manifest(m):
    insist(m['版本']==VERSION, '清单版本不符')
    people=m['名单']
    insist(set(people)==set(PEOPLE) and all(map(text,people.values())) and len(set(people.values()))==4,'用四个唯一姓名或代号填写名单')
    games=m['场次']
    insist(games and valid_ids([g['场'] for g in games]),'场号不合法或重复')
    for g in games:
        ids=g['回合']
        skip=g['排除']
        insist(text(g['录像']) and text(g['站位']) and valid_ids(ids) and valid_ids(list(skip)) and not set(ids)&set(skip) and all(map(text,skip.values())) and (ids or skip),g['场']+' 场清单异常')
def fingerprint(m,g,files):
    h=sha256()
    for b in [BOOK.read_bytes(),BOOK.with_name('rally-review.md').read_bytes(),BOOK.with_name('rally-dispatch.md').read_bytes(),Path(__file__).read_bytes(),Path(__file__).with_name('rally_review.py').read_bytes(),dump([m['版本'],m['名单'],g]).encode()]+files:
        h.update(len(b).to_bytes(8,'big'))
        h.update(b)
    return h.hexdigest()
def inspect(base,m,g):
    n=g['场']
    folder=base/('G'+n)
    ids=g['回合']
    paths={i:folder/'初审'/(i+'.json') for i in ids}
    extra=sorted(p.stem for p in (folder/'初审').glob('*.json') if p.stem not in paths)
    pending,issues,risks,rows,refs,files=[],{}, {}, [],{},[]
    def flag(i,msg):
        risks.setdefault(i,[]).append(msg)
    for j,i in enumerate(ids):
        file=paths[i]
        if not file.is_file():
            pending.append(i)
            continue
        try:
            b=file.read_bytes()
            row=json.loads(b.decode('utf-8'))
            files.append(b)
            result=check(row)
            insist((row['场'],row['回合'])==(n,i),'场号或回合错位')
            if result['问题']:
                issues[i]=result['问题']
                continue
            s=row['整球']
            nxt=s['参考下一回合']
            if nxt:
                insist(j+1<len(ids) and ids[j+1]==nxt,'发球核验只能指向清单内同场相邻下一球')
                refs[i]=nxt
                flag(i,'下一球发球推断，检查有无漏球、重发或剪辑')
            if s['结束方式'] in ('出界','未过网','结束待核','其他违例') or s['得分方']=='结果待核' or s['结论来源']!='画面':
                flag(i,'复查末拍、结果和责任')
            for w in result['复查提示']:
                flag(i,w)
            for a in row['逐拍']:
                if a['触球']=='疑似' or a['人'] not in PEOPLE or a['技术']=='技术待核' or a['拍序可靠']=='否':
                    flag(i,'触拍、归属、顺序或技术存疑')
                    break
            if j%10==0:
                flag(i,'按顺序每十球抽一球')
            rows.append({'原记录':row,'派生':result})
        except (ValueError,KeyError,TypeError,AttributeError,IndexError) as exc:
            issues[i]=[str(exc)]
    key='G'+n
    state={'任务':key,'场':n,'总回合':len(ids),'初审有效':len(rows),'缺失':pending,'退回':issues,'多余编号':extra}
    if pending or issues or extra:
        state['阶段']='初审或返工'
        return state,[]
    records={item['原记录']['回合']:item['原记录'] for item in rows}
    for i in g.get('加查',[]):
        insist(i in ids,'加查编号不在本场正式回合中')
        flag(i,'指定复核')
    for j,i in enumerate(ids):
        if i[-1].isalpha():
            for neighbor in ids[max(0,j-1):j+2]:
                flag(neighbor,'补录球和相邻边界')
        flag(i,'全量复核')
    for i,nxt in refs.items():
        a=records[nxt]['逐拍'][0]
        winner=records[i]['整球']['得分方']
        if a['触球']!='确认' or a['人'] not in PEOPLE or a['拍序可靠']!='是' or a['技术'] not in ('发短球','偷后场','发后场') or winner not in ('结果待核',a['人'][0]+'队得分'):
            issues[i]=['下一球发球依据不足或与结论冲突。不能据此定分，保留冲突说明。']
    if issues:
        state['阶段']='初审或返工'
        return state,[]
    files.extend([Path(__file__).with_name('rally_rules.py').read_bytes(),BOOK.with_name('quality-control.md').read_bytes()])
    blind=folder/'盲审'
    missing=[i for i in ids if not (blind/(i+'.json')).is_file()]
    extra=sorted(p.stem for p in blind.glob('*.json') if p.stem not in ids)
    state.update({'阶段':'独立复核','盲审待交':missing,'盲审多余':extra,'必查':risks,'排除项':g['排除']})
    if missing or extra:
        return state,[]
    delta={}
    for i in ids:
        try:
            raw=(blind/(i+'.json')).read_bytes()
            b=json.loads(raw)
            insist((b['场'],b['回合'])==(n,i),'盲审编号错位')
            checked=check(b)
            insist(not checked['问题'],'盲审需补查 '+str(checked['问题']))
            for w in checked['复查提示']:flag(i,'盲审 '+w)
            files.append(raw)
            a1,a2=(worksheet_snapshot(row,PEOPLE,TEAMS) for row in (records[i],b))
            for field,values in differences(a1,a2).items():delta[i+' '+field]=values
        except (OSError,ValueError,TypeError,KeyError,AttributeError) as exc:
            state['盲审退回']={i:str(exc)}
            return state,[]
    code=fingerprint(m,g,files)
    state.update({'指纹':code,'逐项差异':delta})
    qa=folder/'复核.json'
    if not qa.exists():
        return state,[]
    try:
        r=read(qa)
        insist(r['方式'] in ('独立复核','同人二看') and (r['方式']=='同人二看')==(r['主审'].strip()==r['复核人'].strip()),'复核方式和人员不符')
        insist(r['方式']!='同人二看' or written(r.get('二看原因')),'同人二看需说明原因')
        insist(r['指纹']==code,'初审或规则已更新，核对差异并重新签收')
        insist(text(r['主审']) and text(r['复核人']),'需记录主审及复核人')
        insist(not g.get('要求独立',False) or r['方式']=='独立复核','本场要求独立复核')
        insist(valid_ids(list(r['复看'])) and set(risks)<=set(r['复看'])<=set(ids) and all(map(text,r['复看'].values())),'缺少必查回合复看依据或存在未知编号')
        insist(set(r['排除复查'])==set(g['排除']) and all(map(text,r['排除复查'].values())),'排除片段未复查')
        insist(isinstance(r['分歧'],dict) and set(r['分歧'])<=set(ids),'分歧记录有未知编号')
        if r['分歧']:
            state.update({'阶段':'主任务裁决','分歧':r['分歧']})
            return state,[]
        insist(set(r.get('逐项裁决',{}))==set(delta) and all(map(written,r['逐项裁决'].values())),'缺少逐项裁决')
        insist(set(r.get('五项复核',{}))==set(PASSES) and all(map(written,r['五项复核'].values())),'五项复核缺失')
        insist(written(r['整场核对']),'缺少整场边界和一致性结论')
        state.update({'阶段':'已验收','复核方式':'同人二看' if r['主审']==r['复核人'] else '独立复核'})
        return state,[{'清单':g,'复核':r,'记录':rows}]
    except (ValueError,KeyError,TypeError,AttributeError) as exc:
        state['复核缺项']=str(exc)
        return state,[]

def run(manifest,slots=3,busy=()):
    m=read(manifest)
    validate_manifest(m)
    states,merged=[],[]
    for g in m['场次']:
        state,pack=inspect(manifest.parent,m,g)
        states.append(state)
        merged.extend(pack)
    insist(len(busy)==len(set(busy)) and set(busy)<={s['任务'] for s in states},'在跑任务编号错误或重复')
    insist(0<=len(busy)<=slots,'并发额度不足')
    ready=[s for s in states if s['任务'] not in busy and s['阶段'] in ('初审或返工','独立复核')]
    ready.sort(key=lambda s:(s['阶段']!='初审或返工',-len(s['缺失'])-len(s['退回'])))
    return {'可合并':not busy and len(merged)==len(states),'建议派发':[s['任务']+' '+s['阶段'] for s in ready[:slots-len(busy)]],'各场':states}, {'版本':VERSION,'名单':m['名单'],'场次':merged}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('manifest',type=Path)
    ap.add_argument('--slots',type=int,default=3,help='本次可用的子任务总并发，含已在跑的任务')
    ap.add_argument('--busy',nargs='*',default=[])
    ap.add_argument('--merge',type=Path,help='全部通过后写入新的合并文件')
    args=ap.parse_args()
    status,data=run(args.manifest,args.slots,args.busy)
    print(dump(status))
    if args.merge:
        insist(status['可合并'],'仍有未验收任务或运行中的任务')
        with args.merge.open('x',encoding='utf-8') as f:
            f.write(dump(data)+'\n')

if __name__=='__main__':
    try:
        main()
    except (OSError,ValueError,TypeError,KeyError,AttributeError) as e:
        sys.exit('检查失败　'+str(e))
