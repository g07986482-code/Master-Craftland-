#!/usr/bin/env python3
"""CRAFTLAND V2 web dashboard. Keeps the existing Runner and SQLite schema."""
from __future__ import annotations
import os, sys, re, json, time, secrets, sqlite3, hashlib
from pathlib import Path
from functools import wraps
from datetime import datetime

ROOT = Path(__file__).resolve().parents[1]
WEB = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(WEB))
from envloader import load_env
load_env(ROOT / '.env', WEB / '.env')
DATA_DIR = Path(os.environ.get('JNL_DATA_DIR', str(WEB / 'instance'))).expanduser()
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / 'jnlnalso.db'
os.environ.setdefault('JNL_EMBEDDED_WORKER', '0')
os.environ.setdefault('JNL_TG_BOT', '0')
os.environ.setdefault('JNL_POOL_MONITOR', '0')
os.environ.setdefault('JNL_TG_BACKUP', '0')
os.environ.setdefault('JNL_ROTATION', '0')

from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify, abort
from werkzeug.security import generate_password_hash, check_password_hash
import schema
from runner import RunnerManager

app = Flask(__name__, template_folder='templates', static_folder='static')
app.config.update(
    SECRET_KEY=os.environ.get('JNL_WEB_SECRET') or secrets.token_hex(32),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    SESSION_COOKIE_SECURE=os.environ.get('JNL_COOKIE_SECURE', '0') == '1',
    PERMANENT_SESSION_LIFETIME=60 * 60 * 12,
    MAX_CONTENT_LENGTH=2 * 1024 * 1024,
)
manager = RunnerManager()


def dbconn():
    c = sqlite3.connect(DB_PATH, timeout=25)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    c.execute('PRAGMA busy_timeout=25000')
    return c


def now():
    return time.strftime('%Y-%m-%d %H:%M:%S')


def init_db():
    with dbconn() as db:
        schema.ensure_schema(db, stamp=now())
        db.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('registration_open','1')")
        db.commit()


def ensure_access_schema():
    """Add access-key support without replacing existing users or match data."""
    with dbconn() as db:
        cols = {r['name'] for r in db.execute('PRAGMA table_info(users)').fetchall()}
        if 'access_key_id' not in cols:
            db.execute('ALTER TABLE users ADD COLUMN access_key_id INTEGER')
        db.execute("""CREATE TABLE IF NOT EXISTS access_keys (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            key_hash TEXT NOT NULL UNIQUE,
            label TEXT NOT NULL DEFAULT 'User key',
            duration_hours REAL NOT NULL,
            max_uses INTEGER NOT NULL DEFAULT 1,
            uses INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            activated_at TEXT,
            expires_at TEXT,
            revoked INTEGER NOT NULL DEFAULT 0,
            created_by INTEGER
        )""")
        db.commit()


def _key_hash(value):
    return hashlib.sha256((value or '').strip().encode('utf-8')).hexdigest()


def _owner_key():
    return os.environ.get('OWNER_ACCESS_KEY', 'CRAFT-MASTER-436').strip()


def _ensure_owner():
    """Adopt the legacy hidden admin row, preserving its accounts and history."""
    with dbconn() as db:
        row = db.execute("SELECT id FROM users WHERE role='admin' ORDER BY id LIMIT 1").fetchone()
        if row:
            owner_id = row['id']
            db.execute("UPDATE users SET role='admin',status='approved',like_access=1 WHERE id=?", (owner_id,))
        else:
            stamp = now()
            uname = 'MASTER_OWNER'
            row = db.execute('SELECT id FROM users WHERE username=?', (uname,)).fetchone()
            if row:
                owner_id = row['id']
                db.execute("UPDATE users SET role='admin',status='approved',like_access=1 WHERE id=?", (owner_id,))
            else:
                cur = db.execute("INSERT INTO users(username,password_hash,role,status,created_at,like_access) VALUES(?,?, 'admin','approved',?,1)",
                                 (uname, generate_password_hash(secrets.token_urlsafe(48)), stamp))
                owner_id = cur.lastrowid
        db.commit()
    return owner_id


def current_user():
    uid = session.get('user_id')
    if not uid:
        return None
    with dbconn() as db:
        row = db.execute('SELECT id,username,role,status,like_access,id_limit,created_at,access_key_id FROM users WHERE id=?', (uid,)).fetchone()
        key_expiry = None
        if row and row['access_key_id']:
            keyrow = db.execute('SELECT revoked,expires_at FROM access_keys WHERE id=?', (row['access_key_id'],)).fetchone()
            if not keyrow or keyrow['revoked'] or (keyrow['expires_at'] and keyrow['expires_at'] <= now()):
                row = None
            elif keyrow:
                key_expiry = keyrow['expires_at']
    if not row or row['status'] != 'approved':
        session.clear()
        return None
    result = dict(row)
    result['access_expires_at'] = key_expiry
    result['access_expires_epoch'] = int(datetime.strptime(key_expiry, '%Y-%m-%d %H:%M:%S').timestamp() * 1000) if key_expiry else None
    if result.get('role') == 'admin' and result.get('username') == '__jnl_local__':
        result['username'] = 'MASTER OWNER'
    return result


def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        user = current_user()
        if not user:
            flash('Please sign in to continue.', 'warning')
            return redirect(url_for('login'))
        return fn(user, *args, **kwargs)
    return wrapped


def admin_required(fn):
    @wraps(fn)
    @login_required
    def wrapped(user, *args, **kwargs):
        if user['role'] != 'admin' or not session.get('owner_access'):
            abort(403)
        return fn(user, *args, **kwargs)
    return wrapped


def csrf_token():
    if '_csrf' not in session:
        session['_csrf'] = secrets.token_urlsafe(24)
    return session['_csrf']


@app.before_request
def protect_posts():
    if request.method == 'POST':
        token = request.form.get('_csrf') or request.headers.get('X-CSRF-Token')
        if not token or not secrets.compare_digest(token, session.get('_csrf', '')):
            abort(400, 'Security token expired. Refresh the page and try again.')


@app.context_processor
def inject_globals():
    return {'me': current_user(), 'csrf': csrf_token, 'brand': 'MASTER OFFICIAL', 'now_text': now()}


def get_setting(db, key, default=''):
    row = db.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
    return row['value'] if row else default


def log_activity(actor, action, detail=''):
    with dbconn() as db:
        db.execute('INSERT INTO activity_log(actor_id,actor_name,action,detail,created_at) VALUES(?,?,?,?,?)',
                   (actor['id'] if actor else None, actor['username'] if actor else 'system', action, detail[:500], now()))
        db.commit()


def map_code(raw):
    code = (raw or '').strip().lstrip('#').strip()
    if code.upper().startswith('FREEFIRE'):
        code = code[len('FREEFIRE'):].split('/', 1)[0]
        if len(code) != 36:
            raise ValueError('Craftland ID must contain exactly 36 characters.')
        return code, 'CRAFTLAND'
    if len(code) == 36:
        return code, 'CRAFTLAND'
    if len(code) == 6:
        return code.upper(), 'BR'
    raise ValueError('Enter a 6-character BR code or 36-character Craftland ID.')


@app.route('/')
def index():
    return redirect(url_for('dashboard') if current_user() else url_for('login'))


@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user():
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        raw = request.form.get('access_key', '').strip()
        if not raw or len(raw) > 160:
            flash('Enter a valid access key.', 'danger')
            return render_template('auth.html', mode='login')
        # Owner key is never stored in the database and grants the single owner account.
        if secrets.compare_digest(raw, _owner_key()):
            owner_id = _ensure_owner()
            session.clear(); session['user_id'] = owner_id; session['owner_access'] = True; session.permanent = True; csrf_token()
            with dbconn() as db:
                db.execute('UPDATE users SET last_login=? WHERE id=?', (now(), owner_id)); db.commit()
            owner = current_user()
            log_activity(owner, 'Owner access granted', 'Owner master key login')
            return redirect(url_for('dashboard'))
        digest = _key_hash(raw)
        with dbconn() as db:
            keyrow = db.execute('SELECT * FROM access_keys WHERE key_hash=? AND revoked=0', (digest,)).fetchone()
            if not keyrow:
                flash('Access key invalid or revoked.', 'danger')
            elif keyrow['expires_at'] and keyrow['expires_at'] <= now():
                flash('This access key has expired.', 'warning')
            elif keyrow['uses'] >= keyrow['max_uses']:
                flash('This access key has reached its activation limit.', 'warning')
            else:
                stamp = now()
                if not keyrow['activated_at']:
                    expiry = datetime.fromtimestamp(time.time() + float(keyrow['duration_hours']) * 3600).strftime('%Y-%m-%d %H:%M:%S')
                    db.execute('UPDATE access_keys SET activated_at=?,expires_at=? WHERE id=?', (stamp, expiry, keyrow['id']))
                else:
                    expiry = keyrow['expires_at']
                uname = 'CRAFT_USER_' + secrets.token_hex(5).upper()
                cur = db.execute("INSERT INTO users(username,password_hash,role,status,created_at,last_login,like_access,access_key_id) VALUES(?,?,'user','approved',?,?,1,?)",
                                 (uname, generate_password_hash(secrets.token_urlsafe(40)), stamp, stamp, keyrow['id']))
                db.execute('UPDATE access_keys SET uses=uses+1 WHERE id=?', (keyrow['id'],))
                db.commit()
                user_id = cur.lastrowid
                session.clear(); session['user_id'] = user_id; session.permanent = True; csrf_token()
                log_activity({'id': user_id, 'username': uname}, 'Access key activated', f'Key #{keyrow["id"]}; expires {expiry}')
                return redirect(url_for('dashboard'))
    return render_template('auth.html', mode='login')


@app.route('/logout', methods=['POST'])
@login_required
def logout(user):
    log_activity(user, 'Signed out')
    session.clear()
    return redirect(url_for('login'))


@app.route('/dashboard')
@login_required
def dashboard(user):
    with dbconn() as db:
        accounts = db.execute("SELECT COUNT(*) total, SUM(status='idle') idle, SUM(status='online') online, SUM(status='offline') offline FROM bot_accounts WHERE user_id=?", (user['id'],)).fetchone()
        run = db.execute('SELECT * FROM match_runs WHERE user_id=? ORDER BY id DESC LIMIT 1', (user['id'],)).fetchone()
        history = db.execute('SELECT id,map_code,status,joined,total_bots,points,likes_sent,started_at FROM match_runs WHERE user_id=? ORDER BY id DESC LIMIT 6', (user['id'],)).fetchall()
        logs = db.execute('SELECT level,message,created_at FROM bot_logs WHERE user_id=? ORDER BY id DESC LIMIT 7', (user['id'],)).fetchall()
    return render_template('dashboard.html', accounts=dict(accounts), run=dict(run) if run else None,
                           history=[dict(x) for x in history], logs=[dict(x) for x in reversed(logs)],
                           running=manager.is_running(user['id']))


@app.route('/accounts')
@login_required
def accounts_page(user):
    with dbconn() as db:
        rows = db.execute('SELECT id,uid,status,fail_streak,matches_joined,last_error,updated_at FROM bot_accounts WHERE user_id=? ORDER BY id DESC LIMIT 500', (user['id'],)).fetchall()
    return render_template('accounts.html', accounts=[dict(x) for x in rows])


@app.route('/accounts/import', methods=['POST'])
@login_required
def import_accounts(user):
    upload = request.files.get('accounts_file')
    if not upload or not upload.filename:
        flash('Choose a TXT or JSON account file.', 'danger'); return redirect(url_for('accounts_page'))
    raw = upload.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        flash('File is too large (maximum 1 MB).', 'danger'); return redirect(url_for('accounts_page'))
    try:
        content = raw.decode('utf-8-sig')
        try:
            data = json.loads(content)
            if isinstance(data, dict):
                data = next((data[k] for k in ('accounts','data','users','ids','list') if isinstance(data.get(k), list)), [])
            if not isinstance(data, list): raise ValueError('JSON must contain an account list.')
            pairs = []
            for item in data:
                if isinstance(item, dict):
                    uid = str(item.get('uid') or item.get('id') or '').strip()
                    pwd = str(item.get('password') or item.get('pass') or '').strip()
                    if uid and pwd: pairs.append((uid, pwd))
        except json.JSONDecodeError:
            pairs = []
            for line in content.splitlines():
                line = line.strip()
                if not line or line.startswith('#'): continue
                bits = re.split(r'[\s|:,]+', line, maxsplit=1)
                if len(bits) == 2 and all(bits): pairs.append(tuple(bits))
        unique = list({u: (u, p) for u, p in pairs}.values())
        if not unique: raise ValueError('No valid UID/password pairs found.')
        with dbconn() as db:
            db.execute('DELETE FROM bot_accounts WHERE user_id=?', (user['id'],))
            stamp = now()
            db.executemany("INSERT INTO bot_accounts(user_id,uid,password,status,created_at,updated_at) VALUES(?,?,?,'idle',?,?)",
                           [(user['id'], u, p, stamp, stamp) for u, p in unique])
            db.commit()
        log_activity(user, 'Imported accounts', f'{len(unique)} unique accounts; previous pool replaced')
        flash(f'Imported {len(unique)} accounts successfully.', 'success')
    except Exception as exc:
        flash(str(exc), 'danger')
    return redirect(url_for('accounts_page'))


@app.route('/accounts/<int:account_id>/delete', methods=['POST'])
@login_required
def delete_account(user, account_id):
    with dbconn() as db:
        db.execute('DELETE FROM bot_accounts WHERE id=? AND user_id=?', (account_id, user['id']))
        db.commit()
    log_activity(user, 'Deleted account', f'Account row #{account_id}')
    flash('Account removed.', 'success')
    return redirect(url_for('accounts_page'))


@app.route('/session/start', methods=['POST'])
@login_required
def start_session(user):
    if not user.get('like_access') and user['role'] != 'admin':
        flash('Your account does not have session access yet. Contact admin.', 'warning')
        return redirect(url_for('dashboard'))
    if manager.is_running(user['id']):
        flash('A session is already running for this account.', 'warning'); return redirect(url_for('dashboard'))
    try:
        map_id, kind = map_code(request.form.get('map_code'))
        match_time = max(10, min(86400, float(request.form.get('match_time', 150))))
        delay = max(0, min(86400, float(request.form.get('delay', 3))))
        rounds = max(1, min(999999999, int(request.form.get('rounds', 1))))
        with dbconn() as db:
            rows = db.execute('SELECT * FROM bot_accounts WHERE user_id=? ORDER BY id', (user['id'],)).fetchall()
            if not rows: raise ValueError('Import accounts before starting a session.')
            max_concurrency = min(len(rows), 1000)
            concurrency = max(1, min(max_concurrency, int(request.form.get('concurrency', max_concurrency))))
            stamp = now()
            db.execute("UPDATE bot_accounts SET status='idle',fail_streak=0,last_error=NULL WHERE user_id=?", (user['id'],))
            cur = db.execute("INSERT INTO match_runs(user_id,map_code,code_type,match_time,delay,rounds,concurrency,status,total_bots,started_at) VALUES(?,?,?,?,?,?,?,'starting',?,?)",
                             (user['id'], map_id, kind, match_time, delay, rounds, concurrency, len(rows), stamp))
            run_id = cur.lastrowid; db.commit()
        manager.start(run_id=run_id, user_id=user['id'], accounts=[dict(r) for r in rows], map_code=map_id,
                      match_time=match_time, delay=delay, rounds=rounds, concurrency=concurrency,
                      like_api_url=os.environ.get('LIKE_API_URL', 'https://clientbp.freefireind.in/SendWorkshopLike').strip())
        log_activity(user, 'Started session', f'Run #{run_id} · {kind}')
        flash(f'Session #{run_id} started.', 'success')
    except Exception as exc:
        if 'run_id' in locals():
            with dbconn() as db:
                db.execute("UPDATE match_runs SET status='failed',stopped_at=?,error=? WHERE id=?", (now(), str(exc)[:500], run_id)); db.commit()
        flash(str(exc), 'danger')
    return redirect(url_for('dashboard'))


@app.route('/session/stop', methods=['POST'])
@login_required
def stop_session(user):
    stopped = manager.stop(user['id'], wait=4)
    log_activity(user, 'Stop requested' if stopped else 'Stop requested with no active runner')
    flash('Stop request sent.' if stopped else 'No active session is running.', 'success' if stopped else 'warning')
    return redirect(url_for('dashboard'))


@app.route('/history')
@login_required
def history_page(user):
    with dbconn() as db:
        rows = db.execute('SELECT * FROM match_runs WHERE user_id=? ORDER BY id DESC LIMIT 100', (user['id'],)).fetchall()
    return render_template('history.html', runs=[dict(x) for x in rows])


@app.route('/api/live')
@login_required
def live_api(user):
    with dbconn() as db:
        run = db.execute('SELECT id,map_code,code_type,status,total_bots,joined,points,likes_sent,started_at,stopped_at,error FROM match_runs WHERE user_id=? ORDER BY id DESC LIMIT 1', (user['id'],)).fetchone()
        logs = db.execute('SELECT level,message,created_at FROM bot_logs WHERE user_id=? ORDER BY id DESC LIMIT 15', (user['id'],)).fetchall()
        counts = db.execute("SELECT COUNT(*) total,SUM(status='idle') idle,SUM(status='online') online,SUM(status='offline') offline FROM bot_accounts WHERE user_id=?", (user['id'],)).fetchone()
    return jsonify({'run': dict(run) if run else None, 'logs': [dict(x) for x in reversed(logs)], 'accounts': dict(counts), 'running': manager.is_running(user['id'])})


@app.route('/admin')
@admin_required
def admin(user):
    with dbconn() as db:
        users = db.execute("SELECT id,CASE WHEN username='__jnl_local__' THEN 'MASTER OWNER' ELSE username END AS username,role,status,like_access,id_limit,created_at,last_login FROM users ORDER BY id DESC LIMIT 200").fetchall()
        totals = {
            'users': db.execute('SELECT COUNT(*) n FROM users').fetchone()['n'],
            'pending': db.execute("SELECT COUNT(*) n FROM users WHERE status='pending'").fetchone()['n'],
            'accounts': db.execute('SELECT COUNT(*) n FROM bot_accounts').fetchone()['n'],
            'runs': db.execute('SELECT COUNT(*) n FROM match_runs').fetchone()['n'],
        }
        activity = db.execute('SELECT actor_name,action,detail,created_at FROM activity_log ORDER BY id DESC LIMIT 12').fetchall()
        reg_open = get_setting(db, 'registration_open', '1') == '1'
        keys = db.execute('SELECT id,label,duration_hours,max_uses,uses,created_at,activated_at,expires_at,revoked FROM access_keys ORDER BY id DESC LIMIT 50').fetchall()
    new_key = session.pop('new_access_key', None)
    return render_template('admin.html', users=[dict(x) for x in users], totals=totals, activity=[dict(x) for x in activity], reg_open=reg_open, keys=[dict(x) for x in keys], new_key=new_key)


@app.route('/admin/users/<int:user_id>', methods=['POST'])
@admin_required
def admin_user_action(admin_user, user_id):
    action = request.form.get('action')
    if user_id == admin_user['id'] and action in ('ban', 'reject', 'role_user'):
        flash('You cannot disable your own admin account.', 'danger'); return redirect(url_for('admin'))
    with dbconn() as db:
        target = db.execute('SELECT * FROM users WHERE id=?', (user_id,)).fetchone()
        if not target:
            abort(404)
        if action == 'approve':
            db.execute("UPDATE users SET status='approved' WHERE id=?", (user_id,))
        elif action == 'reject':
            db.execute("UPDATE users SET status='rejected' WHERE id=?", (user_id,))
        elif action == 'ban':
            db.execute("UPDATE users SET status='banned' WHERE id=?", (user_id,))
        elif action == 'unban':
            db.execute("UPDATE users SET status='approved' WHERE id=?", (user_id,))
        elif action == 'toggle_access':
            db.execute('UPDATE users SET like_access=CASE WHEN like_access=1 THEN 0 ELSE 1 END WHERE id=?', (user_id,))
        else:
            abort(400)
        db.commit()
    log_activity(admin_user, f'Admin {action}', f'{target["username"]} (#{user_id})')
    flash(f'Updated {target["username"]}.', 'success')
    return redirect(url_for('admin'))


@app.route('/admin/keys', methods=['POST'])
@admin_required
def create_access_key(user):
    try:
        hours = float(request.form.get('duration_hours', '24'))
        max_uses = int(request.form.get('max_uses', '1'))
        label = (request.form.get('label') or 'Temporary user').strip()[:60]
        if not (0.25 <= hours <= 8760): raise ValueError('Duration must be between 0.25 and 8760 hours.')
        if not (1 <= max_uses <= 100): raise ValueError('Activations must be between 1 and 100.')
        raw = 'CRAFT-' + secrets.token_hex(3).upper() + '-' + secrets.token_hex(4).upper()
        with dbconn() as db:
            db.execute('INSERT INTO access_keys(key_hash,label,duration_hours,max_uses,created_at,created_by) VALUES(?,?,?,?,?,?)',
                       (_key_hash(raw), label, hours, max_uses, now(), user['id']))
            db.commit()
        session['new_access_key'] = raw
        log_activity(user, 'Generated access key', f'{label}; {hours:g} hours; {max_uses} activation(s)')
        flash('Access key generated. Copy it now; it will not be shown again.', 'success')
    except Exception as exc:
        flash(str(exc), 'danger')
    return redirect(url_for('admin'))


@app.route('/admin/keys/<int:key_id>/revoke', methods=['POST'])
@admin_required
def revoke_access_key(user, key_id):
    with dbconn() as db:
        db.execute('UPDATE access_keys SET revoked=1 WHERE id=?', (key_id,))
        db.commit()
    log_activity(user, 'Revoked access key', f'Key #{key_id}')
    flash('Key revoked. Active sessions using it will be blocked.', 'success')
    return redirect(url_for('admin'))


@app.route('/terminal')
@login_required
def terminal_page(user):
    return render_template('terminal.html')


@app.route('/api/terminal')
@login_required
def terminal_api(user):
    after = max(0, int(request.args.get('after', '0') or 0))
    with dbconn() as db:
        rows = db.execute('SELECT id,level,message,created_at FROM bot_logs WHERE user_id=? AND id>? ORDER BY id ASC LIMIT 250', (user['id'], after)).fetchall()
        latest = db.execute('SELECT COALESCE(MAX(id),0) n FROM bot_logs WHERE user_id=?', (user['id'],)).fetchone()['n']
        run = db.execute('SELECT id,status,joined,total_bots,points,likes_sent FROM match_runs WHERE user_id=? ORDER BY id DESC LIMIT 1', (user['id'],)).fetchone()
    return jsonify({'logs':[dict(x) for x in rows], 'latest':latest, 'run':dict(run) if run else None, 'server_time':now()})


@app.route('/admin/settings', methods=['POST'])
@admin_required
def admin_settings(user):
    value = '1' if request.form.get('registration_open') == '1' else '0'
    with dbconn() as db:
        db.execute("INSERT INTO settings(key,value) VALUES('registration_open',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (value,)); db.commit()
    log_activity(user, 'Changed registration setting', f'registration_open={value}')
    flash('Settings saved.', 'success')
    return redirect(url_for('admin'))


@app.errorhandler(403)
def forbidden(_):
    return render_template('error.html', code=403, message='You do not have permission to view this page.'), 403


@app.errorhandler(404)
def not_found(_):
    return render_template('error.html', code=404, message='The page you requested was not found.'), 404


init_db()
ensure_access_schema()
if __name__ == '__main__':
    host = os.environ.get('JNL_WEB_HOST', '0.0.0.0')
    port = int(os.environ.get('PORT', os.environ.get('JNL_WEB_PORT', '8080')))
    debug = os.environ.get('JNL_WEB_DEBUG', '0') == '1'
    app.run(host=host, port=port, debug=debug, threaded=True)
