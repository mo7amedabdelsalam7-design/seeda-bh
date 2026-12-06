# SEEDA V6 marketplace, profile, chat, push and administration services.
import os, time, json, secrets, hashlib, base64, re, hmac, logging
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit, quote
from fastapi import Request, Form, File, UploadFile
from fastapi.responses import RedirectResponse, JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

try:
    from PIL import Image, ImageOps
except Exception:
    Image = None
    ImageOps = None

LOG = logging.getLogger('seeda.v6')
SF = None
UPLOAD_ROOT = None
UPLOAD_PUBLIC_PREFIX = '/uploads'


def schema(conn):
    c = conn.cursor()
    real = 'DOUBLE PRECISION' if getattr(conn, 'kind', '') == 'pg' else 'REAL'
    statements = [
        f'''CREATE TABLE IF NOT EXISTS v5_threads(
            id TEXT PRIMARY KEY, listing_id INTEGER NOT NULL, buyer_id INTEGER NOT NULL,
            seller_id INTEGER NOT NULL, created_at {real} NOT NULL,
            UNIQUE(listing_id,buyer_id))''',
        f'''CREATE TABLE IF NOT EXISTS v5_messages(
            id TEXT PRIMARY KEY, thread_id TEXT NOT NULL, sender_id INTEGER NOT NULL,
            body TEXT NOT NULL, created_at {real} NOT NULL,
            message_type TEXT NOT NULL DEFAULT 'text', image_url TEXT, offer_id TEXT,
            delivered_at {real}, read_at {real})''',
        f'''CREATE TABLE IF NOT EXISTS v5_reviews(
            thread_id TEXT PRIMARY KEY, seller_id INTEGER NOT NULL, buyer_id INTEGER NOT NULL,
            rating INTEGER NOT NULL, body TEXT NOT NULL, created_at {real} NOT NULL)''',
        f'''CREATE TABLE IF NOT EXISTS v5_verifications(
            user_id INTEGER PRIMARY KEY, state TEXT NOT NULL,
            requested_at {real} NOT NULL, updated_at {real} NOT NULL)''',
        f'''CREATE TABLE IF NOT EXISTS v5_profiles(
            user_id INTEGER PRIMARY KEY, avatar_url TEXT, updated_at {real} NOT NULL)''',
        f'''CREATE TABLE IF NOT EXISTS v5_push(
            id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, subscription TEXT NOT NULL,
            created_at {real} NOT NULL)''',
        f'''CREATE TABLE IF NOT EXISTS v5_push_delivery(
            sub_id TEXT NOT NULL, notice_id TEXT NOT NULL, state TEXT NOT NULL,
            attempts INTEGER NOT NULL, next_at {real} NOT NULL,
            PRIMARY KEY(sub_id,notice_id))''',
        f'''CREATE TABLE IF NOT EXISTS v5_admin_audit(
            id TEXT PRIMARY KEY, action TEXT NOT NULL, subject TEXT NOT NULL,
            created_at {real} NOT NULL)''',
        f'''CREATE TABLE IF NOT EXISTS v5_game_challenges(
            id TEXT PRIMARY KEY, price {real} NOT NULL, created_at {real} NOT NULL,
            consumed_at {real})''',
        f'''CREATE TABLE IF NOT EXISTS v63_listing_edits(
            id TEXT PRIMARY KEY, listing_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
            payload TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending', admin_note TEXT,
            created_at {real} NOT NULL, reviewed_at {real})''',
        f'''CREATE TABLE IF NOT EXISTS v63_admin_threads(
            user_id INTEGER PRIMARY KEY, created_at {real} NOT NULL, updated_at {real} NOT NULL,
            admin_unread INTEGER NOT NULL DEFAULT 0, user_unread INTEGER NOT NULL DEFAULT 0)''',
        f'''CREATE TABLE IF NOT EXISTS v63_admin_messages(
            id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, sender_role TEXT NOT NULL,
            body TEXT NOT NULL, created_at {real} NOT NULL, read_at {real})''',
        f'''CREATE TABLE IF NOT EXISTS v63_game_sessions(
            id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, game TEXT NOT NULL,
            started_at {real} NOT NULL, expires_at {real} NOT NULL,
            last_submit_at {real}, submissions INTEGER NOT NULL DEFAULT 0)''',
        f'''CREATE TABLE IF NOT EXISTS v63_game_scores(
            user_id INTEGER NOT NULL, game TEXT NOT NULL, week_start TEXT NOT NULL,
            best_score INTEGER NOT NULL, updated_at {real} NOT NULL,
            PRIMARY KEY(user_id,game,week_start))''',
    ]
    for statement in statements:
        c.execute(statement)

    # Additive account moderation columns; existing users and sessions remain intact.
    user_migrations = {'is_banned': 'INTEGER NOT NULL DEFAULT 0', 'ban_reason': 'TEXT', 'banned_at': real}
    if getattr(conn, 'kind', '') == 'pg':
        for name, kind in user_migrations.items():
            c.execute(f'ALTER TABLE users ADD COLUMN IF NOT EXISTS {name} {kind}')
    else:
        c.execute('PRAGMA table_info(users)')
        user_columns = {row['name'] for row in c.fetchall()}
        for name, kind in user_migrations.items():
            if name not in user_columns:
                c.execute(f'ALTER TABLE users ADD COLUMN {name} {kind}')

    # Safe additive migration for databases that already have the V5 text-only chat.
    migrations = {
        'message_type': "TEXT NOT NULL DEFAULT 'text'",
        'image_url': 'TEXT',
        'offer_id': 'TEXT',
        'delivered_at': real,
        'read_at': real,
    }
    if getattr(conn, 'kind', '') == 'pg':
        for name, kind in migrations.items():
            c.execute(f'ALTER TABLE v5_messages ADD COLUMN IF NOT EXISTS {name} {kind}')
    else:
        c.execute('PRAGMA table_info(v5_messages)')
        columns = {row['name'] for row in c.fetchall()}
        for name, kind in migrations.items():
            if name not in columns:
                c.execute(f'ALTER TABLE v5_messages ADD COLUMN {name} {kind}')

    profile_migrations = {'display_name': 'TEXT', 'bio': 'TEXT'}
    if getattr(conn, 'kind', '') == 'pg':
        for name, kind in profile_migrations.items():
            c.execute(f'ALTER TABLE v5_profiles ADD COLUMN IF NOT EXISTS {name} {kind}')
    else:
        c.execute('PRAGMA table_info(v5_profiles)')
        profile_columns = {row['name'] for row in c.fetchall()}
        for name, kind in profile_migrations.items():
            if name not in profile_columns:
                c.execute(f'ALTER TABLE v5_profiles ADD COLUMN {name} {kind}')

    for statement in [
        'CREATE INDEX IF NOT EXISTS v5_msg_thread ON v5_messages(thread_id,created_at)',
        'CREATE INDEX IF NOT EXISTS v5_msg_sender ON v5_messages(sender_id,created_at)',
        'CREATE INDEX IF NOT EXISTS v5_msg_unread ON v5_messages(thread_id,read_at,sender_id)',
        'CREATE INDEX IF NOT EXISTS v5_thread_seller ON v5_threads(seller_id)',
        'CREATE INDEX IF NOT EXISTS v5_thread_buyer ON v5_threads(buyer_id)',
        'CREATE INDEX IF NOT EXISTS v5_reviews_seller ON v5_reviews(seller_id)',
        'CREATE INDEX IF NOT EXISTS v5_push_user ON v5_push(user_id)',
        'CREATE INDEX IF NOT EXISTS v63_listing_edits_state ON v63_listing_edits(state,created_at)',
        'CREATE INDEX IF NOT EXISTS v63_admin_messages_user ON v63_admin_messages(user_id,created_at)',
        'CREATE INDEX IF NOT EXISTS v63_game_sessions_user ON v63_game_sessions(user_id,game,expires_at)',
        'CREATE INDEX IF NOT EXISTS v63_game_scores_week ON v63_game_scores(week_start,best_score DESC)',
    ]:
        c.execute(statement)


def e(value):
    return SF.e(value)


def execute(db, cursor, query, params=()):
    return SF.sql(db, cursor, query, params)


def uid(request):
    return SF.user_id(request)


def deny(request):
    return not uid(request) or not SF.same_origin(request)


def err(message='طلب غير مسموح', status=403):
    return SF.error(message, status)


def audit(db, cursor, action, subject):
    execute(db, cursor, 'INSERT INTO v5_admin_audit VALUES (?,?,?,?)',
            (secrets.token_hex(16), action, str(subject), time.time()))


def member(db, cursor, thread_id, user_id):
    execute(db, cursor,
            'SELECT * FROM v5_threads WHERE id=? AND (buyer_id=? OR seller_id=?)',
            (thread_id, user_id, user_id))
    return cursor.fetchone()


def validate_listing_edit(payload):
    if not isinstance(payload, dict):
        raise ValueError('بيانات التعديل غير صالحة.')
    title = str(payload.get('title') or '').strip()
    description = str(payload.get('description') or '').strip()
    category = str(payload.get('category') or '').strip()
    condition = str(payload.get('condition') or '').strip()
    area = str(payload.get('area') or '').strip()
    if not 5 <= len(title) <= 120:
        raise ValueError('عنوان الإعلان لازم يكون من 5 إلى 120 حرف.')
    if not 10 <= len(description) <= 2000:
        raise ValueError('الوصف لازم يكون من 10 إلى 2000 حرف.')
    if category not in SF.A.USED_CATEGORIES:
        raise ValueError('اختار قسماً صحيحاً.')
    if condition not in SF.A.USED_CONDITIONS:
        raise ValueError('اختار حالة المنتج بشكل صحيح.')
    if area not in SF.A.BAHRAIN_AREAS:
        raise ValueError('اختار منطقة صحيحة في البحرين.')
    price = SF.number(payload.get('price'), maximum=1000000)
    if price is None:
        raise ValueError('اكتب سعراً صحيحاً بالدينار البحريني.')
    whatsapp = re.sub(r'[^0-9+]', '', str(payload.get('whatsapp') or ''))[:20]
    telegram = re.sub(r'[^A-Za-z0-9_]', '', str(payload.get('telegram') or '').strip().lstrip('@'))[:40]
    if not whatsapp and not telegram:
        raise ValueError('لازم توفر رقم واتساب أو حساب تيليجرام للتواصل.')
    result = {
        'title': title, 'description': description, 'category': category,
        'condition': condition, 'area': area, 'price': price,
        'negotiable': 1 if payload.get('negotiable') in (True, 1, '1', 'true', 'on', 'yes') else 0,
        'has_box': 1 if payload.get('has_box') in (True, 1, '1', 'true', 'on', 'yes') else 0,
        'has_warranty': 1 if payload.get('has_warranty') in (True, 1, '1', 'true', 'on', 'yes') else 0,
        'whatsapp': whatsapp, 'telegram': telegram,
        'images': payload.get('images') if isinstance(payload.get('images'), list) else None,
    }
    if result_images := (payload.get('images') if isinstance(payload.get('images'), list) else None):
        if len(result_images) > 4 or any(not isinstance(x,str) or not x.startswith('/static/uploads/used/') or len(x)>300 for x in result_images):
            raise ValueError('الصور المختارة غير صالحة.')
    return result


def get_or_create_thread(db, cursor, listing_id, buyer_id, seller_id):
    execute(db, cursor,
            'INSERT INTO v5_threads(id,listing_id,buyer_id,seller_id,created_at) VALUES (?,?,?,?,?) ON CONFLICT(listing_id,buyer_id) DO NOTHING',
            (secrets.token_hex(16), int(listing_id), int(buyer_id), int(seller_id), time.time()))
    execute(db, cursor, 'SELECT id FROM v5_threads WHERE listing_id=? AND buyer_id=?',
            (int(listing_id), int(buyer_id)))
    row = cursor.fetchone()
    if not row:
        raise RuntimeError('Could not create conversation thread')
    return str(row['id'])


def profile_info(db, cursor, user_id):
    execute(db, cursor, '''SELECT u.id,u.name,u.email,u.picture,p.avatar_url,p.display_name,p.bio
        FROM users u LEFT JOIN v5_profiles p ON p.user_id=u.id WHERE u.id=?''',
        (int(user_id),))
    return cursor.fetchone() or {}


def _safe_avatar(value):
    raw = str(value or '').strip()
    if raw.startswith(('/static/uploads/avatars/', '/uploads/avatars/')):
        return raw
    return SF.safe_url(raw)


def _profile_avatar(info):
    custom = _safe_avatar(info.get('avatar_url'))
    if custom and custom.startswith('/uploads/avatars/'):
        try:
            if not (UPLOAD_ROOT / 'avatars' / Path(custom).name).is_file():
                custom = ''
        except Exception:
            custom = ''
    if custom and custom.startswith('/static/uploads/avatars/'):
        try:
            if not (Path(SF.A.STATIC_DIR) / 'uploads' / 'avatars' / Path(custom).name).is_file():
                custom = ''
        except Exception:
            custom = ''
    return custom or _safe_avatar(info.get('picture'))


def avatar_url(user_id, fallback=''):
    try:
        with SF.database() as (db, cursor):
            row = profile_info(db, cursor, int(user_id))
        return _profile_avatar(row) or _safe_avatar(fallback)
    except Exception:
        return _safe_avatar(fallback)


def _process_image(data, max_side):
    if Image is None:
        raise ValueError('معالجة الصور غير متاحة حالياً؛ تأكد من تثبيت Pillow.')
    try:
        source = Image.open(BytesIO(data))
        if source.width < 1 or source.height < 1 or source.width * source.height > 25000000:
            raise ValueError('أبعاد الصورة كبيرة أو غير صالحة.')
        source = ImageOps.exif_transpose(source) if ImageOps else source
        has_alpha = 'A' in source.getbands()
        source = source.convert('RGBA' if has_alpha else 'RGB')
        resampling = getattr(getattr(Image, 'Resampling', Image), 'LANCZOS')
        source.thumbnail((max_side, max_side), resampling)
        output = BytesIO()
        source.save(output, format='WEBP', quality=84, method=6)
        return output.getvalue()
    except ValueError:
        raise
    except Exception:
        raise ValueError('الملف المرفوع ليس صورة سليمة.')


def _save_image(data, folder, max_side):
    if UPLOAD_ROOT is None:
        raise ValueError('مساحة رفع الصور غير مهيأة.')
    if folder not in {'avatars', 'chat'}:
        raise ValueError('نوع رفع غير مدعوم.')
    converted = _process_image(data, max_side)
    directory = (UPLOAD_ROOT / folder).resolve()
    root = UPLOAD_ROOT.resolve()
    if root not in directory.parents and directory != root:
        raise ValueError('مسار رفع غير صالح.')
    directory.mkdir(parents=True, exist_ok=True)
    filename = secrets.token_hex(18) + '.webp'
    (directory / filename).write_bytes(converted)
    if folder == 'avatars':
        return f'/uploads/avatars/{filename}'
    return f'/api/v5/chat-images/{filename}'


def _delete_uploaded(url, folder):
    raw = str(url or '')
    if folder == 'avatars':
        prefixes = ('/uploads/avatars/', '/static/uploads/avatars/')
    elif folder == 'chat':
        prefixes = ('/api/v5/chat-images/', '/static/uploads/chat/', '/uploads/chat/')
    else:
        return
    if not raw.startswith(prefixes):
        return
    name = Path(raw).name
    if not name or name in {'.', '..'}:
        return
    try:
        path = (UPLOAD_ROOT / folder / name).resolve()
        if path.parent == (UPLOAD_ROOT / folder).resolve() and path.is_file():
            path.unlink()
    except Exception:
        pass


def _profile_listing_cards(rows):
    cards = []
    for row in rows:
        images = SF.A._parse_images_json(row.get('images_json'))
        image = str(images[0]) if images else '/favicon.svg'
        cards.append(f'''<a class="deal-card seller-product-card" href="/used/{int(row['id'])}">
            <div class="deal-thumb used-card-media"><span class="used-photo-wrap"><img src="{e(image)}" alt="{e(row.get('title'))}" loading="lazy" onerror="this.src='/favicon.svg'"><img class="used-photo-watermark" src="{e(SF.A.USED_WATERMARK_URL)}" alt="صيدة" aria-hidden="true"></span></div>
            <div class="deal-body"><h3 class="deal-title">{e(row.get('title'))}</h3>
            <div class="price-now">{float(row.get('price') or 0):.3f} BHD</div>
            <p class="deal-cat">{e(row.get('area') or '')} · {e(row.get('condition') or '')}</p></div>
        </a>''')
    return '<div class="products-grid seller-products-grid">' + ''.join(cards) + '</div>' if cards else '<p class="muted">ما عنده منتجات معروضة للبيع حالياً.</p>'


def seller_panel(listing_id, user, owner, row):
    if row.get('status') != 'approved':
        return ''
    try:
        with SF.database() as (db, cursor):
            seller = profile_info(db, cursor, row['user_id'])
            execute(db, cursor, 'SELECT state FROM v5_verifications WHERE user_id=?', (row['user_id'],))
            verification = cursor.fetchone()
            execute(db, cursor, 'SELECT AVG(rating) AS avg, COUNT(*) AS n FROM v5_reviews WHERE seller_id=?',
                    (row['user_id'],))
            rating = cursor.fetchone()
        name = seller.get('display_name') or seller.get('name') or row.get('seller_name') or 'مستخدم صيدة'
        avatar = _profile_avatar(seller)
        label = 'بائع راجعته الإدارة' if verification and verification['state'] == 'approved' else 'بائع غير موثّق'
        stars = f'{float(rating["avg"]):.1f}/5 ({rating["n"]} تقييم)' if rating and rating['n'] else 'لا توجد تقييمات بعد'
    except Exception:
        name, avatar, label, stars = row.get('seller_name') or 'مستخدم صيدة', '', 'حالة التوثيق غير متاحة', ''
    avatar_html = f'<img class="seller-avatar" src="{e(avatar)}" alt="{e(name)}" onerror="this.style.display=\'none\'">' if avatar else '<span class="seller-avatar seller-avatar-fallback">👤</span>'
    button = f'<form method="post" action="/messages/start/{int(listing_id)}"><button class="btn-primary">💬 كلّم البائع داخل صيدة</button></form>' if user and not owner and not row.get('is_sold') else ''
    return f'''<section class="hero-showcase seller-mini-card">
        <div class="seller-mini-head">{avatar_html}<div><h3>{e(name)}</h3><p>{e(label)} · {e(stars)}</p></div></div>
        <a class="btn-outline" href="/seller/{int(row["user_id"])}">👤 عرض الملف الشخصي ومنتجات البائع</a>
        <p class="seller-disclaimer">التوثيق الإداري لا يضمن جودة المنتج أو هوية البائع.</p>{button}
    </section>'''


def admin_panel():
    with SF.database() as (db, cursor):
        queries = [
            ('SELECT COUNT(*) AS n FROM v5_threads', 'threads'),
            ('SELECT COUNT(*) AS n FROM v5_messages', 'messages'),
            ('SELECT COUNT(*) AS n FROM v5_push', 'push'),
            ("SELECT COUNT(*) AS n FROM used_listings WHERE status='pending'", 'pending'),
            ("SELECT COUNT(*) AS n FROM v5_verifications WHERE state='pending'", 'verify'),
            ("SELECT COUNT(*) AS n FROM v63_listing_edits WHERE state='pending'", 'edits'),
        ]
        counts = {}
        for query, key in queries:
            execute(db, cursor, query)
            counts[key] = int(cursor.fetchone()['n'] or 0)
        execute(db, cursor, "SELECT v.user_id,v.state,v.requested_at,u.name,u.email FROM v5_verifications v LEFT JOIN users u ON u.id=v.user_id ORDER BY v.requested_at DESC LIMIT 50")
        verifications = cursor.fetchall()
        execute(db, cursor, "SELECT id,title,description,price,area,status FROM used_listings WHERE status='pending' ORDER BY created_at DESC LIMIT 50")
        pending = cursor.fetchall()
        execute(db, cursor, "SELECT e.id,e.listing_id,e.user_id,e.payload,e.created_at,u.name,u.email,l.title AS current_title FROM v63_listing_edits e LEFT JOIN users u ON u.id=e.user_id LEFT JOIN used_listings l ON l.id=e.listing_id WHERE e.state='pending' ORDER BY e.created_at DESC LIMIT 50")
        edit_requests = cursor.fetchall()
        execute(db, cursor, "SELECT action,subject,created_at FROM v5_admin_audit ORDER BY created_at DESC LIMIT 30")
        logs = cursor.fetchall()

    verify_rows = [[
        f"<strong>#{int(row['user_id'])} {e(row.get('name') or 'مستخدم صيدة')}</strong><small>{e(row.get('email') or '')}</small>",
        e({'pending':'قيد المراجعة','approved':'تم الاعتماد','rejected':'مرفوض'}.get(row['state'],row['state'])),
        e(SF.A.format_time_ago(row['requested_at'])),
        (f'''<form method="post" action="/admin/v5/verify/{int(row['user_id'])}" class="admin-inline-actions" data-admin-review-form>
        <button type="submit" name="state" value="approved" class="btn-primary">اعتماد</button>
        <button type="submit" name="state" value="rejected" class="btn-outline">رفض الطلب</button></form>'''
         if row['state']=='pending' else '<span class="admin-status-ok">تمت المراجعة</span>')
    ] for row in verifications]
    listing_rows = [[f'''<strong>#{int(row['id'])} {e(row['title'])}</strong>
        <p>{e(row['description'])}</p><p>{e(row['price'])} BHD · {e(row['area'])}</p>''',
        f'''<form method="post" action="/admin/v5/listing/{int(row['id'])}" class="admin-inline-actions" data-admin-review-form>
        <input name="note" maxlength="300" placeholder="سبب القرار">
        <button type="submit" name="state" value="approved" class="btn-outline">نشر</button>
        <button type="submit" name="state" value="rejected" class="btn-outline">رفض</button></form>'''] for row in pending]
    edit_rows=[]
    for row in edit_requests:
        try:
            payload=json.loads(row.get('payload') or '{}')
        except Exception:
            payload={}
        summary=f"<strong>#{int(row['listing_id'])} {e(row.get('current_title') or 'إعلان')}</strong><small>{e(row.get('name') or 'مستخدم صيدة')} · {e(row.get('email') or '')}</small>"
        photos=payload.get('images') if isinstance(payload.get('images'),list) else None
        photo_html=''.join(f'<span class="used-photo-wrap"><img src="{e(url)}" alt="صورة مقترحة للتعديل" loading="lazy"><img class="used-photo-watermark is-small" src="{e(SF.A.USED_WATERMARK_URL)}" alt="صيدة" aria-hidden="true"></span>' for url in (photos or []) if isinstance(url,str) and url.startswith('/static/uploads/used/'))
        photo_note='سيتم حذف الصور الحالية' if photos==[] else ('صور جديدة مرفقة: '+str(len(photos)) if photos else 'الصور الحالية بدون تغيير')
        details=f"""{e(payload.get('title') or '')}<br><small>السعر: {e(payload.get('price') or '')} BHD · {e(payload.get('area') or '')} · {e(payload.get('category') or '')}</small><br><small>{e(photo_note)}</small><div class="admin-edit-photo-preview">{photo_html}</div>"""
        actions=f'''<form method="post" action="/admin/v63/listing-edit/{e(row['id'])}" class="admin-inline-actions" data-admin-review-form><input name="note" maxlength=300 placeholder="سبب الرفض (اختياري)"><button type="submit" name="state" value="approved" class="btn-primary">اعتماد التعديل</button><button type="submit" name="state" value="rejected" class="btn-outline">رفض</button></form>'''
        edit_rows.append([summary,details,e(SF.A.format_time_ago(row['created_at'])),actions])
    audit_rows = [[e(row['action']), e(row['subject']), e(SF.A.format_time_ago(row['created_at']))] for row in logs]
    return f'''<div class="admin-market-tools">
        <div class="admin-kpi-grid">
            <div class="admin-kpi"><strong>{counts['pending']}</strong><span>إعلانات تنتظر المراجعة</span></div>
            <div class="admin-kpi"><strong>{counts['verify']}</strong><span>طلبات توثيق معلّقة</span></div>
            <div class="admin-kpi"><strong>{counts['edits']}</strong><span>طلبات تعديل معلّقة</span></div>
            <div class="admin-kpi"><strong>{counts['threads']}</strong><span>محادثة</span></div>
            <div class="admin-kpi"><strong>{counts['messages']}</strong><span>رسالة محفوظة</span></div>
            <div class="admin-kpi"><strong>{counts['push']}</strong><span>اشتراك إشعارات</span></div>
        </div>
        <section class="admin-subsection"><h3>🛍️ مراجعة إعلانات المستعمل</h3>
            {SF.table(['الإعلان','القرار'], listing_rows)}</section>
        <section class="admin-subsection"><h3>✏️ طلبات تعديل الإعلانات</h3>
            <p class="admin-note">لا تتغير بيانات الإعلان المنشور إلا بعد اعتمادك للتعديل.</p>
            {SF.table(['الإعلان وصاحبه','البيانات المطلوبة','تاريخ الطلب','القرار'], edit_rows) if edit_rows else '<p class="muted">لا توجد طلبات تعديل معلّقة.</p>'}</section>
        <section class="admin-subsection"><h3>🛡️ طلبات توثيق البائعين</h3>
            <p class="admin-note">التوثيق مراجعة يدوية؛ لا تعتمد أي حساب قبل التحقق المناسب خارج الموقع.</p>
            {SF.table(['الحساب','الحالة','تاريخ الطلب','الإجراء'], verify_rows)}</section>
        <section class="admin-subsection"><h3>🧾 سجل قرارات الإدارة</h3>
            {SF.table(['الإجراء','المرجع','الوقت'], audit_rows)}</section>
        <p class="admin-note">لا تعرض لوحة الإدارة محتوى الرسائل الخاصة أو مفاتيح الخدمات. استخدم النسخ الاحتياطي من جهاز موثوق.</p>
    </div>'''


PUSH_HOSTS={'fcm.googleapis.com','android.googleapis.com','updates.push.services.mozilla.com','web.push.apple.com','wns.windows.com','notify.windows.com','push.services.mozilla.com','push.apple.com'}
def push_endpoint(url):
    try:
        p=urlsplit(url)
        return p.scheme=='https' and p.port in (None,443) and not p.username and not p.password and not p.fragment and bool(p.path.strip('/')) and ((p.hostname in PUSH_HOSTS and (p.hostname!='fcm.googleapis.com' or p.path.startswith(('/fcm/send/','/wp/')))) or bool(p.hostname and re.fullmatch(r'[a-z0-9-]+\.notify\.windows\.com',p.hostname)))
    except (ValueError,TypeError):return False

def push_ready():return all(os.getenv(k,'').strip() for k in ('SEEDA_VAPID_PUBLIC','SEEDA_VAPID_PRIVATE','SEEDA_VAPID_SUBJECT'))
def push_key(v,n):
    if not isinstance(v,str) or len(v)>200 or not re.fullmatch(r'[A-Za-z0-9_-]+',v):return False
    try:return len(base64.urlsafe_b64decode(v+'='*(-len(v)%4)))==n
    except Exception:return False

def deliver_push(limit=10):
    if not push_ready():return 0
    try:
        from pywebpush import webpush, WebPushException
        import requests
    except ImportError:return 0
    # Do not follow redirects to arbitrary addresses. Only fixed provider hostnames accepted.
    class NoRedirect(requests.Session):
        def request(self,*a,**kw):kw['allow_redirects']=False;return super().request(*a,**kw)
    sent=0; now=time.time()
    with SF.database() as (db,c):
        execute(db,c,"UPDATE v5_push_delivery SET state='retry',next_at=? WHERE state='sending' AND next_at<?",(now,now-300));execute(db,c,"DELETE FROM v5_push_delivery WHERE next_at<?",(now-172800,));db.commit()
        execute(db,c,'''SELECT s.id AS sid,s.subscription,n.id AS nid FROM v5_push s JOIN seeda_notifications n ON n.user_id=s.user_id AND n.created_at>=s.created_at LEFT JOIN v5_push_delivery d ON d.sub_id=s.id AND d.notice_id=n.id WHERE n.created_at>? AND (d.state IS NULL OR (d.state='retry' AND d.next_at<=? AND d.attempts<3)) ORDER BY n.created_at LIMIT ?''',(now-86400,now,limit)); rows=c.fetchall()
    for r in rows:
        sub=json.loads(r['subscription']);sid=r['sid'];nid=r['nid']
        if not push_endpoint(sub.get('endpoint','')):continue
        with SF.database() as (db,c):
            execute(db,c,"INSERT INTO v5_push_delivery VALUES (?,?,'sending',1,?) ON CONFLICT(sub_id,notice_id) DO NOTHING",(sid,nid,now));claimed=c.rowcount==1
            if not claimed:
                execute(db,c,"UPDATE v5_push_delivery SET state='sending',attempts=attempts+1,next_at=? WHERE sub_id=? AND notice_id=? AND state='retry' AND next_at<=? AND attempts<3",(now,sid,nid,now));claimed=c.rowcount==1
            db.commit()
        if not claimed:continue
        state='sent';gone=False
        try:
            with NoRedirect() as sess:
                resp=webpush(subscription_info=sub,data=json.dumps({'title':'صيدة البحرين','body':'عندك إشعار يديد. افتح صيدة وشوف التفاصيل.','url':'/notifications'},ensure_ascii=False),vapid_private_key=os.environ['SEEDA_VAPID_PRIVATE'],vapid_claims={'sub':os.environ['SEEDA_VAPID_SUBJECT']},ttl=3600,timeout=6,requests_session=sess)
                if not 200<=resp.status_code<300:raise RuntimeError('push status')
            sent+=1
        except Exception as ex:
            status=getattr(getattr(ex,'response',None),'status_code',None);gone=status in (404,410);state='retry';LOG.warning('Push delivery failed status=%s',status)
        with SF.database() as (db,c):
            execute(db,c,'UPDATE v5_push_delivery SET state=?,next_at=? WHERE sub_id=? AND notice_id=?',(state,time.time()+300,sid,nid))
            if gone:execute(db,c,'DELETE FROM v5_push WHERE id=?',(sid,))
            db.commit()
    return sent

PUSH_SW=r'''
self.addEventListener('push',e=>{let d={};try{d=e.data.json()}catch{};e.waitUntil(self.registration.showNotification('صيدة البحرين',{body:'عندك إشعار يديد. افتح صيدة وشوف التفاصيل.',icon:'/pwa-icon/192.png',data:{url:'/notifications'}}))});self.addEventListener('notificationclick',e=>{e.notification.close();e.waitUntil(clients.openWindow('/notifications'))});
'''
PUSH_UI=r'''<script>(()=>{let b=document.getElementById('v5Push'),off=document.getElementById('v5PushOff'),out=document.getElementById('v5PushStatus');if(!b)return;const post=async(p,d)=>{let r=await fetch(p,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d)});if(!r.ok)throw Error('تعذر حفظ الإعداد');return r.json()};b.onclick=async()=>{try{if(!('serviceWorker'in navigator)||!('PushManager'in window)||!('Notification'in window))throw Error('المتصفح لا يدعم الإشعارات');let k=await(await fetch('/api/v5/push/key')).json();if(!k.key)throw Error('الإدارة لم تفعّل Push بعد');if(await Notification.requestPermission()!=='granted')throw Error('لم يتم منح الإذن');let r=await navigator.serviceWorker.ready,s=await r.pushManager.getSubscription();if(!s){let t=k.key.replace(/-/g,'+').replace(/_/g,'/');let bytes=Uint8Array.from(atob(t+'='.repeat((4-t.length%4)%4)),x=>x.charCodeAt(0));s=await r.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:bytes})}await post('/api/v5/push/subscribe',s.toJSON());out.textContent='تم تفعيل إشعارات هالجهاز'}catch(e){out.textContent=e.message}};off.onclick=async()=>{try{let r=await navigator.serviceWorker.ready,s=await r.pushManager.getSubscription();if(s){await post('/api/v5/push/unsubscribe',{endpoint:s.endpoint});await s.unsubscribe()}out.textContent='تم إيقاف إشعارات هالجهاز'}catch(e){out.textContent=e.message}}})();</script>'''

# Canvas uses only the site's same-origin logo. Product text is never interpreted as HTML.
SHARE_JS=r'''<script>window.seedaShareCard=async function(title,price,store,url){let c=document.createElement('canvas');c.width=1080;c.height=1080;let x=c.getContext('2d');let g=x.createLinearGradient(0,0,1080,1080);g.addColorStop(0,'#121a2d');g.addColorStop(1,'#420c20');x.fillStyle=g;x.fillRect(0,0,1080,1080);x.fillStyle='#ef2449';x.fillRect(0,0,1080,18);let img=new Image();img.src='/logo.png';try{await img.decode();let s=Math.min(190/img.width,145/img.height);x.drawImage(img,80,75,img.width*s,img.height*s)}catch{}x.textAlign='right';x.direction='rtl';x.fillStyle='#fff';x.font='bold 60px Arial';x.fillText('خوش صيدة 🇧🇭',1000,145);x.fillStyle='#ff8fa2';x.font='36px Arial';x.fillText(String(store).slice(0,45),1000,235);x.fillStyle='white';x.font='bold 51px Arial';let line='',y=365;for(let word of String(title).slice(0,180).split(/\s+/)){let t=line+' '+word;if(x.measureText(t).width>900&&line){x.fillText(line,1000,y);y+=72;line=word}else line=t}x.fillText(line,1000,y,900);x.fillStyle='#ff4565';x.font='bold 100px Arial';x.fillText(String(price).slice(0,20)+' BHD',1000,810,900);x.fillStyle='#c6cfdf';x.font='29px Arial';x.fillText('السعر آخر قراءة محفوظة • تحقّق قبل الشراء',1000,910,920);x.fillText(location.host,1000,995,920);let blob=await new Promise(r=>c.toBlob(r,'image/png'));if(!blob)return false;let f=new File([blob],'seeda-offer.png',{type:'image/png'});if(navigator.canShare&&navigator.canShare({files:[f]})){try{await navigator.share({files:[f],title:'صيدة البحرين',text:String(title)+' '+String(price)+' BHD '+url});return true}catch(e){if(e.name==='AbortError')return true}}let a=document.createElement('a'),u=URL.createObjectURL(blob);a.href=u;a.download=f.name;a.click();setTimeout(()=>URL.revokeObjectURL(u),3000);return true};</script>'''

# Canvas uses only the site's same-origin logo. Product text is never interpreted as HTML.
SHARE_JS=r'''<script>window.seedaShareCard=async function(title,price,store,url){let c=document.createElement('canvas');c.width=1080;c.height=1080;let x=c.getContext('2d');let g=x.createLinearGradient(0,0,1080,1080);g.addColorStop(0,'#121a2d');g.addColorStop(1,'#420c20');x.fillStyle=g;x.fillRect(0,0,1080,1080);x.fillStyle='#ef2449';x.fillRect(0,0,1080,18);let img=new Image();img.src='/logo.png';try{await img.decode();let s=Math.min(190/img.width,145/img.height);x.drawImage(img,80,75,img.width*s,img.height*s)}catch{}x.textAlign='right';x.direction='rtl';x.fillStyle='#fff';x.font='bold 60px Arial';x.fillText('خوش صيدة 🇧🇭',1000,145);x.fillStyle='#ff8fa2';x.font='36px Arial';x.fillText(String(store).slice(0,45),1000,235);x.fillStyle='white';x.font='bold 51px Arial';let line='',y=365;for(let word of String(title).slice(0,180).split(/\s+/)){let t=line+' '+word;if(x.measureText(t).width>900&&line){x.fillText(line,1000,y);y+=72;line=word}else line=t}x.fillText(line,1000,y,900);x.fillStyle='#ff4565';x.font='bold 100px Arial';x.fillText(String(price).slice(0,20)+' BHD',1000,810,900);x.fillStyle='#c6cfdf';x.font='29px Arial';x.fillText('السعر آخر قراءة محفوظة • تحقّق قبل الشراء',1000,910,920);x.fillText(location.host,1000,995,920);let blob=await new Promise(r=>c.toBlob(r,'image/png'));if(!blob)return false;let f=new File([blob],'seeda-offer.png',{type:'image/png'});if(navigator.canShare&&navigator.canShare({files:[f]})){try{await navigator.share({files:[f],title:'صيدة البحرين',text:String(title)+' '+String(price)+' BHD '+url});return true}catch(e){if(e.name==='AbortError')return true}}let a=document.createElement('a'),u=URL.createObjectURL(blob);a.href=u;a.download=f.name;a.click();setTimeout(()=>URL.revokeObjectURL(u),3000);return true};</script>'''




def install(app, sf):
    global SF, UPLOAD_ROOT, UPLOAD_PUBLIC_PREFIX
    SF = sf
    configured_root = os.getenv('SEEDA_UPLOAD_DIR', '').strip()
    default_root = Path(sf.A.BASE_DIR) / 'seeda_uploads'
    UPLOAD_ROOT = Path(configured_root).expanduser().resolve() if configured_root else default_root.resolve()
    UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)
    (UPLOAD_ROOT / 'avatars').mkdir(parents=True, exist_ok=True)
    (UPLOAD_ROOT / 'chat').mkdir(parents=True, exist_ok=True)
    UPLOAD_PUBLIC_PREFIX = '/uploads'
    # Only public avatars are mounted. Chat images are served through a membership-checked endpoint.
    app.mount('/uploads/avatars', StaticFiles(directory=str(UPLOAD_ROOT / 'avatars')), name='seeda_avatars')

    @app.get('/me')
    def me(request: Request):
        user_id = uid(request)
        if not user_id:
            return RedirectResponse('/login', 303)
        with sf.database() as (db, cursor):
            vals = []
            for query in [
                'SELECT COUNT(*) AS n FROM watched_targets WHERE user_id=? AND is_active=1',
                'SELECT COUNT(*) AS n FROM saved_deals WHERE user_id=?',
                'SELECT COUNT(*) AS n FROM seeda_notifications WHERE user_id=? AND read_at IS NULL',
                'SELECT COUNT(*) AS n FROM used_listings WHERE user_id=?',
            ]:
                execute(db, cursor, query, (user_id,))
                vals.append(int(cursor.fetchone()['n'] or 0))
            execute(db, cursor, 'SELECT state FROM v5_verifications WHERE user_id=?', (user_id,))
            verification = cursor.fetchone()
        links = [
            ('/targets', '🎯 استهدافاتي', vals[0]),
            ('/wishlist', '⭐ مفضلتي', vals[1]),
            ('/notifications', '🔔 تنبيهاتي', vals[2]),
            ('/my-used', '📦 إعلاناتي', vals[3]),
            ('/messages', '💬 محادثاتي', ''),
            ('/offers', '🤝 عروضي', ''),
            ('/profile', '👤 ملفي الشخصي', ''),
            ('/play', '🎮 سلي وقتك', '7 ألعاب'),
            ('/support', '💬 تواصل مع إدارة صيدة', ''),
        ]
        body = '<section class="profile-dashboard"><div class="profile-dashboard-head"><div><span class="eyebrow">مساحتك في صيدة</span><h1>صيدي — كل شيء بمكانه ✨</h1><p>تابع حسابك ومحادثاتك وعروضك من لوحة واحدة.</p></div><a class="btn-primary" href="/profile">تعديل صورتي وملفي</a></div><div class="products-grid account-shortcuts">' + ''.join(
            f'<a class="stat-item account-shortcut" href="{p}"><strong>{e(n)}</strong><span>{e(label)}</span></a>' for p, label, n in links
        ) + '</div><h2>توثيق البائع</h2><p>حالة الطلب: ' + e({'approved': 'راجعته الإدارة', 'pending': 'قيد المراجعة', 'rejected': 'مرفوض'}.get(verification['state'], 'غير معروف') if verification else 'لم تطلب بعد') + '</p><p class="muted">التوثيق مراجعة يدوية من الإدارة، وليس تحققاً تلقائياً من الهوية أو الهاتف.</p><form method="post" action="/api/v5/verify"><button class="btn-outline">اطلب توثيق حساب البيع</button></form><h2>إشعارات الجهاز</h2><button id="v5Push" class="btn-primary">فعّل الإشعارات</button> <button id="v5PushOff" class="btn-outline">وقف الإشعارات</button><p id="v5PushStatus" role="status"></p></section>'
        return sf.private_page(request, 'صيدي', body, '', PUSH_UI)

    @app.get('/profile', response_class=sf.HTMLResponse)
    def profile_page(request: Request):
        user_id = uid(request)
        if not user_id:
            return RedirectResponse('/login', 303)
        with sf.database() as (db, cursor):
            info = profile_info(db, cursor, user_id)
            execute(db, cursor, 'SELECT * FROM used_listings WHERE user_id=? ORDER BY created_at DESC LIMIT 60', (user_id,))
            listings = cursor.fetchall()
            execute(db, cursor, 'SELECT COUNT(*) AS n FROM saved_deals WHERE user_id=?', (user_id,))
            favorites_count = int(cursor.fetchone()['n'] or 0)
            execute(db, cursor, 'SELECT COUNT(*) AS n FROM watched_targets WHERE user_id=? AND is_active=1', (user_id,))
            targets_count = int(cursor.fetchone()['n'] or 0)
        name = info.get('display_name') or info.get('name') or 'مستخدم صيدة'
        avatar = avatar_url(user_id, info.get('picture'))
        avatar_html = f'<img id="profileAvatarPreview" class="profile-avatar-large" src="{e(avatar)}" alt="{e(name)}">' if avatar else '<div id="profileAvatarFallback" class="profile-avatar-large profile-avatar-fallback">👤</div>'
        bio = str(info.get('bio') or '')
        body = f'''<section class="profile-page">
            <div class="profile-hero">
                {avatar_html}
                <div><span class="eyebrow">حساب صيدة</span><h1>{e(name)}</h1>
                <p>{e(info.get('email') or '')}</p><a class="btn-outline" href="/seller/{user_id}">معاينة ملفي العام ↗</a></div>
            </div>
            <div class="profile-action-grid">
                <a href="/me"><strong>لوحة حسابي</strong><small>كل حسابك في مكان واحد</small></a>
                <a href="/wishlist"><strong>المفضلة · {favorites_count}</strong><small>منتجات حفظتها</small></a>
                <a href="/targets"><strong>استهدافاتي · {targets_count}</strong><small>راقب الأسعار</small></a>
                <a href="/notifications"><strong>الإشعارات</strong><small>آخر التنبيهات والتحديثات</small></a>
                <a href="/messages"><strong>محادثاتي</strong><small>تواصل مع البائعين</small></a>
                <a href="/offers"><strong>عروضي</strong><small>تابع عروض الأسعار</small></a>
                <a href="/my-used"><strong>إعلاناتي</strong><small>إدارة ما تعرضه للبيع</small></a>
                <a href="/play"><strong>🎮 سلي وقتك</strong><small>7 ألعاب وتحديات ممتعة</small></a>
                <a href="/support"><strong>💬 تواصل مع الإدارة</strong><small>محادثة مباشرة مع فريق صيدة</small></a>
            </div>
            <section class="profile-settings-card">
                <div><span class="eyebrow">تخصيص حسابك</span><h2>بيانات ملفك الشخصي</h2><p class="muted">اختار الاسم والوصف اللي يظهران في ملف البائع العام.</p></div>
                <form id="profileDetailsForm" class="profile-details-form">
                    <label for="profileDisplayName">الاسم الظاهر</label>
                    <input id="profileDisplayName" name="display_name" maxlength="40" minlength="2" value="{e(info.get('display_name') or '')}" placeholder="اكتب الاسم اللي تحب يظهر للناس">
                    <label for="profileBio">نبذة قصيرة</label>
                    <textarea id="profileBio" name="bio" maxlength="280" rows="3" placeholder="عرف الناس بنفسك أو بنشاطك...">{e(bio)}</textarea>
                    <button class="btn-primary" type="submit">حفظ بيانات الملف</button>
                    <span id="profileDetailsStatus" role="status" class="profile-form-status"></span>
                </form>
            </section>
            <form id="profileAvatarForm" class="profile-upload" enctype="multipart/form-data">
                <label for="profileAvatarFile">📷 غيّر صورة حسابك</label>
                <input id="profileAvatarFile" name="file" type="file" accept="image/jpeg,image/png,image/webp" required>
                <button class="btn-primary" type="submit">حفظ الصورة</button>
                <span id="profileAvatarStatus" role="status"></span>
                <small>JPG أو PNG أو WEBP — حد أقصى 5 ميجابايت. تُحوّل الصورة تلقائياً إلى WEBP.</small>
            </form>
            <h2>إعلاناتي ومنتجاتي</h2>
            {_profile_listing_cards(listings)}
        </section>'''
        script = r'''<script>(()=>{
        const f=document.getElementById('profileAvatarForm'),i=document.getElementById('profileAvatarFile'),s=document.getElementById('profileAvatarStatus'),preview=document.getElementById('profileAvatarPreview');
        if(f){i.onchange=()=>{const file=i.files&&i.files[0];if(!file)return;if(preview)preview.src=URL.createObjectURL(file)};f.onsubmit=async ev=>{ev.preventDefault();if(!i.files.length)return;s.textContent='جاري رفع الصورة...';const b=f.querySelector('button');b.disabled=true;try{const r=await fetch('/api/v5/profile/avatar',{method:'POST',body:new FormData(f),credentials:'same-origin'});const d=await r.json();if(!r.ok)throw Error(d.error||'تعذر حفظ الصورة');s.textContent='تم تحديث صورة الحساب';setTimeout(()=>location.reload(),500)}catch(e){s.textContent=e.message}finally{b.disabled=false}}}
        const details=document.getElementById('profileDetailsForm'),status=document.getElementById('profileDetailsStatus');
        if(details)details.onsubmit=async ev=>{ev.preventDefault();const b=details.querySelector('button');b.disabled=true;status.textContent='جاري الحفظ...';try{const payload={display_name:document.getElementById('profileDisplayName').value,bio:document.getElementById('profileBio').value};const r=await fetch('/api/v5/profile/update',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});const d=await r.json();if(!r.ok||!d.ok)throw Error(d.error||'تعذر حفظ البيانات');status.textContent='✓ تم حفظ بيانات ملفك';}catch(e){status.textContent=e.message}finally{b.disabled=false}}
        })();</script>'''
        return sf.private_page(request, 'ملفي الشخصي', body, '', script)

    @app.post('/api/v5/profile/update')
    async def profile_update(request: Request):
        if deny(request):
            return err()
        try:
            payload = await request.json()
            if not isinstance(payload, dict):
                raise ValueError()
            display_name = str(payload.get('display_name') or '').strip()
            bio = str(payload.get('bio') or '').strip()
            if display_name and not 2 <= len(display_name) <= 40:
                return err('الاسم الظاهر يجب أن يكون من حرفين إلى 40 حرفاً.', 400)
            if len(bio) > 280:
                return err('النبذة لا يمكن أن تتجاوز 280 حرفاً.', 400)
        except Exception:
            return err('بيانات الملف غير صالحة.', 400)
        user_id = uid(request)
        with sf.database() as (db, cursor):
            execute(db, cursor, '''INSERT INTO v5_profiles(user_id,display_name,bio,updated_at)
                VALUES (?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET
                display_name=excluded.display_name,bio=excluded.bio,updated_at=excluded.updated_at''',
                (user_id, display_name or None, bio, time.time()))
            db.commit()
        return {'ok': True, 'display_name': display_name, 'bio': bio}

    @app.post('/api/v5/profile/avatar')
    async def profile_avatar(request: Request, file: UploadFile = File(...)):
        if deny(request):
            return err()
        if (file.content_type or '').lower() not in ('image/jpeg', 'image/png', 'image/webp'):
            return err('ارفع JPG أو PNG أو WEBP فقط.', 400)
        data = await file.read(5 * 1024 * 1024 + 1)
        if len(data) > 5 * 1024 * 1024:
            return err('حجم الصورة أكبر من 5 ميجابايت.', 413)
        try:
            new_url = await run_in_threadpool(_save_image, data, 'avatars', 512)
        except ValueError as exc:
            return err(str(exc), 400)
        user_id = uid(request)
        with sf.database() as (db, cursor):
            execute(db, cursor, 'SELECT avatar_url FROM v5_profiles WHERE user_id=?', (user_id,))
            old = cursor.fetchone()
            execute(db, cursor, '''INSERT INTO v5_profiles(user_id,avatar_url,updated_at) VALUES (?,?,?)
                ON CONFLICT(user_id) DO UPDATE SET avatar_url=excluded.avatar_url,updated_at=excluded.updated_at''',
                (user_id, new_url, time.time()))
            db.commit()
        if old:
            _delete_uploaded(old.get('avatar_url'), 'avatars')
        return {'ok': True, 'avatar_url': new_url}

    @app.get('/seller/{seller_id}', response_class=sf.HTMLResponse)
    def seller(seller_id: int, request: Request):
        with sf.database() as (db, cursor):
            info = profile_info(db, cursor, seller_id)
            if not info:
                return sf.page(request, 'حساب غير موجود', '<section class="wishlist-empty"><h1>هذا الحساب غير موجود.</h1><a class="btn-primary" href="/used">سوق المستعمل</a></section>', 'used')
            execute(db, cursor, 'SELECT state FROM v5_verifications WHERE user_id=?', (seller_id,))
            verification = cursor.fetchone()
            execute(db, cursor, 'SELECT AVG(rating) AS avg,COUNT(*) AS n FROM v5_reviews WHERE seller_id=?', (seller_id,))
            rating = cursor.fetchone()
            execute(db, cursor, "SELECT * FROM used_listings WHERE user_id=? AND status='approved' AND COALESCE(is_sold,0)=0 ORDER BY created_at DESC LIMIT 60", (seller_id,))
            listings = cursor.fetchall()
            execute(db, cursor, 'SELECT rating,body,created_at FROM v5_reviews WHERE seller_id=? ORDER BY created_at DESC LIMIT 30', (seller_id,))
            reviews = cursor.fetchall()
        name = info.get('display_name') or info.get('name') or 'مستخدم صيدة'
        avatar = _profile_avatar(info)
        avatar_html = f'<img class="profile-avatar-large" src="{e(avatar)}" alt="{e(name)}" onerror="this.style.display=\'none\'">' if avatar else '<div class="profile-avatar-large profile-avatar-fallback">👤</div>'
        verified = bool(verification and verification['state'] == 'approved')
        avg = f'{float(rating["avg"]):.1f}/5' if rating and rating['n'] else 'لا توجد تقييمات بعد'
        review_rows = [[f'{int(r["rating"])}/5 ⭐', e(r['body']), e(SF.A.format_time_ago(r['created_at']))] for r in reviews]
        body = f'''<section class="seller-profile-page">
            <div class="profile-hero">{avatar_html}<div><span class="eyebrow">ملف البائع</span><h1>{e(name)}</h1>
            <p>{'🛡️ بائع راجعته الإدارة' if verified else 'بائع غير موثّق'} · ⭐ {e(avg)}</p>
            {f'<p class="seller-bio">{e(info.get("bio") or "")}</p>' if info.get('bio') else ''}
            <span class="tag-pill">{len(listings)} منتج معروض</span></div></div>
            <h2>🛍️ المنتجات المعروضة للبيع</h2>{_profile_listing_cards(listings)}
            <h2>⭐ تقييمات المشترين</h2>{SF.table(['التقييم','التعليق','التاريخ'], review_rows)}
            <p class="seller-disclaimer">التوثيق الإداري ومراجعات المستخدمين لا يضمنان جودة المنتج أو هوية البائع.</p>
        </section>'''
        return sf.page(request, 'ملف البائع', body, 'used')

    @app.post('/api/v5/verify')
    def verify(request: Request):
        if deny(request):
            return err()
        user_id = uid(request)
        now = time.time()
        with sf.database() as (db, cursor):
            execute(db, cursor, '''INSERT INTO v5_verifications VALUES (?,'pending',?,?)
                ON CONFLICT(user_id) DO UPDATE SET state='pending',requested_at=excluded.requested_at,updated_at=excluded.updated_at
                WHERE v5_verifications.state='rejected' AND v5_verifications.updated_at<?''',
                (user_id, now, now, now - 86400))
            db.commit()
        return RedirectResponse('/me', 303)

    @app.post('/messages/start/{listing_id}')
    def start(listing_id: int, request: Request):
        if deny(request):
            return err()
        user_id = uid(request)
        with sf.database() as (db, cursor):
            execute(db, cursor, "SELECT user_id FROM used_listings WHERE id=? AND status='approved' AND COALESCE(is_sold,0)=0", (listing_id,))
            listing = cursor.fetchone()
            if not listing or int(listing['user_id']) == user_id:
                return err('الإعلان مو متاح لبدء محادثة.', 404)
            thread_id = get_or_create_thread(db, cursor, listing_id, user_id, listing['user_id'])
            db.commit()
        return RedirectResponse('/messages/' + thread_id, 303)

    @app.get('/messages', response_class=sf.HTMLResponse)
    def messages(request: Request):
        user_id = uid(request)
        if not user_id:
            return RedirectResponse('/login', 303)
        with sf.database() as (db, cursor):
            now = time.time()
            execute(db, cursor, '''UPDATE v5_messages SET delivered_at=?
                WHERE sender_id<>? AND delivered_at IS NULL
                AND thread_id IN (SELECT id FROM v5_threads WHERE buyer_id=? OR seller_id=?)''',
                (now, user_id, user_id, user_id))
            db.commit()
            execute(db, cursor, '''SELECT t.id,t.listing_id,t.buyer_id,t.seller_id,l.title,
                CASE WHEN t.buyer_id=? THEN COALESCE(s.name,'البائع') ELSE COALESCE(b.name,'المشتري') END AS peer_name,
                CASE WHEN t.buyer_id=? THEN ps.avatar_url ELSE pb.avatar_url END AS peer_custom_avatar,
                CASE WHEN t.buyer_id=? THEN s.picture ELSE b.picture END AS peer_picture,
                (SELECT m.body FROM v5_messages m WHERE m.thread_id=t.id ORDER BY m.created_at DESC,m.id DESC LIMIT 1) AS last_body,
                (SELECT m.message_type FROM v5_messages m WHERE m.thread_id=t.id ORDER BY m.created_at DESC,m.id DESC LIMIT 1) AS last_type,
                (SELECT m.created_at FROM v5_messages m WHERE m.thread_id=t.id ORDER BY m.created_at DESC,m.id DESC LIMIT 1) AS last_at,
                (SELECT COUNT(*) FROM v5_messages m WHERE m.thread_id=t.id AND m.sender_id<>? AND m.read_at IS NULL) AS unread,
                t.created_at
                FROM v5_threads t LEFT JOIN used_listings l ON l.id=t.listing_id
                LEFT JOIN users b ON b.id=t.buyer_id LEFT JOIN users s ON s.id=t.seller_id
                LEFT JOIN v5_profiles pb ON pb.user_id=b.id LEFT JOIN v5_profiles ps ON ps.user_id=s.id
                WHERE t.buyer_id=? OR t.seller_id=?
                ORDER BY COALESCE((SELECT MAX(m2.created_at) FROM v5_messages m2 WHERE m2.thread_id=t.id),t.created_at) DESC LIMIT 100''',
                (user_id, user_id, user_id, user_id, user_id, user_id))
            rows = cursor.fetchall()
        cards = []
        for row in rows:
            avatar = _profile_avatar({'avatar_url': row.get('peer_custom_avatar'), 'picture': row.get('peer_picture')})
            avatar_html = f'<img src="{e(avatar)}" alt="" class="conversation-avatar">' if avatar else '<span class="conversation-avatar conversation-avatar-fallback">👤</span>'
            preview = '📷 صورة' if row.get('last_type') == 'image' else '🤝 عرض سعر' if row.get('last_type') == 'offer' else row.get('last_body') or 'ابدأ المحادثة برسالة ترحيب'
            unread = int(row.get('unread') or 0)
            cards.append(f'''<a class="conversation-card" href="/messages/{e(row['id'])}">
                {avatar_html}<div class="conversation-main"><strong>{e(row.get('peer_name') or 'مستخدم صيدة')}</strong>
                <span>{e(row.get('title') or 'إعلان محذوف')}</span><small>{e(preview)}</small></div>
                <div class="conversation-side"><small>{e(SF.A.format_time_ago(row.get('last_at') or row.get('created_at')))}</small>
                {f'<b class="conversation-unread">{unread}</b>' if unread else ''}</div></a>''')
        body = '<section class="messages-page"><div class="messages-page-head"><div><span class="eyebrow">سوق المستعمل</span><h1>محادثاتي 💬</h1><p>تواصل مع البائعين والمشترين داخل صيدة.</p></div><a class="btn-outline" href="/used">تصفح المنتجات</a></div><div class="conversation-list">' + ''.join(cards) + ('<p class="muted">ما عندك محادثات للحين. افتح إعلان مستعمل واضغط «كلّم البائع».</p>' if not cards else '') + '</div></section>'
        return sf.private_page(request, 'محادثاتي', body)

    @app.get('/messages/{tid}', response_class=sf.HTMLResponse)
    def thread(tid: str, request: Request):
        user_id = uid(request)
        if not user_id:
            return RedirectResponse('/login', 303)
        with sf.database() as (db, cursor):
            thread_row = member(db, cursor, tid, user_id)
            if not thread_row:
                return err('المحادثة مو موجودة.', 404)
            peer_id = int(thread_row['seller_id'] if user_id == int(thread_row['buyer_id']) else thread_row['buyer_id'])
            peer = profile_info(db, cursor, peer_id)
            execute(db, cursor, 'SELECT title,price,negotiable FROM used_listings WHERE id=?', (thread_row['listing_id'],))
            listing = cursor.fetchone() or {}
        peer_name = peer.get('name') or 'مستخدم صيدة'
        peer_avatar = _profile_avatar(peer)
        avatar_html = f'<img class="chat-peer-avatar" src="{e(peer_avatar)}" alt="{e(peer_name)}">' if peer_avatar else '<span class="chat-peer-avatar chat-peer-fallback">👤</span>'
        offer_form = ''
        if user_id == int(thread_row['buyer_id']) and listing.get('negotiable'):
            offer_form = '''<form id="v6OfferForm" class="chat-offer-form"><input id="v6OfferAmount" type="number" min="0.001" step="0.001" required placeholder="قيمة العرض بالدينار"><input id="v6OfferNote" maxlength="300" placeholder="ملاحظة للبائع (اختياري)"><button type="submit">🤝 إرسال عرض سعر</button></form>'''
        review = f'''<form method="post" action="/messages/{e(tid)}/review" class="chat-review-form"><label>قيّم تعامل البائع بعد قبول العرض</label><select name="rating">{''.join(f'<option value="{n}">{n} نجوم</option>' for n in range(5,0,-1))}</select><input name="body" maxlength="300" placeholder="تعليق اختياري"><button class="btn-outline">حفظ التقييم</button></form>''' if user_id == int(thread_row['buyer_id']) else ''
        body = f'''<section class="wa-chat">
            <header class="wa-chat-head">{avatar_html}<div class="wa-chat-peer"><strong>{e(peer_name)}</strong><span>بخصوص: {e(listing.get('title') or 'إعلان مستعمل')}</span></div>
            <a class="wa-listing-link" href="/used/{int(thread_row['listing_id'])}">عرض المنتج ↗</a></header>
            <div class="wa-chat-safety">🔒 محادثة خاصة بين طرفي الإعلان. لا ترسل رموز تحقق أو بيانات دفع. المحادثة ليست مشفّرة طرفاً لطرف.</div>
            <div id="v6ChatLog" class="wa-chat-log" role="log" aria-live="polite"></div>
            <div id="v6ChatStatus" class="wa-chat-status" role="status"></div>
            {offer_form}
            <form id="v6ChatForm" class="wa-chat-compose"><input id="v6ChatFile" type="file" accept="image/jpeg,image/png,image/webp" hidden>
                <button id="v6Attach" type="button" class="wa-attach" title="إرسال صورة" aria-label="إرسال صورة">📎</button>
                <textarea id="v6ChatText" rows="1" maxlength="1200" placeholder="اكتب رسالتك..." aria-label="رسالتك"></textarea>
                <button id="v6ChatSend" type="submit">إرسال</button></form>
            {review}
        </section>'''
        script = r'''<script>(()=>{const $=id=>document.getElementById(id),log=$('v6ChatLog'),status=$('v6ChatStatus'),form=$('v6ChatForm'),text=$('v6ChatText'),file=$('v6ChatFile'),attach=$('v6Attach'),send=$('v6ChatSend');if(!log||!form)return;const api=location.pathname.replace('/messages/','/api/v5/messages/');let last='',busy=false;const escTime=v=>{try{return new Date(Number(v)*1000).toLocaleTimeString('ar-BH',{hour:'2-digit',minute:'2-digit'})}catch{return ''}};function addMessage(m){const wrap=document.createElement('article');wrap.className='wa-message '+(m.mine?'wa-mine':'wa-theirs');if(m.message_type==='image'&&m.image_url){const a=document.createElement('a');a.href=m.image_url;a.target='_blank';a.rel='noopener';const img=document.createElement('img');img.src=m.image_url;img.alt='صورة مرسلة في المحادثة';img.loading='lazy';a.append(img);wrap.append(a)}else if(m.message_type==='offer'){const card=document.createElement('div');card.className='wa-offer-card';const h=document.createElement('strong');h.textContent='🤝 عرض سعر';const amount=document.createElement('b');amount.textContent=Number(m.offer_amount||0).toFixed(3)+' BHD';const note=document.createElement('p');note.textContent=m.offer_note||m.body||'عرض سعر جديد';const state=document.createElement('span');const labels={pending:'بانتظار رد البائع',accepted:'تم قبول العرض مبدئياً',rejected:'تم رفض العرض'};state.className='wa-offer-state '+(m.offer_state||'pending');state.textContent=labels[m.offer_state]||'عرض سعر';card.append(h,amount,note,state);if(m.can_respond&&m.offer_state==='pending'){const actions=document.createElement('div');actions.className='wa-offer-actions';for(const [label,value] of [['قبول','accepted'],['رفض','rejected']]){const b=document.createElement('button');b.type='button';b.textContent=label;b.dataset.offer=m.offer_id;b.dataset.state=value;actions.append(b)}card.append(actions)}wrap.append(card)}else{const p=document.createElement('p');p.textContent=m.body||'';wrap.append(p)}const meta=document.createElement('div');meta.className='wa-message-meta';const time=document.createElement('time');time.textContent=escTime(m.created_at);meta.append(time);if(m.mine){const tick=document.createElement('span');tick.className='wa-ticks '+(m.read_at?'read':m.delivered_at?'delivered':'sent');tick.textContent=m.read_at?'✓✓':m.delivered_at?'✓✓':'✓';tick.title=m.read_at?'مقروءة':m.delivered_at?'وصلت للطرف الآخر':'تم الإرسال';meta.append(tick)}wrap.append(meta);log.append(wrap)}async function load(){try{const r=await fetch(api,{cache:'no-store'});if(!r.ok)throw Error();const d=await r.json(),key=JSON.stringify(d.items);if(key===last)return;const nearBottom=log.scrollHeight-log.scrollTop-log.clientHeight<110;last=key;log.replaceChildren();for(const m of d.items||[])addMessage(m);if(nearBottom)log.scrollTop=log.scrollHeight}catch(e){status.textContent='تعذر تحديث المحادثة حالياً'}}async function sendImage(f){const fd=new FormData();fd.append('file',f);status.textContent='جاري إرسال الصورة...';const r=await fetch(api+'/image',{method:'POST',body:fd});const d=await r.json();if(!r.ok)throw Error(d.error||'تعذر إرسال الصورة');status.textContent='تم إرسال الصورة';last='';await load()}attach.onclick=()=>file.click();file.onchange=async()=>{const f=file.files&&file.files[0];if(!f)return;if(f.size>5*1024*1024){status.textContent='حجم الصورة أكبر من 5 ميجابايت';file.value='';return}try{await sendImage(f)}catch(e){status.textContent=e.message}finally{file.value=''}};form.onsubmit=async ev=>{ev.preventDefault();if(busy||!text.value.trim())return;busy=true;send.disabled=true;try{const r=await fetch(api,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({body:text.value})});const d=await r.json();if(!r.ok)throw Error(d.error||'تعذر الإرسال');text.value='';status.textContent='تم الإرسال';last='';await load()}catch(e){status.textContent=e.message}finally{busy=false;send.disabled=false}};const offer=$('v6OfferForm');if(offer)offer.onsubmit=async ev=>{ev.preventDefault();const b=offer.querySelector('button');b.disabled=true;try{const r=await fetch(api+'/offer',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({amount:$('v6OfferAmount').value,note:$('v6OfferNote').value})});const d=await r.json();if(!r.ok)throw Error(d.error||'تعذر إرسال العرض');$('v6OfferAmount').value='';$('v6OfferNote').value='';status.textContent='تم إرسال عرض السعر داخل المحادثة';last='';await load()}catch(e){status.textContent=e.message}finally{b.disabled=false}};log.addEventListener('click',async ev=>{const b=ev.target.closest('[data-offer]');if(!b)return;b.disabled=true;try{const r=await fetch('/api/offers/'+b.dataset.offer,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({state:b.dataset.state})});const d=await r.json();if(!r.ok)throw Error(d.error||'تعذر تحديث العرض');status.textContent='تم تحديث العرض';last='';await load()}catch(e){status.textContent=e.message}finally{b.disabled=false}});load();setInterval(()=>{if(!document.hidden)load()},4000)})();</script>'''
        return sf.private_page(request, 'محادثة', body, '', script)

    @app.get('/api/v5/chat-images/{filename}')
    def chat_image(filename: str, request: Request):
        user_id = uid(request)
        if not user_id:
            return err('سجّل دخولك لعرض الصورة.', 401)
        if not re.fullmatch(r'[a-f0-9]{36}\.webp', filename):
            return err('الصورة غير موجودة.', 404)
        image_url = '/api/v5/chat-images/' + filename
        with sf.database() as (db, cursor):
            execute(db, cursor, '''SELECT 1 FROM v5_messages m
                JOIN v5_threads t ON t.id=m.thread_id
                WHERE m.image_url=? AND (t.buyer_id=? OR t.seller_id=?) LIMIT 1''',
                (image_url, user_id, user_id))
            allowed = cursor.fetchone()
        path = (UPLOAD_ROOT / 'chat' / filename).resolve()
        if not allowed or path.parent != (UPLOAD_ROOT / 'chat').resolve() or not path.is_file():
            return err('الصورة غير موجودة أو لا تملك صلاحية عرضها.', 404)
        return FileResponse(path, media_type='image/webp',
                            headers={'Cache-Control': 'private, no-store',
                                     'X-Content-Type-Options': 'nosniff'})

    @app.get('/api/v5/messages/{tid}')
    def read_messages(tid: str, request: Request):
        user_id = uid(request)
        if not user_id:
            return err('سجّل دخولك.', 401)
        with sf.database() as (db, cursor):
            thread_row = member(db, cursor, tid, user_id)
            if not thread_row:
                return err('المحادثة مو موجودة.', 404)
            now = time.time()
            execute(db, cursor, '''UPDATE v5_messages SET delivered_at=COALESCE(delivered_at,?),read_at=?
                WHERE thread_id=? AND sender_id<>? AND read_at IS NULL''', (now, now, tid, user_id))
            execute(db, cursor, '''UPDATE seeda_notifications SET read_at=?
                WHERE user_id=? AND link=? AND read_at IS NULL''', (now, user_id, '/messages/' + tid))
            db.commit()
            execute(db, cursor, '''SELECT m.id,m.sender_id,m.body,m.created_at,m.message_type,m.image_url,
                m.offer_id,m.delivered_at,m.read_at,o.amount AS offer_amount,o.note AS offer_note,
                o.state AS offer_state,o.seller_id AS offer_seller_id
                FROM v5_messages m LEFT JOIN seeda_used_offers o ON o.id=m.offer_id
                WHERE m.thread_id=? ORDER BY m.created_at ASC,m.id ASC LIMIT 150''', (tid,))
            rows = cursor.fetchall()
        items = []
        for row in rows:
            mine = int(row['sender_id']) == user_id
            image = str(row.get('image_url') or '')
            if not re.fullmatch(r'/api/v5/chat-images/[a-f0-9]{36}\.webp', image):
                image = ''
            items.append({
                'id': row['id'], 'mine': mine, 'body': row['body'],
                'created_at': row['created_at'], 'message_type': row.get('message_type') or 'text',
                'image_url': image, 'offer_id': row.get('offer_id'),
                'offer_amount': row.get('offer_amount'), 'offer_note': row.get('offer_note'),
                'offer_state': row.get('offer_state'), 'delivered_at': row.get('delivered_at'),
                'read_at': row.get('read_at'),
                'can_respond': (not mine and int(thread_row['seller_id']) == user_id and bool(row.get('offer_id'))),
            })
        return JSONResponse({'items': items}, headers={'Cache-Control': 'no-store'})

    @app.post('/api/v5/messages/{tid}')
    async def send_message(tid: str, request: Request):
        if deny(request):
            return err()
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > 10000:
                return err('الرسالة طويلة.', 413)
        try:
            body = json.loads(raw).get('body', '').strip()
        except Exception:
            return err('رسالة غير صالحة.', 400)
        if not 1 <= len(body) <= 1200:
            return err('اكتب رسالة من 1 إلى 1200 حرف.', 400)
        user_id = uid(request)
        with sf.database() as (db, cursor):
            thread_row = member(db, cursor, tid, user_id)
            if not thread_row:
                return err('المحادثة مو موجودة.', 404)
            execute(db, cursor, 'SELECT COUNT(*) AS n FROM v5_messages WHERE sender_id=? AND created_at>?',
                    (user_id, time.time() - 60))
            if int(cursor.fetchone()['n'] or 0) >= 12:
                return err('خفف عدد الرسائل شوي.', 429)
            execute(db, cursor, '''INSERT INTO v5_messages
                (id,thread_id,sender_id,body,created_at,message_type) VALUES (?,?,?,?,?,'text')''',
                (secrets.token_hex(16), tid, user_id, body, time.time()))
            other = int(thread_row['seller_id'] if user_id == int(thread_row['buyer_id']) else thread_row['buyer_id'])
            sf.notice(db, cursor, other, 'message', 'رسالة يديدة', 'عندك رسالة في سوق المستعمل', '/messages/' + tid)
            db.commit()
        return {'ok': True}

    @app.post('/api/v5/messages/{tid}/image')
    async def send_message_image(tid: str, request: Request, file: UploadFile = File(...)):
        if deny(request):
            return err()
        user_id = uid(request)
        with sf.database() as (db, cursor):
            thread_row = member(db, cursor, tid, user_id)
            if not thread_row:
                return err('المحادثة مو موجودة.', 404)
            execute(db, cursor, 'SELECT COUNT(*) AS n FROM v5_messages WHERE sender_id=? AND created_at>?',
                    (user_id, time.time() - 60))
            if int(cursor.fetchone()['n'] or 0) >= 12:
                return err('انتظر قليلاً قبل إرسال صورة أخرى.', 429)
        if (file.content_type or '').lower() not in ('image/jpeg', 'image/png', 'image/webp'):
            return err('الصور المسموحة JPG وPNG وWEBP فقط.', 400)
        data = await file.read(5 * 1024 * 1024 + 1)
        if len(data) > 5 * 1024 * 1024:
            return err('حجم الصورة أكبر من 5 ميجابايت.', 413)
        try:
            image_url = await run_in_threadpool(_save_image, data, 'chat', 1600)
        except ValueError as exc:
            return err(str(exc), 400)
        with sf.database() as (db, cursor):
            thread_row = member(db, cursor, tid, user_id)
            if not thread_row:
                _delete_uploaded(image_url, 'chat')
                return err('المحادثة مو موجودة.', 404)
            now = time.time()
            execute(db, cursor, '''INSERT INTO v5_messages
                (id,thread_id,sender_id,body,created_at,message_type,image_url)
                VALUES (?,?,?,?,?,'image',?)''',
                (secrets.token_hex(16), tid, user_id, 'صورة', now, image_url))
            other = int(thread_row['seller_id'] if user_id == int(thread_row['buyer_id']) else thread_row['buyer_id'])
            sf.notice(db, cursor, other, 'message', 'صورة جديدة في المحادثة', 'أرسل لك الطرف الآخر صورة.', '/messages/' + tid)
            db.commit()
        return {'ok': True, 'image_url': image_url}

    @app.post('/api/v5/messages/{tid}/offer')
    async def send_offer_message(tid: str, request: Request):
        if deny(request):
            return err()
        try:
            payload = await request.json()
            amount = sf.number(payload.get('amount'))
            note = str(payload.get('note') or '').strip()[:300]
        except Exception:
            return err('أدخل قيمة عرض صحيحة.', 400)
        user_id = uid(request)
        with sf.database() as (db, cursor):
            thread_row = member(db, cursor, tid, user_id)
            if not thread_row or int(thread_row['buyer_id']) != user_id:
                return err('تقديم العرض متاح للمشتري فقط.', 403)
            execute(db, cursor, "SELECT title,negotiable,status,is_sold,user_id FROM used_listings WHERE id=?",
                    (thread_row['listing_id'],))
            listing = cursor.fetchone()
            if not listing or listing['status'] != 'approved' or int(listing.get('is_sold') or 0) or not listing.get('negotiable'):
                return err('الإعلان غير متاح للتفاوض.', 400)
            execute(db, cursor, 'SELECT COUNT(*) AS n FROM seeda_used_offers WHERE buyer_id=? AND created_at>?',
                    (user_id, time.time() - 3600))
            if int(cursor.fetchone()['n'] or 0) >= 10:
                return err('بلغت حد العروض خلال الساعة.', 429)
            offer_id = secrets.token_hex(16)
            now = time.time()
            execute(db, cursor, '''INSERT INTO seeda_used_offers
                (id,listing_id,buyer_id,seller_id,amount,note,created_at)
                VALUES (?,?,?,?,?,?,?)''',
                (offer_id, thread_row['listing_id'], user_id, thread_row['seller_id'], amount, note, now))
            execute(db, cursor, '''INSERT INTO v5_messages
                (id,thread_id,sender_id,body,created_at,message_type,offer_id)
                VALUES (?,?,?,?,?,'offer',?)''',
                (secrets.token_hex(16), tid, user_id, note or 'عرض سعر جديد', now, offer_id))
            sf.notice(db, cursor, int(thread_row['seller_id']), 'used_offer', 'عرض سعر جديد',
                      f'{listing["title"]}\n{amount:.3f} BHD', '/messages/' + tid)
            db.commit()
        return {'ok': True, 'offer_id': offer_id}

    @app.post('/messages/{tid}/review')
    def review(tid: str, request: Request, rating: int = Form(...), body: str = Form('')):
        if deny(request) or not 1 <= rating <= 5 or len(body) > 300:
            return err()
        user_id = uid(request)
        with sf.database() as (db, cursor):
            thread_row = member(db, cursor, tid, user_id)
            if not thread_row or int(thread_row['buyer_id']) != user_id:
                return err()
            execute(db, cursor, "SELECT id FROM seeda_used_offers WHERE listing_id=? AND buyer_id=? AND seller_id=? AND state='accepted'",
                    (thread_row['listing_id'], user_id, thread_row['seller_id']))
            if not cursor.fetchone():
                return err('التقييم متاح بعد قبول عرضك.', 400)
            execute(db, cursor, '''INSERT INTO v5_reviews VALUES (?,?,?,?,?,?)
                ON CONFLICT(thread_id) DO UPDATE SET rating=excluded.rating,body=excluded.body,created_at=excluded.created_at''',
                (tid, thread_row['seller_id'], user_id, rating, body, time.time()))
            db.commit()
        return RedirectResponse('/messages/' + tid, 303)

    @app.get('/api/v5/push/key')
    def key(request: Request):
        if not uid(request):
            return err('سجّل دخولك.', 401)
        return {'key': os.getenv('SEEDA_VAPID_PUBLIC', '') if push_ready() else ''}

    @app.post('/api/v5/push/subscribe')
    async def subscribe(request: Request):
        if deny(request) or not push_ready():
            return err()
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > 8000:
                return err('طلب طويل.', 413)
        try:
            payload = json.loads(raw)
            endpoint = payload['endpoint']
            keys = payload['keys']
            if not isinstance(endpoint, str) or len(endpoint) > 2048 or not push_endpoint(endpoint) or not push_key(keys['p256dh'], 65) or not push_key(keys['auth'], 16):
                raise ValueError()
        except Exception:
            return err('اشتراك غير مدعوم.', 400)
        user_id = uid(request)
        sub_id = hashlib.sha256(endpoint.encode()).hexdigest()
        with sf.database() as (db, cursor):
            execute(db, cursor, 'SELECT COUNT(*) AS n FROM v5_push WHERE user_id=? AND id<>?', (user_id, sub_id))
            if int(cursor.fetchone()['n'] or 0) >= 5:
                return err('الحد الأقصى خمسة أجهزة.', 429)
            execute(db, cursor, '''INSERT INTO v5_push VALUES (?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET user_id=excluded.user_id,subscription=excluded.subscription,created_at=excluded.created_at''',
                (sub_id, user_id, json.dumps({'endpoint': endpoint, 'keys': {'p256dh': keys['p256dh'], 'auth': keys['auth']}}), time.time()))
            db.commit()
        return {'ok': True}

    @app.post('/api/v5/push/unsubscribe')
    async def unsubscribe(request: Request):
        if deny(request):
            return err()
        try:
            payload = await request.json()
            endpoint = payload['endpoint']
            if not isinstance(endpoint, str) or len(endpoint) > 2048:
                raise ValueError()
        except Exception:
            return err('طلب غير صالح.', 400)
        with sf.database() as (db, cursor):
            execute(db, cursor, 'DELETE FROM v5_push WHERE id=? AND user_id=?',
                    (hashlib.sha256(endpoint.encode()).hexdigest(), uid(request)))
            db.commit()
        return {'ok': True}

    @app.post('/api/v63/used/{listing_id}/edit-request')
    async def used_edit_request(listing_id: int, request: Request):
        user_id = uid(request)
        if not user_id or not SF.same_origin(request):
            return err('سجّل دخولك أولاً.', 401)
        saved_images = []
        try:
            form = await request.form()
            raw_payload = {key: form.get(key) for key in ('title','description','category','condition','area','price','whatsapp','telegram','negotiable','has_box','has_warranty')}
            payload = validate_listing_edit(raw_payload)
            uploads = [up for up in form.getlist('photos') if getattr(up, 'filename', '')][:4]
            if form.get('remove_photos'):
                payload['images'] = []
            elif uploads:
                for upload in uploads:
                    image_url = SF.A._save_uploaded_used_image(upload)
                    if not image_url:
                        raise ValueError('تعذر حفظ إحدى الصور. تأكد أنها صورة سليمة وأقل من 8 ميجابايت.')
                    saved_images.append(image_url)
                payload['images'] = saved_images
        except ValueError as exc:
            if saved_images: SF.A._delete_used_image_files(saved_images)
            return err(str(exc), 400)
        except Exception:
            if saved_images: SF.A._delete_used_image_files(saved_images)
            return err('بيانات التعديل أو الصور غير صالحة.', 400)
        now = time.time()
        with SF.database() as (db, c):
            suffix = ' FOR UPDATE' if getattr(db, 'kind', '') == 'pg' else ''
            execute(db, c, 'SELECT id,user_id,status,is_sold FROM used_listings WHERE id=?' + suffix, (listing_id,))
            listing = c.fetchone()
            if not listing or int(listing['user_id']) != user_id:
                if saved_images: SF.A._delete_used_image_files(saved_images)
                return err('ما تقدر تعدل إعلان مو تابع لحسابك.', 403)
            if int(listing.get('is_sold') or 0):
                if saved_images: SF.A._delete_used_image_files(saved_images)
                return err('ما تقدر تعدل إعلان تم بيعه.', 409)
            execute(db, c, "SELECT id FROM v63_listing_edits WHERE listing_id=? AND user_id=? AND state='pending' LIMIT 1", (listing_id,user_id))
            if c.fetchone():
                if saved_images: SF.A._delete_used_image_files(saved_images)
                return err('عندك طلب تعديل قيد المراجعة بالفعل.', 409)
            edit_id = secrets.token_hex(16)
            execute(db, c, 'INSERT INTO v63_listing_edits(id,listing_id,user_id,payload,state,created_at) VALUES (?,?,?,?,?,?)',
                    (edit_id, listing_id, user_id, json.dumps(payload,ensure_ascii=False), 'pending', now))
            db.commit()
        return {'ok':True,'edit_id':edit_id,'state':'pending'}

    @app.get('/support', response_class=SF.HTMLResponse)
    def support_page(request: Request):
        user_id = uid(request)
        if not user_id:
            return RedirectResponse('/login', 303)
        body = '''<section class="support-chat-page"><div class="messages-page-head"><div><span class="eyebrow">مركز المساعدة</span><h1>محادثتك مع إدارة صيدة 💬</h1><p>اكتب استفسارك أو بلاغك، وفريق صيدة بيرد عليك من هنا.</p></div><a class="btn-outline" href="/me">حسابي</a></div><div class="support-chat-box"><div id="supportChatLog" class="wa-chat-log" role="log" aria-live="polite"></div><p id="supportChatStatus" class="wa-chat-status" role="status"></p><form id="supportChatForm" class="wa-chat-compose"><textarea id="supportChatText" rows="1" maxlength="1200" placeholder="اكتب رسالتك لإدارة صيدة..."></textarea><button type="submit">إرسال</button></form></div></section>'''
        script = r'''<script>(()=>{const log=document.getElementById('supportChatLog'),form=document.getElementById('supportChatForm'),input=document.getElementById('supportChatText'),status=document.getElementById('supportChatStatus');let last='';function add(m){const a=document.createElement('article');a.className='wa-message '+(m.mine?'wa-mine':'wa-theirs');const p=document.createElement('p');p.textContent=m.body;a.append(p);const meta=document.createElement('div');meta.className='wa-message-meta';const who=document.createElement('small');who.textContent=m.mine?'أنت':'إدارة صيدة';const tm=document.createElement('time');tm.textContent=new Date(Number(m.created_at)*1000).toLocaleString('ar-BH',{hour:'2-digit',minute:'2-digit'});meta.append(who,tm);a.append(meta);log.append(a)}async function load(){try{const r=await fetch('/api/support/messages',{cache:'no-store'});if(!r.ok)throw Error();const d=await r.json(),key=JSON.stringify(d.items);if(key===last)return;const bottom=log.scrollHeight-log.scrollTop-log.clientHeight<100;last=key;log.replaceChildren();(d.items||[]).forEach(add);if(bottom)log.scrollTop=log.scrollHeight}catch(e){status.textContent='تعذر تحميل المحادثة حالياً'}}form.onsubmit=async e=>{e.preventDefault();const body=input.value.trim();if(!body)return;const b=form.querySelector('button');b.disabled=true;try{const r=await fetch('/api/support/messages',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({body})});const d=await r.json();if(!r.ok||!d.ok)throw Error(d.error||'تعذر إرسال الرسالة');input.value='';status.textContent='تم إرسال رسالتك لإدارة صيدة';last='';await load()}catch(e){status.textContent=e.message}finally{b.disabled=false}};load();setInterval(()=>{if(!document.hidden)load()},5000)})();</script>'''
        return SF.private_page(request, 'محادثة إدارة صيدة', body, '', script)

    @app.get('/api/support/messages')
    def support_messages(request: Request):
        user_id = uid(request)
        if not user_id:
            return err('سجّل دخولك أولاً.', 401)
        now = time.time()
        with SF.database() as (db, c):
            execute(db, c, 'INSERT INTO v63_admin_threads(user_id,created_at,updated_at,admin_unread,user_unread) VALUES (?,?,?,?,0) ON CONFLICT(user_id) DO NOTHING', (user_id, now, now, 0))
            execute(db, c, "UPDATE v63_admin_messages SET read_at=COALESCE(read_at,?) WHERE user_id=? AND sender_role='admin' AND read_at IS NULL", (now, user_id))
            execute(db, c, 'UPDATE v63_admin_threads SET user_unread=0,updated_at=? WHERE user_id=?', (now, user_id))
            execute(db, c, 'SELECT id,sender_role,body,created_at,read_at FROM (SELECT id,sender_role,body,created_at,read_at FROM v63_admin_messages WHERE user_id=? ORDER BY created_at DESC LIMIT 200) recent ORDER BY created_at ASC', (user_id,))
            rows = c.fetchall(); db.commit()
        return {'items':[{'id':r['id'],'mine':r['sender_role']=='user','body':r['body'],'created_at':r['created_at'],'read_at':r.get('read_at')} for r in rows]}

    @app.post('/api/support/messages')
    async def support_send(request: Request):
        user_id = uid(request)
        if not user_id or not SF.same_origin(request):
            return err('سجّل دخولك أولاً.', 401)
        try:
            payload = await request.json(); body = str(payload.get('body') or '').strip()
        except Exception:
            return err('رسالة غير صالحة.', 400)
        if not 1 <= len(body) <= 1200:
            return err('اكتب رسالة من 1 إلى 1200 حرف.', 400)
        now = time.time()
        with SF.database() as (db, c):
            execute(db, c, "SELECT COUNT(*) AS n FROM v63_admin_messages WHERE user_id=? AND sender_role='user' AND created_at>?", (user_id, now-60))
            if int(c.fetchone()['n'] or 0) >= 10:
                return err('انتظر قليلاً قبل إرسال رسائل إضافية.', 429)
            execute(db, c, 'INSERT INTO v63_admin_threads(user_id,created_at,updated_at,admin_unread,user_unread) VALUES (?,?,?,?,0) ON CONFLICT(user_id) DO NOTHING', (user_id, now, now, 0))
            execute(db, c, 'INSERT INTO v63_admin_messages(id,user_id,sender_role,body,created_at) VALUES (?,?,?,?,?)', (secrets.token_hex(16), user_id, 'user', body, now))
            execute(db, c, 'UPDATE v63_admin_threads SET admin_unread=admin_unread+1,updated_at=? WHERE user_id=?', (now, user_id))
            db.commit()
        return {'ok':True}


def install_admin(app,admin_ok):
    def wants_json(request):
        return request.headers.get('x-requested-with','').lower() == 'xmlhttprequest' or 'application/json' in request.headers.get('accept','').lower()

    @app.post('/admin/v5/verify/{user_id}')
    async def verify(user_id: int, request: Request):
        if not admin_ok(request) or not SF.same_origin(request):
            return err('انتهت جلسة الإدارة أو لا تملك صلاحية تنفيذ القرار. سجّل دخول الإدارة مرة أخرى.', 403)
        try:
            content_type = request.headers.get('content-type', '').lower()
            if 'application/json' in content_type:
                payload = await request.json()
                state = str(payload.get('state') or '').strip()
            else:
                form = await request.form()
                state = str(form.get('state') or '').strip()
        except Exception:
            state = ''
        if state not in ('approved', 'rejected'):
            return err('اختار اعتماد أو رفض الطلب.', 400)
        with SF.database() as (db, c):
            suffix = ' FOR UPDATE' if getattr(db, 'kind', '') == 'pg' else ''
            execute(db, c, 'SELECT state FROM v5_verifications WHERE user_id=?' + suffix, (user_id,))
            current = c.fetchone()
            if not current:
                return err('طلب التوثيق غير موجود.', 404)
            if current.get('state') == state:
                return {'ok': True, 'state': state, 'already_reviewed': True} if wants_json(request) else RedirectResponse('/admin', 303)
            if current.get('state') != 'pending':
                return err('تمت مراجعة طلب التوثيق مسبقاً. حدّث لوحة الإدارة.', 409)
            execute(db, c, "UPDATE v5_verifications SET state=?,updated_at=? WHERE user_id=? AND state='pending'",
                    (state, time.time(), user_id))
            if c.rowcount != 1:
                execute(db, c, 'SELECT state FROM v5_verifications WHERE user_id=?', (user_id,))
                latest = c.fetchone()
                if latest and latest.get('state') == state:
                    db.commit()
                    return {'ok': True, 'state': state, 'already_reviewed': True} if wants_json(request) else RedirectResponse('/admin', 303)
                return err('تعذر تحديث حالة التوثيق بسبب تغيير متزامن. حدّث الصفحة وحاول مرة أخرى.', 409)
            audit(db, c, 'seller_' + state, user_id)
            db.commit()
            execute(db, c, 'SELECT state FROM v5_verifications WHERE user_id=?', (user_id,))
            verified = c.fetchone()
            if not verified or verified.get('state') != state:
                return err('لم يتم تأكيد حفظ القرار. حدّث الصفحة وحاول مرة أخرى.', 500)
        return {'ok': True, 'state': state} if wants_json(request) else RedirectResponse('/admin', 303)

    @app.post('/admin/v5/listing/{listing_id}')
    def listing(listing_id:int,request:Request,state:str=Form(...),note:str=Form('')):
        if not admin_ok(request) or not SF.same_origin(request) or state not in ('approved','rejected') or len(note)>300:
            return err('طلب غير مسموح أو بيانات غير صحيحة',403)
        with SF.database() as (db,c):
            suffix = ' FOR UPDATE' if getattr(db,'kind','') == 'pg' else ''
            execute(db,c,'SELECT user_id,status,title FROM used_listings WHERE id=?'+suffix,(listing_id,))
            row = c.fetchone()
            if not row:
                return err('الإعلان غير موجود',404)
            if row.get('status') == state:
                return {'ok':True,'state':state,'already_reviewed':True} if wants_json(request) else RedirectResponse('/admin',303)
            if row.get('status') != 'pending':
                return err('تمت مراجعة الإعلان مسبقاً',409)
            execute(db,c,"UPDATE used_listings SET status=?,admin_note=?,updated_at=? WHERE id=? AND status='pending'",(state,note,time.time(),listing_id))
            execute(db,c,'SELECT status FROM used_listings WHERE id=?',(listing_id,))
            verified = c.fetchone()
            if not verified or verified.get('status') != state:
                return err('لم يتم تأكيد حفظ القرار؛ حدّث الصفحة وحاول مرة أخرى',409)
            audit(db,c,'listing_'+state,listing_id)
            SF.notice(db,c,row['user_id'],'listing','تمت مراجعة إعلانك','تم النشر' if state=='approved' else 'تم رفض الإعلان: '+note,'/my-used')
            db.commit()
        SF.A._invalidate_summary_cache()
        return {'ok':True,'state':state,'listing_id':listing_id} if wants_json(request) else RedirectResponse('/admin',303)

    @app.post('/admin/v63/listing-edit/{edit_id}')
    async def review_listing_edit(edit_id: str, request: Request):
        if not admin_ok(request) or not SF.same_origin(request):
            return err('انتهت جلسة الإدارة أو لا تملك صلاحية تنفيذ القرار.', 403)
        try:
            form = await request.form()
            state = str(form.get('state') or '').strip()
            note = str(form.get('note') or '').strip()[:300]
        except Exception:
            return err('طلب غير صالح.', 400)
        if state not in ('approved', 'rejected') or not re.fullmatch(r'[a-f0-9]{32}', edit_id):
            return err('اختار اعتماد أو رفض طلب التعديل.', 400)
        with SF.database() as (db, c):
            suffix = ' FOR UPDATE' if getattr(db, 'kind', '') == 'pg' else ''
            execute(db, c, 'SELECT * FROM v63_listing_edits WHERE id=?' + suffix, (edit_id,))
            edit = c.fetchone()
            if not edit:
                return err('طلب التعديل غير موجود.', 404)
            if edit.get('state') != 'pending':
                return {'ok':True,'state':edit['state'],'already_reviewed':True} if wants_json(request) else RedirectResponse('/admin',303)
            payload = validate_listing_edit(json.loads(edit['payload']))
            old_images = None
            if state == 'approved':
                execute(db,c,'SELECT images_json FROM used_listings WHERE id=? AND user_id=?',(edit['listing_id'],edit['user_id']))
                current_listing = c.fetchone()
                if not current_listing:
                    return err('الإعلان غير موجود أو تغيّر مالكه.',409)
                old_images = current_listing.get('images_json')
                new_images_json = json.dumps(payload['images'],ensure_ascii=False) if payload.get('images') is not None else None
                execute(db, c, '''UPDATE used_listings SET title=?,description=?,category=?,condition=?,area=?,price=?,
                    negotiable=?,has_box=?,has_warranty=?,whatsapp=?,telegram=?,images_json=COALESCE(?,images_json),updated_at=? WHERE id=? AND user_id=?''',
                    (payload['title'],payload['description'],payload['category'],payload['condition'],payload['area'],payload['price'],
                     payload['negotiable'],payload['has_box'],payload['has_warranty'],payload['whatsapp'],payload['telegram'],new_images_json,time.time(),edit['listing_id'],edit['user_id']))
                if c.rowcount != 1:
                    return err('تعذر تحديث الإعلان؛ ربما تم حذفه أو تغيّر مالكه.', 409)
            execute(db, c, "UPDATE v63_listing_edits SET state=?,admin_note=?,reviewed_at=? WHERE id=? AND state='pending'", (state,note,time.time(),edit_id))
            if c.rowcount != 1:
                return err('تمت مراجعة الطلب من جلسة أخرى. حدّث الصفحة.', 409)
            audit(db,c,'listing_edit_'+state,edit_id)
            SF.notice(db,c,int(edit['user_id']),'listing_edit','تمت مراجعة طلب تعديل إعلانك', 'تم اعتماد التعديلات ونشرها.' if state=='approved' else 'تم رفض التعديلات.' + ((' السبب: '+note) if note else ''),'/my-used')
            db.commit()
        if state == 'approved' and payload.get('images') is not None:
            SF.A._delete_used_image_files(old_images)
        elif state == 'rejected' and payload.get('images') is not None:
            SF.A._delete_used_image_files(payload['images'])
        SF.A._invalidate_summary_cache()
        return {'ok':True,'state':state,'edit_id':edit_id} if wants_json(request) else RedirectResponse('/admin',303)

    @app.post('/admin/v63/users/{user_id}/ban')
    async def moderate_user(user_id: int, request: Request):
        if not admin_ok(request) or not SF.same_origin(request):
            return err('انتهت جلسة الإدارة أو لا تملك صلاحية تنفيذ القرار.', 403)
        try:
            payload = await request.json()
            banned = bool(payload.get('banned'))
            reason = str(payload.get('reason') or '').strip()[:300]
        except Exception:
            return err('بيانات الحظر غير صالحة.', 400)
        with SF.database() as (db,c):
            execute(db,c,'SELECT id,name,email,is_banned FROM users WHERE id=?',(user_id,)); user = c.fetchone()
            if not user:
                return err('الحساب غير موجود.',404)
            if banned:
                execute(db,c,'UPDATE users SET is_banned=1,ban_reason=?,banned_at=? WHERE id=?',(reason or 'مخالفة شروط الاستخدام',time.time(),user_id))
                audit(db,c,'user_banned',user_id)
            else:
                execute(db,c,'UPDATE users SET is_banned=0,ban_reason=NULL,banned_at=NULL WHERE id=?',(user_id,))
                audit(db,c,'user_unbanned',user_id)
            db.commit()
        return {'ok':True,'banned':banned,'user_id':user_id}

    @app.get('/admin/messages/{user_id}', response_class=SF.HTMLResponse)
    def admin_support_chat(user_id: int, request: Request):
        if not admin_ok(request):
            return RedirectResponse('/admin',303)
        with SF.database() as (db,c):
            execute(db,c,'SELECT id,name,email,is_banned FROM users WHERE id=?',(user_id,)); user = c.fetchone()
            if not user:
                return err('الحساب غير موجود.',404)
            execute(db,c,'INSERT INTO v63_admin_threads(user_id,created_at,updated_at,admin_unread,user_unread) VALUES (?,?,?,?,0) ON CONFLICT(user_id) DO NOTHING',(user_id,time.time(),time.time(),0)); db.commit()
        body = f'''<section class="support-chat-page"><div class="messages-page-head"><div><span class="eyebrow">محادثة إدارية خاصة</span><h1>محادثة مع {e(user.get('name') or user.get('email') or ('مستخدم #'+str(user_id)))}</h1><p>{e(user.get('email') or '')} · حساب #{user_id}</p></div><a class="btn-outline" href="/admin?user_q={quote(str(user.get('email') or user_id))}">رجوع للمستخدمين</a></div><div class="support-chat-box"><div id="supportChatLog" class="wa-chat-log" role="log" aria-live="polite"></div><p id="supportChatStatus" class="wa-chat-status" role="status"></p><form id="supportChatForm" class="wa-chat-compose"><textarea id="supportChatText" rows="1" maxlength="1200" placeholder="اكتب رسالة من إدارة صيدة..."></textarea><button type="submit">إرسال</button></form></div></section>'''
        script = f'''<script>(()=>{{const uid={int(user_id)},log=document.getElementById('supportChatLog'),form=document.getElementById('supportChatForm'),input=document.getElementById('supportChatText'),status=document.getElementById('supportChatStatus');let last='';function add(m){{const a=document.createElement('article');a.className='wa-message '+(m.mine?'wa-mine':'wa-theirs');const p=document.createElement('p');p.textContent=m.body;a.append(p);const meta=document.createElement('div');meta.className='wa-message-meta';const who=document.createElement('small');who.textContent=m.mine?'إدارة صيدة':'المستخدم';const tm=document.createElement('time');tm.textContent=new Date(Number(m.created_at)*1000).toLocaleString('ar-BH',{{hour:'2-digit',minute:'2-digit'}});meta.append(who,tm);a.append(meta);log.append(a)}}async function load(){{try{{const r=await fetch('/admin/api/messages/'+uid,{{cache:'no-store'}});if(!r.ok)throw Error();const d=await r.json(),key=JSON.stringify(d.items);if(key===last)return;const bottom=log.scrollHeight-log.scrollTop-log.clientHeight<100;last=key;log.replaceChildren();(d.items||[]).forEach(add);if(bottom)log.scrollTop=log.scrollHeight}}catch(e){{status.textContent='تعذر تحميل المحادثة'}}}}form.onsubmit=async e=>{{e.preventDefault();const body=input.value.trim();if(!body)return;const b=form.querySelector('button');b.disabled=true;try{{const r=await fetch('/admin/api/messages/'+uid,{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{body}})}});const d=await r.json();if(!r.ok||!d.ok)throw Error(d.error||'تعذر الإرسال');input.value='';status.textContent='تم إرسال الرسالة';last='';await load()}}catch(e){{status.textContent=e.message}}finally{{b.disabled=false}}}};load();setInterval(()=>{{if(!document.hidden)load()}},4000)}})();</script>'''
        return SF.page(request,'محادثة إدارة صيدة',body,'admin',script)

    @app.get('/admin/api/messages/{user_id}')
    def admin_support_messages(user_id: int, request: Request):
        if not admin_ok(request): return err('غير مصرح.',403)
        now=time.time()
        with SF.database() as (db,c):
            execute(db,c,'SELECT id FROM users WHERE id=?',(user_id,));
            if not c.fetchone(): return err('الحساب غير موجود.',404)
            execute(db,c,"UPDATE v63_admin_messages SET read_at=COALESCE(read_at,?) WHERE user_id=? AND sender_role='user' AND read_at IS NULL",(now,user_id))
            execute(db,c,'UPDATE v63_admin_threads SET admin_unread=0,updated_at=? WHERE user_id=?',(now,user_id))
            execute(db,c,'SELECT id,sender_role,body,created_at,read_at FROM (SELECT id,sender_role,body,created_at,read_at FROM v63_admin_messages WHERE user_id=? ORDER BY created_at DESC LIMIT 200) recent ORDER BY created_at ASC',(user_id,)); rows=c.fetchall();db.commit()
        return {'items':[{'id':r['id'],'mine':r['sender_role']=='admin','body':r['body'],'created_at':r['created_at'],'read_at':r.get('read_at')} for r in rows]}

    @app.post('/admin/api/messages/{user_id}')
    async def admin_support_send(user_id: int, request: Request):
        if not admin_ok(request) or not SF.same_origin(request): return err('غير مصرح.',403)
        try: payload=await request.json(); body=str(payload.get('body') or '').strip()
        except Exception: return err('رسالة غير صالحة.',400)
        if not 1<=len(body)<=1200:return err('اكتب رسالة من 1 إلى 1200 حرف.',400)
        now=time.time()
        with SF.database() as (db,c):
            execute(db,c,'SELECT id FROM users WHERE id=?',(user_id,))
            if not c.fetchone():return err('الحساب غير موجود.',404)
            execute(db,c,'INSERT INTO v63_admin_threads(user_id,created_at,updated_at,admin_unread,user_unread) VALUES (?,?,?,?,0) ON CONFLICT(user_id) DO NOTHING',(user_id,now,now,0))
            execute(db,c,'INSERT INTO v63_admin_messages(id,user_id,sender_role,body,created_at) VALUES (?,?,?,?,?)',(secrets.token_hex(16),user_id,'admin',body,now))
            execute(db,c,'UPDATE v63_admin_threads SET user_unread=user_unread+1,updated_at=? WHERE user_id=?',(now,user_id))
            SF.notice(db,c,user_id,'support','رسالة من إدارة صيدة',body[:240],'/support')
            db.commit()
        return {'ok':True}


# Actions use an exact catalog URL; prices, titles and keys are read server-side.
def install_actions(app,sf):
    @app.post('/api/v5/chat-action')
    async def action(request:Request):
        if deny(request):return err()
        raw=bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw)>10000:return err('طلب طويل',413)
        try:
            p=json.loads(raw);url=p['url'];kind=p['kind'];price=sf.number(p.get('target_price'))
            if kind not in ('favorite','target') or not isinstance(url,str) or len(url)>4096 or not sf.safe_url(url):raise ValueError()
            if p.get('target_price') is not None and price is None:raise ValueError()
        except Exception:return err('طلب غير صالح',400)
        u=uid(request)
        def find_or_save():
            from datetime import datetime,timezone
            with sf.database() as (db,c):
                execute(db,c,'SELECT sku,name,current_price,product_url FROM products WHERE product_url=? AND COALESCE(in_stock,1)=1 AND current_price>0 ORDER BY updated_at DESC LIMIT 1',(url,));r=c.fetchone()
                if not r:return False
                if kind=='favorite':
                    created=time.time()
                    if getattr(db,'kind','')=='pg':
                        c.execute("SELECT a.atttypid::regtype::text AS data_type FROM pg_attribute a WHERE a.attrelid=to_regclass('saved_deals') AND a.attname='created_at' AND NOT a.attisdropped");col=c.fetchone();dtype=str(col['data_type'] if col else '')
                        if dtype.startswith('timestamp'):created=datetime.now(timezone.utc) if 'with time zone' in dtype else datetime.now(timezone.utc).replace(tzinfo=None)
                    execute(db,c,'INSERT INTO saved_deals(user_id,deal_key,title,price,url,created_at) VALUES (?,?,?,?,?,?) ON CONFLICT(user_id,deal_key) DO NOTHING',(u,str(r['sku']),r['name'],f'{float(r["current_price"]):.3f} BHD',r['product_url'],created));db.commit()
                return True
        if not await run_in_threadpool(find_or_save):return err('المنتج مو موجود في الكتالوج الحين',404)
        if kind=='favorite':return {'ok':True,'saved':True}
        # Delegate to the original target route with its authentication, limits and validation.
        payload={'product_url':url,'notify_on':'target_price' if price is not None else 'drop_only','target_price':price}
        async def receive():return {'type':'http.request','body':json.dumps(payload).encode(),'more_body':False}
        import asyncio
        original=Request(request.scope,receive=receive)
        return await run_in_threadpool(lambda:asyncio.run(sf.A.api_targets_add(original)))

