import os, sqlite3, bcrypt, jwt, json, uuid, mimetypes
from datetime import datetime, timedelta
from functools import wraps
from flask import Flask, request, jsonify, send_file, send_from_directory, g
from flask_cors import CORS
from werkzeug.utils import secure_filename
import urllib.request, urllib.error

app = Flask(__name__, static_folder='static')
CORS(app)

SECRET = 'lora-secret-key-change-in-production'
UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), 'uploads')
DB_PATH = os.path.join(os.path.dirname(__file__), 'lora.db')
OPENROUTER_KEY = os.environ.get('OPENROUTER_API_KEY', '')

os.makedirs(UPLOAD_FOLDER, exist_ok=True)

ALLOWED_EXT = {'pdf', 'png', 'jpg', 'jpeg', 'gif', 'mp3', 'txt', 'md'}

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXT

# ── DATABASE ──
def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(e=None):
    db = g.pop('db', None)
    if db: db.close()

def init_db():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.executescript('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT DEFAULT 'user',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            literacy_score INTEGER DEFAULT 0,
            ai_awareness_score INTEGER DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS modules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT,
            icon TEXT DEFAULT '📚',
            order_num INTEGER DEFAULT 0,
            published INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS lessons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            module_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            content TEXT,
            order_num INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (module_id) REFERENCES modules(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS lesson_files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lesson_id INTEGER NOT NULL,
            filename TEXT NOT NULL,
            original_name TEXT NOT NULL,
            file_type TEXT,
            uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (lesson_id) REFERENCES lessons(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS quizzes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lesson_id INTEGER NOT NULL,
            question TEXT NOT NULL,
            options TEXT NOT NULL,
            correct_index INTEGER NOT NULL,
            explanation TEXT,
            FOREIGN KEY (lesson_id) REFERENCES lessons(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS user_progress (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            lesson_id INTEGER NOT NULL,
            completed INTEGER DEFAULT 0,
            score INTEGER DEFAULT 0,
            completed_at TIMESTAMP,
            UNIQUE(user_id, lesson_id),
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (lesson_id) REFERENCES lessons(id)
        );

        CREATE TABLE IF NOT EXISTS chat_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS budget_entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            year INTEGER NOT NULL,
            month INTEGER NOT NULL,
            type TEXT NOT NULL,
            description TEXT NOT NULL,
            category TEXT,
            amount REAL NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS budget_fixed (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            description TEXT NOT NULL,
            category TEXT,
            amount REAL NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS budget_savings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            target REAL NOT NULL,
            saved REAL DEFAULT 0,
            target_date TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
    ''')

    # Seed admin user
    existing = db.execute('SELECT id FROM users WHERE email = ?', ('admin@lora.ai',)).fetchone()
    if not existing:
        pw = bcrypt.hashpw(b'admin123', bcrypt.gensalt()).decode()
        db.execute("INSERT INTO users (name, email, password, role) VALUES (?, ?, ?, 'admin')",
                   ('Admin', 'admin@lora.ai', pw))

    # Seed sample modules
    existing_mods = db.execute('SELECT COUNT(*) as c FROM modules').fetchone()['c']
    if existing_mods == 0:
        modules = [
            ('Basi del Credito', 'Tassi d\'interesse, TAEG, rate e come leggere un contratto di credito al consumo.', '💳', 1, 1),
            ('Inflazione e Potere d\'Acquisto', 'Cosa erode il valore del denaro nel tempo e come proteggersi.', '📈', 2, 1),
            ('Frodi AI e Sicurezza Digitale', 'Deepfake, chatbot fraudolenti e phishing di nuova generazione.', '🛡️', 3, 1),
            ('Diversificazione', 'Asset class, correlazioni e la logica dietro la gestione del rischio.', '🎯', 4, 0),
            ('Behavioral Finance', 'Bias cognitivi, effetto gregge e avversione alle perdite.', '🧠', 5, 0),
            ('Pianificazione e Risparmio', 'Budget personale, fondo di emergenza e obiettivi di lungo periodo.', '🔒', 6, 0),
        ]
        for m in modules:
            db.execute('INSERT INTO modules (title, description, icon, order_num, published) VALUES (?,?,?,?,?)', m)
            mod_id = db.execute('SELECT last_insert_rowid()').fetchone()[0]
            # Add a sample lesson to each module
            db.execute('INSERT INTO lessons (module_id, title, content, order_num) VALUES (?,?,?,?)',
                (mod_id, f'Introduzione a {m[0]}',
                 f'<h2>Benvenuto in questo modulo</h2><p>In questo modulo esplorerai <strong>{m[0]}</strong>. {m[1]}</p><p>Utilizza i materiali caricati dall\'amministratore e completa i quiz per avanzare.</p>',
                 1))
            lesson_id = db.execute('SELECT last_insert_rowid()').fetchone()[0]
            # Sample quiz
            db.execute('INSERT INTO quizzes (lesson_id, question, options, correct_index, explanation) VALUES (?,?,?,?,?)',
                (lesson_id,
                 f'Quale affermazione descrive meglio l\'argomento "{m[0]}"?',
                 json.dumps([f'Riguarda esclusivamente la matematica', f'Aiuta a prendere decisioni finanziarie consapevoli', f'È rilevante solo per i professionisti', f'Non ha applicazioni pratiche']),
                 1,
                 f'Corretta! {m[0]} è fondamentale per chiunque voglia gestire consapevolmente il proprio denaro.'))

    db.commit()
    db.close()

# ── JWT HELPERS ──
def make_token(user_id, role):
    return jwt.encode({'user_id': user_id, 'role': role,
                       'exp': datetime.utcnow() + timedelta(days=7)}, SECRET, algorithm='HS256')

def require_auth(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get('Authorization', '').replace('Bearer ', '')
        if not token:
            return jsonify({'error': 'Token mancante'}), 401
        try:
            payload = jwt.decode(token, SECRET, algorithms=['HS256'])
            g.user_id = payload['user_id']
            g.role = payload['role']
        except jwt.ExpiredSignatureError:
            return jsonify({'error': 'Token scaduto'}), 401
        except Exception:
            return jsonify({'error': 'Token non valido'}), 401
        return f(*args, **kwargs)
    return decorated

def require_admin(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get('Authorization', '').replace('Bearer ', '')
        if not token:
            return jsonify({'error': 'Non autorizzato'}), 401
        try:
            payload = jwt.decode(token, SECRET, algorithms=['HS256'])
            if payload.get('role') != 'admin':
                return jsonify({'error': 'Accesso admin richiesto'}), 403
            g.user_id = payload['user_id']
            g.role = payload['role']
        except Exception:
            return jsonify({'error': 'Token non valido'}), 401
        return f(*args, **kwargs)
    return decorated

# ══════════════════════════════════════
# AUTH ROUTES
# ══════════════════════════════════════

@app.route('/api/auth/register', methods=['POST'])
def register():
    data = request.json
    name = data.get('name', '').strip()
    email = data.get('email', '').strip().lower()
    password = data.get('password', '')
    if not name or not email or not password:
        return jsonify({'error': 'Tutti i campi sono obbligatori'}), 400
    if len(password) < 6:
        return jsonify({'error': 'Password minimo 6 caratteri'}), 400
    db = get_db()
    if db.execute('SELECT id FROM users WHERE email = ?', (email,)).fetchone():
        return jsonify({'error': 'Email già registrata'}), 409
    pw_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    db.execute('INSERT INTO users (name, email, password) VALUES (?, ?, ?)', (name, email, pw_hash))
    db.commit()
    user = db.execute('SELECT * FROM users WHERE email = ?', (email,)).fetchone()
    token = make_token(user['id'], user['role'])
    return jsonify({'token': token, 'user': {'id': user['id'], 'name': user['name'], 'email': user['email'], 'role': user['role']}})

@app.route('/api/auth/login', methods=['POST'])
def login():
    data = request.json
    email = data.get('email', '').strip().lower()
    password = data.get('password', '')
    db = get_db()
    user = db.execute('SELECT * FROM users WHERE email = ?', (email,)).fetchone()
    if not user or not bcrypt.checkpw(password.encode(), user['password'].encode()):
        return jsonify({'error': 'Email o password errati'}), 401
    token = make_token(user['id'], user['role'])
    return jsonify({'token': token, 'user': {'id': user['id'], 'name': user['name'], 'email': user['email'], 'role': user['role']}})

@app.route('/api/auth/me', methods=['GET'])
@require_auth
def me():
    db = get_db()
    user = db.execute('SELECT id, name, email, role, literacy_score, ai_awareness_score, created_at FROM users WHERE id = ?', (g.user_id,)).fetchone()
    return jsonify(dict(user))

# ══════════════════════════════════════
# MODULES & LESSONS
# ══════════════════════════════════════

@app.route('/api/modules', methods=['GET'])
@require_auth
def get_modules():
    db = get_db()
    is_admin = g.role == 'admin'
    if is_admin:
        mods = db.execute('SELECT * FROM modules ORDER BY order_num').fetchall()
    else:
        mods = db.execute('SELECT * FROM modules WHERE published = 1 ORDER BY order_num').fetchall()

    result = []
    for m in mods:
        lessons = db.execute('SELECT id FROM lessons WHERE module_id = ?', (m['id'],)).fetchall()
        lesson_ids = [l['id'] for l in lessons]
        completed = 0
        if lesson_ids:
            placeholders = ','.join('?' * len(lesson_ids))
            completed = db.execute(
                f'SELECT COUNT(*) as c FROM user_progress WHERE user_id = ? AND lesson_id IN ({placeholders}) AND completed = 1',
                [g.user_id] + lesson_ids).fetchone()['c']
        result.append({**dict(m), 'total_lessons': len(lesson_ids), 'completed_lessons': completed})
    return jsonify(result)

@app.route('/api/modules/<int:mod_id>/lessons', methods=['GET'])
@require_auth
def get_lessons(mod_id):
    db = get_db()
    lessons = db.execute('SELECT * FROM lessons WHERE module_id = ? ORDER BY order_num', (mod_id,)).fetchall()
    result = []
    for l in lessons:
        files = db.execute('SELECT * FROM lesson_files WHERE lesson_id = ?', (l['id'],)).fetchall()
        quizzes = db.execute('SELECT * FROM quizzes WHERE lesson_id = ?', (l['id'],)).fetchall()
        progress = db.execute('SELECT * FROM user_progress WHERE user_id = ? AND lesson_id = ?', (g.user_id, l['id'])).fetchone()
        q_list = []
        for q in quizzes:
            qd = dict(q)
            qd['options'] = json.loads(qd['options'])
            # Don't send correct_index to non-admins unless they've completed
            if g.role != 'admin' and not (progress and progress['completed']):
                qd.pop('correct_index', None)
                qd.pop('explanation', None)
            q_list.append(qd)
        result.append({
            **dict(l),
            'files': [dict(f) for f in files],
            'quizzes': q_list,
            'progress': dict(progress) if progress else None
        })
    return jsonify(result)

@app.route('/api/lessons/<int:lesson_id>/complete', methods=['POST'])
@require_auth
def complete_lesson(lesson_id):
    data = request.json or {}
    answers = data.get('answers', [])
    db = get_db()
    quizzes = db.execute('SELECT * FROM quizzes WHERE lesson_id = ?', (lesson_id,)).fetchall()
    score = 0
    total = len(quizzes)
    results = []
    for i, q in enumerate(quizzes):
        correct = q['correct_index']
        user_ans = answers[i] if i < len(answers) else -1
        is_correct = user_ans == correct
        if is_correct: score += 1
        results.append({'correct': is_correct, 'correct_index': correct, 'explanation': q['explanation']})

    pct = int((score / total * 100)) if total > 0 else 100
    db.execute('''INSERT INTO user_progress (user_id, lesson_id, completed, score, completed_at)
                  VALUES (?, ?, 1, ?, ?)
                  ON CONFLICT(user_id, lesson_id) DO UPDATE SET completed=1, score=?, completed_at=?''',
               (g.user_id, lesson_id, pct, datetime.utcnow(), pct, datetime.utcnow()))
    db.commit()
    return jsonify({'score': score, 'total': total, 'percentage': pct, 'results': results})

# ══════════════════════════════════════
# ADMIN ROUTES
# ══════════════════════════════════════

@app.route('/api/admin/modules', methods=['POST'])
@require_admin
def create_module():
    data = request.json
    db = get_db()
    db.execute('INSERT INTO modules (title, description, icon, order_num, published) VALUES (?,?,?,?,?)',
               (data['title'], data.get('description',''), data.get('icon','📚'),
                data.get('order_num', 99), data.get('published', 0)))
    db.commit()
    mod_id = db.execute('SELECT last_insert_rowid()').fetchone()[0]
    return jsonify({'id': mod_id, 'message': 'Modulo creato'})

@app.route('/api/admin/modules/<int:mod_id>', methods=['PUT'])
@require_admin
def update_module(mod_id):
    data = request.json
    db = get_db()
    db.execute('UPDATE modules SET title=?, description=?, icon=?, published=? WHERE id=?',
               (data['title'], data.get('description',''), data.get('icon','📚'), data.get('published',0), mod_id))
    db.commit()
    return jsonify({'message': 'Modulo aggiornato'})

@app.route('/api/admin/modules/<int:mod_id>', methods=['DELETE'])
@require_admin
def delete_module(mod_id):
    db = get_db()
    db.execute('DELETE FROM modules WHERE id = ?', (mod_id,))
    db.commit()
    return jsonify({'message': 'Modulo eliminato'})

@app.route('/api/admin/lessons', methods=['POST'])
@require_admin
def create_lesson():
    data = request.json
    db = get_db()
    db.execute('INSERT INTO lessons (module_id, title, content, order_num) VALUES (?,?,?,?)',
               (data['module_id'], data['title'], data.get('content',''), data.get('order_num', 99)))
    db.commit()
    lesson_id = db.execute('SELECT last_insert_rowid()').fetchone()[0]
    return jsonify({'id': lesson_id, 'message': 'Lezione creata'})

@app.route('/api/admin/lessons/<int:lesson_id>', methods=['PUT'])
@require_admin
def update_lesson(lesson_id):
    data = request.json
    db = get_db()
    db.execute('UPDATE lessons SET title=?, content=? WHERE id=?',
               (data['title'], data.get('content',''), lesson_id))
    db.commit()
    return jsonify({'message': 'Lezione aggiornata'})

@app.route('/api/admin/lessons/<int:lesson_id>', methods=['DELETE'])
@require_admin
def delete_lesson(lesson_id):
    db = get_db()
    db.execute('DELETE FROM lessons WHERE id = ?', (lesson_id,))
    db.commit()
    return jsonify({'message': 'Lezione eliminata'})

@app.route('/api/admin/lessons/<int:lesson_id>/upload', methods=['POST'])
@require_admin
def upload_file(lesson_id):
    if 'file' not in request.files:
        return jsonify({'error': 'Nessun file'}), 400
    file = request.files['file']
    if not file.filename or not allowed_file(file.filename):
        return jsonify({'error': 'Tipo file non permesso'}), 400
    ext = file.filename.rsplit('.', 1)[1].lower()
    unique_name = f"{uuid.uuid4().hex}.{ext}"
    file.save(os.path.join(UPLOAD_FOLDER, unique_name))
    db = get_db()
    db.execute('INSERT INTO lesson_files (lesson_id, filename, original_name, file_type) VALUES (?,?,?,?)',
               (lesson_id, unique_name, secure_filename(file.filename), ext))
    db.commit()
    return jsonify({'message': 'File caricato', 'filename': unique_name, 'original_name': file.filename})

@app.route('/api/admin/files/<int:file_id>', methods=['DELETE'])
@require_admin
def delete_file(file_id):
    db = get_db()
    f = db.execute('SELECT * FROM lesson_files WHERE id = ?', (file_id,)).fetchone()
    if f:
        path = os.path.join(UPLOAD_FOLDER, f['filename'])
        if os.path.exists(path): os.remove(path)
        db.execute('DELETE FROM lesson_files WHERE id = ?', (file_id,))
        db.commit()
    return jsonify({'message': 'File eliminato'})

@app.route('/api/admin/quizzes', methods=['POST'])
@require_admin
def create_quiz():
    data = request.json
    db = get_db()
    db.execute('INSERT INTO quizzes (lesson_id, question, options, correct_index, explanation) VALUES (?,?,?,?,?)',
               (data['lesson_id'], data['question'], json.dumps(data['options']),
                data['correct_index'], data.get('explanation','')))
    db.commit()
    return jsonify({'message': 'Quiz creato'})

@app.route('/api/admin/quizzes/<int:quiz_id>', methods=['DELETE'])
@require_admin
def delete_quiz(quiz_id):
    db = get_db()
    db.execute('DELETE FROM quizzes WHERE id = ?', (quiz_id,))
    db.commit()
    return jsonify({'message': 'Quiz eliminato'})

@app.route('/api/admin/users', methods=['GET'])
@require_admin
def get_users():
    db = get_db()
    users = db.execute('SELECT id, name, email, role, literacy_score, ai_awareness_score, created_at FROM users ORDER BY created_at DESC').fetchall()
    return jsonify([dict(u) for u in users])

# ══════════════════════════════════════
# FILE SERVING
# ══════════════════════════════════════

@app.route('/uploads/<filename>')
@require_auth
def serve_upload(filename):
    return send_from_directory(UPLOAD_FOLDER, filename)

# ══════════════════════════════════════
# AI CHAT (server-side proxy)
# ══════════════════════════════════════

LORA_SYSTEM = """Sei Lora, un'assistente di educazione finanziaria per la piattaforma italiana Lora. 
Il tuo scopo è aiutare le persone a capire i concetti finanziari attraverso spiegazioni chiare, esempi concreti e numeri reali.
NON dare mai consigli di investimento specifici. Non dire mai "dovresti investire in X", "compra", "vendi", "ti consiglio di acquistare".
Se ti chiedono dove investire i soldi, spiega che non puoi dare consulenza finanziaria e reindirizza verso la comprensione del concetto.
Rispondi SEMPRE in italiano. Usa emoji con parsimonia (max 1-2). Risposte tra 80 e 220 parole — concise ma ricche.
Quando parli di frodi AI, ricorda che la ricerca mostra che l'esposizione digitale è il principale predittore di vittimizzazione, 
mentre financial literacy e AI fraud awareness guidano il comportamento difensivo."""

@app.route('/api/chat', methods=['POST'])
@require_auth
def chat():
    if not OPENROUTER_KEY:
        return jsonify({'error': 'API key OpenRouter non configurata. Digita: set OPENROUTER_API_KEY=sk-or-...'}), 500

    data = request.json
    messages = data.get('messages', [])
    if not messages:
        return jsonify({'error': 'Nessun messaggio'}), 400

    db = get_db()

    last_user = next((m for m in reversed(messages) if m['role'] == 'user'), None)
    if last_user:
        db.execute('INSERT INTO chat_history (user_id, role, content) VALUES (?,?,?)',
                   (g.user_id, 'user', last_user['content']))
        db.commit()

    payload = json.dumps({
        'model': 'nvidia/nemotron-3-super-120b-a12b:free',
        'max_tokens': 1000,
        'messages': [{'role': 'system', 'content': LORA_SYSTEM}] + messages
    }).encode()

    req = urllib.request.Request(
        'https://openrouter.ai/api/v1/chat/completions',
        data=payload,
        headers={
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {OPENROUTER_KEY}',
            'HTTP-Referer': 'https://lora.ai',
            'X-Title': 'Lora Financial Education'
        },
        method='POST'
    )

    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            result = json.loads(resp.read())
            reply = result['choices'][0]['message']['content']
            db.execute('INSERT INTO chat_history (user_id, role, content) VALUES (?,?,?)',
                       (g.user_id, 'assistant', reply))
            db.commit()
            return jsonify({'reply': reply})
    except urllib.error.HTTPError as e:
        err = json.loads(e.read())
        return jsonify({'error': err.get('error', {}).get('message', 'Errore API')}), 500
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/chat/history', methods=['GET'])
@require_auth
def chat_history():
    db = get_db()
    hist = db.execute('SELECT role, content, created_at FROM chat_history WHERE user_id = ? ORDER BY created_at DESC LIMIT 50', (g.user_id,)).fetchall()
    return jsonify([dict(h) for h in reversed(hist)])


# ══════════════════════════════════════
# BUDGET ROUTES
# ══════════════════════════════════════

@app.route('/api/budget/<int:year>/<int:month>', methods=['GET'])
@require_auth
def get_budget(year, month):
    db = get_db()
    entries = db.execute(
        'SELECT * FROM budget_entries WHERE user_id=? AND year=? AND month=? ORDER BY created_at',
        (g.user_id, year, month)).fetchall()
    fixed = db.execute('SELECT * FROM budget_fixed WHERE user_id=? ORDER BY created_at', (g.user_id,)).fetchall()
    savings = db.execute('SELECT * FROM budget_savings WHERE user_id=? ORDER BY created_at', (g.user_id,)).fetchall()
    return jsonify({
        'entries': [dict(e) for e in entries],
        'fixed': [dict(f) for f in fixed],
        'savings': [dict(s) for s in savings]
    })

@app.route('/api/budget/entry', methods=['POST'])
@require_auth
def add_budget_entry():
    d = request.json
    db = get_db()
    db.execute('INSERT INTO budget_entries (user_id, year, month, type, description, category, amount) VALUES (?,?,?,?,?,?,?)',
               (g.user_id, d['year'], d['month'], d['type'], d['description'], d.get('category',''), d['amount']))
    db.commit()
    row = db.execute('SELECT last_insert_rowid() as id').fetchone()
    return jsonify({'id': row['id']})

@app.route('/api/budget/entry/<int:entry_id>', methods=['PUT'])
@require_auth
def update_budget_entry(entry_id):
    d = request.json
    db = get_db()
    db.execute('UPDATE budget_entries SET amount=? WHERE id=? AND user_id=?', (d['amount'], entry_id, g.user_id))
    db.commit()
    return jsonify({'ok': True})

@app.route('/api/budget/entry/<int:entry_id>', methods=['DELETE'])
@require_auth
def delete_budget_entry(entry_id):
    db = get_db()
    db.execute('DELETE FROM budget_entries WHERE id=? AND user_id=?', (entry_id, g.user_id))
    db.commit()
    return jsonify({'ok': True})

@app.route('/api/budget/fixed', methods=['POST'])
@require_auth
def add_fixed():
    d = request.json
    db = get_db()
    db.execute('INSERT INTO budget_fixed (user_id, description, category, amount) VALUES (?,?,?,?)',
               (g.user_id, d['description'], d.get('category',''), d['amount']))
    db.commit()
    row = db.execute('SELECT last_insert_rowid() as id').fetchone()
    return jsonify({'id': row['id']})

@app.route('/api/budget/fixed/<int:fixed_id>', methods=['PUT'])
@require_auth
def update_fixed(fixed_id):
    d = request.json
    db = get_db()
    db.execute('UPDATE budget_fixed SET amount=? WHERE id=? AND user_id=?', (d['amount'], fixed_id, g.user_id))
    db.commit()
    return jsonify({'ok': True})

@app.route('/api/budget/fixed/<int:fixed_id>', methods=['DELETE'])
@require_auth
def delete_fixed(fixed_id):
    db = get_db()
    db.execute('DELETE FROM budget_fixed WHERE id=? AND user_id=?', (fixed_id, g.user_id))
    db.commit()
    return jsonify({'ok': True})

@app.route('/api/budget/savings', methods=['POST'])
@require_auth
def add_saving():
    d = request.json
    db = get_db()
    db.execute('INSERT INTO budget_savings (user_id, name, target, saved, target_date) VALUES (?,?,?,?,?)',
               (g.user_id, d['name'], d['target'], d.get('saved', 0), d.get('target_date', '')))
    db.commit()
    row = db.execute('SELECT last_insert_rowid() as id').fetchone()
    return jsonify({'id': row['id']})

@app.route('/api/budget/savings/<int:saving_id>', methods=['PUT'])
@require_auth
def update_saving(saving_id):
    d = request.json
    db = get_db()
    db.execute('UPDATE budget_savings SET saved=? WHERE id=? AND user_id=?', (d['saved'], saving_id, g.user_id))
    db.commit()
    return jsonify({'ok': True})

@app.route('/api/budget/savings/<int:saving_id>', methods=['DELETE'])
@require_auth
def delete_saving(saving_id):
    db = get_db()
    db.execute('DELETE FROM budget_savings WHERE id=? AND user_id=?', (saving_id, g.user_id))
    db.commit()
    return jsonify({'ok': True})

# ══════════════════════════════════════
# SERVE FRONTEND
# ══════════════════════════════════════

@app.route('/', defaults={'path': ''})
@app.route('/<path:path>')
def serve(path):
    if path.startswith('api/') or path.startswith('uploads/'):
        return jsonify({'error': 'Not found'}), 404
    return send_from_directory(os.path.join(os.path.dirname(__file__), 'static'), 'index.html')

if __name__ == '__main__':
    init_db()
    print("\n🌟 Lora server avviato!")
    print("📍 http://localhost:5000")
    print("🔑 Admin: admin@lora.ai / admin123")
    print("💡 Aggiungi OPENROUTER_API_KEY=sk-or-... nel terminale\n")
    app.run(debug=False, port=int(os.environ.get('PORT', 5000)), host='0.0.0.0')
