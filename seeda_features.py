"""Seeda v4 additive services. No secrets or new Python dependencies."""
import html
import sys
import seeda_chat
import seeda_ui
import seeda_v5
import seeda_games
import hmac
import hashlib
import json
import logging
import math
import os
import re
import secrets
import time
import threading
from collections import deque
from datetime import datetime, timezone, timedelta
from contextlib import contextmanager
from urllib.parse import quote, urlsplit
from xml.sax.saxutils import escape as xml_escape

from fastapi import Request, Form
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

A = None
LOG = logging.getLogger('seeda.features')
PUBLIC_BASE = os.getenv('SEEDA_PUBLIC_URL', 'https://seeda-bh.onrender.com').strip().rstrip('/') or 'https://seeda-bh.onrender.com'
RELEASE = '7.1'


def e(value):
    return html.escape(str(value if value is not None else ''), quote=True)


def safe_url(value):
    try:
        p = urlsplit(str(value or ''))
        if p.scheme in ('https', 'http') and p.hostname and not p.username and not p.password:
            return str(value)
    except ValueError:
        pass
    return ''


@contextmanager
def database():
    conn = A.get_db()
    try:
        yield conn, conn.cursor()
    except Exception:
        try:
            getattr(conn, 'conn', conn).rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()


def sql(conn, cur, statement, params=()):
    return cur.execute(A._sql(conn, statement), params)


def ensure_schema(conn):
    seeda_chat.schema(conn)
    seeda_ui.ensure_schema(conn)
    seeda_v5.schema(conn)
    cur = conn.cursor()
    pg = getattr(conn, 'kind', '') == 'pg'
    real = 'DOUBLE PRECISION' if pg else 'REAL'
    if not pg:
        cur.execute('PRAGMA table_info(watched_targets)')
        columns = {r['name'] for r in cur.fetchall()}
    for name, kind in [('target_price', real), ('target_drop_pct', real), ('rule_baseline', real), ('rule_baseline_currency', 'TEXT')]:
        if pg:
            cur.execute(f'ALTER TABLE watched_targets ADD COLUMN IF NOT EXISTS {name} {kind}')
        elif name not in columns:
            cur.execute(f'ALTER TABLE watched_targets ADD COLUMN {name} {kind}')
    cur.execute(f'''CREATE TABLE IF NOT EXISTS seeda_notifications (
        id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, kind TEXT NOT NULL,
        target_id INTEGER, title TEXT NOT NULL, body TEXT NOT NULL, link TEXT,
        image_url TEXT, created_at {real} NOT NULL, read_at {real},
        delivery_state TEXT NOT NULL DEFAULT 'none', attempts INTEGER NOT NULL DEFAULT 0,
        next_attempt_at {real} NOT NULL DEFAULT 0)''')
    cur.execute(f'''CREATE TABLE IF NOT EXISTS seeda_used_offers (
        id TEXT PRIMARY KEY, listing_id INTEGER NOT NULL, buyer_id INTEGER NOT NULL,
        seller_id INTEGER NOT NULL, amount {real} NOT NULL, note TEXT,
        state TEXT NOT NULL DEFAULT 'pending', created_at {real} NOT NULL)''')
    cur.execute(f'''CREATE TABLE IF NOT EXISTS seeda_used_reports (
        id TEXT PRIMARY KEY, listing_id INTEGER NOT NULL, reporter_id INTEGER NOT NULL,
        reason TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'open', created_at {real} NOT NULL,
        UNIQUE(listing_id, reporter_id))''')
    cur.execute(f'''CREATE TABLE IF NOT EXISTS seeda_monitor_health (
        name TEXT PRIMARY KEY, checked_at {real} NOT NULL, detail TEXT NOT NULL)''')
    cur.execute(f'''CREATE TABLE IF NOT EXISTS seeda_device_sessions (
        visitor_id TEXT PRIMARY KEY, user_id INTEGER, device_type TEXT NOT NULL,
        os_name TEXT NOT NULL, browser_name TEXT NOT NULL, app_mode TEXT NOT NULL,
        user_agent TEXT, first_seen {real} NOT NULL, last_seen {real} NOT NULL,
        last_path TEXT, page_views INTEGER NOT NULL DEFAULT 1)''')
    for stmt in ['CREATE INDEX IF NOT EXISTS idx_seeda_notices_user ON seeda_notifications(user_id,created_at)',
                 'CREATE INDEX IF NOT EXISTS idx_seeda_outbox ON seeda_notifications(delivery_state,next_attempt_at)',
                 'CREATE INDEX IF NOT EXISTS idx_seeda_offers_seller ON seeda_used_offers(seller_id,created_at)',
                 'CREATE INDEX IF NOT EXISTS idx_seeda_offers_buyer ON seeda_used_offers(buyer_id,created_at)',
                 'CREATE INDEX IF NOT EXISTS idx_seeda_devices_seen ON seeda_device_sessions(last_seen)',
                 'CREATE INDEX IF NOT EXISTS idx_seeda_devices_user ON seeda_device_sessions(user_id,last_seen)']:
        cur.execute(stmt)


def number(value, maximum=1000000):
    if value in (None, ''):
        return None
    if isinstance(value, bool):
        raise ValueError('قيمة رقمية غير صحيحة')
    try:
        n = float(value)
    except (TypeError, ValueError):
        raise ValueError('قيمة رقمية غير صحيحة')
    if not math.isfinite(n) or not 0 < n <= maximum:
        raise ValueError('القيمة خارج النطاق المسموح')
    if round(n,3) <= 0: raise ValueError("القيمة أقل من الحد الأدنى")
    return round(n, 3)


def rule_settings(payload):
    mode = str(payload.get('notify_on') or 'any_change')
    if mode not in ('any_change', 'drop_only', 'target_price', 'drop_pct'):
        raise ValueError('نوع التنبيه غير صحيح')
    price = number(payload.get('target_price')) if mode == 'target_price' else None
    pct = number(payload.get('target_drop_pct'), 99.999) if mode == 'drop_pct' else None
    if mode == 'target_price' and price is None:
        raise ValueError('حدد السعر المطلوب')
    if mode == 'drop_pct' and pct is None:
        raise ValueError('حدد نسبة انخفاض السعر')
    return mode, price, pct


def should_alert(target, new, currency):
    old = target.get('current_price')
    if old is not None and target.get('currency') and str(target['currency']).upper() != currency.upper():
        return False
    mode = target.get('notify_on') or 'any_change'
    if mode == 'target_price':
        threshold = target.get('target_price')
        return threshold is not None and new <= float(threshold) and (old is None or float(old) > float(threshold))
    if mode == 'drop_pct':
        baseline = target.get('rule_baseline')
        if not baseline or str(target.get('rule_baseline_currency') or '').upper() != currency.upper():
            return False
        threshold = float(baseline) * (1 - float(target.get('target_drop_pct') or 0) / 100)
        return new <= threshold + 1e-8 and (old is None or float(old) > threshold + 1e-8)
    if old is None:
        return False
    old = float(old)
    return abs(new - old) >= 0.0009999 and (mode != 'drop_only' or new < old)


def notice(conn, cur, uid, kind, title, body, link='', image='', target_id=None, key=None, telegram=False):
    uid = int(uid)
    key = key or secrets.token_hex(16)
    sql(conn, cur, '''INSERT INTO seeda_notifications
        (id,user_id,kind,target_id,title,body,link,image_url,created_at,delivery_state,next_attempt_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO NOTHING''',
        (key, uid, kind, target_id, str(title)[:240], str(body)[:1200], str(link)[:4096], safe_url(image), time.time(), 'pending' if telegram else 'none', 0))
    return key


def queue_price_alert(conn, cur, t, new, currency, observed_at, title, store, image, url):
    old = t.get('current_price')
    mode = t.get('notify_on') or 'any_change'
    heading = 'بلغ السعر المستهدف' if mode == 'target_price' else 'بلغ نسبة الانخفاض المطلوبة' if mode == 'drop_pct' else 'انخفض السعر' if old is not None and new < float(old) else 'تغيّر السعر'
    body = f'{title}\nالمتجر: {store}\nالسعر الحالي: {new:.3f} {currency}'
    if old is not None:
        body += f'\nالسعر السابق: {float(old):.3f} {currency}'
        if float(old)>0: body += f'\nالتغير: {(new-float(old))/float(old)*100:+.1f}%'
    if mode == 'target_price':
        body += f'\nالسعر المطلوب: {float(t["target_price"]):.3f} {currency}'
    elif mode == 'drop_pct':
        body += f'\nانخفاض مطلوب: {float(t["target_drop_pct"]):g}% من السعر المرجعي'
    return notice(conn, cur, t['user_id'], 'price', heading, body, url, image, int(t['id']), f'price:{t["id"]}:{observed_at:.6f}', True)


def deliver_pending(user_id=None, limit=30):
    """Caller holds the monitor lock. A failed send remains in the outbox."""
    count = 0
    with database() as (conn, cur):
        sql(conn, cur, "SELECT * FROM seeda_notifications WHERE delivery_state='pending' AND next_attempt_at<=?" + (' AND user_id=?' if user_id is not None else '') + ' ORDER BY created_at LIMIT ?', (time.time(), int(user_id), limit) if user_id is not None else (time.time(), limit))
        pending = cur.fetchall()
    for n in pending:
        with database() as (conn, cur):
            linked = A._get_linked_telegram_for_user(conn, n['user_id'])
            chat = str(linked.get('telegram_chat_id') or '')
            # Never route a customer's alert to the admin's chat.
            if n.get('target_id') is not None:
                sql(conn, cur, 'SELECT is_active FROM watched_targets WHERE id=? AND user_id=?', (n['target_id'], n['user_id']))
                target = cur.fetchone()
                if not target or not target.get('is_active'):
                    sql(conn, cur, "UPDATE seeda_notifications SET delivery_state='cancelled' WHERE id=?", (n['id'],))
                    conn.commit()
                    continue
            text = '<b>' + e(n['title']) + '</b>\n' + e(n['body'])
            if safe_url(n.get('link')):
                text += '\n<a href="' + e(n['link']) + '">فتح المنتج</a>'
            sent = False
            if chat and A.TARGET_BOT_TOKEN:
                sent = send_photo_or_text(chat, text, n.get('image_url'))
            attempts = int(n.get('attempts') or 0) + 1
            state = 'sent' if sent else 'pending'
            sql(conn, cur, 'UPDATE seeda_notifications SET delivery_state=?,attempts=?,next_attempt_at=? WHERE id=?', (state, attempts, time.time()+min(21600, 60*2**min(attempts,8)), n['id']))
            conn.commit()
            count += int(sent)
    return count


def send_photo_or_text(chat, text, image):
    image = safe_url(image)
    if image and len(text) <= 950:
        try:
            response = A.requests.post(f'https://api.telegram.org/bot{A.TARGET_BOT_TOKEN}/sendPhoto', json={'chat_id':chat,'photo':image,'caption':text,'parse_mode':'HTML'}, timeout=12)
            if response.ok and response.json().get('ok'):
                return True
            # Definitive rejection can fall back; a network error is ambiguous.
            if response.status_code != 400:
                return False
        except Exception:
            return False
    return A.send_target_telegram_alert(chat, text)


@contextmanager
def monitor_lock():
    """PostgreSQL transaction advisory lock; works with transaction poolers."""
    if not A.is_pg():
        yield True
        return
    with database() as (conn, cur):
        cur.execute('SELECT pg_try_advisory_xact_lock(734128993) AS locked')
        acquired = bool(cur.fetchone()['locked'])
        try:
            yield acquired
        finally:
            # The lock is released at transaction end, not left on a pooled session.
            getattr(conn, 'conn', conn).rollback()


def monitor_health(stats):
    with database() as (conn, cur):
        sql(conn, cur, '''INSERT INTO seeda_monitor_health(name,checked_at,detail) VALUES (?,?,?)
          ON CONFLICT(name) DO UPDATE SET checked_at=excluded.checked_at,detail=excluded.detail''', ('price_monitor',time.time(),json.dumps(stats)))
        conn.commit()


def score_history(prices, current):
    vals = [float(x) for x in prices if x is not None and math.isfinite(float(x)) and float(x)>0]
    if len(vals) < 3 or current is None:
        return {'count':len(vals), 'score':None, 'label':'بيانات تاريخية غير كافية', 'low':min(vals) if vals else None, 'average':round(sum(vals)/len(vals),3) if vals else None}
    lo, hi = min(vals), max(vals)
    avg = sum(vals)/len(vals)
    # Neutral for flat history; relative position + discount vs observed mean.
    position = max(0,min(1,(hi-float(current))/(hi-lo))) if hi>lo else .5
    discount = max(-.3,min(.3,(avg-float(current))/avg))
    score = round(max(0,min(100, 25+50*position+discount*80)))
    return {'count':len(vals),'score':score,'label':'سعر ممتاز تاريخياً' if score>=75 else 'سعر جيد' if score>=60 else 'سعر قريب من المعتاد' if score>=40 else 'أعلى من الأسعار المعتادة','low':round(lo,3),'high':round(hi,3),'average':round(avg,3)}


def catalog_age(value):
    try:
        if isinstance(value, datetime):
            ts=(value if value.tzinfo else value.replace(tzinfo=timezone.utc)).timestamp()
        else:
            try: ts=float(value)
            except (TypeError,ValueError):
                dt=datetime.fromisoformat(str(value).replace('Z','+00:00'))
                ts=(dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp()
        if not math.isfinite(ts) or ts<=0: return None
        if ts>1e12: ts/=1000
        return round(max(0,time.time()-ts)/3600,1)
    except (TypeError,ValueError,OverflowError,OSError): return None


def search_catalog(query, budget=None, limit=30):
    words = [w for w in re.findall(r'[\w]+',str(query).lower(),re.UNICODE) if len(w)>=2][:8]
    if not words:
        return []
    with database() as (conn, cur):
        # Exact terms, not an assertion of identical model/variant.
        def esc(w): return w.replace('!','!!').replace('%','!%').replace('_','!_')
        where = ' AND '.join("LOWER(name) LIKE ? ESCAPE '!'" for _ in words)
        params = ['%'+esc(w)+'%' for w in words]
        if budget is not None:
            where += ' AND current_price<=?'
            params.append(budget)
        sql(conn, cur, 'SELECT sku,store,name,current_price,image_url,product_url,updated_at FROM products WHERE COALESCE(in_stock,1)=1 AND current_price>0 AND ('+where+') ORDER BY current_price ASC LIMIT ?', (*params, min(60, max(1, int(limit)))))
        rows = cur.fetchall()
    for row in rows:
        row['store_label'] = A.STORE_META.get(row.get('store'),{}).get('label',row.get('store'))
        row['age_hours'] = catalog_age(row.get('updated_at'))
    return rows


# Arabic intent parser and grouped synonyms: all meaningful concepts must match,
# but alternative terms within a concept can match English or Arabic catalog names.
ASSISTANT_ALIASES = {
    'phone': ('phone','smartphone','mobile','galaxy','iphone','موبايل','موبيل','هاتف','جوال','تليفون','تلفون','هواتف'),
    'laptop': ('laptop','notebook','macbook','لابتوب','لاب توب','لاب','حاسوب محمول'),
    'samsung': ('samsung','سامسونج','سامسونغ'), 'iphone': ('iphone','ايفون','آيفون'),
    'galaxy': ('galaxy','جالكسي','جالاكسي','جالكسي'), 'lenovo': ('lenovo','لينوفو'),
    'apple': ('apple','ابل','أبل'), 'airpods': ('airpods','ايربودز','إيربودز'),
    'watch': ('watch','smartwatch','ساعة','ساعه'), 'perfume': ('perfume','fragrance','عطر','عطور'),
    'headphones': ('headphone','earbuds','headset','سماعة','سماعات'),
    'tv': ('tv','television','تلفزيون','شاشة'), 'pro': ('pro','برو'), 'max': ('max','ماكس'),
    'ultra': ('ultra','الترا','ألترا'), 'gb': ('gb','جيجا'), 'tb': ('tb','تيرا'),
}


def assistant_normalize(value):
    value = str(value).lower().translate(str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫أإآٱؤئءىة','01234567890123456789.ااااويءيه'))
    return re.sub(r'[\u064b-\u065f\u0670ـ]','',value)


def assistant_search(question):
    q=assistant_normalize(str(question or '')[:300])
    m=re.search(r'(?:في حدود|بحدود|حدود|بميزانيه|ميزانيه|اقل من|بحد اقصي|حد اقصي|تحت|حتي|معايا|معي|budget|under|up to)\s*(\d+(?:\.\d+)?)',q,re.I)
    if not m: m=re.search(r'(\d+(?:\.\d+)?)\s*(?:دينار|bhd|bd)\b',q,re.I)
    budget=number(m.group(1)) if m else None
    if m: q=q[:m.start()]+' '+q[m.end():]
    q=q.replace('لاب توب','لابتوب')
    stop=set('عايز عاوز عايزه عاوزه عايزين عاوزين محتاج محتاجه اريد ابغي ابي افضل ارخص احسن عروض عرض خصومات خصم صيدات صيده منتج منتجات مناسب مناسبه في من بحدود حدود دينار بحريني البحرين بميزانيه ميزانيه سعر اسعار بكم ابحث عن لي ممكن ايه شراء اشتري ابي عندكم موجود متوفر هل ما هو هي جديد جديده كويس كويسه حلو حلوه ليه ليك لو سمحت بالله ممكن يكون حدود سعره سعرها افضلهم best find cheap cheapest for a the bhd bd deals offers'.split())
    reverse={assistant_normalize(alias):key for key,aliases in ASSISTANT_ALIASES.items() for alias in aliases if ' ' not in alias}
    words=[]
    for word in re.findall(r'[\w]+',q):
        if word in stop: continue
        word=reverse.get(word,word)
        if word not in words: words.append(word)
    return ' '.join(words[:8]),budget


def assistant_catalog(question, limit=12):
    words,budget=assistant_search(question)
    if not words and budget is None: return words,budget,[]
    groups=[]
    for word in words.split():
        groups.append(tuple(dict.fromkeys((word,*ASSISTANT_ALIASES.get(word,())))))
    with database() as (conn,cur):
        params=[]; conditions=['COALESCE(in_stock,1)=1','current_price>0']
        for group in groups:
            conditions.append('('+' OR '.join("LOWER(COALESCE(name,'') || ' ' || COALESCE(category,'') || ' ' || COALESCE(sku,'')) LIKE ? ESCAPE '!'" for _ in group)+')')
            params.extend('%'+v.replace('!','!!').replace('%','!%').replace('_','!_')+'%' for v in group)
        if budget is not None: conditions.append('current_price<=?');params.append(budget)
        if 'phone' in words.split() or 'laptop' in words.split() or 'iphone' in words.split():
            # Exclude common accessory-only titles for explicit device queries.
            for accessory in ('case for','phone case','screen protector','laptop sleeve','كفر','جراب','حافظة','حافظه','غطاء','cover','case','protector','شاحن','charger','كابل','cable','power bank','باور بنك','حماية شاشة'):
                conditions.append('LOWER(name) NOT LIKE ?');params.append('%'+accessory+'%')
        sql(conn,cur,'SELECT sku,store,name,current_price,image_url,product_url,updated_at FROM products WHERE '+' AND '.join(conditions)+' ORDER BY current_price ASC LIMIT ?',(*params, min(60,max(1,int(limit)))))
        rows=cur.fetchall()
    for row in rows:
        row['store_label']=A.STORE_META.get(row.get('store'),{}).get('label',row.get('store'))
        row['age_hours']=catalog_age(row.get('updated_at'))
    return words,budget,rows


def ai_enabled():
    # Legacy standalone assistant is retired; all AI uses the floating Gemini chat.
    return False


def ai_query(question):
    words,budget=assistant_search(question)
    return words,budget,False


def telegram_message_text(msg):
    """Telegram URL and text_link entities use UTF-16 offsets. Captions can contain links too."""
    text=str(msg.get('text') or msg.get('caption') or '').strip()
    if text.startswith('/') and not text.lower().startswith('/add'):
        return text
    raw=str(msg.get('text') or msg.get('caption') or '')
    entities=msg.get('entities') or msg.get('caption_entities') or []
    for ent in entities:
        try:
            if ent.get('type')=='text_link': url=str(ent.get('url') or '')
            elif ent.get('type')=='url':
                offset=int(ent['offset']); length=int(ent['length'])
                url=raw.encode('utf-16-le')[offset*2:(offset+length)*2].decode('utf-16-le')
            else: continue
            if url.lower().startswith('www.'): url='https://'+url
            if re.match(r'https?://',url,re.I): return url
        except (ValueError,TypeError,KeyError,UnicodeError): continue
    return text


def telegram_product_url(text):
    m=re.search(r'(?:https?://|www\.)[^\s<>\u200b\u200c\u200d\u200e\u200f]+',str(text or ''),re.I)
    if not m: return ''
    url=m.group(0).rstrip('.,،؛!\"\'')
    # Only remove unmatched closing punctuation, not valid balanced URL characters.
    for a,b in [('(',')'),('[',']'),('{','}')]:
        while url.endswith(b) and url.count(b)>url.count(a): url=url[:-1]
    if url.lower().startswith('www.'): url='https://'+url
    if url.lower().startswith('https://') or url.lower().startswith('http://'):
        url=url.split(':',1)[0].lower()+':'+url.split(':',1)[1]
    return url


def bot_command(chat, text):
    text=str(text or '').strip()
    # Normalize commands addressed to the bot, e.g. /list@seeda_bot_bot.
    text=re.sub(r'^(/\w+)@\w+',r'\1',text)
    link=telegram_product_url(text)
    if not (text.startswith('/') or link):
        return False
    if link and (not text.startswith('/') or text.lower().startswith('/add')):
        return bot_save_product(chat,link)
    if text.startswith('/start') and 'link_' in text:
        return False
    if text.startswith('/start') or text.startswith('/help'):
        A.send_target_telegram_alert(chat, 'أهلاً بك في صيدة 🎯\nاربط حسابك من صفحة الاستهداف، ثم أرسل رابط منتج مباشرة.\n/add رابط_المنتج\n/list منتجاتك\n/account تحقق من الحساب المرتبط\n/price رقم_المنتج السعر المطلوب\n/drop رقم_المنتج النسبة\n/compare اسم المنتج\n'+e(PUBLIC_BASE+'/targets'))
        return True
    with database() as (conn, cur):
        sql(conn,cur,'SELECT l.user_id,u.email FROM user_telegram_links l JOIN users u ON u.id=l.user_id WHERE l.telegram_chat_id=? LIMIT 2',(chat,))
        rows = cur.fetchall()
        if len(rows)!=1:
            A.send_target_telegram_alert(chat,'اربط حساباً واحداً فقط من صفحة الاستهداف أولاً: '+e(PUBLIC_BASE+'/targets'))
            return True
        uid = int(rows[0]['user_id'])
        if text.startswith('/account'):
            sql(conn,cur,'SELECT COUNT(*) AS n FROM watched_targets WHERE user_id=?',(uid,))
            count=int(cur.fetchone()['n'])
            A.send_target_telegram_alert(chat,'الحساب المرتبط: #'+str(uid)+' • عدد المنتجات: '+str(count)+'\nافتح صفحة الاستهداف وتأكد من تطابق رقم الحساب: '+e(PUBLIC_BASE+'/targets'))
            return True
        if text.startswith('/list'):
            sql(conn,cur,'SELECT id,product_title,current_price,currency,is_active FROM watched_targets WHERE user_id=? ORDER BY id DESC LIMIT 20',(uid,))
            items = cur.fetchall()
            msg = '\n'.join(f'#{x["id"]} {e(str(x.get("product_title") or "منتج")[:70])} — {e(x.get("current_price") if x.get("current_price") is not None else "بانتظار القراءة")} {e(x.get("currency"))}' for x in items)
            A.send_target_telegram_alert(chat, msg or 'لا توجد منتجات مستهدفة.')
            return True
        m = re.fullmatch(r'/(price|drop)\s+(\d+)\s+(\d+(?:\.\d+)?)',text)
        if m:
            mode = 'target_price' if m[1]=='price' else 'drop_pct'
            try: settings = rule_settings({'notify_on':mode,mode if mode=='target_price' else 'target_drop_pct':m[3]})
            except ValueError as exc:
                A.send_target_telegram_alert(chat,e(exc)); return True
            found = update_rule(conn,cur,uid,int(m[2]),settings,None)
            conn.commit()
            A.send_target_telegram_alert(chat,'تم حفظ إعداد التنبيه.' if found else 'ما حصلنا المنتج في حسابك.')
            return True
        if text.startswith('/compare '):
            matches = search_catalog(text[9:].strip(),limit=5)
            msg = '\n'.join(f'{e(x["name"][:80])} — {float(x["current_price"]):.3f} BHD ({e(x["store_label"])})' for x in matches)
            A.send_target_telegram_alert(chat,(msg or 'لا توجد نتائج مطابقة')+'\nراجع تفاصيل المنتج وتاريخ السعر قبل الشراء. '+e(PUBLIC_BASE+'/deals'))
            return True
        A.send_target_telegram_alert(chat,'أرسل رابط منتج أو /add متبوعاً بالرابط أو /help لعرض الأوامر.')
        return True


def bot_save_product(chat,url):
    """Commit before acknowledging Telegram. Use same insert columns as the web route.
    No dependency on ON CONFLICT(user_id,product_url) in legacy databases.
    """
    def reply(msg):
        if not A.send_target_telegram_alert(chat,msg):
            LOG.warning('TG_ADD_REPLY_FAILED')
        return True
    LOG.info('TG_ADD_RECEIVED')
    if not A._validate_public_product_url(url):
        LOG.warning('TG_ADD_INVALID_URL')
        return reply('الرابط غير صالح أو لا يمكن الوصول إلى نطاقه. جرّب نسخ الرابط الكامل من المتجر.')
    try:
        with database() as (conn,cur):
            sql(conn,cur,'SELECT l.user_id,u.email FROM user_telegram_links l JOIN users u ON u.id=l.user_id WHERE l.telegram_chat_id=? LIMIT 2',(chat,))
            rows=cur.fetchall()
            if len(rows)!=1: return reply('اربط حساباً واحداً من صفحة الاستهداف: '+e(PUBLIC_BASE+'/targets'))
            uid=int(rows[0]['user_id'])
            sql(conn,cur,'SELECT id FROM users WHERE id=?'+(' FOR UPDATE' if getattr(conn,'kind','')=='pg' else ''),(uid,))
            sql(conn,cur,'SELECT user_id FROM user_telegram_links WHERE telegram_chat_id=? LIMIT 2',(chat,))
            verified=cur.fetchall()
            if len(verified)!=1 or int(verified[0]['user_id'])!=uid: return reply('تغيّر ربط الحساب. أعد الربط ثم حاول مرة أخرى.')
            sql(conn,cur,'SELECT id,is_active FROM watched_targets WHERE user_id=? AND product_url=?',(uid,url))
            exists=cur.fetchone()
            if exists:
                conn.commit()
                return reply('المنتج موجود بالفعل (#'+str(exists['id'])+'). '+e(PUBLIC_BASE+'/targets'))
            sql(conn,cur,'SELECT COUNT(*) AS n FROM watched_targets WHERE user_id=? AND COALESCE(is_active,1)=1',(uid,))
            if int(cur.fetchone()['n'])>=A.MAX_TARGET_PRODUCTS_PER_USER: return reply('وصلت للحد الأقصى للمنتجات المستهدفة.')
            now=time.time(); store=A._detect_store_name_from_url(url)
            title=A._fallback_product_title_from_url(url,store)
            currency=A._infer_currency_from_url(url,urlsplit(url).hostname or '')
            sql(conn,cur,'''INSERT INTO watched_targets(user_id,user_email,telegram_chat_id,product_url,store_name,product_title,image_url,currency,current_price,last_notified_price,notify_on,is_active,last_status,last_error,last_checked_at,created_at,updated_at)
                VALUES (?,?,?,?,?,?,?, ?,NULL,NULL,'any_change',1,'pending',?, ?,?,?)''',(uid,str(rows[0].get('email') or ''),chat,url,store,title,'',currency,'بانتظار أول قراءة',now,now,now))
            sql(conn,cur,'SELECT id FROM watched_targets WHERE user_id=? AND product_url=?',(uid,url))
            saved=cur.fetchone()
            if not saved: raise RuntimeError('Target insertion was not verified')
            tid=int(saved['id']);conn.commit()
        LOG.info('TG_ADD_SAVED user_id=%s target_id=%s',uid,tid)
        return reply('🎯 تم حفظ المنتج في حسابك برقم #'+str(tid)+' (الحساب #'+str(uid)+'). سيُجلب السعر في دورة الفحص التالية. '+e(PUBLIC_BASE+'/targets'))
    except Exception as exc:
        # Do not log link parameters, tokens or full SQL values.
        LOG.error('TG_ADD_FAILED type=%s sqlstate=%s',type(exc).__name__,getattr(exc,'pgcode',None) or '-')
        return reply('تعذر حفظ المنتج في قاعدة البيانات (TG-43). حاول مرة أخرى، وأرسل الكود للإدارة إذا تكرر.')


def update_rule(conn,cur,uid,tid,settings,active):
    mode,price,pct = settings
    sql(conn,cur,'SELECT * FROM watched_targets WHERE id=? AND user_id=?'+(' FOR UPDATE' if getattr(conn,'kind','')=='pg' else ''),(tid,uid))
    t=cur.fetchone()
    if not t: return False
    active = int(bool(t.get('is_active'))) if active is None else int(active)
    if active and not t.get('is_active'):
        sql(conn,cur,'SELECT COUNT(*) AS n FROM watched_targets WHERE user_id=? AND COALESCE(is_active,1)=1',(uid,))
        if cur.fetchone()['n']>=A.MAX_TARGET_PRODUCTS_PER_USER: raise ValueError('وصلت للحد الأقصى')
    same_rule = t.get('notify_on')==mode and t.get('target_price')==price and t.get('target_drop_pct')==pct
    baseline = (t.get('rule_baseline') if same_rule and t.get('rule_baseline_currency')==t.get('currency') else t.get('current_price')) if mode=='drop_pct' else None
    sql(conn,cur,'''UPDATE watched_targets SET notify_on=?,target_price=?,target_drop_pct=?,rule_baseline=?,rule_baseline_currency=?,is_active=? WHERE id=? AND user_id=?''',(mode,price,pct,baseline,t.get('currency') if baseline else None,active,tid,uid))
    if active and (not same_rule or not t.get('is_active')) and mode=='target_price' and t.get('current_price') is not None and t.get('last_status') in ('ok','catalog') and float(t['current_price'])<=price:
        # One notice for a newly configured threshold already met.
        t.update(notify_on=mode,target_price=price)
        queue_price_alert(conn,cur,t,float(t['current_price']),str(t.get('currency') or 'BHD'),time.time(),t.get('product_title') or 'منتج',t.get('store_name') or '',t.get('image_url'),t['product_url'])
    return True


def page(request, title, body, nav='', script=''):
    return HTMLResponse(A.render_layout(title,nav,body,script,user=A.get_current_user(request)))


def private_page(request, title, body, nav='', script=''):
    if not A.get_current_user(request):
        return RedirectResponse('/login',303)
    result = page(request,title,body,nav,script)
    result.headers['Cache-Control']='no-store'
    return result


def user_id(request):
    u = A.get_current_user(request)
    return int(u['id']) if u else None


def same_origin(request):
    origin = request.headers.get('origin')
    # Browser cross-origin forms must not mutate account settings.
    if request.headers.get('sec-fetch-site') == 'cross-site': return False
    if origin:
        try:
            host = urlsplit(origin).netloc.lower()
            return host == request.url.netloc.lower() or host == urlsplit(PUBLIC_BASE).netloc.lower()
        except ValueError: return False
    return True


def error(message, status=400):
    return JSONResponse({'ok':False,'error':message},status_code=status)


def table(headers, rows):
    return '<div style="overflow:auto"><table style="width:100%;border-collapse:collapse;text-align:right"><thead><tr>'+''.join('<th style="padding:9px">'+e(h)+'</th>' for h in headers)+'</tr></thead><tbody>'+''.join('<tr style="border-top:1px solid var(--border-color)">'+''.join('<td style="padding:9px">'+c+'</td>' for c in row)+'</tr>' for row in rows)+'</tbody></table></div>'



def _admin_used_images(raw):
    if raw is None:
        return None
    if isinstance(raw, list):
        values = raw
    else:
        try:
            values = json.loads(str(raw or '[]'))
        except Exception:
            values = []
    if not isinstance(values, list):
        return []
    return [str(x) for x in values
            if isinstance(x, str) and x.startswith('/static/uploads/used/') and len(x) <= 300]


def _admin_image_strip(images, empty_label='لا توجد صور مرفقة'):
    if images is None:
        return '<p class="admin-note">الصور لم تتغير عن الإعلان الحالي.</p>'
    valid = _admin_used_images(images)
    if not valid:
        return f'<p class="admin-note">{e(empty_label)}</p>'
    return '<div class="admin-review-images">' + ''.join(
        f'<a href="{e(url)}" target="_blank" rel="noopener" aria-label="فتح الصورة بالحجم الكامل"><img src="{e(url)}" alt="صورة الإعلان" loading="lazy" onerror="this.style.display=\'none\'"></a>'
        for url in valid
    ) + '</div>'


def admin_used_market_panel():
    # Admin review cards with full listing details and before/after comparisons.
    with database() as (db, cur):
        sql(db, cur, "SELECT COUNT(*) AS n FROM used_listings WHERE status='pending'")
        pending_count = int(cur.fetchone()['n'] or 0)
        sql(db, cur, "SELECT COUNT(*) AS n FROM v5_verifications WHERE state='pending'")
        verify_count = int(cur.fetchone()['n'] or 0)
        sql(db, cur, "SELECT COUNT(*) AS n FROM v63_listing_edits WHERE state='pending'")
        edit_count = int(cur.fetchone()['n'] or 0)

        sql(db, cur,
            'SELECT l.id,l.user_id,l.title,l.description,l.category,l.condition,l.area,l.price,'
            'l.negotiable,l.has_box,l.has_warranty,l.whatsapp,l.telegram,l.images_json,l.created_at,'
            "COALESCE(u.name,l.seller_name,'مستخدم صيدة') AS account_name,"
            "COALESCE(u.email,l.seller_email,'') AS account_email "
            'FROM used_listings l LEFT JOIN users u ON u.id=l.user_id '
            "WHERE l.status='pending' ORDER BY l.created_at DESC LIMIT 60")
        listings = cur.fetchall()

        sql(db, cur,
            'SELECT v.user_id,v.state,v.requested_at,u.name,u.email,'
            'p.display_name,p.bio,p.avatar_url,'
            '(SELECT COUNT(*) FROM used_listings x WHERE x.user_id=v.user_id) AS listings_total,'
            "(SELECT COUNT(*) FROM used_listings x WHERE x.user_id=v.user_id AND x.status='approved') AS listings_approved,"
            "(SELECT COUNT(*) FROM used_listings x WHERE x.user_id=v.user_id AND x.status='pending') AS listings_pending,"
            '(SELECT MAX(x.created_at) FROM used_listings x WHERE x.user_id=v.user_id) AS latest_listing_at '
            'FROM v5_verifications v LEFT JOIN users u ON u.id=v.user_id '
            'LEFT JOIN v5_profiles p ON p.user_id=v.user_id '
            "WHERE v.state='pending' ORDER BY v.requested_at DESC LIMIT 60")
        verifications = cur.fetchall()

        sql(db, cur,
            'SELECT e.id AS edit_id,e.listing_id,e.user_id,e.payload,e.created_at,'
            'u.name AS account_name,u.email AS account_email,'
            'l.title AS old_title,l.description AS old_description,l.category AS old_category,'
            'l.condition AS old_condition,l.area AS old_area,l.price AS old_price,'
            'l.negotiable AS old_negotiable,l.has_box AS old_has_box,l.has_warranty AS old_has_warranty,'
            'l.whatsapp AS old_whatsapp,l.telegram AS old_telegram,l.images_json AS old_images_json '
            'FROM v63_listing_edits e LEFT JOIN users u ON u.id=e.user_id '
            'LEFT JOIN used_listings l ON l.id=e.listing_id '
            "WHERE e.state='pending' ORDER BY e.created_at DESC LIMIT 60")
        edits = cur.fetchall()

        sql(db, cur, 'SELECT action,subject,created_at FROM v5_admin_audit ORDER BY created_at DESC LIMIT 30')
        audit = cur.fetchall()

    def when(value):
        return e(A.format_time_ago(value)) if value else '—'

    def yn(value):
        return 'نعم' if bool(value) else 'لا'

    def field(label, value):
        val = e(value if value not in (None, '') else '—')
        return f'<div class="admin-review-field"><small>{e(label)}</small><strong>{val}</strong></div>'

    def review_form(action, kind):
        if kind == 'listing':
            return f'''<form method="post" action="{action}" class="admin-review-actions" data-admin-review-form>
                <input name="note" maxlength="300" placeholder="سبب الرفض (اختياري)">
                <button type="submit" name="state" value="approved" class="btn-primary">✓ اعتماد ونشر</button>
                <button type="submit" name="state" value="rejected" class="btn-outline">رفض الإعلان</button>
            </form>'''
        if kind == 'verify':
            return f'''<form method="post" action="{action}" class="admin-review-actions" data-admin-review-form>
                <button type="submit" name="state" value="approved" class="btn-primary">✓ اعتماد التوثيق</button>
                <button type="submit" name="state" value="rejected" class="btn-outline">رفض التوثيق</button>
            </form>'''
        return f'''<form method="post" action="{action}" class="admin-review-actions" data-admin-review-form>
            <input name="note" maxlength="300" placeholder="سبب الرفض (اختياري)">
            <button type="submit" name="state" value="approved" class="btn-primary">✓ اعتماد التعديلات</button>
            <button type="submit" name="state" value="rejected" class="btn-outline">رفض التعديل</button>
        </form>'''

    listing_cards = []
    for row in listings:
        images = _admin_used_images(row.get('images_json'))
        listing_id = int(row['id'])
        cond = A.USED_CONDITIONS.get(str(row.get('condition') or ''), row.get('condition') or '—')
        details = f'''<details class="admin-review-details">
          <summary>👁️ عرض تفاصيل الإعلان والصور</summary>
          <div class="admin-review-detail-body">
            {_admin_image_strip(images)}
            <div class="admin-review-fields">
              {field('القسم',row.get('category'))}{field('الحالة',cond)}
              {field('السعر بالدينار البحريني',f"{float(row.get('price') or 0):.3f} BHD")}
              {field('المنطقة',row.get('area'))}{field('قابل للتفاوض',yn(row.get('negotiable')))}
              {field('الكرتون الأصلي',yn(row.get('has_box')))}{field('ضمان ساري',yn(row.get('has_warranty')))}
              {field('واتساب',row.get('whatsapp'))}{field('تيليجرام',row.get('telegram'))}
              {field('اسم الحساب',row.get('account_name'))}{field('البريد الإلكتروني',row.get('account_email'))}
            </div>
            <div class="admin-review-description"><b>الوصف الكامل</b><p>{e(row.get('description') or '—')}</p></div>
          </div>
        </details>'''
        listing_cards.append(f'''<article class="admin-review-card">
          <div class="admin-review-card-head"><div><span class="admin-review-id">إعلان #{listing_id}</span>
          <h4>{e(row.get('title') or 'إعلان بدون عنوان')}</h4>
          <p>{e(row.get('account_name') or 'مستخدم صيدة')} · {e(row.get('account_email') or '')}</p></div>
          <strong class="admin-review-price">{float(row.get('price') or 0):.3f} BHD</strong></div>
          {details}<div class="admin-review-card-foot"><small>وصل {when(row.get('created_at'))}</small>
          {review_form(f"/admin/v5/listing/{listing_id}",'listing')}</div>
        </article>''')

    verify_cards = []
    for row in verifications:
        uid = int(row['user_id'])
        avatar = safe_url(row.get('avatar_url')) or (row.get('avatar_url') if str(row.get('avatar_url') or '').startswith('/static/') else '')
        avatar_html = f'<img class="admin-review-avatar" src="{e(avatar)}" alt="" onerror="this.style.display=\'none\'">' if avatar else '<span class="admin-review-avatar-fallback">👤</span>'
        details = f'''<details class="admin-review-details">
          <summary>👤 عرض بيانات الحساب ونشاط البائع</summary>
          <div class="admin-review-detail-body">
            <div class="admin-review-profile">{avatar_html}<div><b>{e(row.get('display_name') or row.get('name') or 'مستخدم صيدة')}</b>
            <small>{e(row.get('email') or '')} · رقم الحساب #{uid}</small></div></div>
            <div class="admin-review-fields">
              {field('الاسم في الحساب',row.get('name'))}{field('الاسم التجاري',row.get('display_name'))}
              {field('إجمالي الإعلانات',row.get('listings_total') or 0)}
              {field('الإعلانات المنشورة',row.get('listings_approved') or 0)}
              {field('الإعلانات قيد المراجعة',row.get('listings_pending') or 0)}
              {field('آخر إعلان',when(row.get('latest_listing_at')))}
            </div>
            <div class="admin-review-description"><b>نبذة البائع</b><p>{e(row.get('bio') or 'لا توجد نبذة في الملف الشخصي.')}</p></div>
            <p class="admin-note">ملاحظة: سجل طلب التوثيق الحالي لا يحتوي على مستند هوية مرفق؛ المعروض هنا بيانات الحساب ونشاطه فقط.</p>
            <a class="btn-outline" href="/seller/{uid}" target="_blank" rel="noopener">فتح ملف البائع</a>
          </div>
        </details>'''
        verify_cards.append(f'''<article class="admin-review-card">
          <div class="admin-review-card-head"><div><span class="admin-review-id">طلب توثيق #{uid}</span>
          <h4>{e(row.get('display_name') or row.get('name') or 'مستخدم صيدة')}</h4>
          <p>{e(row.get('email') or '')}</p></div><span class="admin-review-status">قيد المراجعة</span></div>
          {details}<div class="admin-review-card-foot"><small>وصل {when(row.get('requested_at'))}</small>
          {review_form(f"/admin/v5/verify/{uid}",'verify')}</div>
        </article>''')

    edit_cards = []
    for row in edits:
        try:
            payload = json.loads(row.get('payload') or '{}')
            if not isinstance(payload, dict):
                payload = {}
        except Exception:
            payload = {}
        edit_id = str(row.get('edit_id') or '')
        listing_id = int(row.get('listing_id') or 0)
        old_fields = [
            ('العنوان','old_title','title'),('الوصف','old_description','description'),
            ('القسم','old_category','category'),('الحالة','old_condition','condition'),
            ('المنطقة','old_area','area'),('السعر (BHD)','old_price','price'),
            ('قابل للتفاوض','old_negotiable','negotiable'),('الكرتون','old_has_box','has_box'),
            ('الضمان','old_has_warranty','has_warranty'),('واتساب','old_whatsapp','whatsapp'),
            ('تيليجرام','old_telegram','telegram')
        ]
        comparison = []
        for label, old_key, new_key in old_fields:
            old_value = row.get(old_key)
            new_value = payload.get(new_key, old_value)
            if new_key in ('negotiable','has_box','has_warranty'):
                old_value, new_value = yn(old_value), yn(new_value)
            elif new_key == 'condition':
                old_value = A.USED_CONDITIONS.get(str(old_value or ''), old_value)
                new_value = A.USED_CONDITIONS.get(str(new_value or ''), new_value)
            elif new_key == 'price':
                old_value = f"{float(old_value or 0):.3f}"
                new_value = f"{float(new_value or 0):.3f}"
            comparison.append(f'<div class="admin-compare-row"><b>{e(label)}</b><span>{e(old_value if old_value not in (None,"") else "—")}</span><span>{e(new_value if new_value not in (None,"") else "—")}</span></div>')
        old_images = _admin_used_images(row.get('old_images_json'))
        new_images = payload.get('images') if isinstance(payload.get('images'), list) else None
        images_before = _admin_image_strip(old_images)
        images_after = _admin_image_strip(new_images, 'تم طلب حذف الصور الحالية' if new_images == [] else 'لا توجد صور جديدة')
        details = f'''<details class="admin-review-details">
          <summary>↔️ عرض المقارنة الكاملة قبل وبعد التعديل</summary>
          <div class="admin-review-detail-body">
            <div class="admin-compare-grid">
              <section><h5>قبل التعديل</h5>{images_before}</section>
              <section><h5>بعد التعديل</h5>{images_after}</section>
            </div>
            <div class="admin-compare-table"><div class="admin-compare-row admin-compare-head"><b>البيان</b><b>قبل</b><b>بعد</b></div>{''.join(comparison)}</div>
          </div>
        </details>'''
        edit_cards.append(f'''<article class="admin-review-card">
          <div class="admin-review-card-head"><div><span class="admin-review-id">طلب تعديل للإعلان #{listing_id}</span>
          <h4>{e(row.get('old_title') or 'إعلان')}</h4>
          <p>{e(row.get('account_name') or 'مستخدم صيدة')} · {e(row.get('account_email') or '')}</p></div></div>
          {details}<div class="admin-review-card-foot"><small>وصل {when(row.get('created_at'))}</small>
          {review_form(f"/admin/v63/listing-edit/{e(edit_id)}",'edit')}</div>
        </article>''')

    audit_rows = [[e(row.get('action')),e(row.get('subject')),when(row.get('created_at'))] for row in audit]
    return f'''<style id="seeda-admin-market-review">
.admin-market-review{{display:grid;gap:18px}}
.admin-review-kpis{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:9px;margin:12px 0 18px}}
.admin-review-kpis>div{{padding:13px;border:1px solid var(--border-color);border-radius:14px;background:var(--bg-card);display:grid;gap:4px}}
.admin-review-kpis strong{{font-size:1.35rem;color:var(--bh-red-bright)}}.admin-review-kpis span{{font-size:.75rem;color:var(--text-secondary)}}
.admin-review-section{{display:grid;gap:10px;margin:20px 0}}.admin-review-section>h3{{font-size:1rem;font-weight:900;margin:0}}
.admin-review-card{{min-width:0;padding:14px;border:1px solid var(--border-color);border-radius:17px;background:var(--bg-card);box-shadow:var(--shadow-card);display:grid;gap:12px}}
.admin-review-card-head{{display:flex;align-items:flex-start;justify-content:space-between;gap:10px;min-width:0}}.admin-review-card-head>div{{min-width:0}}
.admin-review-card-head h4{{font-size:.95rem;font-weight:900;overflow-wrap:anywhere;margin:4px 0}}.admin-review-card-head p{{font-size:.75rem;color:var(--text-secondary);overflow-wrap:anywhere}}
.admin-review-id{{font-size:.7rem;color:var(--bh-red-bright);font-weight:900}}.admin-review-price{{white-space:nowrap;color:#2dd4a7;font-size:.95rem}}
.admin-review-status{{font-size:.72rem;padding:6px 9px;border-radius:999px;background:#f59e0b22;color:#fbbf24;white-space:nowrap}}
.admin-review-details summary{{display:inline-flex;align-items:center;justify-content:center;gap:7px;cursor:pointer;list-style:none;padding:9px 13px;border:1px solid var(--border-color);border-radius:11px;background:var(--bg-input);font-size:.78rem;font-weight:900}}
.admin-review-details summary::-webkit-details-marker{{display:none}}.admin-review-details[open] summary{{border-color:var(--bh-red-bright);margin-bottom:10px}}
.admin-review-detail-body{{display:grid;gap:12px;padding:12px;border:1px solid var(--border-color);border-radius:13px;background:var(--bg-surface);min-width:0}}
.admin-review-fields{{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:8px}}
.admin-review-field{{padding:9px;border:1px solid var(--border-color);border-radius:10px;background:var(--bg-card);min-width:0}}
.admin-review-field small{{display:block;color:var(--text-secondary);font-size:.68rem;margin-bottom:4px}}.admin-review-field strong{{display:block;font-size:.78rem;overflow-wrap:anywhere;white-space:pre-wrap}}
.admin-review-description{{padding:10px;border:1px solid var(--border-color);border-radius:10px;background:var(--bg-card)}}.admin-review-description p{{white-space:pre-wrap;overflow-wrap:anywhere;color:var(--text-secondary);font-size:.8rem;line-height:1.8;margin:6px 0 0}}
.admin-review-images{{display:flex;gap:8px;flex-wrap:wrap}}.admin-review-images a{{display:block;width:104px;height:104px;border:1px solid var(--border-color);border-radius:11px;overflow:hidden;background:#fff}}.admin-review-images img{{width:100%;height:100%;object-fit:contain}}
.admin-review-card-foot{{display:grid;gap:9px;border-top:1px solid var(--border-color);padding-top:10px}}.admin-review-card-foot>small{{font-size:.7rem;color:var(--text-secondary)}}
.admin-review-actions{{display:flex;align-items:center;gap:7px;flex-wrap:wrap;min-width:0}}.admin-review-actions input{{flex:1 1 180px;min-width:0;width:100%;padding:9px;border:1px solid var(--border-color);border-radius:10px;background:var(--bg-input);color:var(--text-primary);font:inherit;font-size:.78rem}}
.admin-review-actions button{{min-height:40px;white-space:normal;font-size:.76rem;padding:8px 11px}}
.admin-review-profile{{display:flex;align-items:center;gap:10px}}.admin-review-profile>div{{display:grid;gap:3px;min-width:0}}.admin-review-profile small{{font-size:.72rem;color:var(--text-secondary);overflow-wrap:anywhere}}
.admin-review-avatar,.admin-review-avatar-fallback{{width:52px;height:52px;flex:0 0 52px;border-radius:50%;object-fit:cover;border:1px solid var(--border-color);display:grid;place-items:center;background:var(--bg-input)}}
.admin-compare-grid{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}}.admin-compare-grid>section{{min-width:0;padding:10px;border:1px solid var(--border-color);border-radius:12px;background:var(--bg-card)}}.admin-compare-grid h5{{font-weight:900;margin-bottom:8px}}
.admin-compare-table{{display:grid;gap:0;border:1px solid var(--border-color);border-radius:11px;overflow:hidden}}
.admin-compare-row{{display:grid;grid-template-columns:minmax(70px,.55fr) minmax(0,1fr) minmax(0,1fr);gap:8px;padding:9px;border-top:1px solid var(--border-color);font-size:.75rem;overflow-wrap:anywhere}}
.admin-compare-row:first-child{{border-top:0}}.admin-compare-row>*{{min-width:0;white-space:pre-wrap;overflow-wrap:anywhere}}
.admin-compare-head{{background:var(--bg-input);font-weight:900}}
@media(max-width:640px){{.admin-review-kpis{{grid-template-columns:1fr 1fr}}.admin-review-card{{padding:11px}}.admin-compare-grid{{grid-template-columns:1fr}}.admin-compare-row{{grid-template-columns:72px minmax(0,1fr) minmax(0,1fr);gap:5px;padding:7px;font-size:.68rem}}.admin-review-images a{{width:82px;height:82px}}.admin-review-actions button{{flex:1 1 calc(50% - 8px)}}}}
</style>
<div class="admin-market-review">
  <div class="admin-review-kpis">
    <div><strong>{pending_count}</strong><span>إعلانات جديدة تنتظر المراجعة</span></div>
    <div><strong>{verify_count}</strong><span>طلبات توثيق معلّقة</span></div>
    <div><strong>{edit_count}</strong><span>طلبات تعديل معلّقة</span></div>
  </div>
  <section class="admin-review-section"><h3>🛍️ إعلانات المستعمل الجديدة</h3>
    {''.join(listing_cards) if listing_cards else '<p class="muted">لا توجد إعلانات جديدة قيد المراجعة.</p>'}
  </section>
  <section class="admin-review-section"><h3>✏️ طلبات تعديل الإعلانات — مقارنة قبل وبعد</h3>
    <p class="admin-note">لن تتغير بيانات الإعلان المنشور إلا بعد اعتماد التعديل. افتح المقارنة لمراجعة كل حقل والصور.</p>
    {''.join(edit_cards) if edit_cards else '<p class="muted">لا توجد طلبات تعديل معلّقة.</p>'}
  </section>
  <section class="admin-review-section"><h3>🛡️ طلبات توثيق البائعين</h3>
    <p class="admin-note">افتح بيانات الحساب ونشاط البائع قبل اتخاذ القرار. طلب التوثيق الحالي لا يتضمن مستند هوية مرفقاً.</p>
    {''.join(verify_cards) if verify_cards else '<p class="muted">لا توجد طلبات توثيق معلّقة.</p>'}
  </section>
  <section class="admin-review-section"><h3>🧾 سجل قرارات الإدارة</h3>
    {table(['الإجراء','المرجع','الوقت'],audit_rows) if audit_rows else '<p class="muted">لا توجد قرارات مسجلة بعد.</p>'}
  </section>
</div>'''


def catalog_cards(rows):
    out=[]
    for x in rows:
        pic=safe_url(x.get('image_url')) or '/favicon.svg'
        sku=quote(str(x['sku']),safe='')
        out.append(f'''<article class="deal-card"><div class="deal-thumb"><img loading="lazy" src="{e(pic)}" alt="{e(x['name'])}" referrerpolicy="no-referrer" onerror="this.onerror=null;this.src='/favicon.svg'"></div><div class="deal-body"><h3 class="deal-title">{e(x['name'])}</h3><p class="deal-cat">{e(x['store_label'])} • آخر قراءة منذ {e(str(x['age_hours'])+' ساعة' if x['age_hours'] is not None else 'وقت غير متاح')}</p><p class="price-now">{float(x['current_price']):.3f} BHD</p><a class="btn-outline" href="/product/{sku}">التفاصيل وتاريخ السعر</a></div></article>''')
    return '<div class="products-grid">'+''.join(out)+'</div>' if out else '<p>ما حصلنا نتائج. جرّب اسم الموديل بالإنجليزي أو كلمات أقل.</p>'


def seo_head(active_nav, page_title):
    paths={'home':'/','deals':'/deals','stores':'/stores','categories':'/categories','coupons':'/coupons','assistant':'/assistant','about':'/about','privacy':'/privacy','terms':'/terms','disclaimer':'/disclaimer','feedback':'/feedback'}
    canon = '<link rel="canonical" href="'+e(PUBLIC_BASE+paths[active_nav])+'">' if active_nav in paths else ''
    # Used details and product detail set their own canonical at the route.
    robots = '<meta name="robots" content="noindex,nofollow">' if active_nav in {'targets','wishlist','notifications','admin','offers','my-used','login','register','me','messages','profile'} else ''
    desc = e(str(page_title)+' — صيدة البحرين لاكتشاف العروض ومراقبة تاريخ الأسعار بالدينار البحريني.')
    return f'<meta name="description" content="{desc}"><meta property="og:title" content="{e(page_title)} | صيدة"><meta property="og:description" content="{desc}"><meta name="theme-color" content="#CE1126"><link rel="manifest" href="/manifest.webmanifest"><link rel="apple-touch-icon" href="/pwa-icon/192.png">{canon}{robots}'


PWA_SCRIPT = '''<script>
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/service-worker.js').catch(()=>{});
let seedaInstall=null;
window.addEventListener('beforeinstallprompt',ev=>{ev.preventDefault();seedaInstall=ev;let b=document.getElementById('seedaInstall');if(b){b.hidden=false;b.textContent='تثبيت صيدة';}});
window.addEventListener('DOMContentLoaded',()=>{
 let b=document.getElementById('seedaInstall');
 if(b)b.addEventListener('click',async()=>{if(seedaInstall){await seedaInstall.prompt();seedaInstall=null;b.hidden=true;}});
 const isIOS=/iphone|ipad|ipod/i.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);
 const standalone=(window.matchMedia&&window.matchMedia('(display-mode: standalone)').matches)||navigator.standalone===true;
 if(b&&isIOS&&!standalone){
  b.hidden=false;b.textContent='إضافة صيدة للشاشة الرئيسية';
  b.addEventListener('click',()=>{
   if(seedaInstall)return;
   let modal=document.getElementById('seedaIOSInstallGuide');
   if(!modal){
    modal=document.createElement('div');modal.id='seedaIOSInstallGuide';modal.setAttribute('role','dialog');modal.setAttribute('aria-modal','true');modal.innerHTML='<div class="seeda-ios-guide-card"><button type="button" class="seeda-ios-guide-close" aria-label="إغلاق">×</button><div class="seeda-ios-guide-icon">📲</div><h2>ثبّت صيدة على الآيفون</h2><p>أضف صيدة إلى الشاشة الرئيسية وافتحه كتطبيق مستقل.</p><ol><li>افتح الموقع من متصفح <b>Safari</b>.</li><li>اضغط زر <b>المشاركة</b> <span class="seeda-share-symbol">↑</span> أسفل الشاشة أو أعلى المتصفح.</li><li>اختر <b>إضافة إلى الشاشة الرئيسية</b>.</li><li>اضغط <b>إضافة</b>، وستظهر أيقونة صيدة بجانب تطبيقاتك.</li></ol><button type="button" class="btn-primary seeda-ios-guide-done">تمام</button></div>';
    document.body.append(modal);
    modal.querySelector('.seeda-ios-guide-close').onclick=()=>modal.remove();
    modal.querySelector('.seeda-ios-guide-done').onclick=()=>modal.remove();
    modal.addEventListener('click',ev=>{if(ev.target===modal)modal.remove()});
   }
  });
 }
 if(b&&standalone){b.hidden=true;}
 try{
  const key='seeda_visitor_id';let visitorId=localStorage.getItem(key);
  if(!visitorId){visitorId=(window.crypto&&window.crypto.randomUUID)?window.crypto.randomUUID():('sd-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2)+Math.random().toString(36).slice(2));localStorage.setItem(key,visitorId);}
  fetch('/api/v63/device',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({visitor_id:visitorId,standalone})}).catch(()=>{});
 }catch(e){}
});
</script>'''


def device_profile(user_agent, standalone=False):
    ua = str(user_agent or '')[:500]
    low = ua.lower()
    if 'ipad' in low:
        device, os_name = 'iPad', 'iPadOS'
    elif 'iphone' in low or 'ipod' in low:
        device, os_name = 'iPhone', 'iOS'
    elif 'android' in low:
        os_name = 'Android'
        device = 'جهاز Android لوحي' if ('tablet' in low or 'sm-t' in low) else 'هاتف Android'
    elif 'windows' in low:
        device, os_name = 'كمبيوتر Windows', 'Windows'
    elif 'macintosh' in low or 'mac os' in low:
        device, os_name = 'Mac', 'macOS'
    elif 'linux' in low:
        device, os_name = 'كمبيوتر Linux', 'Linux'
    else:
        device, os_name = 'جهاز غير محدد', 'غير معروف'
    if 'edg/' in low:
        browser = 'Microsoft Edge'
    elif 'opr/' in low or 'opera' in low:
        browser = 'Opera'
    elif 'firefox/' in low or 'fxios' in low:
        browser = 'Firefox'
    elif 'crios' in low or 'chrome/' in low:
        browser = 'Chrome'
    elif 'safari/' in low:
        browser = 'Safari'
    else:
        browser = 'متصفح غير محدد'
    return device, os_name, browser, ('تطبيق مثبت' if standalone else 'متصفح')


def record_device(request, visitor_id, user_id=None, standalone=False):
    visitor_id = str(visitor_id or '').strip()
    if not re.fullmatch(r'[A-Za-z0-9._-]{16,80}', visitor_id):
        return False
    ua = str(request.headers.get('user-agent') or '')[:500]
    device, os_name, browser, app_mode = device_profile(ua, standalone)
    now = time.time()
    with database() as (conn, cur):
        sql(conn, cur, '''INSERT INTO seeda_device_sessions
            (visitor_id,user_id,device_type,os_name,browser_name,app_mode,user_agent,first_seen,last_seen,last_path,page_views)
            VALUES (?,?,?,?,?,?,?,?,?,?,1)
            ON CONFLICT(visitor_id) DO UPDATE SET
              user_id=COALESCE(excluded.user_id,seeda_device_sessions.user_id),
              device_type=excluded.device_type,os_name=excluded.os_name,
              browser_name=excluded.browser_name,app_mode=excluded.app_mode,
              user_agent=excluded.user_agent,last_seen=excluded.last_seen,
              last_path=excluded.last_path,page_views=seeda_device_sessions.page_views+1''',
            (visitor_id, int(user_id) if user_id else None, device, os_name, browser, app_mode, ua, now, now, str(request.url.path)[:240]))
        conn.commit()
    return True


def install(app, module):
    global A
    A=module
    seeda_chat.install(app, sys.modules[__name__])
    seeda_ui.install(app, sys.modules[__name__])
    seeda_v5.install(app, sys.modules[__name__])
    seeda_v5.install_actions(app, sys.modules[__name__])
    seeda_games.install(app, sys.modules[__name__])

    @app.post('/api/v63/device')
    async def device_heartbeat(request: Request):
        try:
            payload = await request.json()
            if not isinstance(payload, dict):
                return error('طلب غير صالح')
            user = A.get_current_user(request)
            record_device(request, payload.get('visitor_id'), user.get('id') if user else None,
                          bool(payload.get('standalone')))
            return {'ok': True}
        except Exception as exc:
            LOG.debug('Device heartbeat skipped: %s', exc)
            return {'ok': False}

    @app.post('/api/targets/{target_id}/settings')
    async def settings_route(target_id:int, request:Request):
        uid=user_id(request)
        if not uid: return error('سجّل دخولك',401)
        if not same_origin(request): return error('طلب غير مسموح',403)
        try:
            p=await request.json()
            if not isinstance(p,dict): raise ValueError('طلب غير صالح')
            settings=rule_settings(p)
            active=p.get('is_active')
            if active is not None and not isinstance(active,bool): raise ValueError('حالة غير صحيحة')
            with database() as (conn,cur):
                sql(conn,cur,'SELECT id FROM users WHERE id=?'+(' FOR UPDATE' if getattr(conn,'kind','')=='pg' else ''),(uid,))
                if not update_rule(conn,cur,uid,target_id,settings,active): return error('ما حصلنا المنتج',404)
                conn.commit()
        except ValueError as exc: return error(str(exc))
        return {'ok':True}

    @app.post('/api/targets/{target_id}/test-alert')
    def test_alert(target_id:int,request:Request):
        uid=user_id(request)
        if not uid:return error('سجّل دخولك',401)
        if not same_origin(request):return error('طلب غير مسموح',403)
        with database() as (conn,cur):
            sql(conn,cur,'SELECT id FROM users WHERE id=?'+(' FOR UPDATE' if getattr(conn,'kind','')=='pg' else ''),(uid,))
            sql(conn,cur,'SELECT * FROM watched_targets WHERE id=? AND user_id=?',(target_id,uid))
            t=cur.fetchone()
            if not t:return error('ما حصلنا المنتج في حسابك',404)
            linked=A._get_linked_telegram_for_user(conn,uid);chat=str(linked.get('telegram_chat_id') or '')
            if not chat or not A.TARGET_BOT_TOKEN:return error('اربط تيليجرام أولاً وتأكد من إعدادات البوت',400)
            sql(conn,cur,"SELECT MAX(created_at) AS last_test FROM seeda_notifications WHERE user_id=? AND kind='test'",(uid,))
            if time.time()-float(cur.fetchone()['last_test'] or 0)<60:return error('انتظر دقيقة قبل إرسال اختبار آخر',429)
            image=safe_url(t.get('image_url')); title='اختبار تنبيه صيدة — ليس تغيراً فعلياً للسعر'
            price=(f"{float(t['current_price']):.3f} {t.get('currency') or 'BHD'}" if t.get('current_price') is not None else 'غير متاح بعد')
            body=f"{t.get('product_title') or 'منتج'}\nآخر سعر محفوظ: {price}"
            nid=notice(conn,cur,uid,'test',title,body,t['product_url'],image,target_id)
            sql(conn,cur,"UPDATE seeda_notifications SET delivery_state='testing' WHERE id=?",(nid,));conn.commit()
        text='<b>'+e(title)+'</b>\n'+e(body[:650])
        photo=False;sent=False;ambiguous=False
        if image:
            try:
                r=A.requests.post(f'https://api.telegram.org/bot{A.TARGET_BOT_TOKEN}/sendPhoto',json={'chat_id':chat,'photo':image,'caption':text,'parse_mode':'HTML'},timeout=12)
                photo=bool(r.ok and r.json().get('ok'));sent=photo
                ambiguous=not photo and r.status_code not in (400,403)
            except Exception: ambiguous=True
        if not sent and not ambiguous: sent=A.send_target_telegram_alert(chat,text)
        with database() as (conn,cur):
            sql(conn,cur,'UPDATE seeda_notifications SET delivery_state=?,attempts=1 WHERE id=?',('sent' if sent else 'unconfirmed' if ambiguous else 'failed',nid));conn.commit()
        message='تم إرسال الاختبار بالصورة' if photo else 'تم إرسال اختبار نصي فقط؛ الصورة غير متاحة أو رفضها تيليجرام' if sent else 'لم يتم تأكيد الإرسال من تيليجرام' if ambiguous else 'تعذر إرسال الاختبار'
        return JSONResponse({'ok':sent,'photo_sent':photo,'message':message},status_code=200 if sent else 502)

    @app.get('/api/notifications')
    def notifications_api(request:Request):
        uid=user_id(request)
        if not uid: return error('سجّل دخولك',401)
        with database() as (conn,cur):
            sql(conn,cur,'SELECT id,kind,title,body,link,created_at,read_at,delivery_state FROM seeda_notifications WHERE user_id=? ORDER BY created_at DESC LIMIT 100',(uid,))
            rows=cur.fetchall()
            sql(conn,cur,'SELECT COUNT(*) AS n FROM seeda_notifications WHERE user_id=? AND read_at IS NULL',(uid,))
            unread=cur.fetchone()['n']
        return JSONResponse({'ok':True,'items':rows,'unread':unread},headers={'Cache-Control':'no-store'})

    @app.post('/api/notifications/read')
    async def notifications_read(request:Request):
        uid=user_id(request)
        if not uid: return error('سجّل دخولك',401)
        if not same_origin(request): return error('طلب غير مسموح',403)
        p=await request.json()
        if not isinstance(p,dict): return error('طلب غير صالح')
        with database() as (conn,cur):
            sql(conn,cur,'UPDATE seeda_notifications SET read_at=? WHERE user_id=? AND read_at IS NULL'+(' AND id=?' if p.get('id') else ''),(time.time(),uid,str(p['id'])) if p.get('id') else (time.time(),uid))
            conn.commit()
        return {'ok':True}

    @app.get('/notifications',response_class=HTMLResponse)
    def notifications_page(request:Request):
        uid=user_id(request)
        if not uid: return RedirectResponse('/login',303)
        with database() as (conn,cur):
            sql(conn,cur,'SELECT * FROM seeda_notifications WHERE user_id=? ORDER BY created_at DESC LIMIT 100',(uid,))
            rows=cur.fetchall()
        cards=[]
        icons={'message':'💬','used_offer':'🤝','listing':'📦','price':'🎯','test':'🧪','system':'✨'}
        for r in rows:
            raw_link=str(r.get('link') or '')
            link=safe_url(raw_link) or (raw_link if raw_link.startswith('/') and not raw_link.startswith('//') else '')
            icon=icons.get(str(r.get('kind') or ''),'🔔')
            cards.append('<article class="notification-page-card '+('is-unread' if r['read_at'] is None else '')+'"><div class="notification-page-icon">'+icon+'</div><div class="notification-page-copy"><strong>'+e(r['title'])+'</strong><p>'+e(r['body'])+'</p><small>'+e(A.format_time_ago(r['created_at']))+'</small>'+(f'<a class="btn-outline" href="{e(link)}">عرض التفاصيل</a>' if link else '')+'</div></article>')
        return private_page(request,'الإشعارات','<section class="notifications-page"><div class="notifications-page-head"><div><span class="eyebrow">كل جديد في حسابك</span><h1>مركز الإشعارات 🔔</h1><p>رسائلك وعروضك وتحديثات إعلاناتك في مكان واحد.</p></div><button class="btn-outline" id="readAll">تحديد الكل كمقروء</button></div><div class="notification-page-list">'+(''.join(cards) or '<p class="muted">لا توجد إشعارات بعد.</p>')+'</div></section>','notifications','''<script>document.getElementById('readAll').onclick=async()=>{let r=await fetch('/api/notifications/read',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});if(r.ok)location.reload();};</script>''')

    @app.get('/compare')
    def compare_redirect():
        return RedirectResponse('/deals',status_code=301)

    @app.get('/assistant',response_class=HTMLResponse)
    def assistant_page(request:Request,q:str=''):
        return RedirectResponse('/?chat=1'+('&question='+quote(q[:300]) if q else ''),303)

    ai_attempts=deque()
    ai_lock=threading.Lock()
    @app.post('/assistant/ai',response_class=HTMLResponse)
    def assistant_ai(request:Request, question:str=Form(...)):
        if not user_id(request):return RedirectResponse('/login',303)
        if not same_origin(request):return error('طلب غير مسموح',403)
        if not ai_enabled():return RedirectResponse('/assistant?q='+quote(question[:300]),303)
        with ai_lock:
            now=time.monotonic()
            while ai_attempts and ai_attempts[0]<now-60:ai_attempts.popleft()
            if len(ai_attempts)>=8:return error('جرّب بعد دقيقة',429)
            ai_attempts.append(now)
        try: words,budget,used=ai_query(question[:300]); rows=search_catalog(words,budget,12)
        except ValueError as exc:return error(str(exc))
        note='تم تحسين كلمات البحث بالذكاء الاصطناعي' if used else 'الخدمة التوليدية غير متاحة حالياً؛ تم استخدام البحث المحلي'
        return page(request,'نتائج مساعد صيدة','<section class="hero-showcase"><h1>'+e(note)+'</h1><p>الكلمات: '+e(words)+'</p><a href="/assistant">بحث جديد</a></section>'+catalog_cards(rows),'assistant')

    @app.get('/api/targets/{target_id}/insights')
    def target_insights(target_id:int,request:Request):
        uid=user_id(request)
        if not uid: return error('سجّل دخولك',401)
        with database() as (conn,cur):
            sql(conn,cur,'SELECT current_price,currency FROM watched_targets WHERE id=? AND user_id=?',(target_id,uid))
            t=cur.fetchone()
            if not t: return error('ما حصلنا المنتج',404)
            sql(conn,cur,"SELECT price,checked_at FROM watched_price_logs WHERE target_id=? AND user_id=? AND source_kind='target' AND currency=? ORDER BY checked_at DESC LIMIT 90",(target_id,uid,t['currency']))
            rows=cur.fetchall()[::-1]
        return {'ok':True,'history':rows,'currency':t['currency'],'analysis':score_history([r['price'] for r in rows],t['current_price'])}

    @app.get('/product/{sku}',response_class=HTMLResponse)
    def product_page(sku:str,request:Request):
        with database() as (conn,cur):
            sql(conn,cur,'SELECT * FROM products WHERE sku=?',(sku,)); r=cur.fetchone()
            if not r: return HTMLResponse('ما حصلنا المنتج',404)
            sql(conn,cur,'SELECT price,recorded_at FROM price_history WHERE sku=? ORDER BY recorded_at DESC LIMIT 90',(sku,)); h=cur.fetchall()[::-1]
        user=A.get_current_user(request)
        store_key=str(r.get('store') or 'noon_bh')
        store_label=A.STORE_META.get(store_key,{}).get('label',store_key)
        title=str(r.get('name') or 'تفاصيل المنتج')
        url=safe_url(r.get('product_url'))
        offer_url=A.apply_affiliate(url) if url else ''
        raw_image=str(r.get('image_url') or '').strip()
        image=safe_url(raw_image) or (raw_image if raw_image.startswith(('/static/','/uploads/')) else '')
        if not image:
            image=A.resolve_local_product_image(r.get('sku'),store_key) or '/favicon.svg'
        current=float(r.get('current_price') or 0)
        low=float(r.get('lowest_price') or current)
        high=float(r.get('highest_price') or current)
        average=float(r.get('avg_price') or current)
        analysis=score_history([x.get('price') for x in h],current)
        score='بيانات تاريخية غير كافية' if analysis['score'] is None else f"{analysis['score']}/100 — {analysis['label']}"
        labels=[time.strftime('%d/%m %H:%M',time.localtime(float(x['recorded_at']))) for x in h]
        values=[round(float(x['price']),3) for x in h]
        history_json=json.dumps({'labels':labels,'values':values},ensure_ascii=False).replace('</','<\\/')
        rows=[[e(time.strftime('%Y-%m-%d %H:%M',time.localtime(float(x['recorded_at'])))),f"{float(x['price']):.3f} BHD"] for x in h[-12:][::-1]]
        is_saved=bool(user and sku in set(A.get_user_saved_keys(int(user['id']))))
        save_payload=json.dumps({'deal_key':sku,'title':title,'price':f'{current:.3f} BHD','url':offer_url},ensure_ascii=False)
        buy_html=f'<a class="btn-primary" href="{e(offer_url)}" rel="noopener noreferrer" target="_blank">🛍️ روح للمتجر</a>' if offer_url else ''
        save_html=(f'<button type="button" class="btn-outline product-action-save {"saved" if is_saved else ""}" data-save="{e(save_payload)}" onclick="toggleSaveDeal(this,JSON.parse(this.dataset.save))" aria-label="المفضلة" title="احفظ في المفضلة">{"⭐ محفوظ" if is_saved else "☆ المفضلة"}</button>' if user else '<a class="btn-outline" href="/login/google?next='+quote('/product/'+sku,safe='')+'">☆ سجّل دخولك للحفظ</a>')
        target_html=f'<a class="btn-outline" href="/targets?url={quote(url,safe="")}">🎯 راقب السعر</a>' if url else ''
        actions_html=f'''<div class="seeda-product-actions">{buy_html}{save_html}{target_html}<button type="button" class="btn-outline" data-title="{e(title)}" data-price="{current:.3f}" data-store="{e(store_label)}" data-url="{e(offer_url)}" onclick="shareDeal(this.dataset.title,this.dataset.price,this.dataset.store,this.dataset.url)">📤 مشاركة</button></div>'''
        chart_html='<div class="seeda-chart-empty">ما عندنا قراءات كافية لعرض الرسم البياني حتى الآن.</div>' if len(values)<2 else '<div class="seeda-product-chart"><canvas id="seedaProductHistoryChart" aria-label="رسم بياني لتاريخ أسعار المنتج"></canvas></div>'
        body=f'''<section class="seeda-product-page">
            <div class="seeda-product-top">
                <div class="seeda-product-image-panel"><span class="seeda-product-store">{e(store_label)}</span><img src="{e(image)}" alt="{e(title)}" loading="eager" onerror="this.onerror=null;this.src='/favicon.svg'"></div>
                <div class="seeda-product-info-panel">
                    <div class="seeda-product-eyebrow">صيدة البحرين • تفاصيل المنتج</div>
                    <h1>{e(title)}</h1>
                    <p class="seeda-product-category">{e(r.get('category') or 'عام')} · آخر تحديث {e(A.format_time_ago(r.get('updated_at')))}</p>
                    <div class="seeda-product-current-price">{current:.3f} <small>BHD</small></div>
                    <div class="seeda-product-stats">
                        <div><small>أقل سعر مسجل</small><strong>{low:.3f} BHD</strong></div>
                        <div><small>متوسط السعر</small><strong>{average:.3f} BHD</strong></div>
                        <div><small>أعلى سعر مسجل</small><strong>{high:.3f} BHD</strong></div>
                    </div>
                    <div class="seeda-product-verdict">📊 مؤشر صيدة: <strong>{e(score)}</strong><small>المؤشر يعتمد على القراءات المتاحة ولا يضمن السعر الحالي لدى المتجر.</small></div>
                    {actions_html}
                    {chart_html}
                </div>
            </div>
            <section class="seeda-product-history-panel">
                <div class="seeda-product-history-head"><div><span class="seeda-product-eyebrow">PRICE TRACKER</span><h2>سجل القراءات السعرية</h2></div><span class="tag-pill">{len(values)} قراءة</span></div>
                {table(['التاريخ','السعر'],rows) if rows else '<p class="muted">لم تُسجّل قراءات سعرية بعد.</p>'}
            </section>
        </section>'''
        script=f'''<script>(()=>{{const history={history_json};const canvas=document.getElementById('seedaProductHistoryChart');if(!canvas||!window.Chart||!history.labels.length)return;new Chart(canvas.getContext('2d'),{{type:'line',data:{{labels:history.labels,datasets:[{{label:'السعر بالدينار البحريني',data:history.values,borderColor:'#F43F68',backgroundColor:'rgba(244,63,104,.14)',fill:true,tension:.32,pointRadius:2.5,pointHoverRadius:6,borderWidth:3}}]}},options:{{responsive:true,maintainAspectRatio:false,interaction:{{intersect:false,mode:'index'}},plugins:{{legend:{{display:false}},tooltip:{{callbacks:{{label:c=>Number(c.raw).toFixed(3)+' BHD'}}}}}},scales:{{x:{{ticks:{{color:'var(--text-secondary)',maxTicksLimit:6}},grid:{{display:false}}}},y:{{ticks:{{color:'var(--text-secondary)',callback:v=>Number(v).toFixed(3)}},grid:{{color:'rgba(148,163,184,.12)'}}}}}}}}}});}})();</script>'''
        markup=A.render_layout(title,'product',body,script,user=user)
        schema={'@context':'https://schema.org','@type':'Product','name':title,'sku':sku,'url':PUBLIC_BASE+'/product/'+quote(sku,safe='')}
        if image.startswith('http'): schema['image']=image
        ld=json.dumps(schema,ensure_ascii=False).replace('<', '\\u003c')
        head=f'<link rel="canonical" href="{e(schema["url"])}"><script type="application/ld+json">{ld}</script>'
        return HTMLResponse(markup.replace('</head>',head+'</head>',1))

    @app.get('/manifest.webmanifest',include_in_schema=False)
    def manifest():
        return JSONResponse({'id':'/','name':'صيدة البحرين','short_name':'صيدة','lang':'ar','dir':'rtl','start_url':'/','scope':'/','display':'standalone','background_color':'#070A10','theme_color':'#CE1126','icons':[{'src':f'/pwa-icon/{n}.png','sizes':f'{n}x{n}','type':'image/png','purpose':'any'} for n in (192,512)]},media_type='application/manifest+json')

    @app.get('/pwa-icon/{size}.png',include_in_schema=False)
    def icon(size:int):
        if size not in (192,512): return Response(status_code=404)
        try:
            from PIL import Image,ImageOps
            from io import BytesIO
            with Image.open(A.BASE_DIR/'logo.png') as im:
                canvas=Image.new('RGBA',(size,size),'#CE1126'); im=ImageOps.contain(im.convert('RGBA'),(int(size*.86),int(size*.86)));canvas.alpha_composite(im,((size-im.width)//2,(size-im.height)//2));b=BytesIO();canvas.save(b,'PNG');data=b.getvalue()
        except Exception: data=A._create_png_bytes(size,size,(206,17,38),(255,210,90))
        return Response(data,media_type='image/png',headers={'Cache-Control':'public,max-age=86400'})

    @app.get('/service-worker.js',include_in_schema=False)
    def service_worker():
        # No private account pages, API responses or session-bearing HTML cached.
        js=r"""const CACHE='seeda-v61-public';const OFFLINE='/offline';self.addEventListener('install',e=>e.waitUntil(caches.open(CACHE).then(c=>c.add(OFFLINE)).then(()=>self.skipWaiting())));self.addEventListener('activate',e=>e.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k.startsWith('seeda-')&&k!==CACHE).map(k=>caches.delete(k)))).then(()=>self.clients.claim())));self.addEventListener('fetch',e=>{if(e.request.method==='GET'&&e.request.mode==='navigate'&&new URL(e.request.url).origin===self.location.origin&&!/^\/(?:robots\.txt|sitemap[^/]*(?:\/.*)?\.xml|sitemap\.xml|api\/|health|seo-check)/.test(new URL(e.request.url).pathname))e.respondWith(fetch(e.request).catch(()=>caches.match(OFFLINE)));});"""
        return Response(js+seeda_v5.PUSH_SW,media_type='application/javascript',headers={'Cache-Control':'no-cache','Service-Worker-Allowed':'/'})

    @app.get('/offline',include_in_schema=False)
    def offline():
        return HTMLResponse('<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><meta name="robots" content="noindex"><body style="font-family:sans-serif;background:#151D2E;color:white;padding:32px"><h1>صيدة — ما في اتصال</h1><p>اتصل بالإنترنت عشان تشوف الأسعار المحدثة.</p><a style="color:white" href="/">إعادة المحاولة</a></body></html>')

    @app.get('/seo-check',response_class=HTMLResponse,include_in_schema=False)
    def seo_check(request:Request):
        return HTMLResponse("<!doctype html><html lang='ar' dir='rtl'><meta charset='utf-8'><meta name='robots' content='noindex'><h1>فحص مسارات صيدة — V5.0</h1><p>النتائج التالية تقيس استجابة الخادم، وليست تأكيداً للأرشفة في جوجل.</p><ul id='out'></ul><script>for(const path of ['/robots.txt','/sitemap.xml','/sitemap-public.xml']){const li=document.createElement('li');document.getElementById('out').append(li);li.textContent=path+' ...';fetch(path,{cache:'no-store'}).then(async r=>{const body=await r.text();const valid=path.endsWith('.txt')?body.includes('User-agent:'):!new DOMParser().parseFromString(body,'application/xml').querySelector('parsererror')&&/sitemapindex|urlset/.test(body);li.textContent=path+' — HTTP '+r.status+' — '+(r.ok&&valid?'صحيح':'استجابة غير متوقعة');}).catch(()=>li.textContent=path+' — تعذر الاتصال');}</script></html>",headers={'Cache-Control':'no-store'})

    @app.api_route('/robots.txt',methods=['GET','HEAD'],include_in_schema=False)
    def robots():
        return Response('User-agent: *\nDisallow: /api/\nDisallow: /admin\nDisallow: /targets\nDisallow: /wishlist\nDisallow: /notifications\nDisallow: /messages\nDisallow: /profile\nDisallow: /me\nDisallow: /offers\nDisallow: /my-used\nDisallow: /auth/\nDisallow: /login\nDisallow: /logout\nDisallow: /register\nSitemap: '+PUBLIC_BASE+'/sitemap.xml\n',media_type='text/plain')

    @app.api_route('/sitemap.xml',methods=['GET','HEAD'],include_in_schema=False)
    def sitemap():
        try:
            with database() as (conn,cur):
                cur.execute('SELECT COUNT(*) AS n FROM products WHERE COALESCE(in_stock,1)=1'); n=int(cur.fetchone()['n'])
        except Exception:
            LOG.exception('Sitemap catalog count failed; serving public index only')
            n=0
        urls=[PUBLIC_BASE+'/sitemap-public.xml']+[PUBLIC_BASE+f'/sitemap-products/{i}.xml' for i in range(1,(n+4999)//5000+1)]
        return Response('<?xml version="1.0" encoding="UTF-8"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+''.join('<sitemap><loc>'+xml_escape(u)+'</loc></sitemap>' for u in urls)+'</sitemapindex>',media_type='application/xml')

    def sitemap_urls(urls):
        return Response('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+''.join('<url><loc>'+xml_escape(PUBLIC_BASE+u)+'</loc></url>' for u in urls)+'</urlset>',media_type='application/xml')

    @app.api_route('/sitemap-public.xml',methods=['GET','HEAD'],include_in_schema=False)
    def sitemap_public():
        try:
            with database() as (conn,cur):
                cur.execute("SELECT id FROM used_listings WHERE status='approved' AND COALESCE(is_sold,0)=0 ORDER BY id DESC LIMIT 49000"); ids=cur.fetchall()
        except Exception:
            LOG.exception('Sitemap used listings unavailable; serving public pages only')
            ids=[]
        return sitemap_urls(['/','/deals','/stores','/categories','/coupons','/used','/about','/feedback','/privacy','/terms','/disclaimer']+['/used/'+str(x['id']) for x in ids])

    @app.api_route('/sitemap-products/{n}.xml',methods=['GET','HEAD'],include_in_schema=False)
    def sitemap_products(n:int):
        if n<1 or n>10000:return Response(status_code=404)
        with database() as (conn,cur):
            sql(conn,cur,'SELECT sku FROM products WHERE COALESCE(in_stock,1)=1 ORDER BY sku LIMIT 5000 OFFSET ?',((n-1)*5000,));rows=cur.fetchall()
        return sitemap_urls(['/product/'+quote(str(x['sku']),safe='') for x in rows])

    @app.post('/api/used/{listing_id}/offer')
    async def used_offer(listing_id:int,request:Request):
        uid=user_id(request)
        if not uid:return error('سجّل دخولك',401)
        if not same_origin(request):return error('طلب غير مسموح',403)
        try:
            p=await request.json(); amount=number(p.get('amount'))
            if amount is None:raise ValueError('أدخل السعر')
            note=str(p.get('note') or '')[:300]
        except (ValueError,AttributeError) as exc:return error(str(exc))
        with database() as (conn,cur):
            sql(conn,cur,"SELECT user_id,title,negotiable FROM used_listings WHERE id=? AND status='approved' AND COALESCE(is_sold,0)=0",(listing_id,));r=cur.fetchone()
            if not r or int(r['user_id'])==uid:return error('الإعلان غير متاح لتقديم عرض')
            if not r.get('negotiable'):return error('السعر غير قابل للتفاوض')
            sql(conn,cur,"SELECT COUNT(*) AS n FROM seeda_used_offers WHERE buyer_id=? AND created_at>?",(uid,time.time()-3600))
            if cur.fetchone()['n']>=10:return error('بلغت حد العروض خلال الساعة',429)
            oid=secrets.token_hex(16)
            now=time.time()
            thread_id=seeda_v5.get_or_create_thread(conn,cur,listing_id,uid,r['user_id'])
            sql(conn,cur,'INSERT INTO seeda_used_offers(id,listing_id,buyer_id,seller_id,amount,note,created_at) VALUES (?,?,?,?,?,?,?)',(oid,listing_id,uid,r['user_id'],amount,note,now))
            sql(conn,cur,'''INSERT INTO v5_messages(id,thread_id,sender_id,body,created_at,message_type,offer_id)
                VALUES (?,?,?,?,?,'offer',?)''',(secrets.token_hex(16),thread_id,uid,note or 'عرض سعر جديد',now,oid))
            notice(conn,cur,r['user_id'],'used_offer','عرض سعر جديد',f'{r["title"]}\n{amount:.3f} BHD','/messages/'+thread_id)
            conn.commit()
        return {'ok':True,'thread_id':thread_id}

    @app.post('/api/used/{listing_id}/report')
    async def used_report(listing_id:int,request:Request):
        uid=user_id(request)
        if not uid:return error('سجّل دخولك',401)
        if not same_origin(request):return error('طلب غير مسموح',403)
        p=await request.json();reason=str(p.get('reason') or '').strip()[:500]
        if not reason:return error('اكتب سبب البلاغ')
        with database() as (conn,cur):
            sql(conn,cur,"SELECT id FROM used_listings WHERE id=? AND status='approved'",(listing_id,))
            if not cur.fetchone():return error('الإعلان غير موجود',404)
            sql(conn,cur,'INSERT INTO seeda_used_reports(id,listing_id,reporter_id,reason,created_at) VALUES (?,?,?,?,?) ON CONFLICT(listing_id,reporter_id) DO NOTHING',(secrets.token_hex(16),listing_id,uid,reason,time.time()));conn.commit()
        return {'ok':True}

    @app.get('/offers',response_class=HTMLResponse)
    def offers_page(request:Request):
        uid=user_id(request)
        if not uid:return RedirectResponse('/login',303)
        with database() as (conn,cur):
            sql(conn,cur,'SELECT o.*,l.title FROM seeda_used_offers o JOIN used_listings l ON l.id=o.listing_id WHERE o.seller_id=? OR o.buyer_id=? ORDER BY o.created_at DESC LIMIT 100',(uid,uid));rows=cur.fetchall()
        cards=[]
        for r in rows:
            actions=''
            if r['seller_id']==uid and r['state']=='pending':
                actions=f'<button class="btn-primary" data-offer="{e(r["id"])}" data-state="accepted">قبول مبدئي</button> <button class="btn-outline" data-offer="{e(r["id"])}" data-state="rejected">رفض</button>'
            cards.append(f'<section class="hero-showcase" style="margin:10px 0"><h3>{e(r["title"])}</h3><p>{float(r["amount"]):.3f} BHD — {e({"pending":"قيد الانتظار","accepted":"مقبول مبدئياً","rejected":"مرفوض"}.get(r["state"],r["state"]))}</p><p>{e(r["note"])}</p><a href="/used/{int(r["listing_id"])}">عرض الإعلان</a>{actions}</section>')
        script='''<script>document.querySelectorAll('[data-offer]').forEach(b=>b.onclick=async()=>{let r=await fetch('/api/offers/'+b.dataset.offer,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({state:b.dataset.state})});let d=await r.json();if(d.ok)location.reload();else alert(d.error);});</script>'''
        return private_page(request,'عروض المستعمل','<h1>عروض الأسعار</h1><p>القبول مبدئي فقط؛ صيدة لا تنفذ الدفع أو التسليم.</p>'+(''.join(cards) or '<p>ما في عروض للحين.</p>'),'offers',script)

    @app.post('/api/offers/{offer_id}')
    async def offer_response(offer_id:str,request:Request):
        uid=user_id(request)
        if not uid:return error('سجّل دخولك',401)
        if not same_origin(request):return error('طلب غير مسموح',403)
        p=await request.json();state=p.get('state')
        if state not in ('accepted','rejected'):return error('حالة غير صالحة')
        with database() as (conn,cur):
            sql(conn,cur,"SELECT * FROM seeda_used_offers WHERE id=? AND seller_id=? AND state='pending'",(offer_id,uid));r=cur.fetchone()
            if not r:return error('العرض غير متاح',404)
            sql(conn,cur,"UPDATE seeda_used_offers SET state=? WHERE id=? AND seller_id=? AND state='pending'",(state,offer_id,uid))
            if cur.rowcount!=1:return error('تمت معالجة العرض سابقاً',409)
            sql(conn,cur,'SELECT id FROM v5_threads WHERE listing_id=? AND buyer_id=? AND seller_id=?',(r['listing_id'],r['buyer_id'],r['seller_id']))
            thread=cur.fetchone()
            link='/messages/'+str(thread['id']) if thread else '/offers'
            notice(conn,cur,r['buyer_id'],'used_offer','تم تحديث عرضك','تم قبول العرض مبدئياً' if state=='accepted' else 'تم رفض العرض',link)
            conn.commit()
        return {'ok':True}

    def admin_ok(request):
        key=os.getenv('ADMIN_DASHBOARD_KEY','').strip()
        stamp=request.session.get('seeda_admin_at',0)
        # Login proof bound to the current admin key; changing key revokes access.
        proof=request.session.get('seeda_admin_proof','')
        return bool(key and stamp and time.time()-float(stamp)<3600 and hmac.compare_digest(str(proof),hmac.new(key.encode(),str(stamp).encode(),'sha256').hexdigest()))

    seeda_v5.install_admin(app,admin_ok)
    admin_attempts=deque()
    admin_attempt_lock=threading.Lock()

    @app.post('/admin/login')
    def admin_login(request:Request,key:str=Form(...)):
        if not same_origin(request):return error('طلب غير مسموح',403)
        with admin_attempt_lock:
            now=time.monotonic()
            while admin_attempts and admin_attempts[0] < now-60: admin_attempts.popleft()
            if len(admin_attempts)>=10:return error('انتظر دقيقة قبل المحاولة مجدداً',429)
            admin_attempts.append(now)
        configured=os.getenv('ADMIN_DASHBOARD_KEY','').strip()
        if not configured or not hmac.compare_digest(key,configured):return HTMLResponse('بيانات الإدارة غير صحيحة',403,headers={'Cache-Control':'no-store'})
        stamp=time.time();request.session['seeda_admin_at']=stamp;request.session['seeda_admin_proof']=hmac.new(configured.encode(),str(stamp).encode(),'sha256').hexdigest()
        return RedirectResponse('/admin',303)

    @app.post('/admin/logout')
    def admin_logout(request:Request):
        if not same_origin(request):return error('طلب غير مسموح',403)
        request.session.pop('seeda_admin_at',None);request.session.pop('seeda_admin_proof',None)
        return RedirectResponse('/admin',303)

    @app.get('/admin',response_class=HTMLResponse)
    def admin_page(request:Request):
        if not admin_ok(request):
            result=page(request,'دخول الإدارة','<section class="admin-login-card"><div class="admin-login-icon">🛡️</div><h1>لوحة إدارة صيدة</h1><p>أدخل مفتاح الإدارة للوصول إلى أدوات التحكم.</p><form action="/admin/login" method="post"><input type="password" name="key" required autocomplete="current-password" placeholder="مفتاح الإدارة"><button class="btn-primary">دخول آمن</button></form></section>','admin')
            result.headers['Cache-Control']='no-store'
            return result
        with database() as (conn,cur):
            stats=[]
            week_start=(datetime.now(timezone.utc).date()-timedelta(days=datetime.now(timezone.utc).weekday())).isoformat()
            for label,stmt in [
                ('المستخدمون','SELECT COUNT(*) AS n FROM users'),
                ('الحسابات المحظورة','SELECT COUNT(*) AS n FROM users WHERE COALESCE(is_banned,0)=1'),
                ('طلبات تعديل معلّقة',"SELECT COUNT(*) AS n FROM v63_listing_edits WHERE state='pending'"),
                ('محادثات دعم جديدة','SELECT COUNT(*) AS n FROM v63_admin_threads WHERE admin_unread>0'),
                ('لاعبون هذا الأسبوع',f"SELECT COUNT(DISTINCT user_id) AS n FROM v63_game_scores WHERE week_start='{week_start}'"),
                ('المنتجات','SELECT COUNT(*) AS n FROM products'),
                ('الاستهداف النشط','SELECT COUNT(*) AS n FROM watched_targets WHERE is_active=1'),
                ('ربط تيليجرام','SELECT COUNT(*) AS n FROM user_telegram_links'),
                ('تنبيهات قيد الإرسال',"SELECT COUNT(*) AS n FROM seeda_notifications WHERE delivery_state='pending'"),
                ('بلاغات مفتوحة',"SELECT COUNT(*) AS n FROM seeda_used_reports WHERE state='open'"),
                ('زوار آخر 24 ساعة',f"SELECT COUNT(*) AS n FROM seeda_device_sessions WHERE last_seen>={time.time()-86400}"),
                ('أجهزة المستخدمين', "SELECT COUNT(*) AS n FROM seeda_device_sessions WHERE user_id IS NOT NULL"),
                ('زيارات التطبيق المثبت خلال 24 ساعة',f"SELECT COUNT(*) AS n FROM seeda_device_sessions WHERE app_mode='تطبيق مثبت' AND last_seen>={time.time()-86400}"),
                ('أجهزة iPhone المسجلة', "SELECT COUNT(*) AS n FROM seeda_device_sessions WHERE device_type='iPhone'"),
                ('إعلانات مستعمل قيد المراجعة', "SELECT COUNT(*) AS n FROM used_listings WHERE status='pending'"),
                ('منتجات بدون صور', "SELECT COUNT(*) AS n FROM products WHERE image_url IS NULL OR TRIM(image_url)=''"),
                ('استخدام صيدة AI اليوم',f"SELECT COALESCE(SUM(calls),0) AS n FROM seeda_chat_usage WHERE usage_day='{datetime.now(timezone.utc).date().isoformat()}'"),
            ]:
                cur.execute(stmt);stats.append((label,int(cur.fetchone()['n'] or 0)))
            cur.execute("SELECT COALESCE(store_name,'غير معروف') AS store,COUNT(*) AS n,SUM(CASE WHEN last_status IN ('ok','catalog') THEN 1 ELSE 0 END) AS good,MAX(last_checked_at) AS latest FROM watched_targets WHERE is_active=1 GROUP BY store_name ORDER BY n DESC")
            stores=cur.fetchall()
            cur.execute("SELECT store_name,last_status,last_checked_at FROM watched_targets WHERE last_status NOT IN ('ok','catalog') ORDER BY last_checked_at DESC LIMIT 40")
            failures=cur.fetchall()
            cur.execute('SELECT * FROM seeda_monitor_health')
            health=cur.fetchall()
            cur.execute("SELECT id,listing_id,reporter_id,reason,created_at FROM seeda_used_reports WHERE state='open' ORDER BY created_at DESC LIMIT 50")
            reports=cur.fetchall()
            user_q=str(request.query_params.get('user_q') or '').strip()[:80]
            if user_q:
                pattern='%'+user_q+'%'
                cur.execute("""SELECT u.id,u.name,u.email,u.created_at,COALESCE(u.is_banned,0) AS is_banned,u.ban_reason,
                    (SELECT d.device_type || ' • ' || d.os_name || ' • ' || d.browser_name FROM seeda_device_sessions d WHERE d.user_id=u.id ORDER BY d.last_seen DESC LIMIT 1) AS last_device,
                    (SELECT d.app_mode FROM seeda_device_sessions d WHERE d.user_id=u.id ORDER BY d.last_seen DESC LIMIT 1) AS last_app_mode,
                    (SELECT d.last_seen FROM seeda_device_sessions d WHERE d.user_id=u.id ORDER BY d.last_seen DESC LIMIT 1) AS device_seen
                    FROM users u WHERE CAST(u.id AS TEXT) LIKE ? OR LOWER(COALESCE(u.name,'')) LIKE LOWER(?) OR LOWER(u.email) LIKE LOWER(?)
                    ORDER BY u.created_at DESC LIMIT 60""",(pattern,pattern,pattern))
            else:
                cur.execute("""SELECT u.id,u.name,u.email,u.created_at,COALESCE(u.is_banned,0) AS is_banned,u.ban_reason,
                    (SELECT d.device_type || ' • ' || d.os_name || ' • ' || d.browser_name FROM seeda_device_sessions d WHERE d.user_id=u.id ORDER BY d.last_seen DESC LIMIT 1) AS last_device,
                    (SELECT d.app_mode FROM seeda_device_sessions d WHERE d.user_id=u.id ORDER BY d.last_seen DESC LIMIT 1) AS last_app_mode,
                    (SELECT d.last_seen FROM seeda_device_sessions d WHERE d.user_id=u.id ORDER BY d.last_seen DESC LIMIT 1) AS device_seen
                    FROM users u ORDER BY u.created_at DESC LIMIT 30""")
            admin_users=cur.fetchall()
            cur.execute("""SELECT d.visitor_id,d.user_id,u.name,u.email,d.device_type,d.os_name,d.browser_name,d.app_mode,d.last_seen,d.last_path,d.page_views
                FROM seeda_device_sessions d LEFT JOIN users u ON u.id=d.user_id
                ORDER BY d.last_seen DESC LIMIT 100""")
            device_sessions=cur.fetchall()
            cur.execute("""SELECT t.user_id,t.updated_at,t.admin_unread,t.user_unread,u.name,u.email,
                (SELECT body FROM v63_admin_messages m WHERE m.user_id=t.user_id ORDER BY m.created_at DESC LIMIT 1) AS last_body
                FROM v63_admin_threads t JOIN users u ON u.id=t.user_id ORDER BY t.updated_at DESC LIMIT 40""")
            support_threads=cur.fetchall()
        stat_html=''.join(f'<div class="admin-stat-card"><strong>{n}</strong><span>{e(label)}</span></div>' for label,n in stats)
        report_rows=[[f'<a href="/used/{int(r["listing_id"])}">إعلان #{int(r["listing_id"])}</a><small>المستخدم #{int(r["reporter_id"])}</small>',
                      e(r['reason']),e(A.format_time_ago(r['created_at'])),
                      f'<button class="btn-outline" data-report="{e(r["id"])}">إغلاق البلاغ</button>'] for r in reports]
        user_rows=[[e(r['id']),e(r.get('name') or 'بدون اسم'),e(r.get('email') or ''),
                    ('<span class="admin-status-off">محظور</span>' if int(r.get('is_banned') or 0) else '<span class="admin-status-ok">نشط</span>'),
                    f'<div class="admin-user-actions"><a class="btn-outline" href="/seller/{int(r["id"])}">الملف</a><a class="btn-outline" href="/admin/messages/{int(r["id"])}">محادثة</a><button type="button" class="btn-outline" data-user-ban="{int(r["id"])}" data-banned="{int(r.get("is_banned") or 0)}">{"إلغاء الحظر" if int(r.get("is_banned") or 0) else "حظر"}</button></div>'] for r in admin_users]
        support_rows=[[f'<strong>{e(r.get("name") or "مستخدم صيدة")}</strong><small>{e(r.get("email") or "")}</small>',e(str(r.get('last_body') or 'لا توجد رسائل')[:150]),e(A.format_time_ago(r.get('updated_at'))),f'<a class="btn-primary" href="/admin/messages/{int(r["user_id"])}">فتح المحادثة</a>',e(r.get('admin_unread') or 0)] for r in support_threads]
        device_rows=[[('<strong>'+e(r.get('name') or ('زائر' if not r.get('user_id') else 'حساب #'+str(r.get('user_id'))))+'</strong><small>'+e(r.get('email') or 'زيارة بدون تسجيل')+'</small>'),e(r.get('device_type')),e(r.get('os_name')),e(r.get('browser_name')),e(r.get('app_mode')),e(r.get('page_views') or 1),e(A.format_time_ago(r.get('last_seen'))),e(r.get('last_path') or '/')] for r in device_sessions]
        device_html=table(['الحساب','نوع الجهاز','النظام','المتصفح','طريقة الفتح','مشاهدات الصفحات','آخر نشاط','آخر صفحة'],device_rows) if device_rows else '<p class="muted">لم تُسجّل زيارات بعد. ستظهر الأجهزة تلقائياً بعد تحميل الموقع.</p>'
        monitor_html=f'''<section class="admin-subsection"><h3>📡 صحة المراقبة</h3>{table(['المهمة','آخر تشغيل','النتيجة'],[[e(r['name']),e(A.format_time_ago(r['checked_at'])),e(r['detail'])] for r in health])}
        <h3>نتائج آخر فحص لكل متجر</h3>{table(['المتجر','عدد المنتجات','نجاح آخر فحص','آخر محاولة'],[[e(r['store']),e(r['n']),e(r['good']),e(A.format_time_ago(r['latest']))] for r in stores])}
        <h3>محاولات غير ناجحة حديثة</h3>{table(['المتجر','الحالة','آخر محاولة'],[[e(r['store_name']),e(r['last_status']),e(A.format_time_ago(r['last_checked_at']))] for r in failures])}</section>'''
        feedback_html='<section class="admin-subsection">'+seeda_ui.admin_feedback(sys.modules[__name__])+'</section>'
        service_rows=[]
        for label,key in [('قاعدة البيانات','DATABASE_URL'),('Gemini AI','GEMINI_API_KEY'),('بوت تيليجرام','TARGET_WATCHER_BOT_TOKEN'),('Web Push','SEEDA_VAPID_PUBLIC'),('مفتاح الإدارة','ADMIN_DASHBOARD_KEY')]:
            service_rows.append([e(label),'<span class="admin-status-ok">مُعدّ</span>' if os.getenv(key,'').strip() else '<span class="admin-status-off">غير مُعدّ</span>'])
        service_rows.append(['حالة تيليجرام داخل التطبيق',e(A._TG_CONNECTION_STATE)])
        body=f'''<section class="admin-dashboard">
            <header class="admin-dashboard-head"><div><span class="eyebrow">مركز التحكم</span><h1>إدارة صيدة 🛠️</h1><p>كل أدوات الإدارة مرتبة حسب المهمة — اختار القسم اللي تبي تديره.</p></div>
            <form method="post" action="/admin/logout"><button class="btn-outline">تسجيل خروج الإدارة</button></form></header>
            <nav class="admin-launchpad" aria-label="أقسام لوحة الإدارة">
                <button type="button" class="admin-launch-card active" data-admin-open="overview"><span>📊</span><b>نظرة عامة</b><small>أرقام الموقع</small></button>
                <button type="button" class="admin-launch-card" data-admin-open="market"><span>🛍️</span><b>سوق المستعمل</b><small>الإعلانات والتوثيق</small></button>
                <button type="button" class="admin-launch-card" data-admin-open="reports"><span>🚩</span><b>البلاغات</b><small>{len(reports)} بلاغ مفتوح</small></button>
                <button type="button" class="admin-launch-card" data-admin-open="users"><span>👥</span><b>المستخدمون</b><small>بحث وحظر ومراسلة</small></button>
                <button type="button" class="admin-launch-card" data-admin-open="devices"><span>📱</span><b>الزوار والأجهزة</b><small>{len(device_sessions)} جهاز مسجل</small></button>
                <button type="button" class="admin-launch-card" data-admin-open="support"><span>💬</span><b>رسائل الدعم</b><small>{sum(int(x.get('admin_unread') or 0) for x in support_threads)} رسالة جديدة</small></button>
                <button type="button" class="admin-launch-card" data-admin-open="monitor"><span>📡</span><b>المراقبة والأسعار</b><small>المتاجر والفحوصات</small></button>
                <button type="button" class="admin-launch-card" data-admin-open="feedback"><span>💬</span><b>آراء المستخدمين</b><small>الاقتراحات والملاحظات</small></button>
                <button type="button" class="admin-launch-card" data-admin-open="services"><span>⚙️</span><b>حالة الخدمات</b><small>الاتصالات والإعدادات</small></button>
            </nav>
            <section class="admin-tab-panel active" data-admin-panel="overview"><div class="admin-panel-heading"><h2>📊 نظرة عامة</h2><p>ملخص سريع لحالة صيدة.</p></div><div class="admin-stat-grid">{stat_html}</div>
                <div class="admin-quick-links"><a href="/messages">💬 محادثات السوق</a><a href="/offers">🤝 عروض الأسعار</a><a href="/notifications">🔔 مركز الإشعارات</a><a href="/used">🛍️ سوق المستعمل</a></div></section>
            <section class="admin-tab-panel" data-admin-panel="market" hidden><div class="admin-panel-heading"><h2>🛍️ إدارة سوق المستعمل</h2><p>راجع الإعلانات وطلبات توثيق البائعين وسجل القرارات.</p></div>{admin_used_market_panel()}</section>
            <section class="admin-tab-panel" data-admin-panel="reports" hidden><div class="admin-panel-heading"><h2>🚩 البلاغات المفتوحة</h2><p>راجع البلاغ وافتح الإعلان قبل إغلاقه.</p></div>{table(['الإعلان والمبلّغ','سبب البلاغ','التاريخ','الإجراء'],report_rows) if report_rows else '<p class="muted">لا توجد بلاغات مفتوحة.</p>'}</section>
            <section class="admin-tab-panel" data-admin-panel="users" hidden><div class="admin-panel-heading"><h2>👥 إدارة المستخدمين</h2><p>ابحث عن حساب وافتح ملفه العام لمراجعة إعلاناته.</p></div>
                <form class="admin-user-search" method="get" action="/admin"><input name="user_q" value="{e(user_q)}" maxlength="80" placeholder="ابحث بالاسم أو البريد الإلكتروني"><button class="btn-primary">بحث</button><a class="btn-outline" href="/admin">مسح</a></form>
                 {table(['رقم الحساب','الاسم','البريد الإلكتروني','آخر جهاز ونظام','الحالة','الإجراءات'],user_rows) if user_rows else '<p class="muted">لا توجد حسابات مطابقة.</p>'}</section>
             <section class="admin-tab-panel" data-admin-panel="devices" hidden><div class="admin-panel-heading"><h2>📱 الزوار والأجهزة</h2><p>نوع الجهاز ونظام التشغيل والمتصفح، وهل الزيارة من التطبيق المثبت أو المتصفح، مع عدد الصفحات وآخر نشاط. لا يتم حفظ عنوان IP.</p></div>{device_html}</section>
            <section class="admin-tab-panel" data-admin-panel="support" hidden><div class="admin-panel-heading"><h2>💬 رسائل الدعم الخاصة</h2><p>محادثات مباشرة بين الإدارة والمستخدمين.</p></div>{table(['المستخدم','آخر رسالة','آخر نشاط','المحادثة','رسائل جديدة'],support_rows) if support_rows else '<p class="muted">لا توجد محادثات دعم حتى الآن.</p>'}</section>
            <section class="admin-tab-panel" data-admin-panel="monitor" hidden><div class="admin-panel-heading"><h2>📡 المراقبة والأسعار</h2><p>متابعة عمليات الفحص والمتاجر التي تحتاج مراجعة.</p></div>{monitor_html}</section>
            <section class="admin-tab-panel" data-admin-panel="feedback" hidden><div class="admin-panel-heading"><h2>💬 آراء المستخدمين</h2><p>اقتراحات وملاحظات العملاء.</p></div>{feedback_html}</section>
            <section class="admin-tab-panel" data-admin-panel="services" hidden><div class="admin-panel-heading"><h2>⚙️ حالة الخدمات</h2><p>حالة وجود إعدادات التشغيل فقط، من دون عرض أي مفاتيح سرية.</p></div>{table(['الخدمة','الحالة'],service_rows)}<p class="admin-note">تعديل مفاتيح الخدمات يتم من إعدادات Render Environment، وليس من هذه الصفحة.</p></section>
        </section>'''
        script='''<script>(()=>{
        const tabs=[...document.querySelectorAll('[data-admin-open]')],panels=[...document.querySelectorAll('[data-admin-panel]')];
        function open(name){tabs.forEach(x=>x.classList.toggle('active',x.dataset.adminOpen===name));panels.forEach(p=>{const active=p.dataset.adminPanel===name;p.hidden=!active;p.classList.toggle('active',active)})}
        tabs.forEach(b=>b.onclick=()=>open(b.dataset.adminOpen));if(new URLSearchParams(location.search).has('user_q'))open('users');
        document.querySelectorAll('[data-admin-review-form]').forEach(form=>{
            form.querySelectorAll('button[name="state"]').forEach(button=>button.addEventListener('click',()=>{form.dataset.pendingState=button.value}));
            form.addEventListener('submit',async ev=>{
                ev.preventDefault();const state=(ev.submitter&&ev.submitter.value)||form.dataset.pendingState||'';let status=form.querySelector('.admin-action-status');
                if(!state)return;if(!status){status=document.createElement('span');status.className='admin-action-status';status.setAttribute('role','status');form.append(status)}
                const buttons=[...form.querySelectorAll('button')];buttons.forEach(b=>b.disabled=true);status.textContent='جارٍ حفظ القرار...';
                const payload=new FormData(form);payload.set('state',state);
                try{const response=await fetch(form.action,{method:'POST',body:payload,credentials:'same-origin',headers:{'Accept':'application/json','X-Requested-With':'XMLHttpRequest'},cache:'no-store'});let data={};try{data=await response.json()}catch{}
                    if(!response.ok||!data.ok)throw Error(data.error||'تعذر حفظ القرار');
                    status.textContent=form.action.includes('/listing-edit/')?(state==='approved'?'✓ تم اعتماد التعديل':'✓ تم رفض التعديل'):form.action.includes('/verify/')?(state==='approved'?'✓ تم اعتماد الحساب':'✓ تم رفض التوثيق'):(state==='approved'?'✓ تم نشر الإعلان':'✓ تم رفض الإعلان');status.classList.add('is-success');
                    const row=form.closest('tr');if(row){row.classList.add('admin-row-reviewed');row.style.opacity='.62';row.style.transition='opacity .25s ease';if(row.cells[1])row.cells[1].textContent=state==='approved'?'تم الاعتماد':'مرفوض'}
                    buttons.forEach(b=>b.remove());
                    const kpis=[...document.querySelectorAll('.admin-review-kpis strong,.admin-kpi strong')];const index=form.action.includes('/verify/')?1:form.action.includes('/listing-edit/')?2:0;const count=kpis[index];if(count&&count.textContent.trim()!=='0')count.textContent=String(Math.max(0,Number(count.textContent)-1));
                }catch(error){status.textContent=error.message;buttons.forEach(b=>b.disabled=false)}
            });
        });
        document.querySelectorAll('[data-user-ban]').forEach(b=>b.onclick=async()=>{const was=b.dataset.banned==='1';let reason='';if(!was){const entered=prompt('اكتب سبب الحظر (اختياري):','مخالفة شروط الاستخدام');if(entered===null)return;reason=entered;}if(!confirm(was?'تأكيد إلغاء حظر هذا الحساب؟':'تأكيد حظر هذا الحساب؟'))return;b.disabled=true;try{const r=await fetch('/admin/v63/users/'+b.dataset.userBan+'/ban',{method:'POST',headers:{'Content-Type':'application/json','X-Requested-With':'XMLHttpRequest'},body:JSON.stringify({banned:!was,reason})});const d=await r.json();if(!r.ok||!d.ok)throw Error(d.error||'تعذر تنفيذ الإجراء');b.dataset.banned=was?'0':'1';b.textContent=was?'حظر':'إلغاء الحظر';const row=b.closest('tr');if(row&&row.cells[3])row.cells[3].innerHTML=was?'<span class="admin-status-ok">نشط</span>':'<span class="admin-status-off">محظور</span>';}catch(e){alert(e.message)}finally{b.disabled=false}});
        document.querySelectorAll('[data-report]').forEach(b=>b.onclick=async()=>{b.disabled=true;try{let r=await fetch('/admin/reports/'+b.dataset.report+'/close',{method:'POST',headers:{'X-Requested-With':'XMLHttpRequest'}});if(r.ok)location.reload();else b.disabled=false}catch{b.disabled=false}});
        })();</script>'''
        result=page(request,'لوحة الإدارة',body,'admin',script)
        result.headers['Cache-Control']='no-store'
        return result

    @app.post('/admin/reports/{rid}/close')
    def report_close(rid:str,request:Request):
        if not admin_ok(request) or not same_origin(request):return error('طلب غير مسموح',403)
        with database() as (conn,cur):
            sql(conn,cur,"UPDATE seeda_used_reports SET state='closed' WHERE id=?",(rid,))
            if cur.rowcount:
                seeda_v5.audit(conn,cur,'report_closed',rid)
            conn.commit()
        return {'ok':True}


def used_edit_control(listing_id, user, owner, row):
    if not user or not owner or row.get('is_sold') or row.get('status') != 'approved':
        return ''
    latest = None
    try:
        with database() as (db,c):
            sql(db,c,'SELECT state,admin_note,created_at FROM v63_listing_edits WHERE listing_id=? AND user_id=? ORDER BY created_at DESC LIMIT 1',(listing_id,int(user['id'])))
            latest=c.fetchone()
    except Exception:
        latest=None
    status_html=''
    if latest and latest.get('state')=='pending':
        status_html='<p class="edit-request-status pending">⏳ طلب تعديلك وصل للإدارة وينتظر المراجعة.</p>'
    elif latest and latest.get('state')=='approved':
        status_html='<p class="edit-request-status approved">✓ آخر طلب تعديل تم اعتماده.</p>'
    elif latest and latest.get('state')=='rejected':
        status_html='<p class="edit-request-status rejected">لم يتم اعتماد آخر تعديل. '+e(latest.get('admin_note') or '')+'</p>'
    category_opts=''.join(f'<option value="{e(x)}" {"selected" if x==row.get("category") else ""}>{e(x)}</option>' for x in A.USED_CATEGORIES)
    condition_opts=''.join(f'<option value="{e(k)}" {"selected" if k==row.get("condition") else ""}>{e(v)}</option>' for k,v in A.USED_CONDITIONS.items())
    area_opts=''.join(f'<option value="{e(x)}" {"selected" if x==row.get("area") else ""}>{e(x)}</option>' for x in A.BAHRAIN_AREAS)
    pending=bool(latest and latest.get('state')=='pending')
    block=f'''<section class="used-edit-request-card"><details><summary>✏️ تعديل بيانات الإعلان</summary>
      <p class="muted">التعديلات ما تظهر للناس إلا بعد مراجعة الإدارة والموافقة عليها.</p>{status_html}
      <form id="usedEditRequestForm" class="used-edit-request-form" data-listing="{int(listing_id)}">
        <label>عنوان الإعلان</label><input name="title" maxlength="120" minlength="5" required value="{e(row.get('title'))}">
        <label>الوصف</label><textarea name="description" maxlength="2000" minlength="10" rows="4" required>{e(row.get('description'))}</textarea>
        <label>القسم</label><select name="category">{category_opts}</select>
        <label>حالة المنتج</label><select name="condition">{condition_opts}</select>
        <label>المنطقة</label><select name="area">{area_opts}</select>
        <label>السعر بالدينار البحريني</label><input name="price" type="number" min="0.001" max="1000000" step="0.001" required value="{float(row.get('price') or 0):.3f}">
        <label>رقم واتساب</label><input name="whatsapp" maxlength="20" value="{e(row.get('whatsapp') or '')}">
        <label>اسم مستخدم تيليجرام</label><input name="telegram" maxlength="40" value="{e(row.get('telegram') or '')}">
        <label>صور جديدة (اختياري — استبدال الصور الحالية، حتى 4 صور)</label><input type="file" name="photos" accept="image/*" multiple>
        <div class="used-edit-checks"><label><input type="checkbox" name="remove_photos"> حذف الصور الحالية</label><label><input type="checkbox" name="negotiable" {'checked' if row.get('negotiable') else ''}> قابل للتفاوض</label><label><input type="checkbox" name="has_box" {'checked' if row.get('has_box') else ''}> بالكرتون</label><label><input type="checkbox" name="has_warranty" {'checked' if row.get('has_warranty') else ''}> عليه ضمان</label></div>
        <button class="btn-primary" type="submit" {'disabled' if pending else ''}>إرسال طلب التعديل للإدارة</button><span id="usedEditRequestStatus" role="status"></span>
      </form></details></section>'''
    script=f'''<script>(()=>{{const f=document.getElementById('usedEditRequestForm');if(!f)return;f.onsubmit=async ev=>{{ev.preventDefault();const b=f.querySelector('button'),out=document.getElementById('usedEditRequestStatus');if(b.disabled)return;const d=new FormData(f);for(const k of ['negotiable','has_box','has_warranty','remove_photos'])if(f.querySelector('[name="'+k+'"]')?.checked)d.set(k,'1');b.disabled=true;out.textContent='جاري إرسال طلبك...';try{{const r=await fetch('/api/v63/used/{int(listing_id)}/edit-request',{{method:'POST',body:d}});const x=await r.json();if(!r.ok||!x.ok)throw Error(x.error||'تعذر إرسال الطلب');out.textContent='✓ وصل طلب التعديل للإدارة';setTimeout(()=>location.reload(),650)}}catch(e){{out.textContent=e.message;b.disabled=false}}}}}})();</script>'''
    return block+script


def used_controls(listing_id, user, owner, row):
    if not user or owner or row.get('status')!='approved' or row.get('is_sold') or not row.get('negotiable'):
        return ''
    form = f'''<section class="used-offer-panel"><div><span class="eyebrow">تفاوض بأمان</span><h3>قدّم عرضك للبائع 🤝</h3><p>العرض يظهر للطرفين داخل المحادثة.</p></div><input id="usedOfferAmount" type="number" min="0.001" step="0.001" placeholder="عرضك بالدينار"><input id="usedOfferNote" maxlength="300" placeholder="ملاحظة اختيارية"><button type="button" class="btn-primary" id="usedOfferBtn">إرسال عرض السعر</button><a href="/offers" class="muted">عرض كل عروضك</a><p id="usedActionResult" role="status"></p></section>'''
    script = '''<script>async function usedOfferAction(){let msg=document.getElementById('usedActionResult');let amount=document.getElementById('usedOfferAmount').value;try{let r=await fetch('/api/used/LISTING/offer',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({amount,note:document.getElementById('usedOfferNote').value})});let d=await r.json();if(!r.ok)throw Error(d.error||'تعذر إرسال العرض');msg.textContent='تم إرسال العرض وفتح المحادثة مع البائع.';setTimeout(()=>location.href='/messages/'+d.thread_id,500)}catch(e){msg.textContent=e.message}}document.getElementById('usedOfferBtn').onclick=usedOfferAction;</script>'''.replace('LISTING',str(int(listing_id)))
    return form+script


def used_report_control(listing_id, user, owner, row):
    if not user or owner or row.get('status')!='approved' or row.get('is_sold'):
        return ''
    block = f'''<div class="used-report-footnote"><details><summary>الإبلاغ عن البائع أو الإعلان</summary>
        <p>استخدم البلاغ عند وجود معلومات مضللة أو سلوك مخالف.</p>
        <textarea id="usedReportReason" maxlength="500" placeholder="اكتب سبب البلاغ باختصار"></textarea>
        <button type="button" class="btn-outline" id="usedReportBtn">إرسال البلاغ</button>
        <span id="usedReportResult" role="status"></span></details></div>'''
    script = '''<script>(()=>{const b=document.getElementById('usedReportBtn');if(!b)return;b.onclick=async()=>{const msg=document.getElementById('usedReportResult'),reason=document.getElementById('usedReportReason').value.trim();if(!reason){msg.textContent='اكتب سبب البلاغ أولاً.';return}b.disabled=true;try{const r=await fetch('/api/used/LISTING/report',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({reason})});const d=await r.json();if(!r.ok)throw Error(d.error||'تعذر إرسال البلاغ');msg.textContent='وصل البلاغ للإدارة، شكراً لتنبيهنا.'}catch(e){msg.textContent=e.message}finally{b.disabled=false}}})();</script>'''.replace('LISTING',str(int(listing_id)))
    return block+script


seeda_ui.CSS += r"""
<style id="seeda-v63-admin-support-edit">
.admin-edit-photo-preview{display:flex;gap:6px;flex-wrap:wrap;margin-top:6px}.admin-edit-photo-preview img{width:54px;height:54px;object-fit:cover;border-radius:8px;border:1px solid var(--border-color)}.admin-user-actions{display:flex;gap:5px;flex-wrap:wrap}.admin-user-actions>*{font-size:.72rem!important;padding:6px 8px!important}
.support-chat-page{max-width:980px;margin:12px auto 36px}.support-chat-box{background:var(--bg-card);border:1px solid var(--border-color);border-radius:20px;overflow:hidden;box-shadow:var(--shadow-card)}.support-chat-box .wa-chat-log{height:min(62vh,620px);min-height:300px}.support-chat-box .wa-chat-compose{border-top:1px solid var(--border-color)}
.used-edit-request-card{margin-top:18px;padding:15px;border:1px solid var(--border-color);border-radius:16px;background:var(--bg-card)}.used-edit-request-card summary{cursor:pointer;font-weight:900;color:var(--bh-red-bright)}.used-edit-request-form{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:9px;margin-top:14px}.used-edit-request-form label{font-size:.8rem;font-weight:800}.used-edit-request-form input:not([type=checkbox]),.used-edit-request-form textarea,.used-edit-request-form select{width:100%;min-width:0;padding:9px 11px;border:1px solid var(--border-color);border-radius:10px;background:var(--bg-input);color:var(--text-primary);font:inherit}.used-edit-request-form textarea,.used-edit-request-form label:has(+textarea),.used-edit-request-form button,.used-edit-request-form span,.used-edit-checks{grid-column:1/-1}.used-edit-checks{display:flex;gap:14px;flex-wrap:wrap}.used-edit-checks label{display:flex;gap:6px;align-items:center}.edit-request-status{padding:9px 12px;border-radius:10px;font-size:.82rem;font-weight:800}.edit-request-status.pending{background:#f59e0b18;color:#f59e0b}.edit-request-status.approved{background:#10b98118;color:#10b981}.edit-request-status.rejected{background:#ef444418;color:#ef4444}
@media(max-width:640px){.used-edit-request-form{grid-template-columns:1fr}.used-edit-request-form>*{grid-column:1!important}.support-chat-page{margin-inline:0}.support-chat-box .wa-chat-log{height:58vh}}
</style>
"""
