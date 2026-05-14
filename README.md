# 🌟 Lora — AI Financial Education Platform

## Stack
- **Backend**: Python / Flask
- **Database**: SQLite (file `lora.db`, creato automaticamente)
- **AI**: Claude Sonnet via Anthropic API (server-side, sicuro)
- **Frontend**: HTML/CSS/JS single-page app

---

## ⚡ Setup in 3 passi

### 1. Installa le dipendenze
```bash
pip install flask flask-cors bcrypt pyjwt
```

### 2. Configura la chiave API Anthropic
Crea un file `.env` nella cartella del progetto:
```
ANTHROPIC_API_KEY=sk-ant-xxxxx...
```

Oppure esporta la variabile:
```bash
export ANTHROPIC_API_KEY=sk-ant-xxxxx...
```

### 3. Avvia il server
```bash
python app.py
```

Apri il browser su: **http://localhost:5000**

---

## 🔑 Accesso di default

| Ruolo | Email | Password |
|-------|-------|----------|
| Admin | admin@lora.ai | admin123 |

⚠️ **Cambia la password admin appena entri!**

---

## 📁 Struttura del progetto

```
lora/
├── app.py              # Server Flask (backend + API)
├── lora.db             # Database SQLite (creato automaticamente)
├── uploads/            # File caricati dall'admin
├── static/
│   └── index.html      # Frontend SPA completo
└── README.md
```

---

## 🎛️ Funzionalità Admin

Accedi con `admin@lora.ai` e vai su **⚙️ Pannello Admin**:

### Moduli & Lezioni
- Crea nuovi moduli con titolo, descrizione, icona
- Pubblica/non pubblicare moduli (gli utenti vedono solo quelli pubblicati)
- Aggiungi lezioni con contenuto HTML
- Carica file per ogni lezione (PDF, immagini, audio, testo)
- Crea quiz con 4 opzioni, risposta corretta e spiegazione

### Utenti
- Visualizza tutti gli utenti registrati

---

## 👤 Funzionalità Utente

- Registrazione e login con JWT
- Dashboard con progresso personale
- Moduli e lezioni con contenuti, file e quiz
- Chat AI con Lora (basata su Claude Sonnet)
- Storico chat salvato per ogni utente

---

## 🤖 Come funziona la Chat AI

La chat è **server-side**: il frontend manda i messaggi al tuo server Flask,
che li passa ad Anthropic con la chiave API. La chiave non è mai esposta nel browser.

Lora ha un system prompt specifico:
- Non dà mai consigli di investimento
- Spiega concetti finanziari con esempi concreti
- Conosce la ricerca sulle frodi AI (paper di Giuseppe)
- Risponde sempre in italiano

---

## 🔒 Sicurezza

- Password hashate con bcrypt
- Autenticazione JWT (7 giorni)
- API admin protette da middleware
- File upload con whitelist estensioni
- Chiave Anthropic mai nel frontend

---

## 🚀 Deploy in produzione

Per produzione, usa Gunicorn:
```bash
pip install gunicorn
gunicorn app:app -w 4 -b 0.0.0.0:5000
```

O su servizi come Railway, Render, o un VPS.

Cambia `SECRET` in `app.py` con una chiave sicura generata random.
