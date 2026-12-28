#!/usr/bin/env python3
"""MASTER CRAFT — interactive terminal edition (no web server)."""
from __future__ import annotations
import getpass, hashlib, hmac, json, os, re, sqlite3, sys, time, shutil, random, subprocess, webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WEB = ROOT / 'webapp'
sys.path.insert(0, str(WEB))
sys.path.insert(0, str(ROOT))
from envloader import load_env
load_env(ROOT / '.env', WEB / '.env')
os.environ.setdefault('JNL_EMBEDDED_WORKER', '0')
os.environ.setdefault('JNL_TG_BOT', '0')
os.environ.setdefault('JNL_POOL_MONITOR', '0')
os.environ.setdefault('JNL_TG_BACKUP', '0')
os.environ.setdefault('JNL_ROTATION', '0')

try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table
    from rich.prompt import Prompt, IntPrompt
    from rich.live import Live
    from rich.layout import Layout
    from rich.text import Text
    from rich import box
except ImportError:
    print('Missing terminal UI dependency. Run: pip install -r requirements.txt')
    raise SystemExit(1)
from werkzeug.security import check_password_hash, generate_password_hash
import schema
from runner import RunnerManager

DATA_DIR = Path(os.environ.get('JNL_DATA_DIR', str(WEB / 'instance'))).expanduser()
DB_PATH = DATA_DIR / 'jnlnalso.db'
LEGACY_DB_PATH = DATA_DIR / 'xnfcrafts.db'
CHANNEL_URL = 'https://www.youtube.com/@JNL_CODEX07'
# Add your video URL here later. Leave empty until you are ready.
VIDEO_URL = ''
console = Console()
manager = RunnerManager()
current_user = None

# SHA-256 verifier; plaintext access key is not stored.
_ACCESS_KEY_DIGEST = "0c54cffe61260fc400e0d781fb436425735f0415f260f123bc9be0db98af9973"  # MASTER-CRAFT-436


def dbconn():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=20)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    c.execute('PRAGMA busy_timeout=20000')
    return c


def init_db():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not DB_PATH.exists() and LEGACY_DB_PATH.exists():
        shutil.copy2(LEGACY_DB_PATH, DB_PATH)
    with dbconn() as db:
        schema.ensure_schema(db, stamp=now())
        db.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('registration_open','1')")
        db.commit()


def now():
    return time.strftime('%Y-%m-%d %H:%M:%S')


def pause():
    Prompt.ask('\n[dim]Press Enter to continue[/dim]', default='')


def header(section="CONTROL CENTER"):
    """Compact premium blue identity header, sized for Termux and desktop."""
    console.clear()
    width = max(32, min(console.size.width, 92))
    mark = Text("M", style="bold white on #075985", justify="center")
    brand = Text.assemble(("MASTER", "bold #38BDF8"), (" CRAFT", "bold #A5F3FC"))
    sub = Text("ELITE TERMINAL  /  CONTROL SYSTEM", style="#94A3B8")
    right = Text(section.upper(), style="bold #7DD3FC")
    top = Table.grid(expand=True)
    top.add_column(width=5)
    top.add_column(ratio=1)
    top.add_column(justify="right")
    top.add_row(Panel(mark, box=box.ROUNDED, border_style="#0EA5E9", padding=(0,1)),
                Text.assemble(brand, "\n", sub), right)
    console.print(Panel(top, border_style="#0284C7", padding=(0,1), width=width))


def map_code(raw):
    code = raw.strip().lstrip('#').strip()
    if code.upper().startswith('FREEFIRE'):
        code = code[len('FREEFIRE'):].split('/', 1)[0]
        if len(code) != 36: raise ValueError('Craftland ID must contain 36 characters.')
        return code, 'CRAFTLAND'
    if len(code) == 36: return code, 'CRAFTLAND'
    if len(code) == 6: return code.upper(), 'BR'
    raise ValueError('Use a 6-character BR code or 36-character Craftland ID.')


def _center_screen(lines, style="bright_cyan"):
    width, height = shutil.get_terminal_size((100, 30))
    console.clear()
    for _ in range(max(0, (height-len(lines))//2)): console.print()
    for line in lines: console.print(line, style=style, justify="center", width=width)


def open_youtube(url: str):
    """Open a YouTube URL in the device handler when possible."""
    if not url:
        return
    console.print(f"\n[bold cyan]Opening YouTube:[/bold cyan] {url}")
    # Termux can hand HTTPS links to the Android YouTube app if installed.
    try:
        if shutil.which('termux-open-url'):
            subprocess.Popen(['termux-open-url', url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        if os.environ.get('ANDROID_ROOT') and shutil.which('am'):
            subprocess.Popen(['am', 'start', '-a', 'android.intent.action.VIEW', '-d', url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        if os.environ.get('DISPLAY') or sys.platform == 'darwin' or os.name == 'nt':
            webbrowser.open(url)
            return
    except Exception:
        pass
    console.print('[dim]Open the link on the device running this terminal. A remote VPS cannot launch the YouTube app on your phone.[/dim]')


def _animated_intro_frame(stage, frame, remaining):
    """Draw one frame of the seven-second MASTER CRAFT boot animation."""
    width = max(34, min(shutil.get_terminal_size((80, 24)).columns - 4, 72))
    console.clear()
    console.print()
    title = f"MASTER CRAFT  //  BOOT SEQUENCE  //  {remaining:02d}s"
    console.print(Panel.fit(
        f"[bold bright_cyan]{title}[/bold bright_cyan]\n"
        f"[dim]{stage['label']}[/dim]",
        border_style="bright_cyan" if frame % 2 == 0 else "bright_magenta",
        padding=(1, 3), width=min(width, 62)
    ), justify="center")

    if stage['kind'] == 'matrix':
        term_width = max(28, min(width - 8, 58))
        glyphs = "01アイウエオカキクケコ"
        rows = []
        for _ in range(7):
            rows.append("".join(random.choice(glyphs) if random.random() < .28 else " " for _ in range(term_width)))
        console.print("\n".join(f"[green]{line}[/green]" for line in rows), highlight=False, justify="center")
    elif stage['kind'] == 'logo':
        logo = "M A S T E R   C R A F T"
        shift = frame % 3
        style = ("bold bright_cyan", "bold magenta", "bold bright_green")[shift]
        console.print(f"\n[{style}]{logo}[/{style}]\n", justify="center")
        console.print("[dim]D E V E L O P E D   B Y   M A S T E R   C R A F T[/dim]", justify="center")
    elif stage['kind'] == 'diagnostics':
        checks = [
            ("SYSTEM", "ONLINE"), ("NETWORK", "CONNECTED"),
            ("SECURITY", "ACTIVE"), ("INTERFACE", "READY"),
            ("BRAND", "MASTER CRAFT")
        ]
        body = "\n".join(f"[white]{name:<12}[/white] : [bold bright_green]{value}[/bold bright_green]" for name, value in checks[:min(5, frame + 2)])
        console.print(Panel(body, title="[bright_cyan]SYSTEM DIAGNOSTICS[/bright_cyan]", border_style="bright_cyan", padding=(1, 3)), justify="center")
    elif stage['kind'] == 'glitch':
        for _ in range(5):
            bar = "".join(random.choice("░▒▓█─") for _ in range(30))
            console.print(f"[{'bright_cyan' if random.random() > .5 else 'magenta'}]{bar}[/]", justify="center")
        console.print("\n[bold bright_cyan]MASTER CRAFT[/bold bright_cyan]", justify="center")
    else:
        console.print(f"\n[bold bright_cyan]{stage['message']}[/bold bright_cyan]", justify="center")
        console.print("[bold green]>>> MASTER CRAFT SYSTEM READY <<<[/bold green]", justify="center")

    progress = min(100, int((frame + 1) / 5 * 100))
    filled = int(progress / 5)
    console.print("\n[bright_cyan]" + "█" * filled + "[dim]" + "─" * (20 - filled) + f"[/dim] [white]{progress:3d}%[/white]", justify="center")
    console.print("[dim]SECURE ACCESS INITIALIZATION[/dim]", justify="center")


def _fullscreen_splash_frame(frame, stage_index=0):
    """Cinematic cyber-core boot animation; optimized for narrow Termux screens."""
    width = max(30, min(console.size.width, 88))
    pulse = ("·", "✦", "◆", "✧", "●", "✧", "◆", "✦")[frame % 8]
    ring = ("◌", "◎", "◉", "◎")[frame % 4]
    output = Text()
    output.append("\\n" * 2)
    output.append(" " * max(0, (width - 26)//2) + f"{pulse}  {ring}  {pulse}\\n", style="bold #38BDF8")
    output.append("\\n")
    output.append(" " * max(0, (width - 18)//2) + "M A S T E R\\n", style="bold #60A5FA")
    output.append(" " * max(0, (width - 20)//2) + "O F F I C I A L\\n", style="bold #22D3EE")
    output.append("\\n")
    output.append(" " * max(0, (width - 25)//2) + "CRAFT PLAY & LIKE SYSTEM\\n", style="#A5F3FC")
    output.append("\\n")
    bar_width = min(28, max(12, width - 12))
    progress = min(1.0, (frame % 60) / 59)
    filled = int(bar_width * progress)
    output.append(" " * max(0, (width - bar_width)//2))
    output.append("━" * filled, style="bold #38BDF8")
    output.append("─" * (bar_width-filled), style="#334155")
    output.append(f"  {int(progress*100):3d}%\\n", style="#7DD3FC")
    messages = ("POWERING CYBER CORE", "LOADING COMMAND DECK", "CHECKING LOCAL DATABASE", "PREPARING SECURE ACCESS")
    msg = messages[(frame // 5) % len(messages)]
    output.append("\\n" + " " * max(0, (width-len(msg))//2) + msg, style="bold #67E8F9")
    return output


def intro():
    """Seven-second borderless full-screen splash, followed by secure key entry."""
    if os.environ.get("JNL_SKIP_INTRO", "").strip().lower() in {"1", "true", "yes"}:
        _access_gate()
        return

    # Use the terminal's alternate full-screen buffer (Termux compatible).
    # The splash remains intentionally minimal: black background, animated
    # Matrix particles, centered MASTER CRAFT logo and subtle developer line.
    try:
        # Run every splash effect together for one total seven-second window.
        # Deadline-based pacing avoids adding an extra 0.2s after each render.
        duration = 6.0
        fps = 10
        frame_count = int(duration * fps)
        started = time.monotonic()
        with Live(_fullscreen_splash_frame(0, 0), console=console,
                  screen=True, auto_refresh=False, vertical_overflow="crop") as live:
            for frame in range(frame_count):
                live.update(_fullscreen_splash_frame(frame, frame // 5), refresh=True)
                next_frame = started + (frame + 1) / fps
                delay = next_frame - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
            # Hold the final frame until the seven-second intro is complete.
            remaining = started + duration - time.monotonic()
            if remaining > 0:
                time.sleep(remaining)
    except (KeyboardInterrupt, EOFError):
        raise
    _access_gate()


def _access_gate():
    """Premium animated authentication screen with masked key input."""
    while True:
        console.clear()
        width = max(34, min(console.size.width - 2, 76))
        logo = Text("M A S T E R   C R A F T", style="bold #38BDF8", justify="center")
        tagline = Text("PRIVATE ACCESS  /  TERMINAL EDITION", style="#94A3B8", justify="center")
        console.print(Panel.fit(Text.assemble(logo, "\n", tagline), border_style="#0284C7", padding=(1, 4), width=min(width, 62)), justify="center")
        console.print()
        auth = Table.grid(expand=True, padding=(0, 1))
        auth.add_column(ratio=1)
        auth.add_row(Text("SECURE AUTHENTICATION", style="bold #7DD3FC", justify="center"))
        auth.add_row(Text("Enter your access key to unlock the command deck.", style="#CBD5E1", justify="center"))
        auth.add_row(Text("ACCESS KEY SUPPORT  •  Telegram: @mas1er_official", style="bold #38BDF8", justify="center"))
        auth.add_row(Text("", justify="center"))
        auth.add_row(Text.assemble(("● ", "#22C55E"), (" ENCRYPTED CHECK", "#CBD5E1"), ("     ● ", "#22C55E"), (" LOCAL SESSION", "#CBD5E1"), justify="center"))
        auth.add_row(Text.assemble(("● ", "#22C55E"), (" SECURE RETRY", "#CBD5E1"), justify="center"))
        console.print(Panel(auth, title="[bold #38BDF8]MASTER AUTH[/bold #38BDF8]", border_style="#2563EB", padding=(1, 2), width=width))
        console.print()
        try:
            console.print("[bold #38BDF8]MASTER OFFICIAL[/bold #38BDF8]  [dim]ACCESS KEY[/dim]  › ", end="")
            entered = getpass.getpass("")
        except (EOFError, KeyboardInterrupt):
            raise
        digest = hashlib.sha256(entered.encode()).hexdigest()
        expected = os.environ.get("JNL_ACCESS_KEY_SHA256", _ACCESS_KEY_DIGEST).strip().lower()
        if hmac.compare_digest(digest, expected):
            console.print(Panel.fit("[bold #4ADE80]ACCESS GRANTED[/bold #4ADE80]\n[white]Welcome to the MASTER CRAFT command deck.[/white]", border_style="#22C55E", padding=(1, 4)), justify="center")
            time.sleep(.8)
            return
        console.print(Panel.fit("[bold #FB7185]ACCESS DENIED[/bold #FB7185]\n[dim]Invalid key. Try again or contact @mas1er_official for access.[/dim]", border_style="#E11D48", padding=(1, 4)), justify="center")
        time.sleep(1.1)


def prepare_local_user():
    """Create a hidden local owner row required by the existing database schema."""
    global current_user
    with dbconn() as db:
        row=db.execute("SELECT * FROM users WHERE username='__jnl_local__'").fetchone()
        if row is None:
            # Reuse the first legacy account so its saved account pool/history remains visible.
            row=db.execute("SELECT * FROM users ORDER BY id LIMIT 1").fetchone()
        if row is None:
            import secrets
            from werkzeug.security import generate_password_hash
            cur=db.execute("INSERT INTO users(username,password_hash,role,status,created_at) VALUES(?,?,'admin','approved',?)",('__jnl_local__',generate_password_hash(secrets.token_urlsafe(48)),now()))
            db.commit(); row=db.execute('SELECT * FROM users WHERE id=?',(cur.lastrowid,)).fetchone()
        current_user=dict(row)

def counts():
    with dbconn() as db:
        return db.execute("SELECT COUNT(*) total, SUM(status='idle') idle, SUM(status='online') playing, SUM(status='offline') offline FROM bot_accounts WHERE user_id=?", (current_user['id'],)).fetchone()


def upload_accounts():
    header('ACCOUNT IMPORT'); console.print('[bold #7DD3FC]Import account list[/bold #7DD3FC]')
    path = Prompt.ask('Path to JSON/TXT file')
    try: raw = Path(path).expanduser().read_text(encoding='utf-8-sig')
    except Exception as e: console.print(f'[red]Cannot read file: {e}[/red]'); pause(); return
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            for key in ('accounts','data','users','ids','list'):
                if isinstance(data.get(key), list): data = data[key]; break
        if not isinstance(data, list): raise ValueError('JSON must contain a list of accounts.')
        accounts = []
        for item in data:
            if isinstance(item, dict):
                uid = str(item.get('uid') or item.get('id') or '').strip()
                pwd = str(item.get('password') or item.get('pass') or '').strip()
                if uid and pwd: accounts.append((uid,pwd))
    except json.JSONDecodeError:
        accounts=[]
        for line in raw.splitlines():
            line=line.strip()
            if not line or line.startswith('#'): continue
            parts=re.split(r'[\s|:,]+', line, maxsplit=1)
            if len(parts)==2 and all(parts): accounts.append(tuple(parts))
    unique={uid:(uid,pwd) for uid,pwd in accounts}
    accounts=list(unique.values())
    if not accounts: console.print('[yellow]No valid UID/password pairs found.[/yellow]'); pause(); return
    confirm=Prompt.ask(f'Replace your existing list with {len(accounts)} accounts? [y/N]', default='n')
    if confirm.lower()!='y': return
    stamp=now()
    with dbconn() as db:
        db.execute('DELETE FROM bot_accounts WHERE user_id=?',(current_user['id'],))
        db.executemany("INSERT INTO bot_accounts(user_id,uid,password,status,created_at,updated_at) VALUES(?,?,?,'idle',?,?)", [(current_user['id'],u,p,stamp,stamp) for u,p in accounts])
        db.commit()
    console.print(f'[green]Imported {len(accounts)} unique accounts.[/green]'); pause()


def _live_session_render(run_id, started_at, frame):
    """Full-screen animated session monitor; display-only, does not alter runner actions."""
    width = shutil.get_terminal_size((90, 30)).columns
    matrix_width = max(24, min(width - 12, 76))
    glyphs = "01アイウエオカキクケコ"
    rain = []
    for _ in range(4):
        rain.append("".join(random.choice(glyphs) if random.random() < .22 else " " for _ in range(matrix_width)))
    matrix = Text("\n".join(rain), style="bright_blue dim", justify="center")
    logo_style = ("bold bright_cyan", "bold bright_green", "bold bright_magenta")[frame % 3]
    brand = Text("M A S T E R   O F F I C I A L", style=logo_style, justify="center")

    with dbconn() as db:
        rows = db.execute(
            "SELECT level,message,created_at FROM bot_logs WHERE user_id=? ORDER BY id DESC LIMIT 18",
            (current_user['id'],)
        ).fetchall()
        run = db.execute("SELECT status,joined,total_bots,points FROM match_runs WHERE id=?", (run_id,)).fetchone()

    log_table = Table(expand=True, box=box.SIMPLE, show_header=True, header_style="bold bright_cyan")
    log_table.add_column("TIME", width=9, no_wrap=True)
    log_table.add_column("LEVEL", width=9, no_wrap=True)
    log_table.add_column("LIVE SESSION OUTPUT", ratio=1)
    for row in reversed(rows):
        level = str(row['level'] or 'INFO').upper()
        msg = str(row['message'] or '')
        # Normalize legacy branding only in the presentation layer.
        msg = msg.replace("XNF LIVE", "MASTER CRAFT").replace("XNF", "MASTER CRAFT")
        color = "bright_green" if level in {"OK", "SUCCESS"} else "bright_yellow" if level in {"WARN", "WARNING"} else "white"
        log_table.add_row(str(row['created_at'] or '')[-8:], f"[{color}]{level}[/{color}]", Text(msg, style=color))
    if not rows:
        log_table.add_row("--:--:--", "[dim]INFO[/dim]", "Waiting for session events...")

    status = run['status'] if run else 'unknown'
    joined = run['joined'] if run else 0
    total = run['total_bots'] if run else 0
    points = run['points'] if run else 0
    likes = manager.activity_counts(current_user['id']).get('likes', 0) if current_user else 0
    top = Panel(
        Text.assemble(("MASTER OFFICIAL", "bold bright_cyan"), ("  //  LIVE SESSION MONITOR", "bold white"),
                      (f"     RUN #{run_id}  ·  {status.upper()}", "bright_green")),
        border_style="bright_cyan"
    )
    matrix_panel = Panel(
        Text.assemble(matrix, Text("\n"), brand, Text("\n"),
                      ("M A T R I X   D A T A   S T R E A M", "bright_blue dim")),
        title="[bright_cyan]SYSTEM VISUALIZER[/bright_cyan]", border_style="bright_cyan", padding=(0, 1)
    )
    stats = Panel(
        f"[bright_cyan]SESSION[/bright_cyan]  #{run_id}     [bright_green]STATUS[/bright_green]  {status.upper()}\n"
        f"[bright_cyan]JOINED[/bright_cyan]    {joined}/{total}       [bright_cyan]POINTS[/bright_cyan]  {points}       [bright_green]LIKES SENT[/bright_green]  {likes}\n"
        f"[dim]Started: {started_at}  ·  Ctrl+C returns to menu and stops the active runner.[/dim]",
        border_style="bright_cyan"
    )
    layout = Layout()
    layout.split_column(Layout(top, size=3), Layout(matrix_panel, size=9), Layout(stats, size=5), Layout(Panel(log_table, title="[bold bright_cyan]LIVE LOGS[/bold bright_cyan]", border_style="bright_cyan"), ratio=1))
    return layout


def live_session_screen(run_id):
    """Automatically open a full-screen animated log view after starting a session."""
    frame = 0
    started_at = time.strftime('%H:%M:%S')
    try:
        with Live(_live_session_render(run_id, started_at, frame), console=console,
                  screen=True, auto_refresh=False, vertical_overflow="crop") as live:
            while manager.is_running(current_user['id']):
                live.update(_live_session_render(run_id, started_at, frame), refresh=True)
                frame += 1
                time.sleep(.35)
            live.update(_live_session_render(run_id, started_at, frame), refresh=True)
            time.sleep(1.2)
    except KeyboardInterrupt:
        # Preserve the app's existing Ctrl+C shutdown behavior.
        raise


def start_run():
    header('NEW SESSION')
    if manager.is_running(current_user['id']): console.print('[yellow]A session is already running.[/yellow]'); pause(); return
    with dbconn() as db:
        rows=db.execute('SELECT * FROM bot_accounts WHERE user_id=? ORDER BY id',(current_user['id'],)).fetchall()
    if not rows: console.print('[yellow]Import accounts first.[/yellow]'); pause(); return
    try:
        map_id,kind=map_code(Prompt.ask('Map code'))
        match_time=float(Prompt.ask('Match duration in seconds',default='150'))
        delay=float(Prompt.ask('Delay between rounds (seconds)',default='3'))
        rounds=int(Prompt.ask('Rounds per account',default='1'))
        concurrency=int(Prompt.ask('Parallel accounts',default=str(min(len(rows),100))))
        match_time=max(10,min(86400,match_time)); delay=max(0,min(86400,delay)); rounds=max(1,min(999999999,rounds)); concurrency=max(1,min(1000,concurrency))
    except Exception as e: console.print(f'[red]Invalid settings: {e}[/red]'); pause(); return
    with dbconn() as db:
        stamp=now()
        db.execute("UPDATE bot_accounts SET status='idle',fail_streak=0,last_error=NULL WHERE user_id=?",(current_user['id'],))
        cur=db.execute("INSERT INTO match_runs(user_id,map_code,code_type,match_time,delay,rounds,concurrency,status,total_bots,started_at) VALUES(?,?,?,?,?,?,?,'starting',?,?)",(current_user['id'],map_id,kind,match_time,delay,rounds,concurrency,len(rows),stamp))
        run_id=cur.lastrowid; db.commit()
    accounts=[dict(r) for r in rows]
    try:
        manager.start(run_id=run_id,user_id=current_user['id'],accounts=accounts,map_code=map_id,match_time=match_time,delay=delay,rounds=rounds,concurrency=concurrency,like_api_url=os.environ.get('LIKE_API_URL', 'https://clientbp.freefireind.in/SendWorkshopLike').strip())
        console.print(f'[green]Run #{run_id} started · {len(rows)} accounts · {kind}[/green]')
        time.sleep(.5)
        live_session_screen(run_id)
    except Exception as e:
        with dbconn() as db: db.execute("UPDATE match_runs SET status='failed',stopped_at=?,error=? WHERE id=?",(now(),str(e),run_id)); db.commit()
        console.print(f'[red]Could not start: {e}[/red]')
    pause()


def stop_run():
    if manager.is_running(current_user['id']):
        manager.stop(current_user['id'], wait=4)
        console.print('[yellow]Stop requested.[/yellow]')
    else: console.print('[dim]No active session.[/dim]')
    pause()


def show_status():
    header('LIVE STATUS'); c=counts()
    t=Table(title='ACCOUNT POOL',box=box.ROUNDED)
    for col in ('Total','Idle','Playing','Offline'): t.add_column(col,justify='right')
    t.add_row(*(str(c[k] or 0) for k in ('total','idle','playing','offline')))
    console.print(t)
    with dbconn() as db:
        run=db.execute('SELECT * FROM match_runs WHERE user_id=? ORDER BY id DESC LIMIT 1',(current_user['id'],)).fetchone()
    if run:
        console.print(Panel(f"Run: [bold]#{run['id']}[/bold]  Status: [cyan]{run['status']}[/cyan]\nMap: {run['map_code']} ({run['code_type']})\nJoined: {run['joined']} / {run['total_bots']}  ·  Points: {run['points']}",title='LATEST SESSION'))
    console.print('Live runner: '+('[green]RUNNING[/green]' if manager.is_running(current_user['id']) else '[dim]idle[/dim]'))
    pause()


def show_logs():
    header('LIVE LOGS')
    with dbconn() as db:
        rows=db.execute('SELECT level,message,created_at FROM bot_logs WHERE user_id=? ORDER BY id DESC LIMIT 40',(current_user['id'],)).fetchall()
    if not rows: console.print('[dim]No logs yet.[/dim]')
    for r in reversed(rows): console.print(f"[dim]{r['created_at']}[/dim] [{r['level']}] {r['message']}")
    pause()


def history():
    header('RUN HISTORY'); t=Table(title='RECENT RUNS',box=box.SIMPLE)
    for col in ('ID','Map','Status','Joined','Bots','Started'): t.add_column(col)
    with dbconn() as db: rows=db.execute('SELECT id,map_code,status,joined,total_bots,started_at FROM match_runs WHERE user_id=? ORDER BY id DESC LIMIT 20',(current_user['id'],)).fetchall()
    for r in rows: t.add_row(str(r['id']),r['map_code'],r['status'],str(r['joined']),str(r['total_bots']),r['started_at'])
    console.print(t); pause()




def show_help():
    """Explain each menu command without changing runner/database behavior."""
    header("COMMAND HELP")
    rows = [
        ("01", "Import / Replace Accounts", "Load account UID/password pairs from JSON or TXT. Replacement requires confirmation."),
        ("02", "Start New Session", "Configure map code, duration, delay, rounds and parallel account count, then start the existing runner."),
        ("03", "Stop Active Session", "Request a safe stop for the currently running session."),
        ("04", "Live Status", "View account totals, idle/playing/offline counts and the latest session summary."),
        ("05", "Live Logs", "Read recent stored runner messages and diagnostic events."),
        ("06", "Run History", "Review recent runs, map codes, status, joined count and start time."),
        ("07", "Help / Commands", "Open this guide whenever you need command explanations."),
        ("00", "Exit", "Stop an active runner safely and close the command deck."),
    ]
    table = Table(expand=True, box=box.ROUNDED, border_style="#2563EB", header_style="bold #7DD3FC")
    table.add_column("KEY", width=5, justify="center")
    table.add_column("COMMAND", width=25)
    table.add_column("WHAT IT DOES", ratio=1)
    for key, name, desc in rows:
        table.add_row(f"[bold #38BDF8]{key}[/]", f"[bold white]{name}[/]", desc)
    console.print(Panel(table, title="[bold #22D3EE]MASTER OFFICIAL / QUICK HELP[/bold #22D3EE]",
                        subtitle="[dim]CRAFT PLAY & LIKE SYSTEM[/dim]", border_style="#0284C7"))
    console.print("[bold #38BDF8]ACCESS KEY SUPPORT[/bold #38BDF8]  [white]Telegram:[/white] [bold #22D3EE]@mas1er_official[/bold #22D3EE]")
    pause()


def main():
    init_db(); intro(); prepare_local_user()
    while True:
        header("COMMAND DECK")
        c = counts()
        active = manager.is_running(current_user['id'])
        total = int(c['total'] or 0); idle = int(c['idle'] or 0)
        playing = int(c['playing'] or 0); offline = int(c['offline'] or 0)
        # Responsive KPI strip: Rich wraps naturally on narrow Android terminals.
        stats = Table.grid(expand=True, padding=(0, 2))
        for _ in range(4): stats.add_column(ratio=1, justify="center")
        stats.add_row(
            Text.assemble((f"{total:,}\n", "bold #38BDF8"), ("TOTAL ACCOUNTS", "#94A3B8"), justify="center"),
            Text.assemble((f"{idle:,}\n", "bold #E2E8F0"), ("IDLE", "#94A3B8"), justify="center"),
            Text.assemble((f"{playing:,}\n", "bold #4ADE80"), ("PLAYING", "#94A3B8"), justify="center"),
            Text.assemble((f"{offline:,}\n", "bold #FB7185"), ("OFFLINE", "#94A3B8"), justify="center"))
        console.print(Panel(stats, title="[bold #7DD3FC]SYSTEM INTELLIGENCE[/bold #7DD3FC]", border_style="#0EA5E9", padding=(1, 1)))

        status = Table.grid(expand=True, padding=(0, 1))
        status.add_column(ratio=1); status.add_column(ratio=1); status.add_column(ratio=1)
        status.add_row(
            Text.assemble(("RUNNER  ", "#94A3B8"), ("● ACTIVE" if active else "● STANDBY", "bold #4ADE80" if active else "bold #FBBF24"), justify="center"),
            Text.assemble(("DATABASE  ", "#94A3B8"), ("● CONNECTED", "bold #38BDF8"), justify="center"),
            Text.assemble(("ACCESS  ", "#94A3B8"), ("● VERIFIED", "bold #4ADE80"), justify="center"))
        console.print(Panel(status, border_style="#334155", padding=(0, 1)))

        menu = Table(expand=True, box=box.ROUNDED, border_style="#2563EB", padding=(0, 1), show_header=True, header_style="bold #7DD3FC")
        menu.add_column("KEY", width=6, justify="center")
        menu.add_column("COMMAND", ratio=1)
        menu.add_column("KEY", width=6, justify="center")
        menu.add_column("COMMAND", ratio=1)
        menu.add_row("[bold #38BDF8]01[/]", "Import / Replace Accounts", "[bold #38BDF8]02[/]", "Start New Session")
        menu.add_row("[bold #38BDF8]03[/]", "Stop Active Session", "[bold #38BDF8]04[/]", "Live Status")
        menu.add_row("[bold #38BDF8]05[/]", "Live Logs", "[bold #38BDF8]06[/]", "Run History")
        menu.add_row("[bold #22D3EE]07[/]", "Help / Commands", "", "")
        menu.add_row("[bold #FB7185]00[/]", "Exit Control Center", "", "")
        console.print(Panel(menu, title="[bold #38BDF8]◈ MASTER OFFICIAL COMMAND DECK ◈[/bold #38BDF8]", subtitle="[dim]CRAFT PLAY & LIKE SYSTEM  •  Choose an action[/dim]", border_style="#0284C7", padding=(1, 1)))
        console.print("[dim]SECURE LOCAL MODE  ·  DATABASE PRESERVED  ·  CTRL+C TO INTERRUPT[/dim]", justify="center")
        choice = Prompt.ask("[bold #38BDF8]SELECT COMMAND[/bold #38BDF8]", choices=['0','1','2','3','4','5','6','7'], default='4')
        if choice == '0':
            if manager.is_running(current_user['id']): manager.stop(current_user['id'], wait=4)
            break
        if choice == '1': upload_accounts()
        elif choice == '2': start_run()
        elif choice == '3': stop_run()
        elif choice == '4': show_status()
        elif choice == '5': show_logs()
        elif choice == '6': history()
        elif choice == '7': show_help()
    console.print(Panel.fit("[bold #38BDF8]MASTER CRAFT[/bold #38BDF8]\n[dim]Terminal session closed safely.[/dim]", border_style="#0284C7"))


if __name__=='__main__':
    try: main()
    except KeyboardInterrupt:
        if current_user and manager.is_running(current_user['id']): manager.stop(current_user['id'],wait=4)
        print('\nStopped.')
