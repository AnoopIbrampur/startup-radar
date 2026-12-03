#!/usr/bin/env python3
"""Loopback-only HTTP application. Run with Python 3.11 or later."""
import argparse
import base64
import datetime as dt
import email.message
import fcntl
import json
import os
import re
import secrets
import ssl
import sys
import threading
import urllib.error
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

from radar import DB_PATH, ROOT, add_board, db, digest, init, ingest, now, profile_for, ranked, weburl

CLIENT_ID = os.getenv("RADAR_GOOGLE_CLIENT_ID", "")
CLIENT_SECRET = os.getenv("RADAR_GOOGLE_CLIENT_SECRET", "")
GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.send"
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
TOKEN = secrets.token_urlsafe(32)
OAUTH = {}
OAUTH_LOCK = threading.Lock()
SYNC = threading.Lock()
MAIL = threading.Lock()
EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
ORIGIN = ""
MAX_BODY = 96000

class AppProblem(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status

def sync_once():
    if not SYNC.acquire(False):
        return
    try:
        with DB_PATH.with_suffix(".lock").open("a") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return
            try:
                result = ingest()
                print(f"Refresh complete: {result['success']} successful, {result['failed']} failed", flush=True)
                return result
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)
    finally:
        SYNC.release()

def sync_when_due(minutes):
    if minutes <= 0 or SYNC.locked():
        return
    with closing(db()) as conn:
        row = conn.execute("SELECT started FROM runs ORDER BY id DESC LIMIT 1").fetchone()
    if not row or (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(row["started"])).total_seconds() > minutes * 60:
        start_sync()

def start_sync():
    threading.Thread(target=sync_once, daemon=True).start()

def secret(conn, key):
    row = conn.execute("SELECT value FROM secrets WHERE key=?",(key,)).fetchone()
    return row["value"] if row else None

def oauth_exchange(data):
    payload = urlencode(data | {"client_id":CLIENT_ID,"client_secret":CLIENT_SECRET}).encode()
    req = Request(TOKEN_URL, data=payload, headers={"Content-Type":"application/x-www-form-urlencoded"})
    with urlopen(req,timeout=17) as response:
        return json.load(response)

def value(data, name, limit, required=True):
    result = data.get(name,"")
    if not isinstance(result,str):
        raise AppProblem(f"Invalid {name}.")
    result = result.strip()
    if len(result)>limit or (required and not result):
        raise AppProblem(f"Enter a valid {name} (up to {limit} characters).")
    return result

def ensure_company(conn, ident):
    if not isinstance(ident,str) or not conn.execute("SELECT 1 FROM companies WHERE id=?", (ident,)).fetchone():
        raise AppProblem("Company not found.",404)

def find_draft(conn, ident):
    if type(ident) is not int:
        raise AppProblem("Draft not found.",404)
    row = conn.execute("SELECT * FROM drafts WHERE id=?", (ident,)).fetchone()
    if row is None:
        raise AppProblem("Draft not found.",404)
    return dict(row)

def content_key(draft):
    return digest(str(draft["id"]),json.dumps([draft["recipient"],draft["subject"],draft["body"]],ensure_ascii=False))

def save_draft(conn, data):
    company = data.get("company")
    ensure_company(conn,company)
    recipient = value(data,"recipient",254,False)
    if recipient and not EMAIL.fullmatch(recipient):
        raise AppProblem("Enter a single valid recipient email address.")
    subject, body = value(data,"subject",180),value(data,"body",14000)
    if "\r" in subject or "\n" in subject:
        raise AppProblem("The subject must be a single line.")
    ident = data.get("id")
    with conn:
        if ident is not None:
            draft = find_draft(conn,ident)
            if draft["company"] != company or not conn.execute(
                "UPDATE drafts SET recipient=?,subject=?,body=?,updated=?,error=NULL,approved=NULL WHERE id=? AND status='draft'",
                (recipient,subject,body,now(),ident)).rowcount:
                raise AppProblem("Only editable drafts can be changed.",409)
        else:
            ident = conn.execute("INSERT INTO drafts(company,recipient,subject,body,updated) VALUES(?,?,?,?,?)",
                                 (company,recipient,subject,body,now())).lastrowid
    return find_draft(conn,ident)

def send_draft(conn, data):
    if data.get("approve") is not True:
        raise AppProblem("Explicit approval is required.")
    with MAIL:
        draft = find_draft(conn,data.get("id"))
        if not draft["recipient"]:
            raise AppProblem("Add a recipient before approving.")
        if draft["status"] != "draft" or data.get("contentKey") != content_key(draft):
            raise AppProblem("This draft changed or was already processed. Reload it to review the current version.",409)
        refresh = secret(conn,"gmail_refresh")
        sender = secret(conn,"gmail_email")
        if not (CLIENT_ID and CLIENT_SECRET and refresh and sender):
            raise AppProblem("Connect Gmail in Settings to send directly.",409)
        try:
            access = oauth_exchange({"grant_type":"refresh_token","refresh_token":refresh})["access_token"]
        except (OSError,ValueError,KeyError) as exc:
            raise AppProblem("Gmail authorization failed. Reconnect Gmail and approve again.",502) from exc
        message = email.message.EmailMessage()
        message["From"] = sender
        message["To"] = draft["recipient"]
        message["Subject"] = draft["subject"]
        message["Message-ID"] = f"<startup-radar.{content_key(draft)}@localhost>"
        message.set_content(draft["body"])
        req = Request(SEND_URL, data=json.dumps({"raw":base64.urlsafe_b64encode(message.as_bytes()).decode()}).encode(),
                      headers={"Authorization":"Bearer "+access,"Content-Type":"application/json"})
        with conn:
            claimed = conn.execute("""UPDATE drafts SET status='sending',approved=? WHERE id=? AND status='draft'
                  AND recipient=? AND subject=? AND body=?""",
                  (now(),draft["id"],draft["recipient"],draft["subject"],draft["body"])).rowcount
            if not claimed:
                raise AppProblem("Draft changed during approval. Review it again.",409)
        try:
            with urlopen(req,timeout=20) as response:
                provider_id = json.load(response)["id"]
        except urllib.error.HTTPError as exc:
            definitive = 400 <= exc.code < 500 and exc.code != 408
            state = "draft" if definitive else "uncertain"
            message = f"Gmail returned HTTP {exc.code}."
            if not definitive:
                message += " Check Gmail Sent before taking further action."
            with conn:
                conn.execute("UPDATE drafts SET status=?,error=? WHERE id=?",(state,message,draft["id"]))
            raise AppProblem(message,502) from exc
        except (OSError,ValueError,KeyError) as exc:
            message = "Gmail delivery could not be confirmed. Check Gmail Sent before taking further action."
            with conn:
                conn.execute("UPDATE drafts SET status='uncertain',error=? WHERE id=?",(message,draft["id"]))
            raise AppProblem(message,502) from exc
        with conn:
            conn.execute("UPDATE drafts SET status='sent',sent=?,provider_id=?,error=NULL WHERE id=?",
                         (now(),provider_id,draft["id"]))
        return find_draft(conn,draft["id"])

def oauth_start():
    if not (CLIENT_ID and CLIENT_SECRET):
        raise AppProblem("Gmail OAuth credentials are not configured.",409)
    state, verifier = secrets.token_urlsafe(32),secrets.token_urlsafe(64)
    import hashlib
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    with OAUTH_LOCK:
        OAUTH.clear()
        OAUTH[state] = (verifier,dt.datetime.now(dt.timezone.utc)+dt.timedelta(minutes=10))
    return "https://accounts.google.com/o/oauth2/v2/auth?"+urlencode({
        "client_id":CLIENT_ID,"redirect_uri":ORIGIN+"/oauth/callback","response_type":"code",
        "scope":"openid email "+GMAIL_SCOPE,"access_type":"offline","prompt":"consent","state":state,
        "code_challenge":challenge,"code_challenge_method":"S256"
    })

def oauth_callback(conn, query):
    params = parse_qs(query)
    state = params.get("state",[""])[0]
    with OAUTH_LOCK:
        record = OAUTH.pop(state,None)
    if record is None or record[1] < dt.datetime.now(dt.timezone.utc):
        return "expired"
    code = params.get("code",[""])[0]
    if not code:
        return "denied"
    try:
        result = oauth_exchange({"grant_type":"authorization_code","code":code,"redirect_uri":ORIGIN+"/oauth/callback","code_verifier":record[0]})
        refresh = result["refresh_token"]
        if GMAIL_SCOPE not in result.get("scope","").split():
            return "denied"
        request = Request(USERINFO_URL,headers={"Authorization":"Bearer "+result["access_token"]})
        with urlopen(request,timeout=12) as response:
            identity = json.load(response)
        sender = identity.get("email","")
        if identity.get("email_verified") is not True or not EMAIL.fullmatch(sender):
            return "denied"
    except (OSError,ValueError,KeyError):
        return "failed"
    with conn:
        conn.executemany("INSERT INTO secrets VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                         [("gmail_refresh",refresh),("gmail_email",sender)])
    return "connected"

def gmail_status(conn):
    address = secret(conn,"gmail_email")
    return {"configured":bool(CLIENT_ID and CLIENT_SECRET),
            "connected":bool(CLIENT_ID and CLIENT_SECRET and address and secret(conn,"gmail_refresh")), "address":address}

def refresh_status(conn):
    run = conn.execute("SELECT * FROM runs WHERE finished IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
    last_success = conn.execute("SELECT finished FROM runs WHERE success>0 ORDER BY id DESC LIMIT 1").fetchone()
    return {"run":dict(run) if run else None,
            "lastSuccess":last_success["finished"] if last_success else None,
            "syncing":SYNC.locked()}

def dashboard(conn):
    result = ranked(conn,profile_for(conn))
    recent = [dict(s)|{"companyName":c["name"]} for c in result for s in c["recent"]]
    rows = [{k:v for k,v in c.items() if k not in {"jobs","signals","recent"}} | {"jobCount":len(c["jobs"])}
            for c in result if c["top"] or c["saved"] or c["recent"] or c["trend"]]
    active = [c for c in result if c["top"] or c["recent"]]
    return {"companies":rows,"profileName":profile_for(conn)["name"],
            "metrics":{"tracked":len(result),"matches":sum(j["score"]>=65 for c in active for j in c["jobs"]),
                       "funding":sum(any(s["kind"]=="funding" for s in c["recent"]) for c in active),
                       "saved":sum(c["saved"] for c in result)},
            "signals":sorted(recent,key=lambda s:s["date"],reverse=True)} | refresh_status(conn)

class Handler(BaseHTTPRequestHandler):
    server_version = "StartupRadar"
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        return

    def respond(self,status,body=b"",ctype="application/json; charset=utf-8",location=None):
        self.send_response(status)
        self.send_header("Content-Type",ctype)
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        if location:
            self.send_header("Location",location)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def json(self,content,status=200):
        self.respond(status,json.dumps(content,ensure_ascii=False).encode())

    def handle_method(self,post):
        if self.headers.get("Host") != urlsplit(ORIGIN).netloc:
            self.close_connection = True
            self.json({"error":"Open Startup Radar using its printed loopback URL."},421)
            return
        if post and (self.headers.get("Origin") != ORIGIN or not secrets.compare_digest(self.headers.get("X-Radar-Token",""),TOKEN)):
            self.close_connection = True
            self.json({"error":"Request failed the local origin and session check."},403)
            return
        parsed = urlsplit(self.path)
        path = parsed.path
        try:
            if not post and path in STATIC:
                name,mime=STATIC[path]
                self.respond(200,(ROOT/"static"/name).read_bytes(),mime)
                return
            payload = {}
            if post:
                try:
                    length = int(self.headers.get("Content-Length",0))
                except ValueError:
                    length = 0
                if not 0 < length <= MAX_BODY or self.headers.get_content_type() != "application/json":
                    self.close_connection = True
                    raise AppProblem("Expected a small JSON request.",415)
                try:
                    payload = json.loads(self.rfile.read(length))
                    if not isinstance(payload,dict):
                        raise ValueError()
                except (ValueError,UnicodeError):
                    raise AppProblem("Invalid JSON request.")
            with closing(db()) as conn:
                if not post and path == "/oauth/callback":
                    state = oauth_callback(conn,parsed.query)
                    self.respond(303,location="/?gmail="+state+"#settings")
                    return
                if not post and path == "/api/bootstrap":
                    self.json({"token":TOKEN} | dashboard(conn))
                    return
                if not post and path == "/api/status":
                    self.json(refresh_status(conn))
                    return
                if not post and path == "/api/dashboard":
                    self.json(dashboard(conn))
                    return
                if not post and path == "/api/settings":
                    sources = [dict(r) for r in conn.execute("""SELECT b.id,c.name||' careers' label,s.url,s.checked,s.success,s.count,s.error
                           FROM boards b JOIN companies c ON c.id=b.company LEFT JOIN sources s ON s.id=b.id
                           UNION ALL SELECT id,label,url,checked,success,count,error FROM sources WHERE id LIKE 'hn-%' OR id LIKE 'rss-%' ORDER BY label""")]
                    runs = [dict(r) for r in conn.execute("SELECT * FROM runs WHERE finished IS NOT NULL ORDER BY id DESC LIMIT 60")]
                    self.json({"profile":profile_for(conn),"sources":sources,"runs":runs,"gmail":gmail_status(conn)})
                    return
                if not post and path.startswith("/api/company/"):
                    ident = path.rsplit("/",1)[-1]
                    ensure_company(conn,ident)
                    rows = ranked(conn,profile_for(conn))
                    company = next(c for c in rows if c["id"]==ident)
                    company["contacts"] = [dict(r) for r in conn.execute("SELECT * FROM contacts WHERE company=? ORDER BY id DESC",(ident,))]
                    company["closed"] = [dict(r) for r in conn.execute("""SELECT title,location,url,first_seen,closed FROM jobs
                         WHERE company=? AND closed IS NOT NULL ORDER BY closed DESC LIMIT 60""",(ident,))]
                    self.json(company)
                    return
                if not post and path == "/api/roles":
                    rows = ranked(conn,profile_for(conn))
                    self.json({"jobs":[j | {"companyName":c["name"], "domain":c["domain"]}
                                      for c in rows for j in c["jobs"]]})
                    return
                if not post and path == "/api/drafts":
                    drafts = [dict(r) for r in conn.execute("SELECT d.*,c.name companyName FROM drafts d JOIN companies c ON c.id=d.company ORDER BY d.updated DESC,d.id DESC")]
                    self.json({"drafts":[d | {"contentKey":content_key(d)} for d in drafts],"gmail":gmail_status(conn)})
                    return
                if post:
                    self.json(self.mutate(conn,path,payload))
                    return
                raise AppProblem("Page not found.",404)
        except AppProblem as exc:
            self.json({"error":str(exc)},exc.status)
        except (ValueError,TypeError) as exc:
            self.json({"error":str(exc) or "Invalid request."},400)
        except (BrokenPipeError,ConnectionResetError):
            return
        except Exception:
            import traceback
            traceback.print_exc(file=sys.stderr)
            self.json({"error":"Unexpected application error. See the server log."},500)

    def mutate(self,conn,path,data):
        if path == "/api/sync":
            start_sync()
            return {"started":True}
        if path == "/api/profile":
            profile = {k:value(data,k,14000 if k in {"experience","workAuthorization"} else 1500 if k=="portfolio" else 160,k in {"name"})
                       for k in ("name","university","graduation","gpa","education","portfolio","experience","workAuthorization","preferredLocation","secondaryLocation")}
            for key in ("roles","skills","projects"):
                items = data.get(key)
                if not isinstance(items,list) or len(items)>80 or any(not isinstance(x,str) or len(x)>120 for x in items):
                    raise AppProblem(f"Check the {key} list.")
                profile[key] = list(dict.fromkeys(x.strip() for x in items if x.strip()))
            if not profile["roles"]:
                raise AppProblem("Add at least one target role.")
            for key in ("remote","otherUS"):
                profile[key] = data.get(key) is True
            if profile["portfolio"] and not weburl(profile["portfolio"]):
                raise AppProblem("Enter a valid HTTPS portfolio URL.")
            years = data.get("maxYears")
            if type(years) is not int or not 0 <= years <= 30:
                raise AppProblem("Years of experience must be between 0 and 30.")
            profile["maxYears"] = years
            with conn:
                conn.execute("UPDATE profile SET data=? WHERE id=1",(json.dumps(profile,ensure_ascii=False),))
            return {"saved":True}
        if path == "/api/save":
            company = data.get("company")
            ensure_company(conn,company)
            with conn:
                conn.execute("UPDATE companies SET saved=? WHERE id=?",(int(data.get("saved") is True),company))
            return {"saved":data.get("saved") is True}
        if path == "/api/boards":
            with conn:
                ident = add_board(conn,value(data,"name",120),value(data,"provider",20),value(data,"slug",120),value(data,"domain",200))
            start_sync()
            return {"company":ident}
        if path in {"/api/evidence","/api/contacts"}:
            company, address = data.get("company"), weburl(value(data,"url",1500))
            ensure_company(conn,company)
            if not address:
                raise AppProblem("A valid HTTPS source URL is required.")
            with conn:
                if path == "/api/evidence":
                    kind = data.get("kind")
                    if kind not in {"funding","founder","community"}:
                        raise AppProblem("Choose an evidence type.")
                    date = dt.date.fromisoformat(value(data,"date",10))
                    if date > dt.datetime.now(dt.timezone.utc).date():
                        raise AppProblem("Evidence date cannot be in the future.")
                    conn.execute("INSERT OR IGNORE INTO signals VALUES(?,?,?,?,?,?,?,?)",
                                 (digest(company,address,kind),company,kind,value(data,"title",300),address,
                                  value(data,"detail",8000,False),date.isoformat(),now()))
                else:
                    recipient = value(data,"email",254,False)
                    if recipient and not EMAIL.fullmatch(recipient):
                        raise AppProblem("Enter a single valid email address.")
                    conn.execute("INSERT INTO contacts(company,name,role,email,url) VALUES(?,?,?,?,?)",
                                 (company,value(data,"name",150),value(data,"role",150,False),recipient,address))
            return {"saved":True}
        if path == "/api/drafts":
            draft = save_draft(conn,data)
            return draft | {"contentKey":content_key(draft)}
        if path == "/api/send":
            return send_draft(conn,data)
        if path == "/api/gmail/start":
            return {"url":oauth_start()}
        if path == "/api/gmail/disconnect":
            with MAIL, conn:
                conn.execute("DELETE FROM secrets WHERE key IN ('gmail_refresh','gmail_email')")
            return {"connected":False}
        raise AppProblem("Action not found.",404)

    def do_GET(self):
        self.handle_method(False)

    def do_POST(self):
        self.handle_method(True)

STATIC={"/":("index.html","text/html; charset=utf-8"),
        "/app.js":("app.js","text/javascript; charset=utf-8"),
        "/style.css":("style.css","text/css; charset=utf-8")}

def main():
    global ORIGIN
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--interval",type=int,default=180,help="Refresh interval in minutes while the app is running. 0 disables auto-refresh.")
    parser.add_argument("--sync",action="store_true",help="Refresh public sources once and exit.")
    parser.add_argument("--open",action="store_true",help="Open the local dashboard in the default browser.")
    options = parser.parse_args()
    if sys.platform == "darwin" and not os.getenv("SSL_CERT_FILE") and not ssl.get_default_verify_paths().cafile:
        if os.path.isfile("/etc/ssl/cert.pem"):
            os.environ["SSL_CERT_FILE"] = "/etc/ssl/cert.pem"
    init()
    if options.sync:
        result = sync_once()
        return 0 if result and result["success"] else 1
    with ThreadingHTTPServer(("127.0.0.1",options.port),Handler) as server:
        ORIGIN = f"http://127.0.0.1:{server.server_port}"
        print(f"Startup Radar is running at {ORIGIN}",flush=True)
        if options.open:
            import webbrowser
            threading.Thread(target=webbrowser.open,args=(ORIGIN+"/",),daemon=True).start()
        if options.interval > 0:
            def scheduler():
                while True:
                    sync_when_due(options.interval)
                    threading.Event().wait(60)
            threading.Thread(target=scheduler,daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0

if __name__=="__main__":
    raise SystemExit(main())
