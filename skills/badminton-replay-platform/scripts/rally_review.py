#!/usr/bin/env python3
"""单球记录模板和结构检查。只读本地文件，不分析视频。Python 3.9+。"""
import argparse
import json
import re
import sys
from pathlib import Path
from rally_rules import MANUAL, outcomes, worksheet_snapshot, written

ROOT = Path(__file__).resolve().parents[1]
PEOPLE = ('甲一', '甲二', '乙一', '乙二')
TEAMS = ('甲队', '乙队')
OPEN = '未检查'
SKIP = ('未出现', '看不清', '不适用')
STATES = ('有依据',) + SKIP
VERSION = '1.2'
BOOK = ROOT / 'references/rally-tags.md'

def vocabulary():
    result = {}
    for line in BOOK.read_text(encoding='utf-8').splitlines():
        if line.startswith('## '):
            key = line.split(' · ')[-1]
            result[key] = {}
        elif line.startswith('### '):
            group = line[4:]
        elif line.startswith('- **'):
            word = line.split('**')[1]
            if word in result[key]:
                raise ValueError('同类重名标签 ' + word)
            result[key][word] = group
    if sum(map(len, result.values())) != 60 or len(set().union(*result.values())) != 59:
        raise ValueError('标签字典数量有变，请同步核对版本和校验规则')
    return result

T = vocabulary()
EXTRA = {'挡杀':'接杀','点杀':'杀球','偷后场':'发后场'}
POINT = {t for t,g in T['rally'].items() if g=='回合结果'}
END = {t for t,g in T['rally'].items() if g=='结束方式'}
ZONES = {'前场','中场','后场','区域待核'}
def text(x):
    return isinstance(x,str) and x.strip() not in ('',OPEN,'-','?')

def blank(n=1, game='', rid=''):
    if n < 1:
        raise ValueError('拍数至少为 1')
    return {'版本':VERSION,'场':game,'回合':rid,'录像定位':'',
            '整球':{'分析':'','得分方':OPEN,'结束方式':OPEN,'结论来源':OPEN,
                  '依据':'','参考下一回合':''},
            '逐拍':[{'序':i+1,'触球':OPEN,'计入估算':'不适用','人':OPEN,'拍序可靠':OPEN,'击球区':OPEN,
                   '技术':OPEN,'球路':[],'触球高度':OPEN,'下压':OPEN,
                   '观察':dict.fromkeys(PEOPLE,OPEN)} for i in range(n)],
            '个人':{p:{'明细':[],
                     '做得好':'','待改进':'','建议':'','证据限制':''} for p in PEOPLE}}

def validate(row):
    errors, warnings, effects, facts = [], [], [], []
    need = lambda ok,msg: None if ok else errors.append(msg)
    for k in ('场','回合','录像定位'):
        need(text(row.get(k)),k+'未填写')
    need(row.get('版本')==VERSION,'版本不符')
    s, shots, players = row['整球'],row['逐拍'],row['个人']
    need(set(players)==set(PEOPLE),'必须覆盖四人')
    need(text(s.get('分析')) and text(s.get('依据')),'缺少整球分析或结论依据')
    need(s['得分方'] in POINT and s['结束方式'] in END,'得分方或结束方式未核')
    need(s['结论来源'] in ('画面','推断','混合','待核'),'结论来源未核')
    need(s['结论来源']!='待核' or (s['得分方']=='结果待核' and s['结束方式']=='结束待核'),'来源待核不能给出明确结论')
    if s.get('参考下一回合'):
        need(s['参考下一回合']!=row['回合'] and s['结论来源'] in ('推断','混合'),'参考下一球须注明推断且不可引用本球')
    need(not {'甲队','乙队','对抗与变化'}.intersection(s),'不再填写双人和回合战术标签')
    need(bool(shots),'缺少逐拍记录')
    confirmed=0
    for i,a in enumerate(shots,1):
        prefix=f'第{i}拍 '
        p,tech,path=a['人'],a['技术'],a['球路']
        need(a['序']==i,prefix+'缺号或重号')
        need(a['触球'] in ('确认','疑似'),prefix+'触球状态未核')
        need(p in PEOPLE+('甲队待核','乙队待核','击球人待核'),prefix+'球员不明时请用待核值')
        need(a['拍序可靠'] in ('是','否'),prefix+'顺序未核')
        need(a['击球区'] in ZONES,prefix+'击球区未核')
        need(tech in T['stroke'] or tech=='技术待核',prefix+'技术未核')
        need(isinstance(path,list) and path and all(t in T['path'] or t=='球路待核' for t in path),prefix+'球路未核')
        need(len(set(path)&ZONES)<=1 and not {'直线','斜线'}<=set(path) and ('球路待核' not in path or len(path)==1),prefix+'球路相互冲突')
        need(a['触球高度'] in ('低于网带','网带附近','高点','其他','待核') and a['下压'] in ('是','否','待核'),prefix+'触球高度或下压未查')
        need(set(a['观察'])==set(PEOPLE) and all(written(x) and x!='看不清' for x in a['观察'].values()),prefix+'缺少击球或无球观察，遮挡须写原因')
        if tech!='技术待核':
            need((T['stroke'].get(tech)=='发球')==(i==1),prefix+'技术与发球顺序冲突')
        if a['触球']=='疑似':
            need(a.get('计入估算') in ('是','否'),prefix+'疑似触球需要判断是否计入估算')
            need(a['拍序可靠']=='否',prefix+'疑似接触只能标记次序，不能确认拍序角色')
        if p in PEOPLE and a['触球']=='确认':
            need(a['观察'].get(p) not in SKIP,prefix+'确认触球需要可见依据')
        if a['触球']=='确认':
            confirmed+=1
        certain=a['触球']=='确认' and p in PEOPLE
        reliable=a['拍序可靠']=='是'
        role=('发球','接发球','第三拍')[i-1] if i<=3 else '相持'
        if reliable:
            need(all(x['触球']=='确认' and x['拍序可靠']=='是' for x in shots[:i-1]),prefix+'前序存疑，不能硬推拍序')
        terms=([role] if reliable else [])+[tech]+([EXTRA[tech]] if tech in EXTRA else [])+path
        facts.append({'序':i,'人':p,'可计入个人':certain,'实际标签':terms if certain else []})
        if not certain:
            continue
        if i==len(shots):
            effects.append([i,p,'不适用' if s['结束方式']!='结束待核' else '待核'])
            continue
        b=shots[i]
        q=b['人']
        if b['触球']!='确认' or q not in PEOPLE or q[0]==p[0] or b['拍序可靠']!='是':
            effects.append([i,p,'待核'])
            if q in PEOPLE and q[0]==p[0] and b['触球']=='确认' and b['拍序可靠']=='是':
                errors.append(prefix+'连续同队触球，复查漏拍、违例或拍序')
            continue
        h=b['触球高度']
        effect='未出现'
        if h=='低于网带':
            effect='对手低点接球'
        elif h=='高点' and b['下压']=='是':
            effect='对手高点下压'
        elif h=='待核' or (h=='高点' and b['下压']=='待核'):
            effect='待核'
        effects.append([i,p,effect])
    derived={}
    for p in PEOPLE:
        person=players[p]
        need('检查' not in person,p+' 已停用逐人打标检查表')
        need(any(written(person.get(k)) for k in ('做得好','待改进','证据限制')),p+'缺点评或证据限制')
        need(written(person.get('建议')) or written(person.get('证据限制')),p+'需说明建议或证据限制')
        for j,tag,why in person.get('明细',[]):
            need(j==len(shots) and tag in MANUAL and written(why),p+' 只在末拍记录失误性质或漏接并说明依据')
    if shots and not errors:
        snap=worksheet_snapshot(row,PEOPLE,TEAMS)
        winner=s['得分方'][0] if s['得分方']!='结果待核' else None
        sides={p:p[0] for p in PEOPLE}
        derived=outcomes(snap['events'],snap['events'][-1]['marks'],winner,s['结束方式'],sides,need)
    if s['参考下一回合']:
        need(text(s['参考下一回合']) and s['得分方']!='结果待核','参考下一球仅填写用于推断得分的可靠编号')
    participation={}
    for p in PEOPLE:
        if any(a['人']==p and a['触球']=='确认' for a in shots):
            participation[p]='明确出拍'
        elif any(a['人']==p for a in shots):
            participation[p]='可能出拍'
        elif any(a['人'] in (p[0]+'队待核','击球人待核') for a in shots):
            participation[p]='触球待核'
        else:
            participation[p]='无球为主'
    def bucket(n):
        return '1–3 拍' if n<=3 else '4–7 拍' if n<=7 else '8 拍以上'
    unsure=[a for a in shots if a['触球']=='疑似']
    estimate=confirmed+sum(a.get('计入估算')=='是' for a in unsure)
    ready=estimate>0 and all(a.get('计入估算') in ('是','否') for a in unsure)
    need(estimate>0,'展示拍数至少包含发球一拍')
    return {'问题':errors,'复查提示':warnings,'确认拍数':confirmed,'可能拍数上限':len(shots),
            '展示拍数':estimate if ready else None,'拍数为估计':bool(unsure),
            '回合长度':bucket(estimate) if ready else None,
            '得失分':derived,'逐拍':facts,'效果':effects,'参与':participation}

def check(row):
    try:
        return validate(row)
    except (TypeError,ValueError,KeyError,AttributeError,IndexError) as exc:
        return {'问题':['格式或必填项错误 '+str(exc)],'复查提示':[]}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    cmd=ap.add_subparsers(dest='cmd',required=True)
    t=cmd.add_parser('template')
    t.add_argument('count',type=int)
    t.add_argument('--game',default='')
    t.add_argument('--id',default='')
    c=cmd.add_parser('check')
    c.add_argument('file',type=Path)
    a=ap.parse_args()
    if a.cmd=='template':
        data=blank(a.count,a.game,a.id)
    else:
        data=check(json.loads(a.file.read_text(encoding='utf-8')))
    print(json.dumps(data,ensure_ascii=False,indent=2))
    return int(bool(data.get('问题')))

if __name__=='__main__':
    sys.exit(main())
