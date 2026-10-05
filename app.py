from pathlib import Path
import sys, os
ROOT=Path(__file__).resolve().parent
if (ROOT/'.vendor').is_dir(): sys.path.insert(0,str(ROOT/'.vendor'))
import argparse, base64, csv, hashlib, hmac, io, json, logging, re, secrets, socket, sqlite3, threading, time, uuid
from datetime import datetime, timedelta, timezone, date
from contextlib import closing, contextmanager
from urllib.parse import urlsplit
from flask import Flask, request, jsonify, g, send_file
from domain import *

TZ=timezone(timedelta(hours=8))
LOCK=threading.RLock()
LIMIT=30*1000**3
MAX_FILE=15*1024**2
SESSION_HOURS=8
def now(): return datetime.now(TZ).isoformat(timespec='seconds')
def today(): return datetime.now(TZ).date().isoformat()
def ident(): return uuid.uuid4().hex
def js(value): return json.dumps(value,ensure_ascii=False,separators=(',',':'))
def digest(value): return hashlib.sha256(value.encode()).hexdigest()
def registration_code():
    return ''.join(secrets.choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(8))
def text(value,label,limit=200,required=True):
    require(isinstance(value,str),f'{label}格式不正确')
    value=value.strip()
    require((bool(value) or not required) and len(value)<=limit,f'请填写{label}（最多{limit}字）')
    return value
def hash_password(password):
    text(password,'密码',128)
    require(len(password)>=6,'密码至少6位')
    salt=secrets.token_hex(16)
    value=hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=32768,r=8,p=1,maxmem=64*1024**2).hex()
    return f'{salt}:{value}'
def check_password(password,stored):
    if not stored or not isinstance(password,str) or len(password)>128: return False
    salt,expected=stored.split(':')
    actual=hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=32768,r=8,p=1,maxmem=64*1024**2).hex()
    return hmac.compare_digest(actual,expected)
def valid_date(value,label,optional=False):
    if optional and not value: return None
    try: return date.fromisoformat(value).isoformat()
    except (ValueError,TypeError): raise Problem(f'{label}请使用有效日期')
def public_user(row,full=False):
    keys=['id','name','department','position','role','year_id']
    if full: keys+=['email_prefix','student_id','rules_seen']
    result={k:row[k] for k in keys}
    if full: result['registered']=bool(row['password_hash'])
    return result

def create_app(data_dir=None,test=False):
    app=Flask(__name__,static_folder=str(ROOT/'static'),static_url_path='/static')
    app.config.update(MAX_CONTENT_LENGTH=MAX_FILE+1024**2,TESTING=test)
    data=Path(data_dir or os.environ.get('CAMPUS_DATA_DIR',str(ROOT/'data'))).resolve()
    data.mkdir(parents=True,exist_ok=True); (data/'uploads').mkdir(exist_ok=True)
    application_bytes=sum(p.stat().st_size for p in ROOT.rglob('*') if p.is_file() and data not in p.parents)
    def storage_used(): return application_bytes+sum(p.stat().st_size for p in data.rglob('*') if p.is_file())
    app.config['DATA_DIR']=data
    database=data/'campus.sqlite3'
    keyfile=data/'setup-key.txt'
    pending_files={}
    @contextmanager
    def file_transaction(db):
        pending_files[id(db)]={'created':[],'deleted':[]}
        committed=False
        try:
            with db: yield
            committed=True
        finally:
            changes=pending_files.pop(id(db))
            for path in changes['deleted'] if committed else changes['created']:
                try: path.unlink(missing_ok=True)
                except OSError: app.logger.error('Deferred file cleanup failed')
    def connect():
        db=sqlite3.connect(database,timeout=15)
        db.row_factory=sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON'); db.execute('PRAGMA secure_delete=ON')
        return db
    with closing(connect()) as db, db:
        db.executescript((ROOT/'schema.sql').read_text(encoding='utf-8'))
        if 'archive_authorized_by' not in {r['name'] for r in db.execute('PRAGMA table_info(years)')}:
            db.execute('ALTER TABLE years ADD COLUMN archive_authorized_by TEXT')
        db.execute('PRAGMA optimize')
        if not db.execute("SELECT 1 FROM users WHERE role='founder'").fetchone() and not keyfile.exists(): keyfile.write_text(secrets.token_urlsafe(32),encoding='utf-8')
    app.extensions['connect']=connect
    allowed_hosts={'127.0.0.1','localhost','::1'}
    try: allowed_hosts.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError: pass
    app.config['ALLOWED_HOSTS']=allowed_hosts
    attempts={}
    def rate_limit():
        key=(request.remote_addr,request.path)
        with LOCK:
            cutoff=time.monotonic()-900
            for k in list(attempts):
                attempts[k]=[t for t in attempts[k] if t>cutoff]
                if not attempts[k]: attempts.pop(k,None)
            seq=attempts.setdefault(key,[])
            require(len(seq)<15,'尝试过于频繁，请15分钟后重试',429)
            seq.append(time.monotonic())
    def active(db=None): return (db or g.db).execute("SELECT * FROM years WHERE status!='archived' ORDER BY created_at DESC LIMIT 1").fetchone()
    def actor():
        require(g.user is not None,'请先登录',401)
        return g.user
    def admin(founder=False):
        u=actor(); require(u['role']=='founder' if founder else u['role'] in ('founder','manager'),'你没有执行此操作的权限',403)
        return u
    def editable_year():
        y=active(); require(y,'请先建立学年',409); require(y['status']=='active','成绩已发布，需先由负责人撤回发布再修改',409)
        return y
    def body():
        value=request.get_json(silent=True)
        require(isinstance(value,dict),'请求数据格式不正确')
        return value
    def audit(action,detail='',db=None,year=None,uid=None):
        conn=db or g.db; y=year if year is not None else active(conn)
        who=uid if uid is not None else (g.user['id'] if hasattr(g,'user') and g.user else None)
        conn.execute('INSERT INTO audit VALUES(?,?,?,?,?,?)',(ident(),y['id'] if y else None,who,action,str(detail)[:1000],now()))
    def set_session(user_id,response):
        token=secrets.token_urlsafe(40)
        g.db.execute('INSERT INTO sessions VALUES(?,?,?)',(digest(token),user_id,(datetime.now(TZ)+timedelta(hours=SESSION_HOURS)).isoformat(timespec='seconds')))
        response.set_cookie('campus_session',token,max_age=SESSION_HOURS*3600,httponly=True,samesite='Strict',secure=request.is_secure,path='/')
        return response
    def term_in_year(tid,year=None):
        y=year or active(); require(y,'请先建立学年',409)
        t=g.db.execute('SELECT * FROM terms WHERE id=? AND year_id=?',(tid,y['id'])).fetchone()
        require(t,'学期不存在',404); return t
    def user_in_year(uid,year=None):
        y=year or active(); require(y,'请先建立学年',409)
        u=g.db.execute('SELECT * FROM users WHERE id=? AND year_id=?',(uid,y['id'])).fetchone()
        require(u,'成员不存在',404); return u
    def task_view(row):
        task=dict(row); task['target_ids']=json.loads(task['target_ids']); task['answers']=json.loads(task['answers'])
        targets=[]
        for uid in task['target_ids']:
            u=g.db.execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone()
            targets.append({**public_user(u),'fields':task_fields(row,u),'max':RUBRICS[u['department'] if task['kind']=='minister' else 'peer']['max'] if task['kind'] in ('minister','peer') else None})
        task['targets']=targets; return task
    def notify_readiness(db,y):
        if not y or y['status']!='active': return
        result=compute(db,y); key=f'{y["id"]}:ready'
        if result['ready']:
            db.execute('INSERT OR IGNORE INTO notifications VALUES(?,?,?,?,?,?)',(ident(),y['id'],key,'十佳大使：资料已收齐','本学年评价、接待、会记、内培及志愿者记录已齐，可核对候选名单并发布成绩。',now()))
        else: db.execute('DELETE FROM notifications WHERE key=?',(key,))
    def dispatch(db,t,y):
        if t['dispatched']: return 0
        members=[dict(r) for r in db.execute('SELECT * FROM users WHERE year_id=?',(y['id'],))]
        officers=[u for u in members if u['position']=='干事']
        require(officers,'请先录入干事名单',409)
        for dept in {u['department'] for u in officers}:
            require(any(u['department']==dept and u['position'] in ('部长','顾问团') for u in members),f'{dept}尚无部长或顾问',409)
            require(sum(u['department']==dept for u in officers)>=2,f'{dept}至少需要两名干事才能互评',409)
        count=0
        for u in members:
            targets=[p['id'] for p in officers if p['department']==u['department'] and p['id']!=u['id']]
            if not targets: continue
            kind='peer' if u['position']=='干事' else 'minister'
            title=f'{t["name"]} · '+('部门干事互评' if kind=='peer' else '部长 / 顾问评分')
            db.execute('INSERT INTO tasks(id,year_id,term_id,batch_id,title,kind,assignee_id,target_ids,due_at) VALUES(?,?,?,?,?,?,?,?,?)',
                       (ident(),y['id'],t['id'],t['id'],title,kind,u['id'],js(targets),t['due_at']))
            count+=1
        db.execute('UPDATE terms SET dispatched=1 WHERE id=?',(t['id'],))
        return count
    def remove_file(db,fid):
        require(re.fullmatch('[0-9a-f]{32}',fid),'文件标识无效')
        target=(data/'uploads'/fid).resolve()
        require(target.parent==(data/'uploads').resolve(),'文件路径无效')
        pending_files[id(db)]['deleted'].append(target)
        db.execute('DELETE FROM files WHERE id=?',(fid,))
    def archive(db,y):
        require(y['status']=='published','须先发布年终成绩才能归档',409)
        results=list(db.execute('SELECT r.total,u.name FROM results r JOIN users u ON u.id=r.user_id WHERE r.year_id=?',(y['id'],)))
        require(results,'没有可归档的成绩',409)
        for r in results: db.execute('INSERT INTO archives VALUES(?,?,?,?)',(ident(),y['name'],r['name'],r['total']))
        fids=[r['id'] for r in db.execute('SELECT id FROM files WHERE year_id=?',(y['id'],))]
        for table in ('results','meetings','volunteers','tasks','project_requests','notifications','audit'):
            db.execute(f'DELETE FROM {table} WHERE year_id=?',(y['id'],))
        db.execute('DELETE FROM metrics WHERE term_id IN (SELECT id FROM terms WHERE year_id=?)',(y['id'],))
        for fid in fids: remove_file(db,fid)
        db.execute('DELETE FROM users WHERE year_id=?',(y['id'],))
        db.execute('DELETE FROM terms WHERE year_id=?',(y['id'],))
        db.execute('DELETE FROM years WHERE id=?',(y['id'],))
        db.execute('DELETE FROM audit WHERE year_id IS NULL')
    def schedule():
        archived=False
        with LOCK,closing(connect()) as db, file_transaction(db):
            y=active(db)
            if not y: return
            if y['status']=='active':
                for t in db.execute('SELECT * FROM terms WHERE year_id=? AND dispatched=0 AND open_at IS NOT NULL AND open_at<=?',(y['id'],today())).fetchall():
                    try:
                        dispatch(db,t,y)
                        audit('自动发布期末任务',t['name'],db,y,'system')
                        db.execute('DELETE FROM notifications WHERE key=?',(f'dispatch:{t["id"]}',))
                    except Problem as e:
                        db.execute('INSERT OR REPLACE INTO notifications VALUES(?,?,?,?,?,?)',(ident(),y['id'],f'dispatch:{t["id"]}','期末任务尚未发布',e.message,now()))
                notify_readiness(db,y)
            elif y['archive_at'] and y['archive_at']<=today() and db.execute("SELECT 1 FROM users WHERE id=? AND role='founder'",(y['archive_authorized_by'],)).fetchone():
                archive(db,y); archived=True
        if archived:
            try:
                with closing(connect()) as db: db.execute('VACUUM')
            except sqlite3.OperationalError: app.logger.error('Database compaction deferred')
    app.extensions['schedule']=schedule

    @app.before_request
    def before():
        hostname=(urlsplit('//'+request.host).hostname or '').lower()
        require(test or hostname in app.config['ALLOWED_HOSTS'],'此访问地址未获允许',403)
        if request.method not in ('GET','HEAD','OPTIONS'):
            origin=request.headers.get('Origin')
            require(not origin or origin==request.host_url.rstrip('/'),'请求来源不匹配',403)
            require(request.headers.get('X-Campus-Request')=='1','缺少请求校验标识',403)
        g.db=connect(); g.user=None
        token=request.cookies.get('campus_session','')
        if token:
            g.user=g.db.execute('SELECT u.* FROM sessions s JOIN users u ON s.user_id=u.id WHERE s.token_hash=? AND s.expires>?',(digest(token),now())).fetchone()
    @app.teardown_request
    def teardown(error):
        if hasattr(g,'db'): g.db.close()
    @app.after_request
    def after(response):
        response.headers.update({'X-Content-Type-Options':'nosniff','X-Frame-Options':'DENY','Referrer-Policy':'no-referrer',
            'Permissions-Policy':'camera=(), microphone=(), geolocation=()',
            'Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"})
        if request.path.startswith('/api/'): response.headers['Cache-Control']='no-store'
        return response
    @app.errorhandler(Problem)
    def known_error(e): return jsonify(error=e.message),e.status
    @app.errorhandler(413)
    def too_big(e): return jsonify(error='单个文件不能超过15 MB'),413
    @app.errorhandler(sqlite3.IntegrityError)
    def integrity(e): return jsonify(error='记录重复或已被更新，请刷新后重试'),409
    @app.errorhandler(Exception)
    def unexpected(e):
        from werkzeug.exceptions import HTTPException
        if isinstance(e,HTTPException): return jsonify(error=e.description),e.code
        app.logger.error('Request failed (%s)',type(e).__name__)
        if test: raise e
        return jsonify(error='操作未完成，数据未保存。请稍后重试。'),500

    @app.get('/')
    def index(): return send_file(ROOT/'static'/'index.html')
    @app.get('/api/status')
    def status():
        founder=g.db.execute("SELECT 1 FROM users WHERE role='founder'").fetchone()
        return jsonify(setup_required=not bool(founder),name='校园大使绩效',service='campus-ambassador-local',storage='本机存储',email_domain=json.loads(active()['settings']).get('email_domain','nottingham.edu.cn') if active() else 'nottingham.edu.cn')
    @app.post('/api/setup')
    def setup():
        rate_limit(); b=body()
        require(request.remote_addr in ('127.0.0.1','::1') or test,'创始者账号须在本机初始化',403)
        with LOCK,g.db:
            require(not g.db.execute("SELECT 1 FROM users WHERE role='founder'").fetchone(),'网站已完成初始化',409)
            require(keyfile.exists() and hmac.compare_digest(str(b.get('key','')),keyfile.read_text().strip()),'注册身份密码不正确，请从本机启动器打开注册页面',403)
            name=text(b.get('name'),'姓名',80); prefix=text(b.get('email_prefix'),'邮箱前缀',100).lower(); sid=text(b.get('student_id'),'学号',40).upper()
            require('@' not in prefix and not re.search(r'\s',prefix),'请仅填写邮箱 @ 前的前缀')
            uid=ident(); hashed=hash_password(b.get('password',''))
            g.db.execute('INSERT INTO users(id,name,email_prefix,student_id,department,position,role,password_hash,created_at) VALUES(?,?,?,?,?,?,?,?,?)',
                         (uid,name,prefix,sid,'','创始者','founder',hashed,now()))
            response=set_session(uid,jsonify(ok=True)); keyfile.unlink(missing_ok=True)
            return response
    @app.post('/api/register')
    def register():
        rate_limit(); b=body()
        with LOCK,g.db:
            y=active(); require(not y or y['status']=='active','当前学年已关闭注册',409)
            name=text(b.get('name'),'姓名',80); prefix=text(b.get('email_prefix'),'邮箱前缀',100).lower(); sid=text(b.get('student_id'),'学号',40).upper()
            if y:
                u=g.db.execute('SELECT * FROM users WHERE year_id=? AND name=? AND email_prefix=? AND student_id=?',(y['id'],name,prefix,sid)).fetchone()
            else:
                u=g.db.execute("SELECT * FROM users WHERE year_id IS NULL AND role='manager' AND name=? AND email_prefix=? AND student_id=?",(name,prefix,sid)).fetchone()
            require(u and not u['password_hash'],'信息与预录名单不匹配，或账号已激活，请联系负责人')
            code=str(b.get('invite','')).strip().upper()
            require(re.fullmatch(r'[A-Z2-9]{8}',code) and u['invite_hash'] and hmac.compare_digest(digest(code),u['invite_hash']),'8位通行码无效，请向发放人核对')
            g.db.execute('UPDATE users SET password_hash=?,invite_hash=NULL WHERE id=?',(hash_password(b.get('password','')),u['id']))
            return set_session(u['id'],jsonify(ok=True))
    @app.post('/api/login')
    def login():
        rate_limit(); b=body(); account=text(b.get('account'),'学号或邮箱前缀',100).lower()
        with LOCK,g.db:
            users=g.db.execute('SELECT * FROM users WHERE student_id=? COLLATE NOCASE OR email_prefix=? ORDER BY created_at DESC',(account,account)).fetchall()
            u=next((u for u in users if check_password(b.get('password',''),u['password_hash'])),None)
            require(u,'账号或密码不正确',401)
            g.db.execute('DELETE FROM sessions WHERE expires<?',(now(),))
            return set_session(u['id'],jsonify(ok=True))
    @app.post('/api/logout')
    def logout():
        with g.db: g.db.execute('DELETE FROM sessions WHERE token_hash=?',(digest(request.cookies.get('campus_session','')),))
        r=jsonify(ok=True); r.delete_cookie('campus_session'); return r
    @app.post('/api/password')
    def password():
        u=actor(); b=body(); require(check_password(b.get('current',''),u['password_hash']),'原密码不正确')
        with LOCK,g.db:
            g.db.execute('UPDATE users SET password_hash=? WHERE id=?',(hash_password(b.get('password','')),u['id']))
            g.db.execute('DELETE FROM sessions WHERE user_id=?',(u['id'],))
            return set_session(u['id'],jsonify(ok=True))
    @app.post('/api/reset-password')
    def reset_password():
        rate_limit(); b=body(); code=digest(str(b.get('code','')))
        with LOCK,g.db:
            u=g.db.execute('SELECT * FROM users WHERE reset_hash=? AND reset_expires>?',(code,now())).fetchone()
            require(u,'重置码无效或已过期')
            g.db.execute('UPDATE users SET password_hash=?,reset_hash=NULL,reset_expires=NULL WHERE id=?',(hash_password(b.get('password','')),u['id']))
            g.db.execute('DELETE FROM sessions WHERE user_id=?',(u['id'],))
        return jsonify(ok=True)
    @app.post('/api/rules-seen')
    def rules_seen():
        u=actor()
        with g.db: g.db.execute('UPDATE users SET rules_seen=? WHERE id=?',(now(),u['id']))
        return jsonify(ok=True)

    @app.get('/api/state')
    def state():
        u=actor(); y=active(); is_admin=u['role'] in ('founder','manager')
        result={'user':public_user(u,True),'departments':DEPARTMENTS,'positions':POSITIONS,'year':None,'terms':[],'tasks':[],
                'directory':[],'members':[],'meetings':[],'volunteers':[],'project_requests':[],'notifications':[],'archives':[],'results':[]}
        if is_admin: result['archives']=[dict(r) for r in g.db.execute('SELECT year_name,name,final_score FROM archives ORDER BY year_name DESC,final_score DESC')]
        if u['role']=='founder' and not y:
            manager=g.db.execute("SELECT * FROM users WHERE year_id IS NULL AND role='manager'").fetchone()
            result['incoming_manager']=public_user(manager,True) if manager else None
        if y:
            result['year']=dict(y); result['year']['settings']=json.loads(y['settings'])
            result['terms']=[dict(r) for r in g.db.execute('SELECT * FROM terms WHERE year_id=? ORDER BY rowid',(y['id'],))]
            members=list(g.db.execute('SELECT * FROM users WHERE year_id=? ORDER BY department,name',(y['id'],)))
            result['directory']=[public_user(m) for m in members]
            result['tasks']=[dict(r) for r in g.db.execute('SELECT id,title,kind,status,due_at,saved_at,term_id FROM tasks WHERE assignee_id=? ORDER BY rowid DESC',(u['id'],))]
            if is_admin:
                result['members']=[public_user(m,True) for m in members]
                result['all_tasks']=[dict(r) for r in g.db.execute('SELECT id,title,kind,status,assignee_id,due_at,submitted_at FROM tasks WHERE year_id=? ORDER BY rowid DESC',(y['id'],))]
                result['notifications']=[dict(r) for r in g.db.execute('SELECT * FROM notifications WHERE year_id=? ORDER BY created_at DESC',(y['id'],))]
                result['metrics']=[dict(r) for r in g.db.execute('SELECT m.* FROM metrics m JOIN terms t ON t.id=m.term_id WHERE t.year_id=?',(y['id'],))]
                result['cleared_modules']=[dict(r) for r in g.db.execute('SELECT c.* FROM cleared_modules c JOIN terms t ON t.id=c.term_id WHERE t.year_id=?',(y['id'],))]
                used=storage_used()
                result['storage']={'used':used,'limit':LIMIT,'file_limit':MAX_FILE}
            meeting_sql='SELECT m.*,f.filename,u.name AS uploader_name,r.name AS recorder_name FROM meetings m JOIN files f ON f.id=m.file_id JOIN users u ON u.id=m.uploader_id LEFT JOIN users r ON r.id=m.recorder_id WHERE m.year_id=?'
            args=[y['id']]
            if not is_admin: meeting_sql+=' AND m.department=?'; args.append(u['department'])
            if is_admin or u['position'] in ('部长','顾问团'): result['meetings']=[dict(r) for r in g.db.execute(meeting_sql+' ORDER BY m.week DESC',args)]
            if is_admin or u['position']=='部长':
                sql='SELECT p.*,u.name AS requester_name FROM project_requests p JOIN users u ON u.id=p.requester_id WHERE p.year_id=?'
                args=[y['id']]
                if not is_admin: sql+=' AND p.requester_id=?'; args.append(u['id'])
                for r in g.db.execute(sql+' ORDER BY p.updated_at DESC',args):
                    item=dict(r); item['mentee_ids']=json.loads(item['mentee_ids']); result['project_requests'].append(item)
            vol_sql='SELECT v.*,u.name,u.department,f.filename FROM volunteers v JOIN users u ON u.id=v.user_id JOIN files f ON f.id=v.file_id WHERE v.year_id=?'
            args=[y['id']]
            if not is_admin: vol_sql+=' AND v.user_id=?'; args.append(u['id'])
            result['volunteers']=[dict(r) for r in g.db.execute(vol_sql+' ORDER BY v.created_at DESC',args)]
            if y['status']=='published':
                sql='SELECT r.*,u.name,u.department FROM results r JOIN users u ON u.id=r.user_id WHERE r.year_id=?'; args=[y['id']]
                if not is_admin: sql+=' AND r.user_id=?'; args.append(u['id'])
                for r in g.db.execute(sql+' ORDER BY rank',args):
                    item=dict(r); item['details']=json.loads(item['details']); result['results'].append(item)
        return jsonify(result)

    @app.post('/api/years')
    def create_year():
        admin(); b=body()
        with LOCK,g.db:
            require(not active(),'请先归档当前学年',409)
            name=text(b.get('name'),'学年名称',50); uid=ident()
            settings={'email_domain':'nottingham.edu.cn','require_invite':True,'score_precision':4,'visibility':'own_published'}
            g.db.execute('INSERT INTO years(id,name,settings,created_at) VALUES(?,?,?,?)',(uid,name,js(settings),now()))
            g.db.execute("UPDATE users SET year_id=? WHERE year_id IS NULL AND role='manager'",(uid,))
            for term in ('秋季学期','春季学期'): g.db.execute('INSERT INTO terms(id,year_id,name) VALUES(?,?,?)',(ident(),uid,term))
            audit('建立学年',name)
        return jsonify(ok=True)
    @app.post('/api/settings')
    def settings():
        caller=admin(); b=body()
        with LOCK,g.db:
            y=editable_year(); settings=json.loads(y['settings'])
            settings['email_domain']=text(b.get('email_domain'),'邮箱域名',120)
            require(re.fullmatch(r'[a-zA-Z0-9.-]+\.[A-Za-z]{2,}',settings['email_domain']),'邮箱域名格式不正确')
            settings['require_invite']=True
            archive_at=y['archive_at']; authorized_by=y['archive_authorized_by']
            if 'archive_at' in b:
                require(caller['role']=='founder','只有创始者可以设置或取消自动归档',403)
                archive_at=valid_date(b.get('archive_at'),'归档日期',True)
                require(not archive_at or archive_at>today(),'自动归档日期必须晚于今天')
                authorized_by=caller['id'] if archive_at else None
            terms=b.get('terms',[]); require(len(terms)==2,'必须设置两个学期')
            ids={r['id'] for r in g.db.execute('SELECT id FROM terms WHERE year_id=?',(y['id'],))}
            require({t.get('id') for t in terms}==ids,'学期不匹配')
            weights=[]
            for t in terms:
                weight=number(t.get('weight'),0,100,'学期权重'); weights.append(weight)
                open_at=valid_date(t.get('open_at'),'期末任务发布日期',True); due_at=valid_date(t.get('due_at'),'任务截止日期',True)
                require(not(open_at and due_at) or due_at>=open_at,'截止日期不能早于发布日期')
                require(not(archive_at and due_at) or archive_at>due_at,'归档日期必须晚于任务截止日期')
                g.db.execute('UPDATE terms SET weight=?,open_at=?,due_at=? WHERE id=?',(weight,open_at,due_at,t['id']))
            require(abs(sum(weights)-100)<.0001,'两学期权重合计须为100%')
            g.db.execute('UPDATE years SET settings=?,archive_at=?,archive_authorized_by=? WHERE id=?',(js(settings),archive_at,authorized_by,y['id']))
            audit('更新年度规则'); notify_readiness(g.db,active())
        schedule(); return jsonify(ok=True)
    @app.post('/api/members')
    def members():
        admin(); b=body(); rows=b.get('members',[])
        require(isinstance(rows,list) and 0<len(rows)<=300,'每次可录入1至300名成员')
        invitations=[]
        with LOCK,g.db:
            y=editable_year(); require(not g.db.execute('SELECT 1 FROM terms WHERE year_id=? AND dispatched=1',(y['id'],)).fetchone(),'期末任务发布后不能增补名单，请在发布前完成名单核对',409)
            for row in rows:
                name=text(row.get('name'),'姓名',80); prefix=text(row.get('email_prefix'),'邮箱前缀',100).lower(); sid=text(row.get('student_id'),'学号',40).upper()
                require(re.fullmatch(r'[A-Za-z0-9._+-]+',prefix),'邮箱前缀格式不正确，请勿包含 @ 或空格')
                require(re.fullmatch(r'[A-Za-z0-9-]+',sid),'学号格式不正确')
                dept=row.get('department'); position=row.get('position')
                require(dept in DEPARTMENTS and position in POSITIONS,'请使用规定的部门及身份名称')
                require(not g.db.execute("SELECT 1 FROM users WHERE role='founder' AND (student_id=? OR email_prefix=?)",(sid,prefix)).fetchone(),'成员信息不可与创始者账号重复')
                uid=ident(); code=registration_code()
                g.db.execute('INSERT INTO users(id,year_id,name,email_prefix,student_id,department,position,invite_hash,created_at) VALUES(?,?,?,?,?,?,?,?,?)',
                             (uid,y['id'],name,prefix,sid,dept,position,digest(code),now()))
                invitations.append({'id':uid,'name':name,'student_id':sid,'invite':code})
            audit('录入年度成员',str(len(rows))); notify_readiness(g.db,y)
        return jsonify(ok=True,invitations=invitations)
    @app.post('/api/members/<uid>/credential')
    def credential(uid):
        caller=admin(); b=body(); kind=b.get('kind')
        with LOCK,g.db:
            if active(): u=user_in_year(uid)
            else:
                require(caller['role']=='founder','只有创始者可管理待建学年的负责人',403)
                u=g.db.execute("SELECT * FROM users WHERE id=? AND year_id IS NULL AND role='manager'",(uid,)).fetchone()
                require(u,'成员不存在',404)
            require(u['role']!='manager' or caller['role']=='founder','绩效负责人的通行码和密码重置码只能由创始者发放',403)
            code=registration_code() if kind=='invite' else secrets.token_urlsafe(16)
            if kind=='invite':
                require(not u['password_hash'],'已激活账号请使用密码重置')
                g.db.execute('UPDATE users SET invite_hash=? WHERE id=?',(digest(code),uid))
            else:
                require(kind=='reset','未知操作')
                require(u['password_hash'],'未注册成员请先使用8位通行码注册')
                g.db.execute('UPDATE users SET reset_hash=?,reset_expires=? WHERE id=?',(digest(code),(datetime.now(TZ)+timedelta(hours=24)).isoformat(timespec='seconds'),uid))
                g.db.execute('DELETE FROM sessions WHERE user_id=?',(uid,))
            audit('发放通行码' if kind=='invite' else '发放密码重置码',uid)
        return jsonify(code=code,name=u['name'])
    @app.post('/api/manager-invitation')
    def invite_incoming_manager():
        admin(True); b=body()
        with LOCK,g.db:
            require(not active(),'已有学年，请在年度成员中任命负责人',409)
            name=text(b.get('name'),'学校注册姓名',80); prefix=text(b.get('email_prefix'),'NetID',100).lower(); sid=text(b.get('student_id'),'学号',40).upper()
            require(re.fullmatch(r'[A-Za-z0-9._+-]+',prefix) and re.fullmatch(r'[A-Za-z0-9-]+',sid),'NetID 或学号格式不正确')
            dept=b.get('department'); require(dept in DEPARTMENTS,'请选择所属部门')
            require(not g.db.execute("SELECT 1 FROM users WHERE role='founder' AND (student_id=? OR email_prefix=?)",(sid,prefix)).fetchone(),'不可与创始者账号重复')
            old=g.db.execute("SELECT * FROM users WHERE year_id IS NULL AND role='manager'").fetchone()
            require(not old or not old['password_hash'],'待建学年的负责人已注册，可由其直接建立学年',409)
            uid=old['id'] if old else ident(); code=registration_code()
            if old:
                g.db.execute('UPDATE users SET name=?,email_prefix=?,student_id=?,department=?,invite_hash=? WHERE id=?',(name,prefix,sid,dept,digest(code),uid))
            else:
                g.db.execute("INSERT INTO users(id,name,email_prefix,student_id,department,position,role,invite_hash,created_at) VALUES(?,?,?,?,?,'干事','manager',?,?)",(uid,name,prefix,sid,dept,digest(code),now()))
            audit('邀请新学年绩效负责人',uid)
        return jsonify(invitations=[{'id':uid,'name':name,'student_id':sid,'invite':code}])
    @app.post('/api/members/<uid>/edit')
    def edit_member(uid):
        caller=admin(); b=body()
        with LOCK,g.db:
            y=editable_year(); u=user_in_year(uid,y)
            require(not g.db.execute('SELECT 1 FROM tasks WHERE year_id=?',(y['id'],)).fetchone() and not g.db.execute('SELECT 1 FROM project_requests WHERE year_id=?',(y['id'],)).fetchone(),
                    '项目申请或评分任务建立后名单已固定。请在发布任务前完成实名信息核对。',409)
            name=text(b.get('name'),'姓名',80); prefix=text(b.get('email_prefix'),'邮箱前缀',100).lower(); sid=text(b.get('student_id'),'学号',40).upper()
            dept=b.get('department'); position=b.get('position')
            require(re.fullmatch(r'[A-Za-z0-9._+-]+',prefix) and re.fullmatch(r'[A-Za-z0-9-]+',sid),'邮箱前缀或学号格式不正确')
            require(dept in DEPARTMENTS and position in POSITIONS,'部门或身份无效')
            require(u['role']!='manager' or position=='干事','绩效负责人须保留干事身份')
            require(not g.db.execute("SELECT 1 FROM users WHERE role='founder' AND (student_id=? OR email_prefix=?)",(sid,prefix)).fetchone(),'不可与创始者账号重复')
            g.db.execute('UPDATE users SET name=?,email_prefix=?,student_id=?,department=?,position=? WHERE id=?',(name,prefix,sid,dept,position,uid))
            audit('修改年度成员信息',uid)
        return jsonify(ok=True)
    @app.post('/api/appoint')
    def appoint():
        admin(True); b=body()
        invitations=[]
        with LOCK,g.db:
            y=editable_year(); u=user_in_year(b.get('user_id'))
            require(u['position']=='干事','绩效负责人须从本学年干事中任命')
            g.db.execute("UPDATE users SET role='member' WHERE year_id=? AND role='manager'",(y['id'],))
            g.db.execute("UPDATE users SET role='manager' WHERE id=?",(u['id'],))
            # Revoke any code previously issued by a manager before granting this role.
            if not u['password_hash']:
                code=registration_code()
                g.db.execute('UPDATE users SET invite_hash=?,reset_hash=NULL,reset_expires=NULL WHERE id=?',(digest(code),u['id']))
                invitations.append({'id':u['id'],'name':u['name'],'student_id':u['student_id'],'invite':code})
            else:
                g.db.execute('UPDATE users SET reset_hash=NULL,reset_expires=NULL WHERE id=?',(u['id'],))
            audit('任命绩效负责人',u['id'])
        return jsonify(ok=True,invitations=invitations)
    @app.post('/api/activity')
    def activity():
        admin(); b=body()
        with LOCK,g.db:
            y=editable_year(); t=term_in_year(b.get('term_id'),y); title=text(b.get('title'),'活动名称',120)
            mentor=user_in_year(b.get('mentor_id'),y); require(mentor['position']=='干事','mentor 须为本学年干事')
            mentees=b.get('mentee_ids',[]); require(isinstance(mentees,list) and len(mentees)>0 and len(set(mentees))==len(mentees),'请选择至少一名不重复的 mentee')
            require(mentor['id'] not in mentees,'mentor 不可重复列为 mentee')
            for uid in mentees: require(user_in_year(uid,y)['position']=='干事','mentee 须为本学年干事')
            due=valid_date(b.get('due_at'),'截止日期',True); batch=ident(); all_ids=[mentor['id']]+mentees
            g.db.execute('INSERT INTO tasks(id,year_id,term_id,batch_id,title,kind,assignee_id,target_ids,due_at) VALUES(?,?,?,?,?,?,?,?,?)',
                (ident(),y['id'],t['id'],batch,title,'activity_mentor',mentor['id'],js(mentees),due))
            for uid in mentees:
                g.db.execute('INSERT INTO tasks(id,year_id,term_id,batch_id,title,kind,assignee_id,target_ids,due_at) VALUES(?,?,?,?,?,?,?,?,?)',
                    (ident(),y['id'],t['id'],batch,title,'activity_peer',uid,js([p for p in all_ids if p!=uid]),due))
            audit('发布活动评价',title); notify_readiness(g.db,y)
        return jsonify(ok=True,count=len(all_ids))
    @app.post('/api/project-requests')
    def request_project():
        u=actor(); require(u['position']=='部长','仅部长可提交项目完成申请',403); b=body()
        with LOCK,g.db:
            y=editable_year(); t=term_in_year(b.get('term_id'),y); title=text(b.get('title'),'活动名称',120)
            mentor=user_in_year(b.get('mentor_id'),y); require(mentor['position']=='干事','mentor 须为本学年干事')
            mentees=b.get('mentee_ids',[])
            require(isinstance(mentees,list) and mentees and len(set(mentees))==len(mentees),'请选择至少一名不重复的 mentee')
            require(mentor['id'] not in mentees,'mentor 不可重复列为 mentee')
            for uid in mentees: require(user_in_year(uid,y)['position']=='干事','mentee 须为本学年干事')
            due=valid_date(b.get('due_at'),'评价截止日期',True)
            old=g.db.execute("SELECT * FROM project_requests WHERE requester_id=? AND status='pending'",(u['id'],)).fetchone()
            if old:
                require(b.get('revision')==old['revision'],'待审申请已更新，请刷新后再覆盖',409)
                pid=old['id']
                g.db.execute("UPDATE project_requests SET term_id=?,title=?,mentor_id=?,mentee_ids=?,due_at=?,reason='',revision=revision+1,updated_at=? WHERE id=?",
                             (t['id'],title,mentor['id'],js(mentees),due,now(),pid))
            else:
                require(b.get('revision') in (None,0),'原申请已审核，请刷新后提交新申请',409)
                pid=ident()
                g.db.execute('INSERT INTO project_requests(id,year_id,term_id,requester_id,department,title,mentor_id,mentee_ids,due_at,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                             (pid,y['id'],t['id'],u['id'],u['department'],title,mentor['id'],js(mentees),due,now(),now()))
            audit('覆盖项目完成申请' if old else '提交项目完成申请',pid); notify_readiness(g.db,y)
        return jsonify(ok=True,replaced=bool(old))
    @app.post('/api/project-requests/<pid>/review')
    def review_project(pid):
        admin(); b=body()
        with LOCK,g.db:
            y=editable_year(); p=g.db.execute('SELECT * FROM project_requests WHERE id=? AND year_id=?',(pid,y['id'])).fetchone(); require(p,'申请不存在',404)
            decision=b.get('decision'); require(decision in ('approve','return'),'审核操作无效')
            if p['status']=='approved':
                require(decision=='approve','已通过的申请不可退回',409)
                return jsonify(ok=True,count=0,already_approved=True)
            require(b.get('revision')==p['revision'],'部长已修改申请，请刷新核对后再审核',409)
            if decision=='return':
                reason=text(b.get('reason'),'退回修改说明',1000)
                g.db.execute('UPDATE project_requests SET reason=?,reviewed_by=?,revision=revision+1,updated_at=? WHERE id=?',(reason,g.user['id'],now(),pid))
                audit('退回项目完成申请修改',pid); return jsonify(ok=True,count=0)
            mentees=json.loads(p['mentee_ids']); all_ids=[p['mentor_id']]+mentees; batch=ident()
            g.db.execute('INSERT INTO tasks(id,year_id,term_id,batch_id,title,kind,assignee_id,target_ids,due_at) VALUES(?,?,?,?,?,?,?,?,?)',
                         (ident(),y['id'],p['term_id'],batch,p['title'],'activity_mentor',p['mentor_id'],js(mentees),p['due_at']))
            for uid in mentees:
                g.db.execute('INSERT INTO tasks(id,year_id,term_id,batch_id,title,kind,assignee_id,target_ids,due_at) VALUES(?,?,?,?,?,?,?,?,?)',
                             (ident(),y['id'],p['term_id'],batch,p['title'],'activity_peer',uid,js([x for x in all_ids if x!=uid]),p['due_at']))
            g.db.execute("UPDATE project_requests SET status='approved',batch_id=?,reviewed_by=?,reason='',updated_at=? WHERE id=?",(batch,g.user['id'],now(),pid))
            audit('审核通过项目并分发评价',pid); notify_readiness(g.db,y)
        return jsonify(ok=True,count=len(all_ids))
    @app.post('/api/terms/<tid>/dispatch')
    def dispatch_term(tid):
        admin()
        with LOCK,g.db:
            y=editable_year(); t=term_in_year(tid,y); count=dispatch(g.db,t,y); audit('发布期末任务',t['name']); notify_readiness(g.db,y)
        return jsonify(ok=True,count=count)
    @app.get('/api/tasks/<tid>')
    def get_task(tid):
        u=actor(); t=g.db.execute('SELECT * FROM tasks WHERE id=?',(tid,)).fetchone(); require(t,'任务不存在',404)
        require(t['assignee_id']==u['id'] or u['role'] in ('founder','manager'),'无权查看该任务',403)
        return jsonify(task_view(t))
    @app.post('/api/tasks/<tid>')
    def save_task(tid):
        u=actor(); b=body()
        with LOCK,g.db:
            y=editable_year(); t=g.db.execute('SELECT * FROM tasks WHERE id=? AND year_id=?',(tid,y['id'])).fetchone(); require(t,'任务不存在',404)
            require(t['assignee_id']==u['id'],'只能填写分配给自己的任务',403)
            require(t['status']!='submitted','任务已提交，如需修改请联系负责人重新开放',409)
            require(b.get('version')==t['version'],'此任务已在另一页面更新，请重新打开后继续',409)
            complete=b.get('submit') is True; targets={r['id']:r for r in g.db.execute('SELECT * FROM users WHERE year_id=?',(y['id'],))}
            answers=validate_answers(t,b.get('answers'),targets,complete)
            g.db.execute('UPDATE tasks SET answers=?,status=?,saved_at=?,submitted_at=?,version=version+1 WHERE id=?',
                         (js(answers),'submitted' if complete else 'draft',now(),now() if complete else None,tid))
            if complete: audit('提交评价任务',tid)
            notify_readiness(g.db,y)
        return jsonify(ok=True,version=t['version']+1,saved_at=now())
    @app.post('/api/tasks/<tid>/reopen')
    def reopen(tid):
        admin()
        with LOCK,g.db:
            y=editable_year(); t=g.db.execute('SELECT * FROM tasks WHERE id=? AND year_id=?',(tid,y['id'])).fetchone(); require(t,'任务不存在',404)
            g.db.execute("UPDATE tasks SET status='draft',submitted_at=NULL,version=version+1 WHERE id=?",(tid,)); audit('重新开放任务',tid); notify_readiness(g.db,y)
        return jsonify(ok=True)

    def save_upload(y,u):
        upload=request.files.get('file'); require(upload and upload.filename,'请选择证明文件')
        filename=Path(upload.filename.replace('\\','/')).name
        filename=text(filename,'文件名',180); suffix=Path(filename).suffix.lower()
        require(suffix in ('.pdf','.docx','.png','.jpg','.jpeg','.webp'),'仅支持 PDF、DOCX、PNG、JPG 和 WEBP')
        fid=ident(); target=data/'uploads'/fid; size=0
        used=storage_used()
        try:
            with target.open('xb') as stream:
                pending_files[id(g.db)]['created'].append(target)
                while chunk:=upload.stream.read(64*1024):
                    size+=len(chunk); require(size<=MAX_FILE,'单个文件不能超过15 MB',413)
                    require(used+size<=LIMIT-2*1024**2,'存储空间已接近30 GB上限，请先清理或归档',413)
                    stream.write(chunk)
            require(size>0,'文件不能为空')
            with target.open('rb') as stream: head=stream.read(16)
            ok=(suffix=='.pdf' and head.startswith(b'%PDF-')) or (suffix=='.docx' and head.startswith(b'PK')) or (suffix=='.png' and head.startswith(b'\x89PNG\r\n\x1a\n')) or (suffix in ('.jpg','.jpeg') and head.startswith(b'\xff\xd8\xff')) or (suffix=='.webp' and head[:4]==b'RIFF' and head[8:12]==b'WEBP')
            require(ok,'文件内容与扩展名不匹配')
            g.db.execute('INSERT INTO files VALUES(?,?,?,?,?,?)',(fid,y['id'],u['id'],filename,size,now()))
            return fid
        except Exception:
            target.unlink(missing_ok=True); raise
    @app.post('/api/meetings')
    def meetings():
        u=actor(); require(u['position']=='部长','仅部长可上传每周会记',403)
        with LOCK,file_transaction(g.db):
            y=editable_year(); t=term_in_year(request.form.get('term_id'),y)
            dt=datetime.now(TZ).date(); week=f'{dt.isocalendar().year}-W{dt.isocalendar().week:02d}'
            old=g.db.execute('SELECT * FROM meetings WHERE year_id=? AND department=? AND week=?',(y['id'],u['department'],week)).fetchone()
            fid=save_upload(y,u)
            if old:
                g.db.execute('UPDATE meetings SET term_id=?,file_id=?,uploader_id=?,recorder_id=NULL,reviewed=0,reviewed_by=NULL,updated_at=? WHERE id=?',(t['id'],fid,u['id'],now(),old['id']))
                remove_file(g.db,old['file_id'])
            else: g.db.execute('INSERT INTO meetings(id,year_id,term_id,department,week,file_id,uploader_id,updated_at) VALUES(?,?,?,?,?,?,?,?)',(ident(),y['id'],t['id'],u['department'],week,fid,u['id'],now()))
            audit('上传每周会记',week); notify_readiness(g.db,y)
        return jsonify(ok=True,replaced=bool(old),week=week)
    @app.post('/api/meetings/<mid>/review')
    def review_meeting(mid):
        admin(); b=body()
        with LOCK,g.db:
            y=editable_year(); m=g.db.execute('SELECT * FROM meetings WHERE id=? AND year_id=?',(mid,y['id'])).fetchone(); require(m,'会记不存在',404)
            uid=b.get('recorder_id'); u=user_in_year(uid,y)
            require(u['position']=='干事' and u['department']==m['department'],'请选择本部门实际记录会记的干事')
            g.db.execute('UPDATE meetings SET recorder_id=?,reviewed=1,reviewed_by=? WHERE id=?',(uid,g.user['id'],mid)); audit('核实会记记录人',mid); notify_readiness(g.db,y)
        return jsonify(ok=True)
    @app.post('/api/volunteers')
    def volunteers():
        u=actor(); require(u['position']=='干事','仅干事可申报志愿者记录',403)
        with LOCK,file_transaction(g.db):
            y=editable_year(); t=term_in_year(request.form.get('term_id'),y)
            project=text(request.form.get('project'),'项目名称',120); dt=valid_date(request.form.get('event_date'),'活动日期')
            require(dt<=today(),'活动日期不能晚于今天')
            description=text(request.form.get('description',''),'额外描述',2000,False)
            require(not g.db.execute('SELECT 1 FROM volunteers WHERE year_id=? AND user_id=? AND project=? AND event_date=?',(y['id'],u['id'],project,dt)).fetchone(),'同一天的同一项目已申报，请勿重复提交',409)
            fid=save_upload(y,u)
            g.db.execute('INSERT INTO volunteers(id,year_id,term_id,user_id,project,event_date,description,file_id,created_at) VALUES(?,?,?,?,?,?,?,?,?)',
                         (ident(),y['id'],t['id'],u['id'],project,dt,description,fid,now()))
            audit('提交志愿者申报',project); notify_readiness(g.db,y)
        return jsonify(ok=True)
    @app.post('/api/volunteers/<vid>/review')
    def review_volunteer(vid):
        admin(); b=body()
        with LOCK,g.db:
            y=editable_year(); v=g.db.execute('SELECT * FROM volunteers WHERE id=? AND year_id=?',(vid,y['id'])).fetchone(); require(v,'申报不存在',404)
            status=b.get('status'); require(status in ('approved','rejected'),'审批状态无效')
            reason=text(b.get('reason',''),'审批说明',1000,status=='rejected')
            g.db.execute('UPDATE volunteers SET status=?,reason=?,reviewed_by=? WHERE id=?',(status,reason,g.user['id'],vid))
            g.db.execute("DELETE FROM cleared_modules WHERE user_id=? AND term_id=? AND module='volunteer'",(v['user_id'],v['term_id']))
            audit('审批志愿者申报',f'{vid}:{status}'); notify_readiness(g.db,y)
        return jsonify(ok=True)
    @app.get('/api/files/<fid>')
    def get_file(fid):
        u=actor(); f=g.db.execute('SELECT * FROM files WHERE id=?',(fid,)).fetchone(); require(f,'文件不存在',404)
        allowed=u['role'] in ('founder','manager') or f['uploader_id']==u['id']
        if not allowed and u['position']=='部长': allowed=bool(g.db.execute('SELECT 1 FROM meetings WHERE file_id=? AND department=?',(fid,u['department'])).fetchone())
        require(allowed,'无权查看此文件',403)
        require(re.fullmatch('[0-9a-f]{32}',fid),'文件标识无效')
        return send_file(data/'uploads'/fid,as_attachment=True,download_name=f['filename'],mimetype='application/octet-stream')
    @app.post('/api/metrics')
    def metrics():
        admin(); b=body()
        with LOCK,g.db:
            y=editable_year(); t=term_in_year(b.get('term_id'),y)
            for row in b.get('rows',[]):
                u=user_in_year(row.get('user_id'),y); require(u['position']=='干事','只对干事计分')
                reception=number(row.get('receptions'),0,10000,'接待次数',True)
                attendance=number(row.get('attendance'),0,8,'例会出勤分')
                late=number(row.get('training_late'),0,100,'内培无官邮请假迟到次数',True)
                absent=number(row.get('training_absent'),0,100,'内培无官邮请假缺勤次数',True)
                note=text(row.get('note',''),'备注',1000,False)
                g.db.execute('INSERT OR REPLACE INTO metrics VALUES(?,?,?,?,?,?,?,?,?)',(u['id'],t['id'],reception,attendance,late,absent,1,note,now()))
                g.db.execute("DELETE FROM cleared_modules WHERE user_id=? AND term_id=? AND module IN ('reception','meeting','training')",(u['id'],t['id']))
            audit('确认接待与出勤记录',t['name']); notify_readiness(g.db,y)
        return jsonify(ok=True)
    @app.get('/api/scores')
    def scores():
        admin(); y=active(); require(y,'当前没有学年',409); return jsonify(compute(g.db,y))
    @app.get('/api/reference')
    def reference():
        u=actor(); require(u['role'] in ('founder','manager') or u['position'] in ('部长','顾问团'),'无权查看项目表现汇总',403)
        y=active(); require(y,'当前没有学年',409); term=request.args.get('term_id'); term_in_year(term,y)
        members=[dict(r) for r in g.db.execute("SELECT id,name,department FROM users WHERE year_id=? AND position='干事'",(y['id'],))]
        if u['role'] not in ('founder','manager'): members=[m for m in members if m['department']==u['department']]
        by_user={m['id']:{**m,'activities':{},'totals':{grade:0 for grade in GRADES}} for m in members}
        for t in g.db.execute("SELECT * FROM tasks WHERE year_id=? AND term_id=? AND kind LIKE 'activity_%' AND status='submitted'",(y['id'],term)):
            for uid,a in json.loads(t['answers']).items():
                if uid not in by_user: continue
                entry=by_user[uid]['activities'].setdefault(t['batch_id'],{'title':t['title'],'counts':{grade:0 for grade in GRADES},'reasons':[]})
                for value in a['scores'].values(): entry['counts'][value]+=1; by_user[uid]['totals'][value]+=1
                if 'F' in a['scores'].values() and a['comment']: entry['reasons'].append(a['comment'])
        return jsonify(rows=list(by_user.values()))
    @app.post('/api/publish')
    def publish():
        admin()
        with LOCK,g.db:
            y=editable_year(); computed=compute(g.db,y); require(computed['ready'],'资料尚未收齐，不能发布年终成绩',409)
            g.db.execute('DELETE FROM results WHERE year_id=?',(y['id'],))
            for r in computed['annual']:
                g.db.execute('INSERT INTO results VALUES(?,?,?,?,?,?)',(y['id'],r['user_id'],r['total'],r['rank'],int(r['award']),js(r['details'])))
            g.db.execute("UPDATE years SET status='published',published_at=? WHERE id=?",(now(),y['id'])); audit('发布年终成绩')
        return jsonify(ok=True)
    @app.post('/api/unpublish')
    def unpublish():
        admin()
        with LOCK,g.db:
            y=active(); require(y and y['status']=='published','成绩尚未发布',409)
            g.db.execute("UPDATE years SET status='active',published_at=NULL WHERE id=?",(y['id'],)); g.db.execute('DELETE FROM results WHERE year_id=?',(y['id'],)); audit('撤回成绩发布')
        return jsonify(ok=True)
    @app.post('/api/archive')
    def archive_year():
        admin(True); b=body()
        with LOCK,file_transaction(g.db):
            y=active(); require(y,'当前没有学年',409); require(b.get('confirm')==y['name'],'请输入完整学年名称确认归档')
            archive(g.db,y)
        try: g.db.execute('VACUUM')
        except sqlite3.OperationalError: app.logger.error('Database compaction deferred')
        return jsonify(ok=True)
    module_labels={'minister':'部长评分','peer':'干事互评','reception':'校园接待','meeting':'周例会','training':'内培出勤','volunteer':'志愿者'}
    def cleanup_scope(b):
        y=editable_year(); t=term_in_year(b.get('term_id'),y); u=user_in_year(b.get('user_id'),y)
        require(u['position']=='干事','请选择参与评分的干事')
        module=b.get('module'); require(module in module_labels,'请选择一个有效的评分模块')
        return y,t,u,module
    @app.post('/api/cleanup/personal-preview')
    def cleanup_personal_preview():
        admin(True); y,t,u,module=cleanup_scope(body())
        descriptions={
            'minister':'清除各部长、顾问对该成员的本学期评分与文字评价，并单独生成该成员的补评任务。其他被评分人的答案保留。',
            'peer':'清除同部门干事对该成员的本学期评分与文字评价，并单独生成该成员的补评任务。其他被评分人的答案保留。',
            'reception':'清除该成员本学期的接待次数，标记为待重新核实。接待分按全体最高次数换算，相关展示分数会重新计算。',
            'meeting':'清除该成员本学期的例会出勤分及会记记录人认定。原会记文件保留，相关会记返回待核实状态。',
            'training':'清除该成员本学期的内培迟到、缺勤记录，标记为待重新核实，不自动按满分处理。',
            'volunteer':'清除该成员本学期的全部志愿者申报、审批及其证明附件。需要重新申报，或由负责人确认没有志愿记录。'
        }
        return jsonify(year_id=y['id'],user_id=u['id'],term_id=t['id'],module=module,name=u['name'],term=t['name'],label=module_labels[module],description=descriptions[module])
    @app.post('/api/cleanup/personal')
    def cleanup_personal():
        admin(True); b=body()
        with LOCK,file_transaction(g.db):
            y,t,u,module=cleanup_scope(b)
            require(b.get('year_id')==y['id'],'学年已变更，请重新选择清理范围',409)
            require(b.get('confirm')==u['name'],'请输入所选成员姓名确认清理')
            if module in ('minister','peer'):
                for task in g.db.execute('SELECT * FROM tasks WHERE year_id=? AND term_id=? AND kind=?',(y['id'],t['id'],module)).fetchall():
                    target_ids=json.loads(task['target_ids'])
                    if u['id'] not in target_ids: continue
                    if len(target_ids)==1:
                        g.db.execute("UPDATE tasks SET answers='{}',status='pending',saved_at=NULL,submitted_at=NULL,version=version+1 WHERE id=?",(task['id'],))
                    else:
                        answers=json.loads(task['answers']); answers.pop(u['id'],None)
                        target_ids.remove(u['id'])
                        g.db.execute('UPDATE tasks SET target_ids=?,answers=?,version=version+1 WHERE id=?',(js(target_ids),js(answers),task['id']))
                        g.db.execute('INSERT INTO tasks(id,year_id,term_id,batch_id,title,kind,assignee_id,target_ids,due_at) VALUES(?,?,?,?,?,?,?,?,?)',
                                     (ident(),y['id'],t['id'],ident(),task['title']+' · '+u['name']+'补评',module,task['assignee_id'],js([u['id']]),task['due_at']))
            else:
                if module=='volunteer':
                    fids=[r['file_id'] for r in g.db.execute('SELECT file_id FROM volunteers WHERE term_id=? AND user_id=?',(t['id'],u['id']))]
                    g.db.execute('DELETE FROM volunteers WHERE term_id=? AND user_id=?',(t['id'],u['id']))
                    for fid in fids: remove_file(g.db,fid)
                else:
                    g.db.execute('INSERT OR IGNORE INTO metrics(user_id,term_id) VALUES(?,?)',(u['id'],t['id']))
                    columns={'reception':'receptions=0','meeting':'attendance=NULL','training':'training_late=0,training_absent=0'}
                    g.db.execute(f'UPDATE metrics SET {columns[module]},updated_at=? WHERE user_id=? AND term_id=?',(now(),u['id'],t['id']))
                    if module=='meeting':
                        g.db.execute('UPDATE meetings SET recorder_id=NULL,reviewed=0,reviewed_by=NULL,updated_at=? WHERE term_id=? AND recorder_id=?',(now(),t['id'],u['id']))
                g.db.execute('INSERT OR REPLACE INTO cleared_modules VALUES(?,?,?,?)',(u['id'],t['id'],module,now()))
            audit('清理个人评分模块',js({'user_id':u['id'],'term_id':t['id'],'module':module})); notify_readiness(g.db,y)
        return jsonify(ok=True)
    @app.post('/api/volunteers/confirm-empty')
    def confirm_empty_volunteering():
        admin(); b=body()
        with LOCK,g.db:
            y=editable_year(); t=term_in_year(b.get('term_id'),y); u=user_in_year(b.get('user_id'),y)
            require(not g.db.execute('SELECT 1 FROM volunteers WHERE term_id=? AND user_id=?',(t['id'],u['id'])).fetchone(),'仍有申报，请通过审批核实记录',409)
            g.db.execute("DELETE FROM cleared_modules WHERE term_id=? AND user_id=? AND module='volunteer'",(t['id'],u['id']))
            audit('确认清理后无志愿记录',u['id']); notify_readiness(g.db,y)
        return jsonify(ok=True)
    @app.post('/api/cleanup/all')
    def cleanup_all():
        caller=admin(True); rate_limit(); b=body()
        require(b.get('confirm')=='清除所有记录','请输入“清除所有记录”确认')
        require(check_password(b.get('password',''),caller['password_hash']),'创始者密码不正确',403)
        with LOCK,file_transaction(g.db):
            fids=[r['id'] for r in g.db.execute('SELECT id FROM files')]
            for table in ('results','meetings','volunteers','tasks','project_requests','notifications','cleared_modules','metrics','archives','audit'):
                g.db.execute(f'DELETE FROM {table}')
            for fid in fids: remove_file(g.db,fid)
            g.db.execute("DELETE FROM users WHERE role!='founder'")
            g.db.execute('DELETE FROM terms'); g.db.execute('DELETE FROM years')
        try: g.db.execute('VACUUM')
        except sqlite3.OperationalError: app.logger.error('Database compaction deferred')
        return jsonify(ok=True)
    @app.get('/api/audit')
    def audit_list():
        admin(); return jsonify(rows=[dict(r) for r in g.db.execute('SELECT a.action,a.detail,a.created_at,u.name FROM audit a LEFT JOIN users u ON u.id=a.actor_id ORDER BY a.created_at DESC LIMIT 200')])

    @app.get('/api/export/<kind>')
    def export(kind):
        admin(); from exports import make_export
        y=active(); blob,name=make_export(g.db,kind,y,request.args)
        return send_file(blob,as_attachment=True,download_name=name,mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    return app

def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--data-dir'); parser.add_argument('--port',type=int,default=8765); parser.add_argument('--lan',action='store_true')
    args=parser.parse_args(); app=create_app(args.data_dir)
    def maintenance():
        while True:
            try: app.extensions['schedule']()
            except Exception as e: logging.error('Scheduled maintenance failed: %s',type(e).__name__)
            time.sleep(30)
    threading.Thread(target=maintenance,daemon=True).start()
    from waitress import serve
    print(f'Campus Ambassador: http://127.0.0.1:{args.port}',flush=True)
    serve(app,host='0.0.0.0' if args.lan else '127.0.0.1',port=args.port,threads=4,max_request_body_size=MAX_FILE+1024**2,channel_timeout=30,connection_limit=50)
if __name__=='__main__': main()
