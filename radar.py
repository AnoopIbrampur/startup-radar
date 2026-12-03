"""Storage, source ingestion, and ranking for Startup Radar."""
import concurrent.futures
import datetime as dt
import hashlib
import html
import json
import os
import re
import sqlite3
import threading
import urllib.parse as url
import urllib.request as http
from contextlib import closing
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB_PATH = Path(os.getenv("RADAR_DB", ROOT / "data" / "radar.sqlite3"))
SCHEMA = """
CREATE TABLE IF NOT EXISTS profile (id INTEGER PRIMARY KEY CHECK(id=1), data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS companies (
 id TEXT PRIMARY KEY, name TEXT NOT NULL, domain TEXT NOT NULL, saved INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS boards (
 id TEXT PRIMARY KEY, company TEXT NOT NULL REFERENCES companies(id), provider TEXT NOT NULL, slug TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
 id TEXT PRIMARY KEY, board TEXT NOT NULL REFERENCES boards(id), company TEXT NOT NULL REFERENCES companies(id),
 title TEXT NOT NULL, location TEXT NOT NULL, url TEXT NOT NULL, description TEXT NOT NULL,
 published TEXT, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, closed TEXT
);
CREATE INDEX IF NOT EXISTS jobs_company ON jobs(company, closed);
CREATE TABLE IF NOT EXISTS snapshots (
 board TEXT NOT NULL REFERENCES boards(id), day TEXT NOT NULL, jobs INTEGER NOT NULL,
 technical INTEGER NOT NULL, PRIMARY KEY(board,day)
);
CREATE TABLE IF NOT EXISTS signals (
 id TEXT PRIMARY KEY, company TEXT NOT NULL REFERENCES companies(id), kind TEXT NOT NULL, title TEXT NOT NULL,
 url TEXT NOT NULL, detail TEXT NOT NULL, date TEXT NOT NULL, captured TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS signals_company ON signals(company, date);
CREATE TABLE IF NOT EXISTS sources (
 id TEXT PRIMARY KEY, url TEXT NOT NULL, label TEXT NOT NULL, checked TEXT NOT NULL,
 success TEXT, count INTEGER, error TEXT
);
CREATE TABLE IF NOT EXISTS runs (id INTEGER PRIMARY KEY, started TEXT NOT NULL, finished TEXT, success INTEGER, failed INTEGER);
CREATE TABLE IF NOT EXISTS contacts (
 id INTEGER PRIMARY KEY, company TEXT NOT NULL REFERENCES companies(id), name TEXT NOT NULL, role TEXT NOT NULL,
 email TEXT NOT NULL, url TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS drafts (
 id INTEGER PRIMARY KEY, company TEXT NOT NULL REFERENCES companies(id), recipient TEXT NOT NULL,
 subject TEXT NOT NULL, body TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'draft',
 updated TEXT NOT NULL, approved TEXT, sent TEXT, provider_id TEXT, error TEXT
);
CREATE TABLE IF NOT EXISTS secrets (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")

def cutoff(days):
    return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).date().isoformat()

def db():
    DB_PATH.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

def digest(*parts):
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:24]

def init():
    with closing(db()) as conn, conn:
        os.chmod(DB_PATH, 0o600)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)
        private_profile = ROOT / "profile.json"
        profile = (private_profile if private_profile.is_file() else ROOT / "profile.example.json").read_text()
        conn.execute("INSERT OR IGNORE INTO profile VALUES(1,?)", (profile,))
        announcements = json.loads((ROOT / "funding-announcements.json").read_text())
        for name, domain, title, address, day, detail in announcements:
            company = ensure_funding_company(conn,name,domain)
            record_funding(conn,company,title,address,detail,day,now(),domain)
        for name, provider, slug, domain in json.loads((ROOT / "boards.json").read_text()):
            add_board(conn, name, provider, slug, domain)

def company_name_key(name):
    name = re.sub(r"(?:[, ]+(?:inc|corp|llc|ltd)\.?)$", "", name.strip(), flags=re.I)
    return re.sub(r"[^a-z0-9]+", "", name.lower())

def ensure_funding_company(conn, name, domain=""):
    if domain:
        company = conn.execute("SELECT id FROM companies WHERE domain=?", (domain,)).fetchone()
        if company:
            return company["id"]
    key = digest("funding",company_name_key(name))
    conn.execute("INSERT OR IGNORE INTO companies(id,name,domain) VALUES(?,?,?)",(key,name,domain))
    if domain:
        conn.execute("UPDATE companies SET domain=? WHERE id=? AND domain=''",(domain,key))
    return key

def add_board(conn, name, provider, slug, domain):
    domain = domain.strip().lower().removeprefix("www.")
    if (not name or len(name) > 120 or provider not in BOARD_URL or
        not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", slug) or
        not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,24}", domain)):
        raise ValueError("Enter a company name, valid domain, and public board slug.")
    existing = conn.execute("SELECT id FROM companies WHERE domain=?",(domain,)).fetchone()
    funding = conn.execute("SELECT id FROM companies WHERE id=? AND domain=''",
                           (digest("funding",company_name_key(name)),)).fetchone()
    key = existing["id"] if existing else funding["id"] if funding else digest(domain)
    conn.execute("INSERT OR IGNORE INTO companies(id,name,domain) VALUES(?,?,?)", (key,name,domain))
    conn.execute("UPDATE companies SET domain=? WHERE id=? AND domain=''",(domain,key))
    conn.execute("INSERT INTO boards VALUES(?,?,?,?) ON CONFLICT(id) DO NOTHING",
                 (f"{provider}:{slug.lower()}", key, provider, slug))
    return key

def clean(value):
    return re.sub(r"[ \t]+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(str(value or ""))))).strip()

def weburl(value):
    value = str(value or "").strip()
    try:
        parsed = url.urlsplit(value)
        return value if parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.password and not re.search(r"[\s\\]",value) else ""
    except ValueError:
        return ""

def get_json(address):
    request = http.Request(address, headers={"Accept": "application/json", "User-Agent": "StartupRadar/1.0"})
    with http.urlopen(request, timeout=11) as response:
        content = response.read(24_000_001)
        if len(content) > 24_000_000:
            raise ValueError("Response exceeds download limit.")
        return json.loads(content)

BOARD_URL = {
    "ashby":"https://api.ashbyhq.com/posting-api/job-board/{}",
    "greenhouse":"https://boards-api.greenhouse.io/v1/boards/{}/jobs?content=true",
    "lever":"https://api.lever.co/v0/postings/{}?mode=json&limit=100&skip={}",
}
HN = "https://hn.algolia.com/api/v1/"
TECH = re.compile(r"engineer|developer|data scien|analytics|machine learning|technical operations", re.I)
NON_TECH = re.compile(r"sales|civil|mechanical|electrical|manufacturing|account|field service", re.I)
EARLY = re.compile(r"\b(?:intern(?:ship)?|junior|associate|new grad(?:uate)?|early career|entry[- ]level|university grad(?:uate)?|graduate programme|engineer i\b|level 1)\b", re.I)
DOCTORAL_TITLE = re.compile(r"\b(?:ph\.?\s*d\.?|doctoral|postdoc(?:toral)?)\b", re.I)
DOCTORAL_REQUIREMENT = re.compile(r"\b(?:currently (?:enrolled in|pursuing)|must (?:be (?:enrolled in|pursuing)|have))\s+(?:a\s+)?(?:ph\.?\s*d\.?|doctorate|doctoral (?:degree|program))\b", re.I)
SENIOR = re.compile(r"\b(?:senior|sr|staff|principal|director|head of|manager|lead|distinguished|vp)\b", re.I)
BAY = r"san francisco|bay area|silicon valley|palo alto|mountain view|san mateo|redwood city|south san francisco|oakland|sunnyvale|santa clara|san jose|menlo park|\bsf\b"
NY = r"new york|\bnyc\b|brooklyn|manhattan"
US = r"united states|\bu\.?s\.?a?\b|\bus[- ]based\b|\b(?:CA|NY|WA|TX|MA|CO|DC|IL|PA|NC|GA|FL|OR|VA|UT|NJ|MD|AZ|MI|MN|OH|WI|IN|TN|NV|MO|RI|NH|CT|DE|ME|VT|NM|ID|MT|HI|AL|AK|OK|IA|KS|NE|AR|LA|MS|SC|ND|SD|WY|WV|KY)\b|seattle|austin|boston|denver|chicago|los angeles"
NO_SPONSOR = re.compile(r"(?:unable|not able) to sponsor|(?:do|does|will|can) not (?:offer|provide|consider|require) (?:\w+ ){0,4}sponsor(?:ship)?|(?:cannot|won't) sponsor|without (?:\w+ ){0,4}sponsor(?:ship)?|no (?:visa )?sponsorship|(?:U\.?S\.? )?citizenship (?:is )?required", re.I)
YES_SPONSOR = re.compile(r"(?:we|company) (?:can|will|do) (?:provide |offer )?(?:visa )?sponsor|sponsorship (?:is )?available|(?:offer|provide) (?:visa|immigration) sponsorship", re.I)
YEARS = re.compile(r"(?<![\d–-])\b(\d{1,2})\s*(?:\+|[-–]\s*\d{1,2})?\s*years?\s+(?:(?:of|in)\s+)?(?:(?:[\w/-]+)\s+){0,4}(?:experience|engineering|development)", re.I)

def is_technical(title):
    return bool(TECH.search(title) and not NON_TECH.search(title))

def board_entries(board):
    provider, slug = board["provider"], url.quote(board["slug"], safe="")
    template = BOARD_URL[provider]
    address = template.format(slug, 0)
    raw = get_json(address)
    if provider == "lever":
        records = []
        for page in range(20):
            if not isinstance(raw, list):
                raise ValueError("Unexpected Lever response.")
            records.extend(raw)
            if len(raw) < 100:
                break
            if page == 19:
                raise ValueError("Board exceeds pagination limit.")
            raw = get_json(template.format(slug, (page + 1) * 100))
    else:
        records = raw.get("jobs") if isinstance(raw,dict) else None
        if not isinstance(records,list):
            raise ValueError("Unexpected job board response.")
    entries = []
    for item in records:
        if provider == "ashby":
            if item.get("isListed") is False:
                continue
            link = item.get("jobUrl")
            locations = [item.get("location"), *[x.get("location") for x in item.get("secondaryLocations") or []]]
            postal = (item.get("address") or {}).get("postalAddress") or {}
            locations.extend([postal.get("addressRegion"), postal.get("addressCountry"), "Remote" if item.get("isRemote") else ""])
            identifier = item.get("id") or link
            title, place = item.get("title"), " · ".join(dict.fromkeys(x for x in locations if x))
            desc, posted = item.get("descriptionPlain") or item.get("descriptionHtml"), item.get("publishedAt")
        elif provider == "greenhouse":
            identifier, title, link = item.get("id"), item.get("title"), item.get("absolute_url")
            place = (item.get("location") or {}).get("name")
            desc, posted = item.get("content"), item.get("first_published")
        else:
            identifier, title, link = item.get("id"), item.get("text"), item.get("hostedUrl")
            categories = item.get("categories") or {}
            place = " · ".join(dict.fromkeys(x for x in [categories.get("location"), *(categories.get("allLocations") or []), item.get("workplaceType")] if x))
            desc = " ".join(filter(None,[item.get("descriptionPlain"),*[(x.get("text","") + " " + x.get("content","")) for x in item.get("lists",[])], item.get("additionalPlain")]))
            posted = None
        if identifier and title and weburl(link):
            entries.append((digest(board["id"], str(identifier)), clean(title)[:300], clean(place)[:500],
                            link, clean(desc)[:35000], posted if isinstance(posted,str) and re.match(r"\d{4}-\d{2}-\d{2}",posted) else None))
    if records and not entries and (provider != "ashby" or any(x.get("isListed") is not False for x in records)):
        raise ValueError("Board returned records without usable public postings.")
    return address, entries

def status(conn, key, address, label, stamp, count=None, error=None):
    conn.execute("""INSERT INTO sources VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
        url=excluded.url,label=excluded.label,checked=excluded.checked,
        success=coalesce(excluded.success,sources.success),count=coalesce(excluded.count,sources.count),error=excluded.error""",
        (key,address,label,stamp,stamp if error is None else None,count,error))

def save_board(conn, board, entries, stamp):
    key, company = board["id"], board["company"]
    conn.executemany("""INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?,?,NULL)
      ON CONFLICT(id) DO UPDATE SET title=excluded.title,location=excluded.location,url=excluded.url,
       description=excluded.description,published=coalesce(excluded.published,jobs.published),last_seen=excluded.last_seen,closed=NULL""",
        [(ident,key,company,title,place,link,desc,published,stamp,stamp) for ident,title,place,link,desc,published in entries])
    conn.execute("UPDATE jobs SET closed=? WHERE board=? AND last_seen<>? AND closed IS NULL", (stamp,key,stamp))
    conn.execute("""INSERT INTO snapshots VALUES(?,?,?,?) ON CONFLICT(board,day) DO UPDATE SET
                 jobs=excluded.jobs,technical=excluded.technical""",
                 (key,stamp[:10],len(entries),sum(is_technical(row[1]) for row in entries)))

def hn_url(query="", tags="", **params):
    return HN+"search_by_date?"+url.urlencode({"query":query,"tags":tags,**params})

def hn_posts():
    query = hn_url("Ask HN: Who is hiring", "story,author_whoishiring", hitsPerPage=4)
    stories = get_json(query)["hits"]
    recent = [s for s in stories if s["created_at"][:10] >= cutoff(75) and re.search(r"^Ask HN: Who is hiring\?", s.get("title") or "", re.I)][:2]
    if not recent:
        raise ValueError("No recent Who Is Hiring threads returned.")
    results = []
    for story in recent:
        for page in range(12):
            data = get_json(hn_url(tags=f"comment,story_{story['objectID']}", hitsPerPage=100, page=page))
            results.extend(x for x in data["hits"] if str(x.get("parent_id")) == str(story["objectID"]))
            if page + 1 >= data["nbPages"]:
                break
    return query, results

def company_lookup(conn):
    return {r["domain"]: dict(r) for r in conn.execute("SELECT * FROM companies WHERE domain<>''")}

def save_hn(conn, hits, stamp):
    companies = company_lookup(conn)
    count = 0
    for post in hits:
        raw = post.get("comment_text") or ""
        first = clean(re.split(r"<p>|<br\s*/?>|\n",raw,1)[0])
        if not 7 <= len(first) <= 320 or "|" not in first:
            continue
        name = clean(first.split("|",1)[0]).strip("- —")
        if not 2 <= len(name) <= 100 or ":" in name or "@" in name or "seeking" in name.lower():
            continue
        detail = clean(raw)
        if not TECH.search(first) and not TECH.search(detail[:1800]):
            continue
        links = [d.lower() for d in re.findall(r'https?://(?:www\.)?([a-z0-9.-]+)(?:[/:?#"\s<]|$)', html.unescape(raw), re.I)]
        known = next((c for c in companies.values() if c["name"].casefold() == name.casefold()),None)
        normalized_name = re.sub(r"[^a-z0-9]","",name.lower())
        aliases = {prefix+normalized_name+suffix for prefix in ("","get","use","try","join") for suffix in ("","ai","tech","hq","labs")}
        candidates = [d.removeprefix("jobs.").removeprefix("careers.") for d in links]
        domain = known["domain"] if known else next((d for d in candidates if d.split(".")[0].replace("-","") in aliases), "")
        if not domain and len(normalized_name)>=4:
            public_domains = {"linkedin.com","github.com","youtube.com","lever.co","ashbyhq.com","greenhouse.io","ycombinator.com","notion.site","google.com","twitter.com","x.com","form.typeform.com","workatastartup.com"}
            header_url = re.search(r"https?://(?:www\.)?([a-z0-9.-]+)",first,re.I)
            if header_url and not any(header_url[1].lower().endswith(x) for x in public_domains):
                domain = header_url[1].lower()
        if not domain:
            continue
        pending = conn.execute("SELECT id FROM companies WHERE id=? AND domain=''",
                               (digest("funding",company_name_key(name)),)).fetchone()
        company = known["id"] if known else pending["id"] if pending else digest(domain)
        conn.execute("INSERT OR IGNORE INTO companies(id,name,domain) VALUES(?,?,?)", (company,name,domain))
        conn.execute("UPDATE companies SET domain=? WHERE id=? AND domain=''",(domain,company))
        founder = bool(re.search(r"\b(?:i['’]m|i am)\s+(?:(?:a|the|one of the)\s+)?(?:co[- ]?founders?|founders?|founding (?:ceo|cto))\b|\b(?:co[- ]?founder|founder) here\b", detail,re.I))
        kind = "founder" if founder else "community"
        address = "https://news.ycombinator.com/item?id="+str(post["objectID"])
        author = clean(post.get("author"))[:100]
        evidence = (f"Hacker News user {author}: " if author else "") + detail
        conn.execute("""INSERT INTO signals VALUES(?,?,?,?,?,?,?,?)
                     ON CONFLICT(id) DO UPDATE SET kind=excluded.kind,title=excluded.title,detail=excluded.detail""",
                     (digest(address),company,kind,first,address,evidence[:8000],post["created_at"][:10],stamp))
        if author and re.search(r"email|contact|reach out|send (?:a|your|me)", detail, re.I):
            addresses = set(re.findall(r"[A-Z0-9._%+\-]+@"+re.escape(domain)+r"(?![A-Z0-9.\-])",detail,re.I))
            for email in sorted(addresses)[:2]:
                conn.execute("""INSERT INTO contacts(company,name,role,email,url)
                    SELECT ?,?,?,?,? WHERE NOT EXISTS(SELECT 1 FROM contacts WHERE company=? AND email=? COLLATE NOCASE)""",
                    (company,author,"Self-identified founder" if founder else "Public hiring contact",email,address,company,email))
        count += 1
    return count

def funding_posts():
    results = {}
    for query in ("raises Series", "raises seed", "raises funding", "announcing our Series"):
        address = hn_url(query,"story",hitsPerPage=60,
                         numericFilters="created_at_i>"+str(int((dt.datetime.now(dt.timezone.utc)-dt.timedelta(days=180)).timestamp())))
        results.update({x["objectID"]:x for x in get_json(address)["hits"]})
    return HN+"search_by_date?query=raises%20funding&tags=story", list(results.values())

def save_funding(conn, hits, stamp):
    companies = company_lookup(conn)
    count = 0
    for post in hits:
        title, link = clean(post.get("title")), weburl(post.get("url"))
        if not (link and re.search(r"\b(?:raises?|raised|announc\w+|secures?|secured|closes?|closed)\b",title,re.I)
                and re.search(r"\b(?:series [A-F]|seed|funding|financing)\b",title,re.I)):
            continue
        domain = url.urlsplit(link).hostname or ""
        domain = domain.removeprefix("www.")
        match = companies.get(domain)
        if match is None:
            match = next((c for c in sorted(companies.values(),key=lambda c:-len(c["name"]))
                          if len(c["name"]) > 2 and re.match(r"^"+re.escape(c["name"])+r"[ ,:’'-]",title,re.I)),None)
        if match is None:
            continue
        address = "https://news.ycombinator.com/item?id="+str(post["objectID"])
        day = post["created_at"][:10]
        record_funding(conn,match["id"],title,link,"Funding report indexed by Hacker News. Discussion: "+address,
                       day,stamp,match["domain"])
        count += 1
    return count


FUNDING_FEEDS = (
    ("rss-techcrunch-startups", "TechCrunch · Startups", "https://techcrunch.com/category/startups/feed/"),
    ("rss-techcrunch-venture", "TechCrunch · Venture", "https://techcrunch.com/category/venture/feed/"),
    ("rss-prnewswire-venture", "PR Newswire · Venture Capital", "https://www.prnewswire.com/rss/financial-services-latest-news/venture-capital-list.rss"),
)
MONEY = re.compile(r"(?:US)?\$\s*([\d,.]+)\s*(trillion|billion|million|thousand|[TBMK])\+?\b", re.I)
ROUND = re.compile(r"\b(?:series [A-Z]|(?:pre[- ]?)?seed)\b", re.I)
FUNDING_VERB = re.compile(r"^(.+?)\s+(?:raises|raised|secures|secured|lands|landed|closes|closed|bags|nabs|announces)\s+(.+)$", re.I)
FUNDING_QUALIFIER = re.compile(r"\b(?:funding|financing|fundraise|raise|investment|valuation|round|led by)\b", re.I)
NON_ROUND = re.compile(r"\b(?:in talks|seeks?|reports? suggest|files? to raise|plans? to raise|looking to raise|could raise|aims? to raise|preparing to raise|targets? a raise|launch(?:es|ing) a (?:venture )?fund|(?:debut|inaugural|buyout|investment|venture|credit) fund\b|fund\s+(?:to (?:back|invest)|at (?:its|a hard cap))|initial public offering|IPO)\b", re.I)
CANDIDATE_NAME = re.compile(r"^[\w][\w .&+\-]{1,74}$")

def funding_amount(text):
    amounts = []
    multipliers = {"k":1_000, "m":1_000_000, "b":1_000_000_000, "t":1_000_000_000_000}
    for number, unit in MONEY.findall(text):
        try:
            amounts.append(round(float(number.replace(",",""))*multipliers[unit[0].lower()]))
        except (ValueError,OverflowError):
            continue
    return amounts

def record_funding(conn, company, title, link, detail, day, stamp, domain):
    """Store one report per round when publisher details agree; prefer the company's announcement."""
    target = url.urlsplit(link).hostname.removeprefix("www.")
    primary = target == domain
    amounts = set(funding_amount(title)[:1])
    stage = ROUND.search(title)
    nearby = conn.execute("""SELECT id,url,title FROM signals WHERE company=? AND kind='funding'
                             AND abs(julianday(date)-julianday(?))<=7""",(company,day))
    for existing in nearby:
        old_stage = ROUND.search(existing["title"])
        same_round = not stage or not old_stage or stage[0].lower() == old_stage[0].lower()
        if existing["url"] == link or existing["title"].casefold() == title.casefold() or (
            same_round and amounts.intersection(funding_amount(existing["title"])[:1])
        ):
            old_domain = url.urlsplit(existing["url"]).hostname.removeprefix("www.")
            if primary and old_domain != domain:
                conn.execute("UPDATE signals SET title=?,url=?,detail=?,date=? WHERE id=?",
                             (title,link,detail,day,existing["id"]))
            return
    conn.execute("INSERT OR IGNORE INTO signals VALUES(?,?,?,?,?,?,?,?)",
                 (digest(link),company,"funding",title,link,detail,day,stamp))

def get_funding_feed(address):
    request = http.Request(address,headers={"Accept":"application/rss+xml, application/xml, text/xml",
                                           "User-Agent":"StartupRadar/1.1"})
    with http.urlopen(request,timeout=12) as response:
        data = response.read(2_000_001)
    if len(data)>2_000_000:
        raise ValueError("RSS response exceeds download limit.")
    items = ElementTree.fromstring(data).findall("./channel/item")
    if not items:
        raise ValueError("The publisher returned no RSS entries.")
    return address, items

def rss_funding_name(title, description):
    if NON_ROUND.search(title) or not funding_amount(title):
        return ""
    action = FUNDING_VERB.match(title)
    if action:
        name, terms = action.groups()
        if not (ROUND.search(terms) or FUNDING_QUALIFIER.search(terms+" "+description)):
            return ""
        if re.match(r"(?:an? |its |their )?(?:debut |new |inaugural |third |second )?\$?[^,]{0,32}\s+fund\b",terms,re.I):
            return ""
        name = re.sub(r"^.*\bstartup\s+", "",name,flags=re.I)
        name = re.sub(r"^.+['’]s\s+", "",name)
        name = re.sub(r"^(?:spend management platform|AI platform|software company)\s+","",name,flags=re.I)
    else:
        investment = re.search(r"\b(?:back(?:s|ed)?|lead(?:s|led)?)\s+(.{2,65}?)['’]s\s+\$[\d.,]+\s*(?:[MB]|million|billion)\b",title,re.I)
        if not investment or not FUNDING_QUALIFIER.search(description):
            return ""
        name = investment[1]
    name = re.sub(r",?\s+(?:Inc|Corp|LLC|Ltd)\.?$", "",name,flags=re.I).strip()
    return name if CANDIDATE_NAME.fullmatch(name) and len(name.split()) <= 6 else ""

def save_rss_funding(conn, items, stamp, label):
    verified = {}
    for row in conn.execute("SELECT id,name,domain FROM companies ORDER BY domain=''"):
        verified.setdefault(company_name_key(row["name"]),row)
    checked = dt.datetime.fromisoformat(stamp)
    count = 0
    for item in items:
        title, link = clean(item.findtext("title")), weburl(item.findtext("link"))
        description = clean(item.findtext("description"))
        name = rss_funding_name(title,description)
        if not (name and link):
            continue
        try:
            published = parsedate_to_datetime(item.findtext("pubDate"))
            if published.tzinfo is None:
                continue
        except (ValueError,TypeError):
            continue
        if published > checked or published < checked-dt.timedelta(days=180):
            continue
        match = verified.get(company_name_key(name))
        company = match["id"] if match else ensure_funding_company(conn,name)
        day = published.astimezone(dt.timezone.utc).date().isoformat()
        record_funding(conn,company,title[:300],link,
                       "Published in "+label+". The publication date is shown.",day,stamp,match["domain"] if match else "")
        count += 1
    return count

def pretty_error(exc):
    if hasattr(exc,"code"):
        return f"HTTP {exc.code}"
    if hasattr(exc,"reason"):
        return str(exc.reason)[:160]
    return str(exc)[:160]

def ingest():
    with closing(db()) as conn:
        stamp = now()
        with conn:
            run = conn.execute("INSERT INTO runs(started) VALUES(?)",(stamp,)).lastrowid
        boards = [dict(x) for x in conn.execute("SELECT b.*,c.name FROM boards b JOIN companies c ON c.id=b.company")]
        passed = failed = 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=7) as pool:
            hn = pool.submit(hn_posts)
            funding = pool.submit(funding_posts)
            rss = [(pool.submit(get_funding_feed,address),key,label,address) for key,label,address in FUNDING_FEEDS]
            work = {pool.submit(board_entries,b): b for b in boards}
            for task in concurrent.futures.as_completed(work):
                board = work[task]
                addr = BOARD_URL[board["provider"]].format(url.quote(board["slug"], safe=""),0)
                try:
                    addr, entries = task.result()
                    with conn:
                        save_board(conn,board,entries,stamp)
                        status(conn,board["id"],addr,board["name"]+" careers",stamp,len(entries))
                    passed += 1
                except Exception as exc:
                    with conn:
                        status(conn,board["id"],addr,board["name"]+" careers",stamp,error=pretty_error(exc))
                    failed += 1
            for task,key,label,saver in [(hn,"hn-hiring","Hacker News · Who Is Hiring",save_hn),(funding,"hn-funding","Hacker News · funding reports",save_funding)]:
                try:
                    address, hits = task.result()
                    with conn:
                        count = saver(conn,hits,stamp)
                        status(conn,key,address,label,stamp,count)
                    passed += 1
                except Exception as exc:
                    with conn:
                        status(conn,key,"https://news.ycombinator.com/",label,stamp,error=pretty_error(exc))
                    failed += 1
            for task,key,label,address in rss:
                try:
                    _, items = task.result()
                    with conn:
                        count = save_rss_funding(conn,items,stamp,label)
                        status(conn,key,address,label,stamp,count)
                    passed += 1
                except Exception as exc:
                    with conn:
                        status(conn,key,address,label,stamp,error=pretty_error(exc))
                    failed += 1
        with conn:
            conn.execute("UPDATE runs SET finished=?,success=?,failed=? WHERE id=?",(now(),passed,failed,run))
        return {"success":passed,"failed":failed}

@lru_cache(maxsize=600)
def keyword_regex(term):
    escaped = re.escape(term).replace(r"\ ",r"[\s-]+")
    return re.compile(r"(?<!\w)"+escaped+r"(?!\w)")

def keyword(term, text):
    term = term.strip().lower()
    text = text.lower()
    return bool(term and term.split(" ",1)[0] in text and keyword_regex(term).search(text))

def location_pattern(value):
    if re.search(r"san francisco|bay area", value,re.I):
        return BAY
    if re.search(r"new york|\bnyc\b",value,re.I):
        return NY
    return re.escape(value.strip()) if value.strip() else r"(?!)"

def job_fit(job, profile):
    title, place, text = job["title"], job["location"], job["description"]
    title_map = [
        ("Software Engineer",r"\b(?:software|full[- ]?stack|front[- ]?end|platform)\b.*\b(?:engineer|developer)\b"),
        ("Backend Engineer",r"\bback[- ]?end\b"), ("Data Engineer",r"\bdata\b.*\bengineer\b"),
        ("AI Engineer",r"\b(?:ai|llm)\b.*\bengineer\b"), ("Machine Learning Engineer",r"\b(?:machine learning|ml)\b.*\bengineer\b"),
        ("Data Scientist",r"\bdata scien(?:tist|ce)\b"), ("Data Analyst",r"\bdata analy(?:st|tics)\b"),
        ("Forward Deployed Engineer",r"\bforward deployed\b.*\bengineer\b"),
    ]
    roles = [r for r in profile["roles"] if keyword(r,title) or
             any(r.casefold()==key.casefold() and re.search(pattern,title,re.I) for key,pattern in title_map)]
    skills = [s for s in profile["skills"] if keyword(s,text)]
    experience = [int(x) for x in YEARS.findall(text) if int(x) <= 25] if "year" in text.lower() else []
    min_years = min(experience) if experience else None
    if DOCTORAL_TITLE.search(title) or DOCTORAL_REQUIREMENT.search(text):
        level, level_score = "Doctoral qualification stated", -30
    elif SENIOR.search(title):
        level, level_score = "Senior title", -24
    elif min_years is not None and min_years > profile["maxYears"]:
        level, level_score = f"{min_years}+ years mentioned", -16
    elif EARLY.search(title):
        level, level_score = "Early-career title", 27
    elif min_years is not None:
        level, level_score = f"{min_years}+ years mentioned", 20
    elif EARLY.search(text[:4500]):
        level, level_score = "Early-career language", 11
    else:
        level, level_score = "Level unspecified", 3
    if re.search(location_pattern(profile["preferredLocation"]),place,re.I):
        region, geo_score = "Preferred location", 17
    elif re.search(location_pattern(profile["secondaryLocation"]),place,re.I):
        region, geo_score = "Secondary location", 14
    elif profile["remote"] and re.search(r"remote",place,re.I) and not (
        re.search(r"emea|europe|canada|united kingdom|\buk\b|india|apac|latam|australia|brazil|germany",place,re.I)
        and not re.search(US,place,re.I)
    ):
        region, geo_score = "Remote · confirm eligibility", 11
    elif profile["otherUS"] and re.search(US,place,re.I):
        region, geo_score = "Other US location", 8
    else:
        region, geo_score = "Location unconfirmed", 0
    lower_text = text.lower()
    negative = NO_SPONSOR.search(text) if "sponsor" in lower_text or "citizenship" in lower_text else None
    positive = YES_SPONSOR.search(text) if "sponsor" in lower_text else None
    visa, visa_score = ("Conflicting language",0) if positive and negative else (
        ("Restriction language",-18) if negative else ("Sponsorship language",5) if positive else ("Unspecified",0))
    factors = [{"label":"Target role", "points":30 if roles else 10 if is_technical(title) else 0,"detail":", ".join(roles) or "Adjacent technical title"},
               {"label":"Experience", "points":level_score,"detail":level},
               {"label":"Skill overlap","points":min(18,len(skills)*3),"detail":", ".join(skills) or "No explicit overlap"},
               {"label":"Location","points":geo_score,"detail":region},
               {"label":"Work authorization language","points":visa_score,"detail":visa}]
    return {"score":max(0,sum(f["points"] for f in factors)),"factors":factors,"region":region,"roles":roles,
            "skills":skills,"level":level,"visa":visa,"visaQuote":(negative or positive).group() if negative or positive else ""}

def profile_for(conn):
    return json.loads(conn.execute("SELECT data FROM profile WHERE id=1").fetchone()[0])

_FIT_CACHE = {}
_FIT_LOCK = threading.Lock()

def ranked(conn, profile):
    fit_settings = tuple(tuple(profile[k]) if isinstance(profile[k],list) else profile[k] for k in
                         ('roles','skills','maxYears','preferredLocation','secondaryLocation','remote','otherUS'))
    companies = {c["id"]:dict(c) | {"jobs":[],"signals":[],"trend":[],"sourceWarnings":[]}
                 for c in conn.execute("SELECT * FROM companies")}
    for row in conn.execute("""SELECT j.*, b.provider FROM jobs j JOIN boards b ON b.id=j.board
                                  WHERE j.closed IS NULL ORDER BY j.first_seen DESC"""):
        job = dict(row)
        if not is_technical(job["title"]) and not any(keyword(r,job["title"]) for r in profile["roles"]):
            continue
        key = (job["id"], job["last_seen"], fit_settings)
        with _FIT_LOCK:
            fit = _FIT_CACHE.get(key)
        if fit is None:
            fit = job_fit(job,profile)
            with _FIT_LOCK:
                if len(_FIT_CACHE) >= 12000:
                    _FIT_CACHE.clear()
                _FIT_CACHE[key] = fit
        job.update(fit)
        del job["description"]
        companies[job["company"]]["jobs"].append(job)
    for row in conn.execute("SELECT * FROM signals ORDER BY date DESC"):
        companies[row["company"]]["signals"].append(dict(row))
    for row in conn.execute("""SELECT b.company,s.day,SUM(s.technical) technical,SUM(s.jobs) jobs
          FROM snapshots s JOIN boards b ON b.id=s.board
          GROUP BY b.company,s.day HAVING count(*)=(SELECT count(*) FROM boards WHERE company=b.company)
          ORDER BY s.day"""):
        companies[row["company"]]["trend"].append(dict(row))
    for row in conn.execute("SELECT b.company,s.error,s.label FROM sources s JOIN boards b ON b.id=s.id WHERE s.error IS NOT NULL"):
        companies[row["company"]]["sourceWarnings"].append(row["label"])
    for c in companies.values():
        c["jobs"].sort(key=lambda job:(-job["score"],job["title"]))
        top = c["jobs"][0] if c["jobs"] else None
        trend = c["trend"]
        baseline = next((s for s in reversed(trend) if trend[-1]["day"][:10] > s["day"] and s["day"] <= cutoff(7)),None) if trend else None
        c["growth"] = trend[-1]["technical"] - baseline["technical"] if baseline and trend[-1]["day"] >= cutoff(2) else None
        c["baseline"] = baseline["day"] if baseline else None
        c["recent"] = [s for s in c["signals"] if s["date"] >= cutoff(180 if s["kind"]=="funding" else 60)]
        newest_round = next((s for s in c["recent"] if s["kind"]=="funding"),None)
        c["fundingDate"] = newest_round["date"] if newest_round else ""
        c["fundingTitle"] = newest_round["title"] if newest_round else ""
        c["fundingUrl"] = newest_round["url"] if newest_round else ""
        funding = bool(newest_round)
        founder = any(s["kind"]=="founder" for s in c["recent"])
        community = any(s["kind"]=="community" for s in c["recent"])
        c["bonuses"] = [
            {"label":"Recent funding report","points":8 if funding else 0},
            {"label":"Founder hiring post","points":8 if founder else 0},
            {"label":"Community hiring post","points":5 if community and not founder else 0},
            {"label":"Technical openings increased","points":6 if (c["growth"] or 0)>0 else 0},
        ]
        c["score"] = min(100,(top["score"] if top else 0) + sum(x["points"] for x in c["bonuses"]))
        c["tags"] = ([f"{len(c['jobs'])} technical opening"+("" if len(c["jobs"])==1 else "s")] if top else []) + (
            ["Early-career signal"] if any(j["level"].startswith("Early-career") for j in c["jobs"]) else []) + (
            ["Funding report"] if funding else []) + (["Founder hiring"] if founder else []) + (
            ["Community hiring"] if community and not founder else []) + (
            [f"+{c['growth']} technical openings"] if (c["growth"] or 0)>0 else [])
        c["top"] = top
    return sorted(companies.values(), key=lambda c:(-c["score"],c["name"].casefold()))
