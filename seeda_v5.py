"""V5 additive account, marketplace, push and administration services."""
import os, time, json, secrets, hashlib, base64, re, hmac, logging
from urllib.parse import urlsplit
from fastapi import Request, Form
from fastapi.responses import RedirectResponse, JSONResponse
from starlette.concurrency import run_in_threadpool
LOG=logging.getLogger('seeda.v5')
SF=None

def schema(conn):
    c=conn.cursor(); real='DOUBLE PRECISION' if getattr(conn,'kind','')=='pg' else 'REAL'
    for s in [f'''CREATE TABLE IF NOT EXISTS v5_threads(id TEXT PRIMARY KEY, listing_id INTEGER NOT NULL,buyer_id INTEGER NOT NULL,seller_id INTEGER NOT NULL,created_at {real} NOT NULL, UNIQUE(listing_id,buyer_id))''',
    f'''CREATE TABLE IF NOT EXISTS v5_messages(id TEXT PRIMARY KEY, thread_id TEXT NOT NULL,sender_id INTEGER NOT NULL,body TEXT NOT NULL,created_at {real} NOT NULL)''',
    f'''CREATE TABLE IF NOT EXISTS v5_reviews(thread_id TEXT PRIMARY KEY,seller_id INTEGER NOT NULL,buyer_id INTEGER NOT NULL,rating INTEGER NOT NULL,body TEXT NOT NULL,created_at {real} NOT NULL)''',
    f'''CREATE TABLE IF NOT EXISTS v5_verifications(user_id INTEGER PRIMARY KEY,state TEXT NOT NULL,requested_at {real} NOT NULL,updated_at {real} NOT NULL)''',
    f'''CREATE TABLE IF NOT EXISTS v5_push(id TEXT PRIMARY KEY,user_id INTEGER NOT NULL,subscription TEXT NOT NULL,created_at {real} NOT NULL)''',
    f'''CREATE TABLE IF NOT EXISTS v5_push_delivery(sub_id TEXT NOT NULL,notice_id TEXT NOT NULL,state TEXT NOT NULL,attempts INTEGER NOT NULL,next_at {real} NOT NULL,PRIMARY KEY(sub_id,notice_id))''',
    f'''CREATE TABLE IF NOT EXISTS v5_admin_audit(id TEXT PRIMARY KEY,action TEXT NOT NULL,subject TEXT NOT NULL,created_at {real} NOT NULL)''',
    'CREATE INDEX IF NOT EXISTS v5_msg_thread ON v5_messages(thread_id,created_at)',
    'CREATE INDEX IF NOT EXISTS v5_msg_sender ON v5_messages(sender_id,created_at)',
    'CREATE INDEX IF NOT EXISTS v5_thread_seller ON v5_threads(seller_id)',
    'CREATE INDEX IF NOT EXISTS v5_thread_buyer ON v5_threads(buyer_id)',
    'CREATE INDEX IF NOT EXISTS v5_reviews_seller ON v5_reviews(seller_id)',
    'CREATE INDEX IF NOT EXISTS v5_push_user ON v5_push(user_id)']:
        c.execute(s)

def e(v):return SF.e(v)
def execute(db,c,q,p=()):return SF.sql(db,c,q,p)
def uid(req):return SF.user_id(req)
def deny(req):return not uid(req) or not SF.same_origin(req)
def err(msg='طلب غير مسموح',status=403):return SF.error(msg,status)
def audit(db,c,action,subject):execute(db,c,'INSERT INTO v5_admin_audit VALUES (?,?,?,?)',(secrets.token_hex(16),action,str(subject),time.time()))
def member(db,c,tid,u):
    execute(db,c,'SELECT * FROM v5_threads WHERE id=? AND (buyer_id=? OR seller_id=?)',(tid,u,u));return c.fetchone()

def seller_panel(listing_id,user,owner,row):
    if row.get('status')!='approved':return ''
    try:
        with SF.database() as (db,c):
            execute(db,c,'SELECT state FROM v5_verifications WHERE user_id=?',(row['user_id'],));v=c.fetchone()
            execute(db,c,'SELECT AVG(rating) AS avg, COUNT(*) AS n FROM v5_reviews WHERE seller_id=?',(row['user_id'],));r=c.fetchone()
        label='طلب توثيق راجعته الإدارة' if v and v['state']=='approved' else 'بائع غير موثّق'
        stars=f'{float(r["avg"]):.1f}/5 ({r["n"]} تقييم)' if r and r['n'] else 'لا توجد تقييمات بعد'
    except Exception: label='حالة التوثيق غير متاحة';stars=''
    button=f'<form method="post" action="/messages/start/{int(listing_id)}"><button class="btn-primary">💬 كلّم البائع داخل صيدة</button></form>' if user and not owner and not row.get('is_sold') else ''
    return f'<section class="hero-showcase"><h3>عن البائع</h3><p>{e(label)} · {e(stars)}</p><a href="/seller/{int(row["user_id"])}">تقييمات البائع</a><p>التوثيق الإداري لا يضمن جودة المنتج أو هوية البائع.</p>{button}</section>'

def admin_panel():
    with SF.database() as (db,c):
        for q,key in [('SELECT COUNT(*) AS n FROM v5_threads','threads'),('SELECT COUNT(*) AS n FROM v5_messages','messages'),('SELECT COUNT(*) AS n FROM v5_push','push')]:
            c.execute(q)
            if key=='threads': threads=c.fetchone()['n']
            elif key=='messages': messages=c.fetchone()['n']
            else: push=c.fetchone()['n']
        c.execute("SELECT user_id,state,requested_at FROM v5_verifications ORDER BY requested_at DESC LIMIT 100");v=c.fetchall()
        c.execute('SELECT store,COUNT(*) AS n,MAX(updated_at) AS latest FROM products GROUP BY store ORDER BY n DESC');stores=c.fetchall()
        c.execute("SELECT id,title,description,price,area,status FROM used_listings WHERE status='pending' ORDER BY created_at DESC LIMIT 50");pending=c.fetchall()
        c.execute('SELECT action,subject,created_at FROM v5_admin_audit ORDER BY created_at DESC LIMIT 30');logs=c.fetchall()
    rows=[[e(x['user_id']),e(x['state']),f'<form method="post" action="/admin/v5/verify/{int(x["user_id"])}"><button name="state" value="approved" class="btn-outline">اعتماد</button> <button name="state" value="rejected" class="btn-outline">رفض / إلغاء</button></form>'] for x in v]
    listing_rows=[[f'<strong>#{int(x["id"])} {e(x["title"])}</strong><p>{e(x["description"])}</p><p>{e(x["price"])} BHD · {e(x["area"])}</p>',f'<form method="post" action="/admin/v5/listing/{int(x["id"])}"><input name="note" maxlength="300" placeholder="سبب القرار"><button name="state" value="approved" class="btn-outline">نشر</button><button name="state" value="rejected" class="btn-outline">رفض</button></form>'] for x in pending]
    return f'''<section class="hero-showcase"><h2>مركز إدارة V5</h2><p>المحادثات: {threads} · الرسائل: {messages} · أجهزة Push: {push}</p><p>Gemini: {e(os.getenv('SEEDA_AI_MODEL','gemini-3.5-flash-lite'))} · Push: {'مفعّل بالإعدادات' if push_ready() else 'غير مفعّل'}</p><h3>طلبات التوثيق (مراجعة يدوية خارج الموقع قبل الاعتماد)</h3>{SF.table(['رقم الحساب','الحالة','الإجراء'],rows)}<h3>إعلانات المستعمل قيد المراجعة</h3>{SF.table(['الإعلان','القرار'],listing_rows)}<h3>آخر تحديث للكتالوج حسب المتجر</h3>{SF.table(['المتجر','المنتجات','آخر تحديث'],[[e(x['store']),e(x['n']),e(x['latest'])] for x in stores])}<h3>سجل قرارات الإدارة</h3>{SF.table(['الإجراء','المرجع','الوقت'],[[e(x['action']),e(x['subject']),e(SF.A.format_time_ago(x['created_at']))] for x in logs])}<p>النسخ الاحتياطي: شغّل seeda_backup.py من جهاز موثوق؛ لا يتم عرض بيانات العملاء أو مفاتيح الخدمات هنا.</p></section>'''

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


def install(app,sf):
    global SF;SF=sf
    @app.get('/me')
    def me(request:Request):
        u=uid(request)
        if not u:return RedirectResponse('/login',303)
        with sf.database() as (db,c):
            vals=[]
            for q in ['SELECT COUNT(*) AS n FROM watched_targets WHERE user_id=? AND is_active=1','SELECT COUNT(*) AS n FROM saved_deals WHERE user_id=?','SELECT COUNT(*) AS n FROM seeda_notifications WHERE user_id=? AND read_at IS NULL','SELECT COUNT(*) AS n FROM used_listings WHERE user_id=?']:
                execute(db,c,q,(u,));vals.append(c.fetchone()['n'])
            execute(db,c,'SELECT state FROM v5_verifications WHERE user_id=?',(u,));v=c.fetchone()
        links=[('/targets','🎯 استهدافاتي',vals[0]),('/wishlist','⭐ مفضلتي',vals[1]),('/notifications','🔔 تنبيهاتي',vals[2]),('/my-used','📦 إعلاناتي',vals[3]),('/messages','💬 محادثاتي',''),('/offers','🤝 عروضي','')]
        body='<section class="hero-showcase"><h1>صيدي — هلا والله</h1><div class="products-grid">'+''.join(f'<a class="stat-item" href="{p}"><strong>{e(n)}</strong><span>{e(l)}</span></a>' for p,l,n in links)+f'''</div><h2>توثيق البائع</h2><p>حالة الطلب: {e({'approved':'راجعته الإدارة','pending':'قيد المراجعة','rejected':'مرفوض'}.get(v['state'],'غير معروف') if v else 'لم تطلب بعد')}</p><p>التوثيق مراجعة يدوية من الإدارة، مو تحقق تلقائي من الهوية أو الهاتف.</p><form method="post" action="/api/v5/verify"><button class="btn-outline">اطلب توثيق حساب البيع</button></form><h2>إشعارات الجهاز</h2><button id="v5Push" class="btn-primary">فعّل الإشعارات</button> <button id="v5PushOff" class="btn-outline">وقف الإشعارات</button><p id="v5PushStatus" role="status"></p></section>'''
        return sf.private_page(request,'صيدي',body,'',PUSH_UI)
    @app.post('/api/v5/verify')
    def verify(request:Request):
        if deny(request):return err()
        u=uid(request);now=time.time()
        with sf.database() as (db,c):
            execute(db,c,"INSERT INTO v5_verifications VALUES (?,'pending',?,?) ON CONFLICT(user_id) DO UPDATE SET state='pending',requested_at=excluded.requested_at,updated_at=excluded.updated_at WHERE v5_verifications.state='rejected' AND v5_verifications.updated_at<?",(u,now,now,now-86400));db.commit()
        return RedirectResponse('/me',303)
    @app.get('/seller/{seller_id}')
    def seller(seller_id:int,request:Request):
        with sf.database() as (db,c):
            execute(db,c,'SELECT state FROM v5_verifications WHERE user_id=?',(seller_id,));v=c.fetchone()
            execute(db,c,'SELECT rating,body FROM v5_reviews WHERE seller_id=? ORDER BY created_at DESC LIMIT 50',(seller_id,));rows=c.fetchall()
        return sf.page(request,'تقييم البائع',f'<section class="hero-showcase"><h1>تقييمات البائع</h1><p>{"راجعته الإدارة" if v and v["state"]=="approved" else "غير موثّق"}</p>'+sf.table(['التقييم','التعليق'],[[e(r['rating'])+'/5',e(r['body'])] for r in rows])+'</section>')
    @app.post('/messages/start/{listing_id}')
    def start(listing_id:int,request:Request):
        if deny(request):return err()
        u=uid(request)
        with sf.database() as (db,c):
            execute(db,c,"SELECT user_id FROM used_listings WHERE id=? AND status='approved' AND COALESCE(is_sold,0)=0",(listing_id,));r=c.fetchone()
            if not r or int(r['user_id'])==u:return err('الإعلان مو متاح',404)
            execute(db,c,'INSERT INTO v5_threads VALUES (?,?,?,?,?) ON CONFLICT(listing_id,buyer_id) DO NOTHING',(secrets.token_hex(16),listing_id,u,r['user_id'],time.time()));execute(db,c,'SELECT id FROM v5_threads WHERE listing_id=? AND buyer_id=?',(listing_id,u));tid=c.fetchone()['id'];db.commit()
        return RedirectResponse('/messages/'+tid,303)
    @app.get('/messages')
    def messages(request:Request):
        u=uid(request)
        if not u:return RedirectResponse('/login',303)
        with sf.database() as (db,c):
            execute(db,c,'SELECT t.id,t.listing_id,l.title FROM v5_threads t LEFT JOIN used_listings l ON l.id=t.listing_id WHERE t.buyer_id=? OR t.seller_id=? ORDER BY t.created_at DESC LIMIT 100',(u,u));rows=c.fetchall()
        return sf.private_page(request,'محادثاتي','<section class="hero-showcase"><h1>محادثاتي</h1>'+''.join(f'<p><a class="btn-outline" href="/messages/{e(r["id"])}">{e(r["title"] or "إعلان محذوف")}</a></p>' for r in rows)+'</section>')
    @app.get('/messages/{tid}')
    def thread(tid:str,request:Request):
        u=uid(request)
        if not u:return RedirectResponse('/login',303)
        with sf.database() as (db,c):
            t=member(db,c,tid,u)
            if not t:return err('المحادثة مو موجودة',404)
        review=f'<form method="post" action="/messages/{e(tid)}/review"><label>تقييم تعامل البائع</label><select name="rating">'+''.join(f'<option>{n}</option>' for n in range(5,0,-1))+'</select><input name="body" maxlength="300" placeholder="تعليق اختياري"><button class="btn-outline">احفظ التقييم</button></form>' if u==int(t['buyer_id']) else ''
        body=f'''<section class="hero-showcase"><h1>محادثة خاصة</h1><a href="/used/{int(t['listing_id'])}">شوف الإعلان</a><p>لا ترسل رموز التحقق أو بيانات الدفع. الرسائل خاصة بطرفي المحادثة وليست مشفرة طرفًا لطرف.</p><div id="v5Log" role="log" style="max-height:440px;overflow:auto"></div><form id="v5Send"><textarea id="v5Text" maxlength="1200" required placeholder="اكتب رسالتك"></textarea><button class="btn-primary">إرسال</button></form><p id="v5Msg" role="status"></p>{review}</section>'''
        script=r'''<script>(()=>{const path=location.pathname.replace('/messages/','/api/v5/messages/'),log=document.getElementById('v5Log'),form=document.getElementById('v5Send'),text=document.getElementById('v5Text'),msg=document.getElementById('v5Msg');let last='';async function load(){try{let r=await fetch(path,{cache:'no-store'});if(!r.ok)throw Error();let d=await r.json(),k=JSON.stringify(d.items);if(k===last)return;last=k;log.replaceChildren();for(const m of d.items){let p=document.createElement('p');p.className='stat-item';p.style.textAlign=m.mine?'right':'left';p.textContent=(m.mine?'أنت: ':'الطرف الثاني: ')+m.body;log.append(p)}log.scrollTop=log.scrollHeight}catch{msg.textContent='تعذر تحديث المحادثة'}}form.onsubmit=async e=>{e.preventDefault();let b=form.querySelector('button');b.disabled=true;try{let r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({body:text.value})});let d=await r.json();if(!r.ok)throw Error(d.error||'تعذر الإرسال');text.value='';msg.textContent='تم الإرسال';await load()}catch(e){msg.textContent=e.message}finally{b.disabled=false}};load();setInterval(()=>{if(!document.hidden)load()},7000)})();</script>'''
        return sf.private_page(request,'محادثة',body,'',script)
    @app.get('/api/v5/messages/{tid}')
    def read(tid:str,request:Request):
        u=uid(request)
        if not u:return err('سجّل دخولك',401)
        with sf.database() as (db,c):
            if not member(db,c,tid,u):return err('المحادثة مو موجودة',404)
            execute(db,c,'SELECT id,sender_id,body,created_at FROM v5_messages WHERE thread_id=? ORDER BY created_at DESC,id DESC LIMIT 100',(tid,));rows=c.fetchall()
        return JSONResponse({'items':[{'id':r['id'],'mine':int(r['sender_id'])==u,'body':r['body'],'created_at':r['created_at']} for r in reversed(rows)]},headers={'Cache-Control':'no-store'})
    @app.post('/api/v5/messages/{tid}')
    async def send(tid:str,request:Request):
        if deny(request):return err()
        raw=bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw)>10000:return err('الرسالة طويلة',413)
        try:body=json.loads(raw).get('body','').strip()
        except Exception:return err('رسالة غير صالحة',400)
        if not 1<=len(body)<=1200:return err('اكتب رسالة من 1 إلى 1200 حرف',400)
        u=uid(request)
        def save():
            with sf.database() as (db,c):
                t=member(db,c,tid,u)
                if not t:return err('المحادثة مو موجودة',404)
                execute(db,c,'SELECT COUNT(*) AS n FROM v5_messages WHERE sender_id=? AND created_at>?',(u,time.time()-60))
                if c.fetchone()['n']>=12:return err('خفف عدد الرسائل شوي',429)
                execute(db,c,'INSERT INTO v5_messages VALUES (?,?,?,?,?)',(secrets.token_hex(16),tid,u,body,time.time()));other=t['seller_id'] if u==int(t['buyer_id']) else t['buyer_id'];sf.notice(db,c,other,'message','رسالة يديدة','عندك رسالة في سوق المستعمل','/messages/'+tid);db.commit()
            return {'ok':True}
        return await run_in_threadpool(save)
    @app.post('/messages/{tid}/review')
    def review(tid:str,request:Request,rating:int=Form(...),body:str=Form('')):
        if deny(request) or not 1<=rating<=5 or len(body)>300:return err()
        u=uid(request)
        with sf.database() as (db,c):
            t=member(db,c,tid,u)
            if not t or int(t['buyer_id'])!=u:return err()
            # Only buyer with an accepted offer, not proof of completed sale.
            execute(db,c,"SELECT id FROM seeda_used_offers WHERE listing_id=? AND buyer_id=? AND seller_id=? AND state='accepted'",(t['listing_id'],u,t['seller_id']))
            if not c.fetchone():return err('التقييم متاح بعد قبول عرضك',400)
            execute(db,c,'INSERT INTO v5_reviews VALUES (?,?,?,?,?,?) ON CONFLICT(thread_id) DO UPDATE SET rating=excluded.rating,body=excluded.body,created_at=excluded.created_at',(tid,t['seller_id'],u,rating,body,time.time()));db.commit()
        return RedirectResponse('/messages/'+tid,303)
    @app.get('/api/v5/push/key')
    def key(request:Request):
        if not uid(request):return err('سجّل دخولك',401)
        return {'key':os.getenv('SEEDA_VAPID_PUBLIC','') if push_ready() else ''}
    @app.post('/api/v5/push/subscribe')
    async def subscribe(request:Request):
        if deny(request) or not push_ready():return err()
        raw=bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw)>8000:return err('طلب طويل',413)
        try:
            p=json.loads(raw);url=p['endpoint'];keys=p['keys']
            if not isinstance(url,str) or len(url)>2048 or not push_endpoint(url) or not push_key(keys['p256dh'],65) or not push_key(keys['auth'],16):raise ValueError()
        except Exception:return err('اشتراك غير مدعوم',400)
        u=uid(request);sid=hashlib.sha256(url.encode()).hexdigest()
        with sf.database() as (db,c):
            execute(db,c,'SELECT COUNT(*) AS n FROM v5_push WHERE user_id=? AND id<>?',(u,sid))
            if c.fetchone()['n']>=5:return err('الحد الأقصى خمسة أجهزة',429)
            execute(db,c,'INSERT INTO v5_push VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET user_id=excluded.user_id,subscription=excluded.subscription,created_at=excluded.created_at',(sid,u,json.dumps({'endpoint':url,'keys':{'p256dh':keys['p256dh'],'auth':keys['auth']}}),time.time()));db.commit()
        return {'ok':True}
    @app.post('/api/v5/push/unsubscribe')
    async def unsubscribe(request:Request):
        if deny(request):return err()
        try:p=await request.json();url=p['endpoint'];assert isinstance(url,str) and len(url)<=2048
        except Exception:return err('طلب غير صالح',400)
        with sf.database() as (db,c):
            execute(db,c,'DELETE FROM v5_push WHERE id=? AND user_id=?',(hashlib.sha256(url.encode()).hexdigest(),uid(request)));db.commit()
        return {'ok':True}

def install_admin(app,admin_ok):
    @app.post('/admin/v5/verify/{user_id}')
    def verify(user_id:int,request:Request,state:str=Form(...)):
        if not admin_ok(request) or not SF.same_origin(request) or state not in ('approved','rejected'):return err()
        with SF.database() as (db,c):
            execute(db,c,'UPDATE v5_verifications SET state=?,updated_at=? WHERE user_id=?',(state,time.time(),user_id))
            if c.rowcount!=1:return err('الطلب غير موجود',404)
            audit(db,c,'seller_'+state,user_id);db.commit()
        return RedirectResponse('/admin',303)


    @app.post('/admin/v5/listing/{listing_id}')
    def listing(listing_id:int,request:Request,state:str=Form(...),note:str=Form('')):
        if not admin_ok(request) or not SF.same_origin(request) or state not in ('approved','rejected') or len(note)>300:return err()
        with SF.database() as (db,c):
            execute(db,c,"SELECT user_id FROM used_listings WHERE id=? AND status='pending'",(listing_id,));r=c.fetchone()
            if not r:return err('الإعلان مو متاح للمراجعة',404)
            execute(db,c,"UPDATE used_listings SET status=?,admin_note=?,updated_at=? WHERE id=? AND status='pending'",(state,note,time.time(),listing_id))
            if c.rowcount!=1:return err('تمت مراجعة الإعلان',409)
            audit(db,c,'listing_'+state,listing_id);SF.notice(db,c,r['user_id'],'listing','تمت مراجعة إعلانك','تم النشر' if state=='approved' else 'تم رفض الإعلان: '+note,'/my-used');db.commit()
        SF.A._invalidate_summary_cache()
        return RedirectResponse('/admin',303)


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

