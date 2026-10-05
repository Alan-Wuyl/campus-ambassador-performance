import sys,unittest,tempfile,json,io
from contextlib import closing
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import create_app
from domain import choose_awards,volunteer_points,RUBRICS

class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.app=create_app(self.temp.name,test=True)
        self.owner=self.app.test_client()
        self.password='Campus-test-2026!'
        key=(Path(self.temp.name)/'setup-key.txt').read_text()
        self.send(self.owner,'/api/setup',{'key':key,'name':'测试创始者','email_prefix':'founder.test','student_id':'TEST-OWNER','password':self.password})
        self.send(self.owner,'/api/years',{'name':'自动测试学年'})
        self.roster=[]
        for idx,dept in enumerate(['行政管理部','对外交流部']):
            for pos,n in [('部长',0),('顾问团',1),('干事',2),('干事',3)]:
                self.roster.append({'name':f'虚拟{idx}{n}','email_prefix':f'test{idx}{n}','student_id':f'TEST-{idx}{n}','department':dept,'position':pos})
        result=self.send(self.owner,'/api/members',{'members':self.roster})
        self.invites={r['student_id']:r for r in result['invitations']}
        self.clients={}
        for member in self.roster:
            c=self.app.test_client(); inv=self.invites[member['student_id']]
            self.send(c,'/api/register',{**member,'invite':inv['invite'],'password':self.password})
            self.clients[inv['id']]=c
        self.state=self.owner.get('/api/state').json
        self.users=self.state['members'];self.terms=self.state['terms']
        self.officers=[u for u in self.users if u['position']=='干事']
        self.ministers=[u for u in self.users if u['position']=='部长']
    def tearDown(self): self.temp.cleanup()
    def send(self,client,url,payload=None,status=200):
        r=client.post(url,json=payload or {},headers={'X-Campus-Request':'1'})
        self.assertEqual(r.status_code,status,(url,r.status_code,r.json))
        return r.json
    def configure(self,open_at=None):
        self.send(self.owner,'/api/settings',{'email_domain':'nottingham.edu.cn','require_invite':True,'terms':[{'id':t['id'],'weight':50,'open_at':open_at,'due_at':None} for t in self.terms]})
    def fill_task(self,client,tid,ratio=.8,submit=True):
        task=client.get('/api/tasks/'+tid).json
        answers={u['id']:{'scores':{f['id']:(f['max']*ratio if 'max' in f else 'A') for f in u['fields']},'comment':'测试反馈'} for u in task['targets']}
        return self.send(client,'/api/tasks/'+tid,{'answers':answers,'version':task['version'],'submit':submit})
    def prepare_complete(self):
        self.configure()
        for t in self.terms:
            self.send(self.owner,'/api/terms/'+t['id']+'/dispatch')
        state=self.owner.get('/api/state').json
        for task in state['all_tasks']: self.fill_task(self.clients[task['assignee_id']],task['id'])
        for t in self.terms:
            rows=[{'user_id':u['id'],'receptions':10,'attendance':8,'training_late':0,'training_absent':0,'note':'测试核对'} for u in self.officers]
            self.send(self.owner,'/api/metrics',{'term_id':t['id'],'rows':rows})
    def test_whitelist_and_privilege_boundaries(self):
        outsider=self.app.test_client()
        self.send(outsider,'/api/register',{'name':'陌生人','email_prefix':'not-listed','student_id':'none','invite':'bad','password':self.password},400)
        member=self.clients[self.officers[0]['id']]
        self.send(member,'/api/appoint',{'user_id':self.officers[0]['id']},403)
        self.assertEqual(member.get('/api/scores').status_code,403)
        self.assertEqual(member.get('/api/export/roster').status_code,403)
        self.assertEqual(member.get('/api/reference?term_id='+self.terms[0]['id']).status_code,403)
        self.assertEqual(member.get('/api/audit').status_code,403)
        self.assertEqual(outsider.get('/api/state').status_code,401)
        state=member.get('/api/state').json
        self.assertFalse(state['members']); self.assertNotIn('all_tasks',state)
        self.assertTrue(all('student_id' not in u and 'email_prefix' not in u for u in state['directory']))
        response=member.post('/api/rules-seen',json={})
        self.assertEqual(response.status_code,403)
        response=member.post('/api/rules-seen',json={},headers={'X-Campus-Request':'1','Origin':'https://attacker.invalid'})
        self.assertEqual(response.status_code,403)
    def test_invite_and_password(self):
        member=self.clients[self.officers[0]['id']]
        self.send(member,'/api/logout')
        self.send(member,'/api/login',{'account':self.officers[0]['student_id'],'password':'wrong'},401)
        r=member.post('/api/login',json={'account':self.officers[0]['student_id'],'password':self.password},headers={'X-Campus-Request':'1'})
        self.assertEqual(r.status_code,200); self.assertIn('HttpOnly',r.headers['Set-Cookie']);self.assertIn('SameSite=Strict',r.headers['Set-Cookie'])
        code=self.send(self.owner,'/api/members/'+self.officers[0]['id']+'/credential',{'kind':'reset'})['code']
        self.assertEqual(member.get('/api/state').status_code,401)
        self.send(member,'/api/reset-password',{'code':code,'password':'New-password-123!'})
        self.send(member,'/api/reset-password',{'code':code,'password':'New-password-123!'},400)
        self.send(member,'/api/login',{'account':self.officers[0]['email_prefix'],'password':'New-password-123!'})
    def test_eight_character_codes_and_six_character_passwords(self):
        row={'name':'通行码测试','email_prefix':'new.test','student_id':'NEW-TEST','department':'行政管理部','position':'干事'}
        inv=self.send(self.owner,'/api/members',{'members':[row]})['invitations'][0]
        self.assertRegex(inv['invite'],r'^[A-Z2-9]{8}$')
        c=self.app.test_client()
        # The server requires a code even if an old client attempts to disable it.
        settings={'email_domain':'nottingham.edu.cn','require_invite':False,'terms':[{'id':t['id'],'weight':50} for t in self.terms]}
        self.send(self.owner,'/api/settings',settings)
        self.assertTrue(self.owner.get('/api/state').json['year']['settings']['require_invite'])
        self.send(c,'/api/register',{**row,'password':'abc123'},400)
        self.send(c,'/api/register',{**row,'invite':inv['invite'],'password':'abc12'},400)
        self.send(self.owner,'/api/members/'+inv['id']+'/credential',{'kind':'reset'},400)
        # Founder's appointment invalidates codes issued before elevation.
        appointed=self.send(self.owner,'/api/appoint',{'user_id':inv['id']})['invitations'][0]
        self.assertRegex(appointed['invite'],r'^[A-Z2-9]{8}$')
        self.assertNotEqual(appointed['invite'],inv['invite'])
        self.send(c,'/api/register',{**row,'invite':inv['invite'],'password':'abc123'},400)
        self.send(c,'/api/register',{**row,'invite':appointed['invite'].lower(),'password':'abc123'})
        self.assertEqual(c.get('/api/state').json['user']['role'],'manager')
        self.send(c,'/api/register',{**row,'invite':appointed['invite'],'password':'abc123'},400)
        self.send(c,'/api/members/'+inv['id']+'/credential',{'kind':'reset'},403)
        self.send(c,'/api/password',{'current':'abc123','password':'abc12'},400)
        self.send(c,'/api/password',{'current':'abc123','password':'xyz456'})
        self.send(c,'/api/logout')
        self.send(c,'/api/login',{'account':row['email_prefix'],'password':'xyz456'})
        code=self.send(self.owner,'/api/members/'+inv['id']+'/credential',{'kind':'reset'})['code']
        self.send(c,'/api/reset-password',{'code':code,'password':'abc12'},400)
        self.send(c,'/api/reset-password',{'code':code,'password':'abc123'})
    def test_mentor_reference_draft_and_concurrency(self):
        mentor,mentee=self.officers[:2]
        self.send(self.owner,'/api/activity',{'term_id':self.terms[0]['id'],'title':'虚拟活动','mentor_id':mentor['id'],'mentee_ids':[mentee['id']]})
        state=self.owner.get('/api/state').json
        task=next(t for t in state['all_tasks'] if t['assignee_id']==mentor['id'])
        c=self.clients[mentor['id']]; other=self.clients[mentee['id']]
        self.assertEqual(other.get('/api/tasks/'+task['id']).status_code,403)
        self.fill_task(c,task['id'],submit=False)
        ref=self.owner.get('/api/reference?term_id='+self.terms[0]['id']).json
        self.assertEqual(sum(u['totals']['A'] for u in ref['rows']),0)
        detail=c.get('/api/tasks/'+task['id']).json
        self.send(c,'/api/tasks/'+task['id'],{'version':0,'answers':detail['answers']},409)
        invalid={mentee['id']:{'scores':{'overall':'F'},'comment':''}}
        self.send(c,'/api/tasks/'+task['id'],{'version':detail['version'],'answers':invalid,'submit':True},400)
        self.fill_task(c,task['id'])
        ref=self.owner.get('/api/reference?term_id='+self.terms[0]['id']).json
        self.assertEqual(sum(u['totals']['A'] for u in ref['rows']),1)
        self.send(c,'/api/tasks/'+task['id'],{'version':2,'answers':{},'submit':False},409)
        self.send(self.owner,'/api/tasks/'+task['id']+'/reopen')
        self.assertEqual(c.get('/api/tasks/'+task['id']).json['status'],'draft')
    def test_upload_replace_review_and_volunteer_idempotence(self):
        head=self.ministers[0];c=self.clients[head['id']]; term=self.terms[0]['id']
        def upload(path,extra,filename='evidence.pdf',payload=b'%PDF-1.4\nTest'):
            return c.post(path,data={**extra,'file':(io.BytesIO(payload),filename)},headers={'X-Campus-Request':'1'},content_type='multipart/form-data')
        self.assertEqual(upload('/api/meetings',{'term_id':term}).status_code,200)
        meetings=self.owner.get('/api/state').json['meetings']; old=meetings[0]['file_id']
        recorder=next(u for u in self.officers if u['department']==head['department'])
        self.send(self.owner,'/api/meetings/'+meetings[0]['id']+'/review',{'recorder_id':recorder['id']})
        self.assertTrue(upload('/api/meetings',{'term_id':term},'updated.pdf').json['replaced'])
        self.assertFalse((Path(self.temp.name)/'uploads'/old).exists())
        m=self.owner.get('/api/state').json['meetings'][0];self.assertFalse(m['reviewed']);self.assertIsNone(m['recorder_id'])
        officer=self.officers[0];c=self.clients[officer['id']]
        self.assertEqual(upload('/api/meetings',{'term_id':term}).status_code,403)
        extra={'term_id':term,'project':'虚拟志愿项目','event_date':'2025-01-01','description':'证明'}
        self.assertEqual(upload('/api/volunteers',extra,filename='bad.pdf',payload=b'<script>').status_code,400)
        self.assertEqual(upload('/api/volunteers',extra).status_code,200)
        self.assertEqual(upload('/api/volunteers',extra).status_code,409)
        v=self.owner.get('/api/state').json['volunteers'][0]
        self.send(self.owner,'/api/volunteers/'+v['id']+'/review',{'status':'approved'})
        self.send(self.owner,'/api/volunteers/'+v['id']+'/review',{'status':'approved'})
        scores=self.owner.get('/api/scores').json
        row=next(r for r in scores['terms'][0]['rows'] if r['user_id']==officer['id'])
        self.assertEqual(row['volunteer_count'],1);self.assertEqual(row['parts']['volunteer'],1)
        outsider=self.clients[self.officers[1]['id']]
        self.assertEqual(outsider.get('/api/files/'+v['file_id']).status_code,403)
    def test_full_lifecycle_normalization_publication_and_archive(self):
        self.send(self.owner,'/api/publish',status=409)
        self.prepare_complete()
        result=self.owner.get('/api/scores').json
        self.assertTrue(result['ready'],result['blockers'])
        for r in result['annual']:
            self.assertEqual(r['total'],82) # 24+20+20+8+10+0
            self.assertEqual(r['details'][0]['parts']['minister'],24)
        self.assertEqual(len(self.owner.get('/api/state').json['notifications']),1)
        self.send(self.owner,'/api/publish')
        user=self.clients[self.officers[0]['id']]
        state=user.get('/api/state').json;self.assertEqual(len(state['results']),1)
        self.assertEqual(state['results'][0]['user_id'],self.officers[0]['id'])
        self.send(self.owner,'/api/metrics',{'term_id':self.terms[0]['id'],'rows':[]},409)
        from openpyxl import load_workbook
        for kind in ('roster','reference','evaluations','feedback','tasks'):
            response=self.owner.get('/api/export/'+kind);self.assertEqual(response.status_code,200)
            wb=load_workbook(io.BytesIO(response.data));self.assertGreater(len(wb.sheetnames),0)
        self.send(self.owner,'/api/archive',{'confirm':'wrong'},400)
        self.send(self.owner,'/api/archive',{'confirm':'自动测试学年'})
        state=self.owner.get('/api/state').json
        self.assertIsNone(state['year']);self.assertEqual(len(state['archives']),4)
        self.assertEqual(set(state['archives'][0]),{'year_name','name','final_score'})
        self.assertEqual(user.get('/api/state').status_code,401)
        with closing(self.app.extensions['connect']()) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM users').fetchone()[0],1)
            for table in ('tasks','files','volunteers','meetings','metrics','results','audit','terms','years'):
                self.assertEqual(db.execute(f'SELECT count(*) FROM {table}').fetchone()[0],0,table)
        self.assertEqual(list((Path(self.temp.name)/'uploads').iterdir()),[])
    def test_scheduler_and_manager_eligibility(self):
        manager=self.officers[0]
        self.send(self.owner,'/api/appoint',{'user_id':manager['id']})
        c=self.clients[manager['id']]
        self.assertEqual(c.get('/api/state').json['user']['position'],'干事')
        self.assertEqual(c.get('/api/state').json['user']['role'],'manager')
        self.send(c,'/api/appoint',{'user_id':self.officers[1]['id']},403)
        self.configure('2020-01-01')
        state=self.owner.get('/api/state').json
        count=len(state['all_tasks']);self.assertTrue(all(t['dispatched'] for t in state['terms']))
        self.app.extensions['schedule']();self.assertEqual(len(self.owner.get('/api/state').json['all_tasks']),count)
        self.assertTrue(any(t['assignee_id']==manager['id'] for t in state['all_tasks']))
    def test_project_request_overwrite_approval_and_duplicate_protection(self):
        head=self.ministers[0]; c=self.clients[head['id']]
        mentor,mentee=self.officers[:2]
        payload={'term_id':self.terms[0]['id'],'title':'活动第一版','mentor_id':mentor['id'],'mentee_ids':[mentee['id']]}
        self.send(c,'/api/project-requests',payload)
        state=self.owner.get('/api/state').json
        self.assertFalse(state['all_tasks']); self.assertEqual(len(state['project_requests']),1)
        p=state['project_requests'][0]
        self.send(c,'/api/project-requests',{**payload,'title':'第二个申请不能直接提交'},409)
        self.send(c,'/api/project-requests',{**payload,'title':'覆盖后的活动','revision':p['revision']})
        state=self.owner.get('/api/state').json
        self.assertEqual(len(state['project_requests']),1); p=state['project_requests'][0]
        self.assertEqual(p['title'],'覆盖后的活动')
        self.send(c,'/api/project-requests/'+p['id']+'/review',{'decision':'approve','revision':p['revision']},403)
        self.send(self.owner,'/api/project-requests/'+p['id']+'/review',{'decision':'approve','revision':1},409)
        self.send(self.owner,'/api/project-requests/'+p['id']+'/review',{'decision':'return','revision':p['revision'],'reason':'请核对人员'})
        p=self.owner.get('/api/state').json['project_requests'][0]
        self.assertEqual(p['status'],'pending');self.assertTrue(p['reason'])
        self.send(c,'/api/project-requests',{**payload,'revision':p['revision']})
        p=self.owner.get('/api/state').json['project_requests'][0]
        self.send(self.owner,'/api/project-requests/'+p['id']+'/review',{'decision':'approve','revision':p['revision']})
        state=self.owner.get('/api/state').json;self.assertEqual(len(state['all_tasks']),2)
        r=self.send(self.owner,'/api/project-requests/'+p['id']+'/review',{'decision':'approve','revision':p['revision']})
        self.assertTrue(r['already_approved']);self.assertEqual(len(self.owner.get('/api/state').json['all_tasks']),2)
        self.send(c,'/api/project-requests',{**payload,'title':'下一次活动'})
        self.assertEqual(len(self.owner.get('/api/state').json['project_requests']),2)
    def test_ties_and_department_limits(self):
        rows=[]
        for d in range(5):
            for i in range(5): rows.append({'user_id':f'{d}-{i}','name':f'{d}-{i}','department':str(d),'total':100-d*4-i})
        result=choose_awards(rows)
        awards=[r for r in result if r['award']]
        self.assertGreaterEqual(len(awards),10)
        for d in range(5): self.assertGreaterEqual(sum(r['department']==str(d) for r in awards),1)
        tied=[{'user_id':str(i),'name':str(i),'department':str(i%5),'total':90} for i in range(12)]
        self.assertEqual(sum(r['award'] for r in choose_awards(tied)),12)
        self.assertEqual([volunteer_points(i) for i in range(5)],[0,1,3,5,5])
        self.assertEqual(RUBRICS['对外交流部']['max'],70)
        self.assertEqual(RUBRICS['行政管理部']['max'],90)

    def test_cleanup_permissions_and_global_reset(self):
        self.send(self.owner,'/api/appoint',{'user_id':self.officers[0]['id']})
        for client in self.clients.values():
            for path in ('/api/cleanup/personal-preview','/api/cleanup/personal','/api/cleanup/all','/api/archive','/api/manager-invitation'):
                self.send(client,path,{},403)
        outsider=self.app.test_client()
        self.send(outsider,'/api/cleanup/all',{},401)
        uid=self.officers[0]['id']; client=self.clients[uid]
        response=client.post('/api/volunteers',data={'term_id':self.terms[0]['id'],'project':'全清理测试','event_date':'2025-01-01','file':(io.BytesIO(b'%PDF-1.4\nTest'),'proof.pdf')},headers={'X-Campus-Request':'1'})
        self.assertEqual(response.status_code,200)
        fid=self.owner.get('/api/state').json['volunteers'][0]['file_id']
        with closing(self.app.extensions['connect']()) as db,db:
            db.execute("INSERT INTO archives VALUES('old-record','历史测试年','虚拟往届',80)")
        before=self.owner.get('/api/state').json
        self.send(self.owner,'/api/cleanup/all',{'confirm':'错误','password':self.password},400)
        self.send(self.owner,'/api/cleanup/all',{'confirm':'清除所有记录','password':'wrong'},403)
        self.assertEqual(len(self.owner.get('/api/state').json['members']),len(before['members']))
        self.send(self.owner,'/api/cleanup/all',{'confirm':'清除所有记录','password':self.password})
        after=self.owner.get('/api/state').json
        self.assertIsNone(after['year']); self.assertFalse(after['archives'])
        self.assertEqual(after['user']['id'],before['user']['id'])
        self.assertFalse((Path(self.temp.name)/'uploads'/fid).exists())
        self.assertEqual(client.get('/api/state').status_code,401)
        self.send(self.owner,'/api/login',{'account':'TEST-OWNER','password':self.password})
        with closing(self.app.extensions['connect']()) as db:
            for table in ('years','terms','tasks','project_requests','metrics','meetings','volunteers','files','cleared_modules','archives','results','audit','notifications'):
                self.assertEqual(db.execute(f'SELECT count(*) FROM {table}').fetchone()[0],0,table)
            self.assertEqual(db.execute('SELECT count(*) FROM users').fetchone()[0],1)

    def test_personal_evaluation_reset_preserves_other_people(self):
        self.prepare_complete()
        selected=self.officers[0]; term=self.terms[0]
        before=self.owner.get('/api/scores').json
        before_rows={t['id']:{u['user_id']:u['parts'] for u in t['rows']} for t in before['terms']}
        for module in ('minister','peer'):
            payload={'term_id':term['id'],'user_id':selected['id'],'module':module,'year_id':self.state['year']['id'],'confirm':selected['name']}
            preview=self.send(self.owner,'/api/cleanup/personal-preview',payload)
            self.assertEqual(preview['user_id'],selected['id'])
            self.send(self.owner,'/api/cleanup/personal',{**payload,'confirm':'错误'},400)
            self.send(self.owner,'/api/cleanup/personal',payload)
            scores=self.owner.get('/api/scores').json
            self.assertFalse(scores['ready'])
            for t in scores['terms']:
                for row in t['rows']:
                    if t['id']==term['id'] and row['user_id']==selected['id']:
                        self.assertIsNone(row['parts'][module])
                        for key,value in row['parts'].items():
                            if key!=module:self.assertEqual(value,before_rows[t['id']][row['user_id']][key])
                    else:self.assertEqual(row['parts'],before_rows[t['id']][row['user_id']])
            state=self.owner.get('/api/state').json; count=len(state['all_tasks'])
            self.send(self.owner,'/api/cleanup/personal',payload)
            state=self.owner.get('/api/state').json;self.assertEqual(len(state['all_tasks']),count)
            for task in state['all_tasks']:
                if task['status']!='submitted':
                    detail=self.clients[task['assignee_id']].get('/api/tasks/'+task['id']).json
                    self.assertEqual(detail['target_ids'],[selected['id']])
                    self.fill_task(self.clients[task['assignee_id']],task['id'])
            self.assertTrue(self.owner.get('/api/scores').json['ready'])
        self.send(self.owner,'/api/publish')
        self.send(self.owner,'/api/cleanup/personal',payload,409)

    def test_personal_metrics_files_and_confirmation(self):
        self.prepare_complete(); uid=self.officers[0]['id']; tid=self.terms[0]['id']
        before=self.owner.get('/api/state').json['metrics']
        for module in ('reception','training','meeting'):
            payload={'user_id':uid,'term_id':tid,'module':module,'year_id':self.state['year']['id'],'confirm':self.officers[0]['name']}
            self.send(self.owner,'/api/cleanup/personal',payload)
            scores=self.owner.get('/api/scores').json
            row=next(r for t in scores['terms'] if t['id']==tid for r in t['rows'] if r['user_id']==uid)
            self.assertIsNone(row['parts'][module]); self.assertFalse(scores['ready'])
            after=self.owner.get('/api/state').json['metrics']
            self.assertEqual([m for m in before if m['user_id']!=uid or m['term_id']!=tid],[m for m in after if m['user_id']!=uid or m['term_id']!=tid])
            self.send(self.owner,'/api/metrics',{'term_id':tid,'rows':[{'user_id':uid,'receptions':10,'attendance':8,'training_late':0,'training_absent':0,'note':'重新核实'}]})
            self.assertTrue(self.owner.get('/api/scores').json['ready'])
        for officer in self.officers[:2]:
            c=self.clients[officer['id']]
            response=c.post('/api/volunteers',data={'term_id':tid,'project':'个人清理测试','event_date':'2025-01-01','file':(io.BytesIO(b'%PDF-1.4\nTest'),'proof.pdf')},headers={'X-Campus-Request':'1'})
            self.assertEqual(response.status_code,200)
        before=self.owner.get('/api/state').json['volunteers']
        for v in before:self.send(self.owner,'/api/volunteers/'+v['id']+'/review',{'status':'approved'})
        self.send(self.owner,'/api/cleanup/personal',{**payload,'module':'volunteer'})
        after=self.owner.get('/api/state').json
        self.assertEqual(len(after['volunteers']),1)
        for v in before:self.assertEqual((Path(self.temp.name)/'uploads'/v['file_id']).exists(),v['user_id']!=uid)
        self.assertTrue(any(c['module']=='volunteer' for c in after['cleared_modules']))
        self.send(self.owner,'/api/volunteers/confirm-empty',{'term_id':tid,'user_id':uid})
        self.assertTrue(self.owner.get('/api/scores').json['ready'])

    def test_incoming_manager_can_register_and_create_year(self):
        self.send(self.owner,'/api/cleanup/all',{'confirm':'清除所有记录','password':self.password})
        new={'name':'下一届负责人','email_prefix':'next.manager','student_id':'NEXT-001','department':'行政管理部'}
        first=self.send(self.owner,'/api/manager-invitation',new)['invitations'][0]
        second=self.send(self.owner,'/api/manager-invitation',new)['invitations'][0]
        c=self.app.test_client()
        self.send(c,'/api/register',{**new,'password':'abc123','invite':first['invite']},400)
        self.send(c,'/api/register',{**new,'password':'abc123','invite':second['invite']})
        self.assertIsNone(c.get('/api/state').json['year'])
        self.assertEqual(c.get('/api/state').json['user']['role'],'manager')
        self.send(c,'/api/years',{'name':'由新负责人创建的学年'})
        state=c.get('/api/state').json
        self.assertEqual(state['year']['name'],'由新负责人创建的学年')
        self.assertEqual(state['user']['year_id'],state['year']['id'])
        self.assertEqual(state['user']['position'],'干事')
        self.assertEqual(len(state['members']),1)
        self.send(c,'/api/members',{'members':[self.roster[0]]})
        self.send(c,'/api/settings',{'email_domain':'nottingham.edu.cn','terms':[{'id':t['id'],'weight':50} for t in state['terms']]})
        self.send(c,'/api/cleanup/all',{'confirm':'清除所有记录','password':'abc123'},403)

    def test_only_founder_can_authorize_automatic_archive(self):
        self.prepare_complete()
        manager=self.officers[0];self.send(self.owner,'/api/appoint',{'user_id':manager['id']})
        c=self.clients[manager['id']]
        settings={'email_domain':'nottingham.edu.cn','terms':[{'id':t['id'],'weight':50} for t in self.terms]}
        self.send(c,'/api/settings',{**settings,'archive_at':'2099-01-01'},403)
        self.send(self.owner,'/api/settings',{**settings,'archive_at':'2099-01-01'})
        self.send(c,'/api/settings',settings)
        self.assertEqual(c.get('/api/state').json['year']['archive_at'],'2099-01-01')
        self.send(c,'/api/settings',{**settings,'archive_at':None},403)
        self.send(c,'/api/publish')
        with closing(self.app.extensions['connect']()) as db,db:
            db.execute("UPDATE years SET archive_at='2020-01-01',archive_authorized_by=NULL")
        self.app.extensions['schedule']()
        self.assertIsNotNone(self.owner.get('/api/state').json['year'])
        with closing(self.app.extensions['connect']()) as db,db:
            db.execute("UPDATE years SET archive_authorized_by=(SELECT id FROM users WHERE role='founder')")
        self.app.extensions['schedule']()
        self.assertIsNone(self.owner.get('/api/state').json['year'])

if __name__=='__main__': unittest.main(verbosity=2)
