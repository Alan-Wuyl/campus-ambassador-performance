"""Administrator-only XLSX exports. Rows are generated from the current roster."""
import io,json
from collections import defaultdict,Counter
from openpyxl import Workbook
from openpyxl.styles import Font,PatternFill,Alignment,Border,Side
from openpyxl.utils import get_column_letter
from domain import RUBRICS,GRADES,task_fields,compute,require

def safe(value):
    if isinstance(value,str) and value.startswith(('=','+','-','@')): return "'"+value
    return value

def sheet(wb,title,headers,rows):
    ws=wb.create_sheet(title[:31]); ws.sheet_view.showGridLines=False
    ws.append([title]); ws.append(headers)
    for row in rows: ws.append([safe(x) for x in row])
    ws.freeze_panes='C3'; ws.auto_filter.ref=f'A2:{get_column_letter(len(headers))}{max(2,ws.max_row)}'
    for cell in ws[1]: cell.font=Font(name='Microsoft YaHei',size=16,bold=True,color='214E8C')
    for cell in ws[2]:
        cell.fill=PatternFill('solid',fgColor='214E8C'); cell.font=Font(name='Microsoft YaHei',color='FFFFFF',bold=True,size=11)
        cell.alignment=Alignment(vertical='center',wrap_text=True)
    ws.row_dimensions[1].height=32; ws.row_dimensions[2].height=32
    for r in range(3,ws.max_row+1):
        ws.row_dimensions[r].height=32
        for cell in ws[r]:
            cell.font=Font(name='Microsoft YaHei',size=11)
            cell.alignment=Alignment(vertical='center',wrap_text=True)
            if r%2: cell.fill=PatternFill('solid',fgColor='F2F6FC')
            if isinstance(cell.value,float): cell.number_format='0.0000'
    for i,header in enumerate(headers,1):
        ws.column_dimensions[get_column_letter(i)].width=45 if any(s in header for s in ('评价','说明','原因','指标','内容')) else 20
    ws.print_options.horizontalCentered=True
    ws.sheet_properties.pageSetUpPr.fitToPage=True
    ws.page_setup.orientation='landscape'; ws.page_setup.paperSize=ws.PAPERSIZE_A4; ws.page_setup.fitToWidth=1; ws.page_setup.fitToHeight=0
    ws.print_title_rows='1:2'
    return ws

def make_export(db,kind,year,args):
    wb=Workbook(); wb.remove(wb.active)
    if kind=='archive':
        rows=db.execute('SELECT year_name,name,final_score FROM archives ORDER BY year_name DESC,final_score DESC').fetchall()
        sheet(wb,'历届成绩',['学年','姓名','最终分数'],[list(r) for r in rows]); name='历届干事最终成绩.xlsx'
    else:
        require(year,'当前没有学年',409)
        members={r['id']:dict(r) for r in db.execute('SELECT * FROM users WHERE year_id=?',(year['id'],))}
        tasks=[dict(r) for r in db.execute('SELECT * FROM tasks WHERE year_id=? ORDER BY rowid',(year['id'],))]
        terms={r['id']:r['name'] for r in db.execute('SELECT * FROM terms WHERE year_id=?',(year['id'],))}
        if kind=='roster':
            sheet(wb,'年度名单',['姓名','NetID','学号','部门','身份','绩效权限','已注册'],
                  [[u['name'],u['email_prefix'],u['student_id'],u['department'],u['position'],'绩效负责人' if u['role']=='manager' else '普通成员','是' if u['password_hash'] else '否'] for u in members.values()])
        elif kind=='reference':
            counts=defaultdict(Counter)
            for t in tasks:
                if not t['kind'].startswith('activity') or t['status']!='submitted': continue
                for uid,a in json.loads(t['answers']).items(): counts[(t['term_id'],uid,t['batch_id'],t['title'])].update(a['scores'].values())
            rows=[[terms[term],members[uid]['department'],members[uid]['name'],title,*[value[g] for g in GRADES]] for (term,uid,batch,title),value in counts.items()]
            sheet(wb,'部长打分参考表',['学期','部门','姓名','项目','A','B+','B-','F','P（不了解）'],rows)
            scored={k[1] for k in counts}
            sheet(wb,'尚无项目记录',['部门','姓名'],[[u['department'],u['name']] for u in members.values() if u['position']=='干事' and u['id'] not in scored])
        elif kind=='evaluations':
            groups=defaultdict(list)
            for t in tasks:
                if t['status']!='submitted': continue
                for uid,a in json.loads(t['answers']).items():
                    target=members[uid]; fields=task_fields(t,target)
                    for f in fields:
                        groups[t['kind']].append([terms[t['term_id']],t['title'],members[t['assignee_id']]['name'],target['name'],target['department'],f['label'],a['scores'].get(f['id']),f.get('max',''),a['comment']])
            names={'activity_peer':'项目组干事互评','activity_mentor':'项目组mentor评价','minister':'部长顾问评分','peer':'部门干事互评'}
            for k,name in names.items(): sheet(wb,name,['学期','项目或任务','评价人','评价对象','部门','指标','等级或分数','指标满分','文字评价'],groups[k])
        elif kind=='tasks':
            sheet(wb,'任务进度',['学期','任务','填写人','状态','截止日期','提交时间'],[[terms[t['term_id']],t['title'],members[t['assignee_id']]['name'],{'pending':'待填写','draft':'草稿','submitted':'已提交'}[t['status']],t['due_at'],t['submitted_at']] for t in tasks])
        elif kind=='feedback':
            scores=compute(db,year)
            for term in scores['terms']:
                sheet(wb,term['name']+'分数反馈',['姓名','部门','部长（30）','互评（25）','接待（20）','例会（10）','内培（10）','志愿（5）','学期总分','缺失信息'],
                    [[r['name'],r['department'],*[r['parts'][k] for k in ('minister','peer','reception','meeting','training','volunteer')],r['total'],'；'.join(r['errors'])] for r in term['rows']])
                sheet(wb,term['name']+'文字反馈',['姓名','评价来源','文字评价'],[[r['name'],f['source'],f['text']] for r in term['rows'] for f in r['feedback']])
            sheet(wb,'年终成绩',['姓名','部门','最终分数','排名','十佳大使','计算状态'],[[r['name'],r['department'],r['total'],r.get('rank'),('是' if r.get('award') else '否') if scores['ready'] else '待资料齐全后确定','完整' if scores['ready'] else '预览'] for r in scores['annual']])
        else: require(False,'未知导出类型',404)
        name=year['name']+'-'+{'roster':'年度名单','reference':'部长打分参考表','evaluations':'评价汇总','tasks':'任务进度','feedback':'干事Feedback'}[kind]+'.xlsx'
    stream=io.BytesIO(); wb.save(stream); stream.seek(0); return stream,name
