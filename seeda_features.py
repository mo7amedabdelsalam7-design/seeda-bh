"""Seeda v4 additive services. No secrets or new Python dependencies."""
import html
import sys
import seeda_chat
import hmac
import json
import logging
import math
import os
import re
import secrets
import time
import threading
from collections import deque
from datetime import datetime, timezone
from contextlib import contextmanager
from urllib.parse import quote, urlsplit
from xml.sax.saxutils import escape as xml_escape

from fastapi import Request, Form
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

A = None
LOG = logging.getLogger('seeda.features')
PUBLIC_BASE = os.getenv('SEEDA_PUBLIC_URL', 'https://seeda-bh.onrender.com').strip().rstrip('/') or 'https://seeda-bh.onrender.com'
RELEASE = '4.3'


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
    for stmt in ['CREATE INDEX IF NOT EXISTS idx_seeda_notices_user ON seeda_notifications(user_id,created_at)',
                 'CREATE INDEX IF NOT EXISTS idx_seeda_outbox ON seeda_notifications(delivery_state,next_attempt_at)',
                 'CREATE INDEX IF NOT EXISTS idx_seeda_offers_seller ON seeda_used_offers(seller_id,created_at)',
                 'CREATE INDEX IF NOT EXISTS idx_seeda_offers_buyer ON seeda_used_offers(buyer_id,created_at)']:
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
    value = str(value).lower().translate(str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫أإآىة','01234567890123456789.ااايه'))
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
            for accessory in ('case for','phone case','screen protector','laptop sleeve','كفر','جراب','حماية شاشة'):
                conditions.append('LOWER(name) NOT LIKE ?');params.append('%'+accessory+'%')
        sql(conn,cur,'SELECT sku,store,name,current_price,image_url,product_url,updated_at FROM products WHERE '+' AND '.join(conditions)+' ORDER BY current_price ASC LIMIT ?',(*params, min(60,max(1,int(limit)))))
        rows=cur.fetchall()
    for row in rows:
        row['store_label']=A.STORE_META.get(row.get('store'),{}).get('label',row.get('store'))
        row['age_hours']=catalog_age(row.get('updated_at'))
    return words,budget,rows


def ai_enabled():
    return bool(os.getenv('SEEDA_AI_API_KEY','').strip() and os.getenv('SEEDA_AI_MODEL','').strip())


def ai_query(question):
    """Optional paid AI: only rewrite search terms. Prices always come from the catalog."""
    fallback,budget=assistant_search(question)
    if not ai_enabled(): return fallback,budget,False
    try:
        r=A.requests.post('https://api.openai.com/v1/responses', headers={'Authorization':'Bearer '+os.environ['SEEDA_AI_API_KEY']}, json={'model':os.environ['SEEDA_AI_MODEL'],'instructions':'Rewrite the shopping request into concise product search keywords for a Bahrain retail catalog. Include only model, brand, product type and explicit variant terms. Translate common Arabic product words into English if helpful. Do not return prices, URLs, personal data, markdown or explanations. Return at most eight words.','input':str(question)[:300],'max_output_tokens':160,'store':False},timeout=15)
        if not r.ok:return fallback,budget,False
        raw=' '.join(str(c.get('text') or '') for item in r.json().get('output',[]) if item.get('type')=='message' for c in item.get('content',[]) if c.get('type')=='output_text')
        query=' '.join(re.findall(r'[\w]+',raw)[:8])[:160]
        return (query,budget,True) if query else (fallback,budget,False)
    except Exception:
        LOG.warning('Optional AI query rewrite unavailable')
        return fallback,budget,False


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
            A.send_target_telegram_alert(chat,'تم حفظ إعداد التنبيه.' if found else 'المنتج غير موجود في حسابك.')
            return True
        if text.startswith('/compare '):
            matches = search_catalog(text[9:].strip(),limit=5)
            msg = '\n'.join(f'{e(x["name"][:80])} — {float(x["current_price"]):.3f} BHD ({e(x["store_label"])})' for x in matches)
            A.send_target_telegram_alert(chat,(msg or 'لا توجد نتائج مطابقة')+'\nقارن المواصفات وتاريخ القراءة قبل الشراء. '+e(PUBLIC_BASE+'/compare'))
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


def catalog_cards(rows):
    out=[]
    for x in rows:
        pic=safe_url(x.get('image_url')) or '/favicon.svg'
        sku=quote(str(x['sku']),safe='')
        out.append(f'''<article class="deal-card"><div class="deal-thumb"><img loading="lazy" src="{e(pic)}" alt="{e(x['name'])}" referrerpolicy="no-referrer" onerror="this.onerror=null;this.src='/favicon.svg'"></div><div class="deal-body"><h3 class="deal-title">{e(x['name'])}</h3><p class="deal-cat">{e(x['store_label'])} • آخر قراءة منذ {e(str(x['age_hours'])+' ساعة' if x['age_hours'] is not None else 'وقت غير متاح')}</p><p class="price-now">{float(x['current_price']):.3f} BHD</p><a class="btn-outline" href="/product/{sku}">التفاصيل وتاريخ السعر</a></div></article>''')
    return '<div class="products-grid">'+''.join(out)+'</div>' if out else '<p>لا توجد نتائج. جرّب اسم الموديل بالإنجليزية أو كلمات أقل.</p>'


def seo_head(active_nav, page_title):
    paths={'home':'/','deals':'/deals','stores':'/stores','categories':'/categories','coupons':'/coupons','compare':'/compare','assistant':'/assistant'}
    canon = '<link rel="canonical" href="'+e(PUBLIC_BASE+paths[active_nav])+'">' if active_nav in paths else ''
    # Used details and product detail set their own canonical at the route.
    robots = '<meta name="robots" content="noindex,nofollow">' if active_nav in {'targets','wishlist','notifications','admin','offers','my-used','login','register'} else ''
    desc = e(str(page_title)+' — صيدة البحرين لمقارنة العروض ومراقبة تاريخ الأسعار بالدينار البحريني.')
    return f'<meta name="description" content="{desc}"><meta property="og:title" content="{e(page_title)} | صيدة"><meta property="og:description" content="{desc}"><meta name="theme-color" content="#CE1126"><link rel="manifest" href="/manifest.webmanifest"><link rel="apple-touch-icon" href="/pwa-icon/192.png">{canon}{robots}'


PWA_SCRIPT = '''<script>if ('serviceWorker' in navigator) navigator.serviceWorker.register('/service-worker.js').catch(()=>{});let seedaInstall=null;window.addEventListener('beforeinstallprompt',ev=>{ev.preventDefault();seedaInstall=ev;let b=document.getElementById('seedaInstall');if(b)b.hidden=false;});window.addEventListener('DOMContentLoaded',()=>{let b=document.getElementById('seedaInstall');if(b)b.addEventListener('click',async()=>{if(seedaInstall){await seedaInstall.prompt();seedaInstall=null;b.hidden=true;}});});</script>'''


def install(app, module):
    global A
    A=module
    seeda_chat.install(app, sys.modules[__name__])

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
                if not update_rule(conn,cur,uid,target_id,settings,active): return error('المنتج غير موجود',404)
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
            if not t:return error('المنتج غير موجود في حسابك',404)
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
        for r in rows:
            link=safe_url(r.get('link')) or (r['link'] if str(r.get('link') or '').startswith('/offers') else '')
            cards.append('<section class="hero-showcase" style="margin:12px 0"><strong>'+('🔴 ' if r['read_at'] is None else '')+e(r['title'])+'</strong><p style="white-space:pre-line">'+e(r['body'])+'</p><small>'+e(A.format_time_ago(r['created_at']))+'</small>'+ (f'<a class="btn-outline" href="{e(link)}">عرض التفاصيل</a>' if link else '')+'</section>')
        return private_page(request,'الإشعارات','<h1>مركز الإشعارات</h1><button class="btn-outline" id="readAll">تحديد الكل كمقروء</button>'+(''.join(cards) or '<p>لا توجد إشعارات بعد.</p>'),'notifications','''<script>document.getElementById('readAll').onclick=async()=>{let r=await fetch('/api/notifications/read',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});if(r.ok)location.reload();};</script>''')

    @app.get('/compare',response_class=HTMLResponse)
    def compare_page(request:Request,q:str='',budget:str=''):
        q=q[:160]; rows=[]; msg=''
        try:
            max_price=number(budget)
            if q.strip(): rows=search_catalog(q,max_price)
        except ValueError as exc: msg=e(exc)
        body=f'''<section class="hero-showcase" style="margin-bottom:20px"><h1>مقارنة أسعار المتاجر</h1><p>نتائج من كتالوج صيدة، مرتبة بالسعر. تأكد من تطابق السعة والموديل والضمان قبل الشراء؛ السعر قد يكون غير محدث.</p><form method="get" action="/compare" style="display:flex;gap:8px;flex-wrap:wrap"><input name="q" maxlength="160" value="{e(q)}" placeholder="اسم أو رقم الموديل" required><input name="budget" type="number" min="0.001" step="0.001" value="{e(budget)}" placeholder="حد السعر BHD"><button class="btn-primary">قارن الأسعار</button></form><p>{msg}</p></section>'''
        return page(request,'مقارنة الأسعار',body+(catalog_cards(rows) if q else ''),'compare')

    @app.get('/api/compare')
    def compare_api(q:str='',budget:float|None=None):
        try: return {'ok':True,'items':search_catalog(q[:160],number(budget)),'match_type':'keyword_candidates'}
        except ValueError as exc:return error(str(exc))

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
            if not t: return error('المنتج غير موجود',404)
            sql(conn,cur,"SELECT price,checked_at FROM watched_price_logs WHERE target_id=? AND user_id=? AND source_kind='target' AND currency=? ORDER BY checked_at DESC LIMIT 90",(target_id,uid,t['currency']))
            rows=cur.fetchall()[::-1]
        return {'ok':True,'history':rows,'currency':t['currency'],'analysis':score_history([r['price'] for r in rows],t['current_price'])}

    @app.get('/product/{sku}',response_class=HTMLResponse)
    def product_page(sku:str,request:Request):
        with database() as (conn,cur):
            sql(conn,cur,'SELECT * FROM products WHERE sku=?',(sku,)); r=cur.fetchone()
            if not r: return HTMLResponse('المنتج غير موجود',404)
            sql(conn,cur,'SELECT price,recorded_at FROM price_history WHERE sku=? ORDER BY recorded_at DESC LIMIT 90',(sku,)); h=cur.fetchall()[::-1]
        analysis=score_history([x['price'] for x in h],r.get('current_price'))
        title=str(r['name']); url=safe_url(r.get('product_url')); img=safe_url(r.get('image_url')) or '/favicon.svg'
        score='بيانات غير كافية' if analysis['score'] is None else f'{analysis["score"]}/100 — {analysis["label"]}'
        lines=[[e(time.strftime('%Y-%m-%d %H:%M',time.gmtime(float(x['recorded_at'])))),f'{float(x["price"]):.3f} BHD'] for x in h[-30:][::-1]]
        body=f'''<section class="hero-box"><div><h1>{e(title)}</h1><p>{e(A.STORE_META.get(r.get('store'),{}).get('label',r.get('store')))}</p><h2>{float(r['current_price']):.3f} BHD</h2><p>آخر قراءة: {e(A.format_time_ago(r.get('updated_at')))}</p><p>مؤشر الصيدة: {e(score)}</p><p>يعتمد على القراءات التاريخية وليس ضماناً للسعر الحالي.</p>{f'<a class="btn-primary" href="{e(url)}" rel="noopener" target="_blank">فتح المنتج</a>' if url else ''}<a class="btn-outline" href="/compare?q={quote(title[:160])}">قارن</a><a class="btn-outline" href="/targets?url={quote(url,safe='')}">راقب السعر</a></div><img src="{e(img)}" alt="{e(title)}" style="max-height:280px;max-width:100%;object-fit:contain"></section><section class="hero-showcase"><h2>تاريخ الأسعار (UTC)</h2>{table(['التاريخ','السعر'],lines)}</section>'''
        markup=A.render_layout(title,'product',body,user=A.get_current_user(request))
        schema={'@context':'https://schema.org','@type':'Product','name':title,'sku':sku,'url':PUBLIC_BASE+'/product/'+quote(sku,safe='')}
        if img.startswith('http'): schema['image']=img
        # No unverified current offers in structured data.
        ld=json.dumps(schema,ensure_ascii=False).replace('<','\\u003c')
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
        js=r"""const CACHE='seeda-v43-public';const OFFLINE='/offline';self.addEventListener('install',e=>e.waitUntil(caches.open(CACHE).then(c=>c.add(OFFLINE)).then(()=>self.skipWaiting())));self.addEventListener('activate',e=>e.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k.startsWith('seeda-')&&k!==CACHE).map(k=>caches.delete(k)))).then(()=>self.clients.claim())));self.addEventListener('fetch',e=>{if(e.request.method==='GET'&&e.request.mode==='navigate'&&new URL(e.request.url).origin===self.location.origin&&!/^\/(?:robots\.txt|sitemap[^/]*(?:\/.*)?\.xml|sitemap\.xml|api\/|health|seo-check)/.test(new URL(e.request.url).pathname))e.respondWith(fetch(e.request).catch(()=>caches.match(OFFLINE)));});"""
        return Response(js,media_type='application/javascript',headers={'Cache-Control':'no-cache','Service-Worker-Allowed':'/'})

    @app.get('/offline',include_in_schema=False)
    def offline():
        return HTMLResponse('<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><meta name="robots" content="noindex"><body style="font-family:sans-serif;background:#151D2E;color:white;padding:32px"><h1>صيدة — لا يوجد اتصال</h1><p>اتصل بالإنترنت لعرض الأسعار المحدثة.</p><a style="color:white" href="/">إعادة المحاولة</a></body></html>')

    @app.get('/seo-check',response_class=HTMLResponse,include_in_schema=False)
    def seo_check(request:Request):
        return HTMLResponse("<!doctype html><html lang='ar' dir='rtl'><meta charset='utf-8'><meta name='robots' content='noindex'><h1>فحص مسارات صيدة — V4.3</h1><p>النتائج التالية تقيس استجابة الخادم، وليست تأكيداً للأرشفة في جوجل.</p><ul id='out'></ul><script>for(const path of ['/robots.txt','/sitemap.xml','/sitemap-public.xml']){const li=document.createElement('li');document.getElementById('out').append(li);li.textContent=path+' ...';fetch(path,{cache:'no-store'}).then(async r=>{const body=await r.text();const valid=path.endsWith('.txt')?body.includes('User-agent:'):!new DOMParser().parseFromString(body,'application/xml').querySelector('parsererror')&&/sitemapindex|urlset/.test(body);li.textContent=path+' — HTTP '+r.status+' — '+(r.ok&&valid?'صحيح':'استجابة غير متوقعة');}).catch(()=>li.textContent=path+' — تعذر الاتصال');}</script></html>",headers={'Cache-Control':'no-store'})

    @app.api_route('/robots.txt',methods=['GET','HEAD'],include_in_schema=False)
    def robots():
        return Response('User-agent: *\nDisallow: /api/\nDisallow: /admin\nDisallow: /targets\nDisallow: /wishlist\nDisallow: /notifications\nDisallow: /offers\nDisallow: /my-used\nDisallow: /auth/\nDisallow: /login\nDisallow: /logout\nDisallow: /register\nSitemap: '+PUBLIC_BASE+'/sitemap.xml\n',media_type='text/plain')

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
        return sitemap_urls(['/','/deals','/stores','/categories','/coupons','/used','/compare','/assistant']+['/used/'+str(x['id']) for x in ids])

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
            sql(conn,cur,'INSERT INTO seeda_used_offers(id,listing_id,buyer_id,seller_id,amount,note,created_at) VALUES (?,?,?,?,?,?,?)',(oid,listing_id,uid,r['user_id'],amount,note,time.time()))
            notice(conn,cur,r['user_id'],'used_offer','عرض سعر جديد',f'{r["title"]}\n{amount:.3f} BHD','/offers')
            conn.commit()
        return {'ok':True}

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
        return private_page(request,'عروض المستعمل','<h1>عروض الأسعار</h1><p>القبول مبدئي فقط؛ صيدة لا تنفذ الدفع أو التسليم.</p>'+(''.join(cards) or '<p>لا توجد عروض بعد.</p>'),'offers',script)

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
            notice(conn,cur,r['buyer_id'],'used_offer','تم تحديث عرضك','تم قبول العرض مبدئياً' if state=='accepted' else 'تم رفض العرض','/offers');conn.commit()
        return {'ok':True}

    def admin_ok(request):
        key=os.getenv('ADMIN_DASHBOARD_KEY','').strip()
        stamp=request.session.get('seeda_admin_at',0)
        # Login proof bound to the current admin key; changing key revokes access.
        proof=request.session.get('seeda_admin_proof','')
        return bool(key and stamp and time.time()-float(stamp)<3600 and hmac.compare_digest(str(proof),hmac.new(key.encode(),str(stamp).encode(),'sha256').hexdigest()))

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
            r=page(request,'دخول الإدارة','<section class="hero-showcase"><h1>لوحة إدارة صيدة</h1><form action="/admin/login" method="post"><input type="password" name="key" required autocomplete="current-password" placeholder="مفتاح الإدارة"><button class="btn-primary">دخول</button></form></section>','admin');r.headers['Cache-Control']='no-store';return r
        with database() as (conn,cur):
            stats=[]
            for label,stmt in [('المستخدمون','SELECT COUNT(*) AS n FROM users'),('المنتجات','SELECT COUNT(*) AS n FROM products'),('الاستهداف النشط','SELECT COUNT(*) AS n FROM watched_targets WHERE is_active=1'),('ربط تيليجرام','SELECT COUNT(*) AS n FROM user_telegram_links'),('تنبيهات قيد الإرسال',"SELECT COUNT(*) AS n FROM seeda_notifications WHERE delivery_state='pending'"),('بلاغات مفتوحة',"SELECT COUNT(*) AS n FROM seeda_used_reports WHERE state='open'")]:
                cur.execute(stmt);stats.append((label,cur.fetchone()['n']))
            cur.execute("SELECT COALESCE(store_name,'غير معروف') AS store,COUNT(*) AS n,SUM(CASE WHEN last_status IN ('ok','catalog') THEN 1 ELSE 0 END) AS good,MAX(last_checked_at) AS latest FROM watched_targets WHERE is_active=1 GROUP BY store_name ORDER BY n DESC"); stores=cur.fetchall()
            cur.execute("SELECT store_name,last_status,last_checked_at FROM watched_targets WHERE last_status NOT IN ('ok','catalog') ORDER BY last_checked_at DESC LIMIT 40"); failures=cur.fetchall()
            cur.execute('SELECT * FROM seeda_monitor_health'); health=cur.fetchall()
            cur.execute("SELECT id,listing_id,reason FROM seeda_used_reports WHERE state='open' ORDER BY created_at DESC LIMIT 50"); reports=cur.fetchall()
        stat_html=''.join(f'<div class="stat-item"><strong>{n}</strong><span>{e(label)}</span></div>' for label,n in stats)
        report_rows=[[f'<a href="/used/{r["listing_id"]}">#{r["listing_id"]}</a>',e(r['reason']),f'<button class="btn-outline" data-report="{e(r["id"])}">إغلاق</button>'] for r in reports]
        body=f'''<section class="hero-showcase"><h1>إدارة صيدة</h1><form method="post" action="/admin/logout"><button class="btn-outline">خروج الإدارة</button></form><div class="products-grid">{stat_html}</div><p>تيليجرام (عملية الويب): {e(A._TG_CONNECTION_STATE)}</p><h2>صحة المراقبة</h2>{table(['المهمة','آخر تشغيل','النتيجة'],[[e(r['name']),e(A.format_time_ago(r['checked_at'])),e(r['detail'])] for r in health])}<h2>نتائج آخر فحص لكل متجر</h2>{table(['المتجر','العدد','نجاح آخر فحص','آخر محاولة'],[[e(r['store']),e(r['n']),e(r['good']),e(A.format_time_ago(r['latest']))] for r in stores])}<h2>محاولات غير ناجحة حديثة</h2>{table(['المتجر','الحالة','آخر محاولة'],[[e(r['store_name']),e(r['last_status']),e(A.format_time_ago(r['last_checked_at']))] for r in failures])}<h2>بلاغات المستعمل</h2>{table(['الإعلان','السبب','الإجراء'],report_rows)}</section>'''
        script='''<script>document.querySelectorAll('[data-report]').forEach(b=>b.onclick=async()=>{let r=await fetch('/admin/reports/'+b.dataset.report+'/close',{method:'POST'});if(r.ok)location.reload();});</script>'''
        result=page(request,'لوحة الإدارة',body,'admin',script);result.headers['Cache-Control']='no-store';return result

    @app.post('/admin/reports/{rid}/close')
    def report_close(rid:str,request:Request):
        if not admin_ok(request) or not same_origin(request):return error('طلب غير مسموح',403)
        with database() as (conn,cur):
            sql(conn,cur,"UPDATE seeda_used_reports SET state='closed' WHERE id=?",(rid,));conn.commit()
        return {'ok':True}


def used_controls(listing_id, user, owner, row):
    if not user or owner or row.get('status')!='approved' or row.get('is_sold'):return ''
    form = f'''<div class="hero-showcase" style="margin-top:15px"><h3>التفاوض والإبلاغ</h3>{'<input id="usedOfferAmount" type="number" min="0.001" step="0.001" placeholder="عرضك BHD"><input id="usedOfferNote" maxlength="300" placeholder="ملاحظة اختيارية"><button type="button" class="btn-primary" id="usedOfferBtn">أرسل عرض سعر</button>' if row.get('negotiable') else ''}<input id="usedReportReason" maxlength="500" placeholder="سبب البلاغ"><button type="button" class="btn-outline" id="usedReportBtn">إبلاغ عن الإعلان</button><a href="/offers">عروضي</a><p id="usedActionResult" role="status"></p></div>'''
    script = '''<script>async function usedAction(kind,data){let msg=document.getElementById('usedActionResult');try{let r=await fetch('/api/used/LISTING/'+kind,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});let d=await r.json();msg.textContent=d.ok?'تم إرسال الطلب.':(d.error||'تعذر الإرسال');}catch(e){msg.textContent='تعذر الاتصال';}}let ob=document.getElementById('usedOfferBtn');if(ob)ob.onclick=()=>usedAction('offer',{amount:document.getElementById('usedOfferAmount').value,note:document.getElementById('usedOfferNote').value});document.getElementById('usedReportBtn').onclick=()=>usedAction('report',{reason:document.getElementById('usedReportReason').value});</script>'''.replace('LISTING',str(int(listing_id)))
    return form+script
