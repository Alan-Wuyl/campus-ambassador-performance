PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS years (
 id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, status TEXT NOT NULL DEFAULT 'active',
 settings TEXT NOT NULL, created_at TEXT NOT NULL, published_at TEXT, archive_at TEXT, archive_authorized_by TEXT
);
CREATE TABLE IF NOT EXISTS users (
 id TEXT PRIMARY KEY, year_id TEXT REFERENCES years(id), name TEXT NOT NULL,
 email_prefix TEXT NOT NULL, student_id TEXT NOT NULL, department TEXT NOT NULL,
 position TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'member', password_hash TEXT,
 invite_hash TEXT, reset_hash TEXT, reset_expires TEXT, rules_seen TEXT, created_at TEXT NOT NULL,
 UNIQUE(year_id,student_id), UNIQUE(year_id,email_prefix)
);
CREATE TABLE IF NOT EXISTS sessions (
 token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 expires TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS terms (
 id TEXT PRIMARY KEY, year_id TEXT NOT NULL REFERENCES years(id), name TEXT NOT NULL,
 weight REAL, open_at TEXT, due_at TEXT, dispatched INTEGER NOT NULL DEFAULT 0,
 UNIQUE(year_id,name)
);
CREATE TABLE IF NOT EXISTS tasks (
 id TEXT PRIMARY KEY, year_id TEXT NOT NULL REFERENCES years(id), term_id TEXT NOT NULL REFERENCES terms(id),
 batch_id TEXT NOT NULL, title TEXT NOT NULL, kind TEXT NOT NULL,
 assignee_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 target_ids TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', answers TEXT NOT NULL DEFAULT '{}',
 due_at TEXT, saved_at TEXT, submitted_at TEXT, version INTEGER NOT NULL DEFAULT 0,
 UNIQUE(batch_id,assignee_id,kind)
);
CREATE TABLE IF NOT EXISTS project_requests (
 id TEXT PRIMARY KEY, year_id TEXT NOT NULL REFERENCES years(id), term_id TEXT NOT NULL REFERENCES terms(id),
 requester_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE, department TEXT NOT NULL,
 title TEXT NOT NULL, mentor_id TEXT NOT NULL REFERENCES users(id), mentee_ids TEXT NOT NULL,
 due_at TEXT, status TEXT NOT NULL DEFAULT 'pending', reason TEXT NOT NULL DEFAULT '',
 revision INTEGER NOT NULL DEFAULT 1, batch_id TEXT, reviewed_by TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_project_requests_one_pending ON project_requests(requester_id) WHERE status='pending';
CREATE INDEX IF NOT EXISTS idx_project_requests_year ON project_requests(year_id,status);
CREATE TABLE IF NOT EXISTS files (
 id TEXT PRIMARY KEY, year_id TEXT NOT NULL REFERENCES years(id),
 uploader_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 filename TEXT NOT NULL, size INTEGER NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meetings (
 id TEXT PRIMARY KEY, year_id TEXT NOT NULL REFERENCES years(id), term_id TEXT NOT NULL REFERENCES terms(id),
 department TEXT NOT NULL, week TEXT NOT NULL, file_id TEXT NOT NULL REFERENCES files(id),
 uploader_id TEXT NOT NULL REFERENCES users(id), recorder_id TEXT REFERENCES users(id),
 reviewed INTEGER NOT NULL DEFAULT 0, reviewed_by TEXT, updated_at TEXT NOT NULL,
 UNIQUE(year_id,department,week)
);
CREATE TABLE IF NOT EXISTS volunteers (
 id TEXT PRIMARY KEY, year_id TEXT NOT NULL REFERENCES years(id), term_id TEXT NOT NULL REFERENCES terms(id),
 user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 project TEXT NOT NULL, event_date TEXT NOT NULL, description TEXT NOT NULL,
 file_id TEXT NOT NULL REFERENCES files(id), status TEXT NOT NULL DEFAULT 'pending',
 reason TEXT NOT NULL DEFAULT '', reviewed_by TEXT, created_at TEXT NOT NULL,
 UNIQUE(year_id,user_id,project,event_date)
);
CREATE TABLE IF NOT EXISTS metrics (
 user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 term_id TEXT NOT NULL REFERENCES terms(id), receptions INTEGER NOT NULL DEFAULT 0,
 attendance REAL, training_late INTEGER NOT NULL DEFAULT 0, training_absent INTEGER NOT NULL DEFAULT 0,
 confirmed INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '', updated_at TEXT,
 PRIMARY KEY(user_id,term_id)
);
CREATE TABLE IF NOT EXISTS results (
 year_id TEXT NOT NULL REFERENCES years(id), user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 total REAL NOT NULL, rank INTEGER NOT NULL, award INTEGER NOT NULL, details TEXT NOT NULL,
 PRIMARY KEY(year_id,user_id)
);
CREATE TABLE IF NOT EXISTS cleared_modules (
 user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 term_id TEXT NOT NULL REFERENCES terms(id) ON DELETE CASCADE,
 module TEXT NOT NULL, cleared_at TEXT NOT NULL,
 PRIMARY KEY(user_id,term_id,module)
);
CREATE TABLE IF NOT EXISTS archives (
 id TEXT PRIMARY KEY, year_name TEXT NOT NULL, name TEXT NOT NULL, final_score REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS notifications (
 id TEXT PRIMARY KEY, year_id TEXT REFERENCES years(id), key TEXT NOT NULL UNIQUE,
 title TEXT NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
 id TEXT PRIMARY KEY, year_id TEXT, actor_id TEXT, action TEXT NOT NULL,
 detail TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_users_year ON users(year_id);
CREATE INDEX IF NOT EXISTS idx_tasks_assignee ON tasks(assignee_id,status);
CREATE INDEX IF NOT EXISTS idx_tasks_year_term ON tasks(year_id,term_id);
CREATE INDEX IF NOT EXISTS idx_volunteers_year ON volunteers(year_id,status);
CREATE INDEX IF NOT EXISTS idx_sessions_expiry ON sessions(expires);
