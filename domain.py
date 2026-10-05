"""Scoring rules. No UI state is trusted by these functions."""
import json, math
from decimal import Decimal, ROUND_HALF_UP
from collections import defaultdict, Counter
from pathlib import Path

DEPARTMENTS = ['行政管理部','对外交流部','国际融合部','内聚发展部','品牌拓展部']
POSITIONS = ['干事','部长','顾问团']
RUBRICS = json.loads(Path(__file__).with_name('rubrics.json').read_text(encoding='utf-8'))
GRADES = ['A','B+','B-','F','P']
ACTIVITY_FIELDS = [
    {'id':'completion','label':'工作完成度','hint':'工作难度、工作质量与截止时间'},
    {'id':'attitude','label':'工作态度','hint':'出勤率、参与度、责任感与积极性'},
    {'id':'ability','label':'工作能力','hint':'创新能力、合作能力与组织能力'},
    {'id':'relationship','label':'人际交往能力','hint':'为人处事与处理分歧的能力'},
]
MENTOR_FIELDS = [{'id':'overall','label':'综合评价','hint':'结合贡献程度、工作质量、截止时间、积极性、责任心、创新、合作、承压和组织能力综合评价。'}]

class Problem(Exception):
    def __init__(self,message,status=400): self.message,self.status=message,status

def require(condition,message,status=400):
    if not condition: raise Problem(message,status)

def number(value,low,high,label,integer=False):
    require(not isinstance(value,bool),f'{label}须填写有效数字')
    try: n=float(value)
    except (ValueError,TypeError): raise Problem(f'{label}须填写数字')
    require(math.isfinite(n) and low<=n<=high,f'{label}须在 {low} 至 {high} 之间')
    require(not integer or n.is_integer(),f'{label}须为整数')
    return int(n) if integer else n

def task_fields(task,target):
    if task['kind']=='activity_mentor': return MENTOR_FIELDS
    if task['kind']=='activity_peer': return ACTIVITY_FIELDS
    return RUBRICS[target['department'] if task['kind']=='minister' else 'peer']['fields']

def validate_answers(task,answers,users,complete):
    require(isinstance(answers,dict),'评分格式不正确')
    targets=json.loads(task['target_ids'])
    require(set(answers)<=set(targets),'评分中包含不属于本任务的成员')
    if complete: require(set(answers)==set(targets),'请完成全部成员的评价')
    clean={}
    for uid,value in answers.items():
        require(uid!=task['assignee_id'],'不可给自己评分')
        require(isinstance(value,dict),'评价格式不正确')
        fields=task_fields(task,users[uid]); scores=value.get('scores',{})
        require(isinstance(scores,dict) and set(scores)<={f['id'] for f in fields},'评分指标不正确')
        if complete: require(set(scores)=={f['id'] for f in fields},f'请补全 {users[uid]["name"]} 的评分')
        normalized={}
        for field in fields:
            raw=scores.get(field['id'])
            if raw is None or raw=='':
                if complete: raise Problem(f'请填写 {users[uid]["name"]} 的{field["label"]}')
                continue
            if task['kind'].startswith('activity'):
                allowed=GRADES if task['kind']=='activity_peer' else GRADES[:-1]
                require(raw in allowed,'等级必须从规定选项中选择')
                normalized[field['id']]=raw
            else:
                normalized[field['id']]=number(raw,0,field['max'],field['label'])
        comment=str(value.get('comment','')).strip()
        require(len(comment)<=2000,'每人的文字评价不能超过2000字')
        if complete and 'F' in normalized.values(): require(comment,'评为 F 时必须说明具体原因')
        clean[uid]={'scores':normalized,'comment':comment}
    return clean

def round_score(value):
    return float(Decimal(str(value)).quantize(Decimal('.0001'),rounding=ROUND_HALF_UP))

def volunteer_points(count): return 0 if count==0 else 1 if count==1 else 3 if count==2 else 5

def choose_awards(rows):
    """One to three per represented department; ties affecting selection are all included."""
    ordered=sorted(rows,key=lambda x:(-x['total'],x['name'],x['user_id']))
    chosen=set(); by_dept=defaultdict(list)
    for row in ordered: by_dept[row['department']].append(row)
    for dept,group in by_dept.items():
        top=group[0]['total']
        chosen.update(r['user_id'] for r in group if r['total']==top)
    for score in sorted({r['total'] for r in ordered},reverse=True):
        if len(chosen)>=10: break
        counts=Counter(r['department'] for r in ordered if r['user_id'] in chosen)
        candidates=[r for r in ordered if r['total']==score and r['user_id'] not in chosen and counts[r['department']]<3]
        chosen.update(r['user_id'] for r in candidates)
    for row in rows:
        row['rank']=1+sum(r['total']>row['total'] for r in rows)
        row['award']=row['user_id'] in chosen
    return rows

def compute(db,year):
    users=[dict(r) for r in db.execute('SELECT * FROM users WHERE year_id=?',(year['id'],))]
    officers=[u for u in users if u['position']=='干事']; user_map={u['id']:u for u in users}
    terms=[dict(r) for r in db.execute('SELECT * FROM terms WHERE year_id=? ORDER BY rowid',(year['id'],))]
    tasks=[dict(r) for r in db.execute('SELECT * FROM tasks WHERE year_id=?',(year['id'],))]
    blockers=[]
    if not officers: blockers.append('尚未录入本学年干事')
    if not terms or any(t['weight'] is None for t in terms): blockers.append('请设置两学期的年终权重')
    elif abs(sum(t['weight'] for t in terms)-100)>.0001: blockers.append('两学期权重之和必须为100%')
    pending=sum(t['status']!='submitted' for t in tasks)
    if pending: blockers.append(f'还有 {pending} 份评价任务未提交')
    pending_vol=db.execute("SELECT count(*) FROM volunteers WHERE year_id=? AND status='pending'",(year['id'],)).fetchone()[0]
    if pending_vol: blockers.append(f'还有 {pending_vol} 份志愿者申报待审批')
    pending_meet=db.execute('SELECT count(*) FROM meetings WHERE year_id=? AND reviewed=0',(year['id'],)).fetchone()[0]
    if pending_meet: blockers.append(f'还有 {pending_meet} 份会记待核实')
    pending_projects=db.execute("SELECT count(*) FROM project_requests WHERE year_id=? AND status='pending'",(year['id'],)).fetchone()[0]
    if pending_projects: blockers.append(f'还有 {pending_projects} 份项目完成申请待审核')
    term_results={}; summaries=[]
    for term in terms:
        issues=[]
        if not term['dispatched']: issues.append('期末任务尚未发布')
        evaluations=defaultdict(lambda: {'minister':[],'peer':[],'feedback':[]})
        for t in tasks:
            if t['term_id']!=term['id'] or t['status']!='submitted' or t['kind'] not in ('minister','peer'): continue
            for uid,a in json.loads(t['answers']).items():
                total=sum(Decimal(str(v)) for v in a['scores'].values())
                maximum=RUBRICS[user_map[uid]['department'] if t['kind']=='minister' else 'peer']['max']
                evaluations[uid][t['kind']].append(total/Decimal(maximum))
                if a.get('comment'): evaluations[uid]['feedback'].append({'source':'部长 / 顾问评价' if t['kind']=='minister' else '部门同伴评价','text':a['comment']})
        metrics={r['user_id']:dict(r) for r in db.execute('SELECT * FROM metrics WHERE term_id=?',(term['id'],))}
        cleared=defaultdict(set)
        for record in db.execute('SELECT user_id,module FROM cleared_modules WHERE term_id=?',(term['id'],)):
            cleared[record['user_id']].add(record['module'])
        maximum=max([metrics.get(u['id'],{}).get('receptions',0) for u in officers],default=0)
        rows=[]
        for u in officers:
            uid=u['id']; ev=evaluations[uid]; metric=metrics.get(uid,{})
            errors=[]
            module_names={'reception':'校园接待','meeting':'周例会','training':'内培出勤','volunteer':'志愿者'}
            errors.extend(module_names[m]+'已清理，待重新核实' for m in sorted(cleared[uid]))
            expected_min=sum(x['department']==u['department'] and x['position'] in ('部长','顾问团') for x in users)
            expected_peer=sum(x['department']==u['department'] and x['position']=='干事' and x['id']!=uid for x in users)
            if not expected_min or len(ev['minister'])!=expected_min: errors.append('部长 / 顾问评分未齐')
            if not expected_peer or len(ev['peer'])!=expected_peer: errors.append('部门互评未齐（每部门需至少2名干事）')
            if not metric.get('confirmed') or metric.get('attendance') is None: errors.append('接待、例会出勤及内培记录未确认')
            recorder=db.execute('SELECT count(*) FROM meetings WHERE term_id=? AND recorder_id=? AND reviewed=1',(term['id'],uid)).fetchone()[0]
            vol=db.execute("SELECT count(*) FROM volunteers WHERE term_id=? AND user_id=? AND status='approved'",(term['id'],uid)).fetchone()[0]
            minister=Decimal(30)*sum(ev['minister'])/len(ev['minister']) if ev['minister'] else None
            peer=Decimal(25)*sum(ev['peer'])/len(ev['peer']) if ev['peer'] else None
            reception=Decimal(20)*Decimal(metric.get('receptions',0))/Decimal(maximum) if maximum else Decimal(0)
            attendance=metric.get('attendance')
            meeting=Decimal(str(attendance))+Decimal(2 if recorder else 0) if attendance is not None else None
            training=max(0,10-5*metric.get('training_late',0)-10*metric.get('training_absent',0))
            parts={'minister':round_score(minister) if minister is not None else None,'peer':round_score(peer) if peer is not None else None,
                   'reception':round_score(reception),'meeting':round_score(meeting) if meeting is not None else None,'training':training,'volunteer':volunteer_points(vol)}
            for module in cleared[uid]: parts[module]=None
            exact_total=minister+peer+reception+meeting+Decimal(training+volunteer_points(vol)) if not errors else None
            row={'user_id':uid,'name':u['name'],'department':u['department'],'parts':parts,'total':round_score(exact_total) if exact_total is not None else None,
                 'errors':errors,'receptions':metric.get('receptions',0),'volunteer_count':vol,'recorded_meetings':recorder,'feedback':ev['feedback']}
            rows.append(row)
            if errors: issues.append(f'{u["name"]}：'+ '、'.join(errors))
        term_results[term['id']]={r['user_id']:r for r in rows}
        summaries.append({'id':term['id'],'name':term['name'],'weight':term['weight'],'rows':rows,'issues':issues,'max_receptions':maximum})
        blockers += [f'{term["name"]}：{e}' for e in issues]
    annual=[]
    valid_weights=terms and all(t['weight'] is not None for t in terms) and abs(sum(t['weight'] for t in terms)-100)<.0001
    for u in officers:
        details=[{'term':t['name'],'weight':t['weight'],**term_results[t['id']][u['id']]} for t in terms]
        if valid_weights and all(d['total'] is not None for d in details):
            total=sum(Decimal(str(d['total']))*Decimal(str(d['weight']))/100 for d in details)
            annual.append({'user_id':u['id'],'name':u['name'],'department':u['department'],'total':round_score(total),'details':details})
    if not blockers: annual=choose_awards(annual)
    return {'ready':not blockers,'blockers':blockers,'terms':summaries,'annual':sorted(annual,key=lambda r:-r['total']),
            'progress':{'submitted':sum(t['status']=='submitted' for t in tasks),'total':len(tasks),'pending_volunteers':pending_vol,'pending_meetings':pending_meet,'pending_projects':pending_projects}}
