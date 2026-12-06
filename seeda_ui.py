"""Seeda V4.6 presentation layer and public information / authenticated feedback."""
import os
import secrets
import re
import time
from fastapi import Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse

CSS = r'''<style id="seeda-premium-v46">
:root{--seeda-motion:cubic-bezier(.2,.75,.24,1);--seeda-shadow:0 12px 32px #0002;--seeda-accent:#ff3757}
html{scroll-behavior:smooth}body{background-image:radial-gradient(ellipse at 90% 0%,rgba(206,17,38,.09),transparent 36%),radial-gradient(ellipse at 0% 28%,rgba(56,189,248,.045),transparent 32%);background-attachment:fixed}
.navbar{backdrop-filter:blur(16px);-webkit-backdrop-filter:blur(16px);box-shadow:0 8px 28px #0002}
.nav-link,.btn-primary,.btn-outline,.theme-btn,.btn-buy,.btn-hist,.strip-arrow,.nav-search button,.card-actions button,.card-actions a,.footer-col a,.seeda-info a{transition:transform .22s var(--seeda-motion),background .22s,color .22s,box-shadow .22s,border-color .22s;}
.nav-link{position:relative}.nav-link::after{content:"";position:absolute;bottom:3px;right:18%;left:18%;height:2px;border-radius:3px;background:currentColor;transform:scaleX(0);transition:transform .22s;pointer-events:none}.nav-link.active::after,.nav-link:hover::after{transform:scaleX(1)}
.hero-box{position:relative;isolation:isolate;overflow:hidden;border:1px solid #ed355635;box-shadow:0 18px 55px #0002;background-image:linear-gradient(125deg,rgba(206,17,38,.10),transparent 52%,rgba(56,189,248,.05));}
.hero-box::before{content:"";position:absolute;z-index:-1;pointer-events:none;width:360px;height:360px;border-radius:50%;inset:-220px auto auto -100px;background:radial-gradient(circle,#ff315b26,transparent 70%);animation:seedaAura 8s ease-in-out infinite alternate}
.hero-title span{color:var(--bh-red-bright)}.hero-showcase{box-shadow:0 10px 32px #0001;border-radius:20px;transition:border-color .25s,box-shadow .25s}
.deal-card,.store-card,.cat-card,.stat-item{transition:transform .25s var(--seeda-motion),box-shadow .25s,border-color .25s,background .25s;box-shadow:0 6px 18px #0001;}
.deal-card{border-radius:19px;overflow:hidden}.deal-thumb{overflow:hidden}.deal-thumb img{transition:transform .42s var(--seeda-motion)}
.deal-card:focus-within,.store-card:focus-visible,.cat-card:focus-visible{border-color:var(--seeda-accent);box-shadow:0 0 0 2px #ff375733}
@media(hover:hover) and (pointer:fine){.deal-card:hover{transform:translateY(-6px);border-color:#ff375777;box-shadow:0 18px 35px #0003,0 0 0 1px #ff37571a}.deal-card:hover .deal-thumb img{transform:scale(1.055)}.store-card:hover,.cat-card:hover,.stat-item:hover{transform:translateY(-4px);box-shadow:0 12px 28px #0003;border-color:#ff37575c}.hero-showcase:hover{border-color:#ff375744}.btn-primary:hover,.btn-buy:hover{transform:translateY(-2px);box-shadow:0 9px 24px #ed15384d}.btn-outline:hover,.btn-hist:hover,.theme-btn:hover,.strip-arrow:hover,.nav-search button:hover,.card-actions button:hover{transform:translateY(-2px);border-color:#ff375777}.footer-col a:hover,.seeda-footer-links a:hover{color:var(--bh-red-bright);text-decoration:underline;text-underline-offset:4px}.seeda-footer-tile:hover{transform:translateY(-3px);border-color:#ff375777;box-shadow:0 8px 20px #0002}}
button:active,.btn-primary:active,.btn-outline:active{transform:scale(.97)}a:focus-visible,button:focus-visible,input:focus-visible,textarea:focus-visible,select:focus-visible{outline:2px solid var(--bh-cyan);outline-offset:3px}
.live-dot{animation:seedaPulse 2.2s ease-in-out infinite}.seeda-animated-orb{animation:seedaFloat 4s ease-in-out infinite}.seeda-animated-orb img{transition:transform .35s}.seeda-animated-orb:hover img{transform:scale(1.06)}
@keyframes seedaPulse{0%,100%{box-shadow:0 0 0 0 #10b98155}60%{box-shadow:0 0 0 6px #10b98100}}@keyframes seedaFloat{0%,100%{translate:0 0}50%{translate:0 -5px}}@keyframes seedaAura{to{transform:translate(50px,25px) scale(1.22)}}
.seeda-footer{position:relative;overflow:hidden;padding:32px 0 24px;margin-top:auto;border-top:1px solid #ff37572b;background:var(--bg-surface)}.seeda-footer::before{content:"";position:absolute;top:0;left:0;right:0;height:2px;background:linear-gradient(90deg,transparent,#ce1126,#ff8392,transparent);pointer-events:none}
.seeda-footer-intro{display:flex;justify-content:space-between;align-items:center;gap:18px;flex-wrap:wrap;padding:0 0 22px;margin-bottom:25px;border-bottom:1px solid var(--border-color)}.seeda-footer-intro strong{font-size:1.13rem}.seeda-footer-intro p{font-size:.86rem;color:var(--text-secondary)}.seeda-footer-tiles{display:flex;gap:10px;flex-wrap:wrap}.seeda-footer-tile{display:inline-flex;align-items:center;gap:8px;padding:10px 14px;background:var(--bg-card);border:1px solid var(--border-color);border-radius:13px;font-weight:800;font-size:.86rem;transition:transform .24s,border-color .24s,box-shadow .24s}.seeda-footer .footer-grid{grid-template-columns:1.3fr 1fr 1fr 1.25fr;gap:24px}.seeda-footer .footer-col p{line-height:1.85;font-size:.84rem;color:var(--text-secondary)}.seeda-footer .footer-col ul{gap:9px}.seeda-footer .footer-col h4{color:var(--text-primary)}.seeda-footer-links{display:flex;gap:15px;align-items:center;justify-content:center;flex-wrap:wrap;margin-top:9px}.seeda-footer .footer-bottom{padding-bottom:50px}.seeda-footer-links a{font-size:.82rem;transition:color .2s}
.seeda-info{max-width:920px;margin:28px auto 40px;line-height:1.9}.seeda-info-head{padding:30px;border-radius:24px;background:linear-gradient(135deg,#ce11261a,transparent 75%),var(--bg-card);border:1px solid var(--border-color);margin-bottom:18px;box-shadow:var(--seeda-shadow)}.seeda-info-head .eyebrow{font-size:.78rem;font-weight:900;color:var(--bh-red-bright);letter-spacing:.04em}.seeda-info-head h1{font-size:clamp(1.5rem,3.6vw,2.2rem);font-weight:900;margin:6px 0}.seeda-info-head p,.seeda-info .muted{color:var(--text-secondary);font-size:.9rem}.seeda-info-card{background:var(--bg-card);border:1px solid var(--border-color);border-radius:18px;padding:22px 25px;margin:12px 0;overflow-wrap:anywhere}.seeda-info-card h2{font-size:1.08rem;margin:0 0 8px;font-weight:850}.seeda-info-card p{margin:.4em 0;color:var(--text-secondary);font-size:.93rem}.seeda-info-card a:not(.btn-primary):not(.btn-outline){color:var(--bh-cyan);text-decoration:underline;text-underline-offset:3px}.seeda-info-card ul{padding-inline-start:20px;color:var(--text-secondary)}.seeda-info-index{display:flex;flex-wrap:wrap;gap:8px}.seeda-info-index a{padding:5px 10px;background:var(--bg-input);border:1px solid var(--border-color);border-radius:9px;font-size:.8rem;text-decoration:none!important}.seeda-info-card[id]{scroll-margin-top:135px}.seeda-feedback-form{display:grid;gap:16px}.seeda-feedback-form label{font-weight:800}.seeda-feedback-form select,.seeda-feedback-form textarea,.seeda-feedback-form input[type=text]{width:100%;font:inherit;color:var(--text-primary);background:var(--bg-input);border:1px solid var(--border-color);padding:12px;border-radius:12px;resize:vertical}.seeda-choice-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:9px}.seeda-choice-grid label{cursor:pointer;display:flex;gap:8px;align-items:center;border:1px solid var(--border-color);border-radius:12px;padding:11px;font-size:.85rem;transition:border-color .2s,background .2s}.seeda-choice-grid label:has(input:checked){border-color:#ff3755;background:#ce112614}.seeda-feedback-form input[type=radio]{accent-color:#ce1126}.seeda-form-result{padding:12px;border-radius:10px;background:#10b98116;border:1px solid #10b98155}.seeda-error-result{background:#ce112615;border-color:#ce112655}
/* Premium conversational panel; theme aware and keyboard accessible. */
#seedaChatPanel header{background:linear-gradient(135deg,#ce1126,#8c102b)!important}#seedaChatPanel .sc-card{transition:transform .2s,border-color .2s;overflow:hidden}#seedaChatPanel .sc-card:hover{transform:translateY(-2px);border-color:#ff375777}#seedaChatPanel .sc-suggestions button:hover{border-color:#ce1126}#seedaChatPanel .sc-card a{font-weight:700}#seedaChatPanel .sc-msg{box-shadow:0 3px 10px #00000008}
html[data-theme="dark"] #seedaChatPanel{background:var(--bg-card);color:var(--text-primary);border-color:var(--border-color)}html[data-theme="dark"] #seedaChatLog{background:var(--bg-main)}html[data-theme="dark"] #seedaChatLog .sc-msg,html[data-theme="dark"] #seedaChatLog .sc-card{background:var(--bg-card);color:var(--text-primary);border-color:var(--border-color)}html[data-theme="dark"] #seedaChatLog .sc-user{background:#56182c;border-color:#ff37574a;color:#fff}html[data-theme="dark"] #seedaChatPanel form,html[data-theme="dark"] #seedaChatPanel .sc-note{background:var(--bg-surface);color:var(--text-secondary);border-color:var(--border-color)}html[data-theme="dark"] #seedaChatInput,html[data-theme="dark"] #seedaChatPanel .sc-suggestions button{background:var(--bg-input);color:var(--text-primary);border-color:var(--border-color)}html[data-theme="dark"] #seedaChatLog a{color:#ff91a1}html[data-theme="dark"] #seedaChatLog .sc-card small{color:var(--text-secondary)}html[data-theme="dark"] #seedaChatLog .sc-error{color:#ff9bac}
/* Keep two fixed actions on opposite sides. Chat stays above the bottom safe area. */
#seedaChatLaunch{animation:seedaFloat 4s ease-in-out infinite;transition:transform .22s,box-shadow .22s!important}#seedaChatLaunch:hover{animation-play-state:paused;transform:translateY(-3px);box-shadow:0 14px 36px #ce112655!important}.toast-bar{bottom:90px!important}
@media(max-width:920px){.seeda-footer .footer-grid{grid-template-columns:1fr 1fr}.navbar-inner{padding-inline:12px}.nav-actions{min-width:0;max-width:100%}.nav-actions span{max-width:100%;overflow:hidden;text-overflow:ellipsis}}
@media(max-width:640px){.navbar-inner{padding:8px 10px!important;gap:7px!important}.navbar-inner>.brand-link{flex:1 1 100%;min-width:0}.nav-actions{flex:1 1 100%;width:100%;max-width:100%;min-width:0;flex-wrap:wrap!important;gap:5px!important}.nav-actions>span{overflow:hidden;text-overflow:ellipsis;max-width:130px}.nav-links{min-width:0;max-width:100%}.nav-search{min-width:0;max-width:100%}}
.nav-search button:hover{transform:translateY(-50%) scale(1.1)}
@media(max-width:640px){body{background-attachment:scroll}.seeda-footer .footer-grid{grid-template-columns:1fr 1fr;gap:20px 14px}.seeda-footer .footer-col:first-child,.seeda-footer .footer-col:last-child{grid-column:1/-1}.seeda-info-head,.seeda-info-card{padding:18px}.seeda-choice-grid{grid-template-columns:1fr}.seeda-footer-intro{gap:10px}.seeda-footer .footer-bottom{padding-bottom:60px}.seeda-footer-tile{font-size:.78rem;padding:8px 10px}.float-tg{max-width:calc(50vw - 20px);white-space:normal;font-size:.7rem!important;line-height:1.4}}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}*,*::before,*::after{animation-duration:.01ms!important;animation-iteration-count:1!important;transition-duration:.01ms!important;scroll-behavior:auto!important} .deal-card:hover,.store-card:hover,.cat-card:hover{transform:none!important}}
</style>'''


def footer(logo, channel, escape):
    tg=escape(channel)
    telegram_link = f'<p><a href="{tg}" target="_blank" rel="noopener noreferrer">✈️ تابع قناة صيدة على تيليجرام</a></p>' if tg else ''
    return f'''<footer class="seeda-footer"><div class="container"><div class="seeda-footer-intro"><div><strong>خوش صيدة تبدأ من هني 🇧🇭</strong><p>دوّر، قارن، وخلّك أول من يدري إذا السعر طاح.</p></div><div class="seeda-footer-tiles"><a class="seeda-footer-tile" href="/feedback">💬 رايك يهمنا</a><a class="seeda-footer-tile" href="/about">🎯 تعرّف على صيدة</a><a class="seeda-footer-tile" href="/targets">🔔 راقب السعر</a></div></div><div class="footer-grid">
    <div class="footer-col"><a class="brand-link" href="/">{logo}<div class="brand-text"><div class="brand-title"><span>صيدة</span> 🎯</div><div class="brand-sub">لأهل البحرين</div></div></a><p>منصتك لمقارنة أسعار متاجر البحرين ومتابعة تاريخ السعر بالدينار البحريني. نساعدك تختار اللي يناسبك وتعرف إذا العرض صج يسوى.</p>{telegram_link}</div>
    <div class="footer-col"><h4>🏬 أشهر المتاجر</h4><ul><li><a href="/deals?store=noon_bh">نون البحرين</a></li><li><a href="/deals?store=extra_bh">إكسترا البحرين</a></li><li><a href="/deals?store=lulu_bh">لولو هايبرماركت</a></li><li><a href="/deals?store=namshi_bh">نمشي البحرين</a></li><li><a href="/deals?store=microless_bh">ميكروليس</a></li><li><a href="/stores">چوف كل المتاجر ←</a></li></ul></div>
    <div class="footer-col"><h4>🔗 روابط سريعة</h4><ul><li><a href="/deals?real_only=1">الصيدات الصجية</a></li><li><a href="/deals?drop_24h=1">أكبر هبوط بالأسعار</a></li><li><a href="/coupons">كوبونات الخصم</a></li><li><a href="/used">سوق المستعمل</a></li><li><a href="/used/new">اعرض غرضك للبيع</a></li><li><a href="/compare">قارن الأسعار</a></li><li><a href="/play">🎮 سلي وقتك</a></li><li><a href="/feedback">رايك يهمنا</a></li><li><a href="/about">عن صيدة</a></li></ul></div>
    <div class="footer-col"><h4>🛡️ إخلاء المسؤولية</h4><p>الأسعار المعروضة هي آخر قراءات مسجلة، وقد تتغير. السعر النهائي والتوفر وشروط الشراء عند المتجر. في المستعمل، عاين الغرض بنفسك ولا تحوّل مبلغ قبل ما تتأكد.</p><p><a href="/disclaimer">اقرأ التفاصيل ←</a></p></div></div>
    <div class="footer-bottom"><div>© 2026 صيدة — مملكة البحرين • BHD</div><nav class="seeda-footer-links" aria-label="معلومات صيدة"><a href="/privacy">سياسة الخصوصية</a><a href="/terms">شروط الاستخدام</a><a href="/disclaimer">إخلاء المسؤولية</a><a href="/feedback">تواصل ويانا</a></nav></div></div></footer>'''

ABOUT=[('شنو صيدة؟','صيدة منصة لمتابعة العروض ومقارنة الأسعار في مملكة البحرين. نجمع قراءات الأسعار من المتاجر ونرتبها لك عشان تختار الأنسب، من غير ما تلف على كل متجر بروحك.'),('شلون نعرف إذا الصيدة تسوى؟','نقارن السعر المرصود بالقراءات السابقة عند توفرها. مؤشر الصيدة يساعدك تفهم تاريخ السعر، لكن مو ضمان إن كل خصم حقيقي أو إن السعر ما بيتغير.'),('خلّ صيدة تراقب عنك','من <a href="/targets">الاستهداف</a> تقدر تحفظ رابط منتج وتحدد السعر اللي تبيه، وتربط حسابك بتيليجرام عشان يوصلك تنبيه لما يتحقق الشرط في فحص ناجح.'),('سوق المستعمل','تقدر تعرض أغراضك أو تدور على مستعمل، وتقدم عروض أسعار حسب الإعلان. اتفق مع البائع وعاين الغرض قبل الدفع؛ صيدة مو طرف في البيع.'),('رفيجك الذكي','صيدة AI يساعدك في التسوق والأسئلة العامة. يعتمد على Gemini وبيانات الكتالوج المتاحة، وقد يخطئ أو يستخدم بيانات مو حديثة. راجع مواصفات المنتج والسعر عند المتجر.'),('نبي نسمع منك','عندك اقتراح، متجر تبي نضيفه أو مشكلة صادفتك؟ <a href="/feedback">قول لنا رايك من هني</a>.')]
PRIVACY=[('نطاق السياسة','توضح هذي السياسة طريقة التعامل مع البيانات عند استخدام صيدة البحرين ومزاياها، بما فيها تطبيق الموقع القابل للتثبيت. مواقع المتاجر وخدمات الطرف الثالث لها سياسات خاصة فيها.'),('البيانات اللي نعالجها','بيانات الحساب وتسجيل الدخول، بيانات المفضلة والاستهداف وسجل الأسعار والإشعارات، ارتباط تيليجرام إذا فعّلته، وإعلانات المستعمل وعروض الأسعار والبلاغات والملاحظات التي ترسلها. قد تسجل الاستضافة معلومات تقنية عن الطلبات والأخطاء لأغراض التشغيل والأمان.'),('ليش نحتاج البيانات؟','لتشغيل الحساب، حفظ اختياراتك، مراقبة المنتجات، توصيل التنبيهات، إدارة إعلانات المستعمل، استقبال ملاحظاتك وتحسين الخدمة وحمايتها من إساءة الاستخدام.'),('تسجيل الدخول والتخزين','تستخدم صيدة جلسات تسجيل الدخول وملفات تعريف الارتباط اللازمة لها، والتخزين المحلي لاختيار المظهر وبعض وظائف الواجهة. قد يستخدم تسجيل الدخول بجوجل بيانات الحساب المصرح بها. يمكن التحكم في الكوكيز من إعدادات المتصفح، لكن بعض الخدمات قد تتوقف.'),('صيدة AI وGemini','تُرسل رسائل المحادثة والسياق اللازم ونتائج البحث ذات الصلة إلى Google Gemini لتوليد الرد. في الباقة المجانية قد تستخدم Google المحتوى لتحسين خدماتها وفق <a href="https://ai.google.dev/gemini-api/terms" rel="noopener noreferrer" target="_blank">شروط Gemini</a>. لا ترسل أرقام بطاقات أو كلمات مرور أو بيانات شخصية أو حساسة في الشات. صيدة لا تحفظ نص المحادثة في قاعدة بياناتها في الإصدار الحالي، لكنها تحفظ عدادات الاستخدام.'),('تيليجرام والإشعارات','إذا ربطت حساب تيليجرام، نستخدم معرّف المحادثة المرتبط لإرسال التنبيهات المطلوبة. تقدر تفصل الربط من <a href="/targets">صفحة الاستهداف</a>، وتوقف مراقبة المنتجات أو تحذفها. فصل الربط لا يحذف الرسائل القديمة من تيليجرام.'),('الإعلانات والملاحظات','قد تظهر معلومات إعلان المستعمل والصور ووسيلة التواصل التي تختارها للزوار حسب إعدادات الإعلان. لا تضع بيانات لا تبي تعرضها للغير. ملاحظاتك تُحفظ للإدارة وليست منشورات عامة.'),('مزودو الخدمات ونقل البيانات','تستخدم الخدمة مزودي استضافة وقواعد بيانات وخدمات تسجيل دخول وذكاء اصطناعي وإشعارات، وقد تتم معالجة البيانات خارج البحرين. روابط المتاجر قد تنقلك لخدمات مستقلة، وقد تكون بعض الروابط روابط تسويق بالعمولة إذا كان ذلك مفعلاً. تتم مراجعة ترتيبات المعالجة والنقل بحسب المتطلبات القانونية المنطبقة.'),('الاحتفاظ والأمان','تُحفظ البيانات بحسب الحاجة لتشغيل الخدمة والالتزامات القانونية والأمنية. لم يُحدد في هذه النسخة جدول معلن لمدد الاحتفاظ لكل نوع من البيانات. نستخدم وسائل حماية مناسبة للتشغيل، لكن لا توجد خدمة إلكترونية خالية من المخاطر.'),('حقوقك والتواصل','تقدر تطلب الوصول لبياناتك أو تصحيحها أو حذفها أو الاعتراض على معالجتها حسب الحقوق والقيود القانونية المنطبقة. ارسل طلبك من <a href="/feedback">رايك يهمنا</a> واختر «خصوصية وحساب». قد نحتاج للتحقق من هويتك قبل المعالجة؛ لا تضع كلمة المرور في الطلب. يمكن الرجوع إلى <a href="https://www.pdp.gov.bh/" target="_blank" rel="noopener noreferrer">جهة حماية البيانات الشخصية في البحرين</a>.'),('تحديث السياسة','قد تتغير السياسة مع تطوير الخدمة. سيتم تعديل تاريخ آخر تحديث عند نشر تغييرات جوهرية.')]
TERMS=[('قبول الشروط','باستخدامك صيدة، فإنك تستخدم الخدمة وفق هذي الشروط وسياسة الخصوصية. استخدم حسابك بمسؤولية ولا تنتحل هوية أحد. خصائص صيدة AI مخصصة لمن يبلغون 18 سنة فأكثر وفق شروط مزود الخدمة.'),('دور صيدة','صيدة منصة معلومات ومقارنة أسعار ومتابعة عروض، وليست متجرًا أو جهة دفع أو شحن. أي شراء من متجر خارجي يخضع لشروطه.'),('الأسعار والكوبونات','الأسعار وتاريخها مبنيان على آخر قراءات متاحة وقد تتأخر أو تخطئ. تحقق من السعر والمخزون والشحن والضريبة قبل الشراء. الكوبونات قد تنتهي أو تخضع لشروط خاصة.'),('الاستهداف والتنبيهات','تصل التنبيهات عندما ينجح الفحص وتتحقق إعدادات المراقبة، وتعتمد على توفر الموقع والمتاجر وتيليجرام. لا نضمن رصد كل تغير أو وصول كل تنبيه في لحظته.'),('الحساب والاستعمال المقبول','حافظ على بيانات الدخول، ولا تستعمل الخدمة لإرسال رسائل مزعجة أو إساءة أو احتيال أو محاولة الوصول لحسابات الغير أو تعطيل الأنظمة. قد يوقف الوصول عند إساءة الاستخدام بما لا يخالف الحقوق القانونية.'),('سوق المستعمل','أنت مسؤول عن صحة وصف الغرض والصور وحقك في عرضه. يمنع نشر إعلانات مخالفة للقانون أو احتيالية. القبول المبدئي لعرض السعر لا يعني أن صيدة نفذت عملية البيع أو ضمنت البائع.'),('حقوق المحتوى','تبقى حقوق العلامات التجارية وصور المنتجات لأصحابها. لا تستخدم محتوى الغير بما يخالف حقوقه. ظهور متجر في صيدة لا يعني شراكة رسمية معه.'),('مساعد الذكاء الاصطناعي','قد تكون الإجابات غير دقيقة أو قديمة ولا تُعد استشارة مهنية. تحقّق من المعلومات المهمة والمواصفات والأسعار، ولا ترسل بيانات حساسة. يخضع الاستخدام لحدود الخدمة المتاحة.'),('المسؤولية والقانون','تطبق الحقوق والالتزامات وفق القوانين المنطبقة، بما فيها قوانين مملكة البحرين حيث تنطبق. لا يقصد من الشروط استبعاد أي حق إلزامي للمستهلك أو للبيانات الشخصية.'),('التواصل والتغييرات','قد نحدّث الخدمة والشروط. لأي اقتراح أو شكوى أو طلب متعلق بحسابك، استخدم <a href="/feedback">رايك يهمنا</a>.')]
DISCLAIMER=[('السعر النهائي عند المتجر','صيدة تعرض آخر سعر مرصود، مو عرض بيع ملزم. قد يختلف السعر والمخزون ومصاريف التوصيل وشروط الكوبون عند فتح صفحة المتجر.'),('مؤشر الصيدة','المؤشر مبني على سجل القراءات المتوفر؛ إذا البيانات قليلة أو قديمة فالنتيجة محدودة. لا تعتبره شهادة بأن السعر هو الأقل في السوق.'),('روابط المتاجر','قد تحتوي بعض الروابط على تتبع أو عمولة إذا كان التسويق بالعمولة مفعلاً. راجع سياسة المتجر عند الانتقال إليه. صيدة لا تدير الدفع أو الشحن في المتاجر الخارجية.'),('المستعمل','عاين الغرض بمكان آمن وتأكد من حالته وملكيته. لا ترسل مبالغ مسبقة لشخص ما تعرفه. البائع والمشتري مسؤولان عن اتفاقهما، وصيدة لا تضمن الصفقة.'),('مساعد صيدة AI','مساعد آلي قد يخطئ أو يعرض بيانات قديمة. لا تعتمد عليه وحده في القرارات المهمة. تحقق من الأسعار والمواصفات عند المصدر الأصلي.')]

PRIVACY += [('محادثات المستعمل والإشعارات','تُحفظ رسائل المستعمل في قاعدة بيانات صيدة وتتاح لطرفي المحادثة. ليست مشفرة من طرف لطرف. تحفظ صيدة تقييمات البيع وطلبات التوثيق الإداري. عند اختيار إشعارات الجهاز نخزّن بيانات اشتراك Web Push اللازمة لتوصيل إشعار عام، ويمكنك إيقافه من صيدي. لا ترسل مستندات هوية أو بيانات دفع في المحادثات.') ]
TERMS += [('التقييم والتوثيق','التقييم يعكس تعامل المستخدم بعد قبول عرض سعر، ولا يثبت اكتمال البيع. التوثيق الإداري ليس ضماناً للهوية أو جودة المنتج. لا تشارك رموز التحقق أو بيانات الدفع مع الآخرين.') ]

FEEDBACK_TYPES={'like':'عجبني الموقع','improve':'في شي ناقص','store':'أبي متجر يديد','feature':'أبي ميزة يديدة','bug':'واجهتني مشكلة','privacy':'خصوصية وحساب','other':'شي ثاني'}

def ensure_schema(conn):
    real='DOUBLE PRECISION' if getattr(conn,'kind','')=='pg' else 'REAL'
    cur=conn.cursor();cur.execute(f'''CREATE TABLE IF NOT EXISTS seeda_feedback (id TEXT PRIMARY KEY,user_id INTEGER NOT NULL,category TEXT NOT NULL,message TEXT NOT NULL,created_at {real} NOT NULL)''')
    cur.execute('CREATE INDEX IF NOT EXISTS idx_seeda_feedback_user_time ON seeda_feedback(user_id,created_at)')


def info_body(title,subtitle,sections,legal=False):
    import html
    e=html.escape
    head=f'<div class="seeda-info-head"><div class="eyebrow">صيدة البحرين • {"معلومات الخدمة" if legal else "حياك ويانا"}</div><h1>{e(title)}</h1><p>{e(subtitle)}</p>{"<p>آخر تحديث: 30 نوفمبر 2026</p>" if legal else ""}</div>'
    toc='<div class="seeda-info-card seeda-info-index">'+''.join(f'<a href="#info-{i}">{i+1}. {e(t)}</a>' for i,(t,_) in enumerate(sections))+'</div>'
    return '<section class="seeda-info">'+head+toc+''.join(f'<article class="seeda-info-card" id="info-{i}"><h2>{i+1}. {e(t)}</h2><p>{body}</p></article>' for i,(t,body) in enumerate(sections))+'</section>'


def contact_html():
    import html
    address=os.getenv('SEEDA_CONTACT_EMAIL','').strip()
    if not re.fullmatch(r'[A-Za-z0-9._+%-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}',address):return ''
    safe=html.escape(address,quote=True)
    return '<p>تقدر تتواصل ويانا بعد على <a href="mailto:'+safe+'">'+safe+'</a>.</p>'


def install(app,sf):
    @app.get('/about',response_class=HTMLResponse)
    def about(request:Request):return sf.page(request,'عن صيدة',info_body('عن صيدة البحرين','منصة لأهل البحرين، تساعدك تصيد العرض اللي صج يسوى.',ABOUT),'about')
    @app.get('/privacy',response_class=HTMLResponse)
    def privacy(request:Request):return sf.page(request,'سياسة الخصوصية',info_body('سياسة الخصوصية','خصوصيتك تهمنا. هني نوضح شلون نتعامل مع بياناتك.',[(title,body+(contact_html() if title=='حقوقك والتواصل' else '')) for title,body in PRIVACY],True),'privacy')
    @app.get('/terms',response_class=HTMLResponse)
    def terms(request:Request):return sf.page(request,'شروط الاستخدام',info_body('شروط الاستخدام','اقرأ شروط استخدام صيدة وخدماتها قبل ما تستخدمها.',TERMS,True),'terms')
    @app.get('/disclaimer',response_class=HTMLResponse)
    def disclaimer(request:Request):return sf.page(request,'إخلاء المسؤولية',info_body('إخلاء المسؤولية','نبيك تشتري على بيّنة، وتعرف حدود المعلومات المعروضة.',DISCLAIMER,True),'disclaimer')
    def feedback_page(request, message='', error=False):
        uid=sf.user_id(request)
        status=f'<p class="seeda-form-result {"seeda-error-result" if error else ""}">{sf.e(message)}</p>' if message else ''
        opts=''.join(f'<label><input type="radio" name="category" value="{k}" required> {sf.e(v)}</label>' for k,v in FEEDBACK_TYPES.items())
        form=f'''<form method="post" action="/feedback" class="seeda-feedback-form"><label>عن شنو تبي تقول لنا؟</label><div class="seeda-choice-grid">{opts}</div><label for="feedbackMessage">قول لنا التفاصيل</label><textarea id="feedbackMessage" name="message" required minlength="5" maxlength="2000" rows="6" placeholder="شنو اللي عجبك أو تبي نطوّره؟"></textarea><small class="muted">ملاحظتك بتنحفظ للإدارة مع معرّف حسابك، مو للعرض العام. لا تكتب كلمة مرور أو بيانات حساسة. <a href="/privacy">سياسة الخصوصية</a></small><button class="btn-primary" type="submit">طرّش لنا رايك ←</button></form>''' if uid else '<p>سجّل دخولك عشان تقدر تطرّش ملاحظتك، ونحمي النموذج من الرسائل المزعجة.</p><a class="btn-primary" href="/login">سجّل دخولك</a>'
        body='<section class="seeda-info"><div class="seeda-info-head"><div class="eyebrow">خلّنا نطوّر صيدة ويّاك</div><h1>💬 رايك يهمنا</h1><p>شنو تحب نضيف؟ وشنو نقدر نسويه أحسن؟ كل اقتراح يفرق ويانا.</p></div><div class="seeda-info-card">'+status+form+contact_html()+'</div></section>'
        r=sf.page(request,'رايك يهمنا',body,'feedback');r.headers['Cache-Control']='no-store';return r
    @app.get('/feedback',response_class=HTMLResponse)
    def feedback(request:Request,sent:int=0):return feedback_page(request,'تسلّم! وصلتنا ملاحظتك.' if sent==1 else '')
    @app.post('/feedback',response_class=HTMLResponse)
    def feedback_submit(request:Request,category:str=Form(...),message:str=Form(...)):
        uid=sf.user_id(request)
        if not uid:return RedirectResponse('/login',303)
        if not sf.same_origin(request):return sf.error('الطلب مو مسموح',403)
        message=message.strip()
        if category not in FEEDBACK_TYPES or not 5<=len(message)<=2000:
            r=feedback_page(request,'اختار نوع الملاحظة واكتب من 5 إلى 2000 حرف.',True);r.status_code=400;return r
        with sf.database() as (conn,cur):
            sf.sql(conn,cur,'SELECT id FROM users WHERE id=?'+(' FOR UPDATE' if getattr(conn,'kind','')=='pg' else ''),(uid,))
            if not cur.fetchone():return sf.error('سجّل دخولك مرة ثانية',401)
            sf.sql(conn,cur,'SELECT COUNT(*) AS n FROM seeda_feedback WHERE user_id=? AND created_at>?',(uid,time.time()-3600))
            if cur.fetchone()['n']>=5:
                r=feedback_page(request,'طرّشت وايد ملاحظات خلال الساعة، جرّب بعدين.',True);r.status_code=429;return r
            sf.sql(conn,cur,'INSERT INTO seeda_feedback(id,user_id,category,message,created_at) VALUES (?,?,?,?,?)',(secrets.token_hex(16),uid,category,message,time.time()));conn.commit()
        return RedirectResponse('/feedback?sent=1',303)


def admin_feedback(sf):
    with sf.database() as (conn,cur):
        cur.execute('SELECT user_id,category,message,created_at FROM seeda_feedback ORDER BY created_at DESC LIMIT 100'); rows=cur.fetchall()
    return '<h2>ملاحظات أهل صيدة</h2>'+sf.table(['الحساب','النوع','الملاحظة','الوقت'],[[sf.e(r['user_id']),sf.e(FEEDBACK_TYPES.get(r['category'],r['category'])),sf.e(r['message']),sf.e(sf.A.format_time_ago(r['created_at']))] for r in rows]) if rows else '<h2>ملاحظات أهل صيدة</h2><p>ما وصلتنا ملاحظات للحين.</p>'


CSS += r"""
<style id="seeda-v6-motion">
:root{
  --bh-red:#F43F68;--bh-red-bright:#FF527C;--bh-gold:#FFC857;
  --bh-green:#2DD4A7;--bh-cyan:#45D9F5;--seeda-violet:#9B83FF;
  --seeda-motion:cubic-bezier(.18,.78,.22,1);
}
html[data-theme="dark"]{
  --bg-main:#080D1B;--bg-surface:#101A30;--bg-card:#17243E;
  --bg-card-hover:#213250;--bg-input:#0D1629;
  --border-color:rgba(167,190,255,.13);--border-strong:rgba(255,82,124,.5);
  --text-primary:#F7F8FF;--text-secondary:#AAB7D1;--text-muted:#71809E;
  --shadow-card:0 18px 42px rgba(0,0,0,.4);--header-bg:rgba(8,13,27,.9);
}
html[data-theme="light"]{
  --bg-main:#F4F6FF;--bg-surface:#FFFFFF;--bg-card:#FFFFFF;
  --bg-card-hover:#F5F3FF;--bg-input:#EEF1FC;
  --border-color:rgba(61,75,115,.12);--border-strong:rgba(244,63,104,.35);
  --text-primary:#17213A;--text-secondary:#596782;--text-muted:#8290A8;
  --shadow-card:0 16px 36px rgba(42,53,88,.09);--header-bg:rgba(255,255,255,.9);
}
@keyframes seedaIconFloat{0%,100%{transform:translateY(0) rotate(0)}50%{transform:translateY(-5px) rotate(4deg)}}
@keyframes seedaIconWiggle{0%,100%{transform:rotate(0) scale(1)}25%{transform:rotate(-9deg) scale(1.08)}65%{transform:rotate(8deg) scale(1.08)}}
@keyframes seedaShine{0%{transform:translateX(130%)}100%{transform:translateX(-150%)}}
@keyframes seedaPing{0%{box-shadow:0 0 0 0 rgba(255,82,124,.45)}70%{box-shadow:0 0 0 9px rgba(255,82,124,0)}100%{box-shadow:0 0 0 0 rgba(255,82,124,0)}}
@keyframes seedaSparkle{0%,100%{opacity:.35;transform:scale(.8) rotate(0)}50%{opacity:1;transform:scale(1.18) rotate(22deg)}}
.btn-primary,.btn-buy{
  background:linear-gradient(125deg,#F43F68 0%,#E34D9B 52%,#805FEA 100%);
  border:1px solid rgba(255,255,255,.13);box-shadow:0 9px 24px rgba(217,52,112,.22);
}
.btn-outline{border-color:var(--border-color);background:linear-gradient(135deg,rgba(255,255,255,.035),rgba(155,131,255,.045))}
.nav-link,.btn-primary,.btn-outline,.btn-buy,.btn-hist,.theme-btn,.nav-user-chip,
.cat-card,.deal-card,.store-card,.wishlist-card,.conversation-card,.admin-launch-card,
.seeda-notice-bell,.cat-badge-icon{transition:transform .28s var(--seeda-motion),box-shadow .28s,border-color .28s,background .28s,color .28s}
.cat-badge-icon{animation:seedaIconFloat 4.6s ease-in-out infinite;filter:drop-shadow(0 5px 8px rgba(155,131,255,.2))}
.cat-card:nth-child(3n) .cat-badge-icon{animation-delay:-1.6s}
.cat-card:nth-child(4n) .cat-badge-icon{animation-delay:-2.7s}
@media(hover:hover) and (pointer:fine){
  .nav-link:hover,.btn-primary:hover,.btn-outline:hover,.btn-buy:hover,.btn-hist:hover,
  .theme-btn:hover,.nav-user-chip:hover,.seeda-notice-bell:hover{transform:translateY(-3px) scale(1.035)}
  .cat-card:hover,.deal-card:hover,.store-card:hover,.wishlist-card:hover,
  .conversation-card:hover,.admin-launch-card:hover{transform:translateY(-7px) rotate(-.35deg) scale(1.012);box-shadow:0 20px 42px rgba(0,0,0,.24),0 0 0 1px rgba(255,82,124,.14);border-color:rgba(255,82,124,.48)}
  .cat-card:hover .cat-badge-icon,.admin-launch-card:hover>span:first-child{animation:seedaIconWiggle .55s ease}
  .deal-card:hover .deal-thumb img,.wishlist-card:hover .wishlist-product-image{transform:scale(1.065)}
}
.seeda-notice-wrap{position:relative;display:inline-flex;align-items:center;z-index:100}
.seeda-notice-bell{position:relative;width:42px;height:42px;border:1px solid var(--border-color);border-radius:14px;background:var(--bg-card);color:var(--text-primary);display:grid;place-items:center;cursor:pointer}
.seeda-notice-bell svg{width:21px;height:21px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.seeda-notice-bell.has-unread{border-color:#ff527c;animation:seedaPing 2.1s infinite}
.seeda-notice-count{position:absolute;top:-7px;right:-7px;min-width:19px;height:19px;padding:0 5px;border-radius:999px;background:linear-gradient(135deg,#ff315e,#a33fff);color:white;font:800 10px/19px Arial,sans-serif;text-align:center;border:2px solid var(--bg-main);box-shadow:0 4px 12px #0004}
.seeda-notice-count[hidden],.seeda-notice-panel[hidden]{display:none!important}
.seeda-notice-panel{position:absolute;top:calc(100% + 12px);right:0;width:min(370px,calc(100vw - 28px));max-height:min(520px,75vh);overflow:hidden;display:flex;flex-direction:column;background:var(--bg-surface);border:1px solid var(--border-color);border-radius:20px;box-shadow:0 24px 70px #0006;backdrop-filter:blur(20px)}
.seeda-notice-panel>header{position:static;display:flex;align-items:center;justify-content:space-between;padding:14px 16px;background:linear-gradient(120deg,rgba(244,63,104,.13),rgba(128,95,234,.13));border-bottom:1px solid var(--border-color);box-shadow:none}
.seeda-notice-panel>header strong{display:block;font-size:1rem}.seeda-notice-panel>header small{display:block;color:var(--text-secondary);font-size:.72rem}.seeda-notice-panel>header a{font-size:.78rem;color:var(--bh-red-bright);font-weight:800}
.seeda-notice-list{overflow:auto;padding:7px;display:flex;flex-direction:column;gap:5px}
.seeda-notice-item{display:flex;align-items:flex-start;gap:10px;padding:11px;border-radius:13px;text-decoration:none;border:1px solid transparent}
.seeda-notice-item:hover{background:var(--bg-card);border-color:var(--border-color)}
.seeda-notice-item.unread{background:rgba(244,63,104,.075);border-color:rgba(244,63,104,.17)}
.seeda-notice-icon{width:36px;height:36px;flex:0 0 36px;border-radius:12px;display:grid;place-items:center;background:linear-gradient(135deg,rgba(244,63,104,.16),rgba(128,95,234,.18));font-size:1.1rem}
.seeda-notice-copy{min-width:0;display:flex;flex-direction:column;gap:3px}.seeda-notice-copy strong{font-size:.82rem}.seeda-notice-copy small{font-size:.72rem;color:var(--text-secondary);white-space:pre-line;overflow-wrap:anywhere}
.seeda-notice-footer{padding:12px;text-align:center;border-top:1px solid var(--border-color);font-size:.8rem;font-weight:800;color:var(--bh-red-bright)}
.notice-empty{padding:20px;text-align:center}
.nav-user-chip{display:inline-flex;align-items:center;gap:7px;max-width:170px;padding:5px 10px;border:1px solid var(--border-color);border-radius:999px;background:var(--bg-card);font-size:.78rem;font-weight:800}
.nav-user-chip span:last-child{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.nav-user-avatar{width:29px;height:29px;flex:0 0 29px;object-fit:cover;border-radius:50%;border:2px solid rgba(255,82,124,.55)}
.nav-user-avatar-fallback{display:grid;place-items:center;background:linear-gradient(135deg,#F43F68,#805FEA)}
.wishlist-card{position:relative;overflow:hidden;display:flex;flex-direction:column;gap:12px;padding:13px;border:1px solid var(--border-color);border-radius:20px;background:var(--bg-card);box-shadow:var(--shadow-card)}
.wishlist-product-media{height:190px;position:relative;display:grid;place-items:center;overflow:hidden;border-radius:15px;background:linear-gradient(145deg,var(--bg-input),rgba(155,131,255,.09));border:1px solid var(--border-color)}
.wishlist-product-image{width:100%;height:100%;object-fit:contain;padding:10px;transition:transform .35s var(--seeda-motion)}
.wishlist-star-decoration{position:absolute;top:10px;left:12px;color:#FFC857;font-size:1.4rem;text-shadow:0 4px 12px #0005;animation:seedaSparkle 2.8s ease-in-out infinite}
.wishlist-product-content{display:flex;flex-direction:column;gap:8px}
.wishlist-card::after{content:"✧";position:absolute;bottom:8px;right:12px;color:#FFC857;opacity:.5;pointer-events:none;animation:seedaSparkle 3.6s ease-in-out infinite}
.profile-dashboard,.profile-page,.seller-profile-page,.messages-page,.notifications-page,.admin-dashboard{margin:18px 0 30px}
.profile-dashboard,.profile-page,.seller-profile-page,.messages-page,.notifications-page,.admin-dashboard{padding:clamp(15px,2.8vw,28px);border:1px solid var(--border-color);border-radius:24px;background:linear-gradient(145deg,var(--bg-surface),var(--bg-card));box-shadow:var(--shadow-card)}
.profile-dashboard-head,.messages-page-head,.notifications-page-head,.admin-dashboard-head{display:flex;align-items:center;justify-content:space-between;gap:15px;flex-wrap:wrap;margin-bottom:20px}
.eyebrow{display:inline-block;color:var(--bh-red-bright);font-size:.76rem;font-weight:900;letter-spacing:.04em;margin-bottom:5px}
.profile-dashboard h1,.profile-page h1,.seller-profile-page h1,.messages-page h1,.notifications-page h1,.admin-dashboard h1{font-size:clamp(1.45rem,3vw,2.1rem);font-weight:900}
.profile-dashboard h2,.profile-page h2,.seller-profile-page h2{margin:22px 0 12px;font-size:1.15rem}
.account-shortcuts{grid-template-columns:repeat(auto-fit,minmax(150px,1fr))}
.account-shortcut{min-height:104px;display:flex;flex-direction:column;justify-content:center;gap:8px}
.account-shortcut strong{font-size:1.3rem}
.profile-hero{display:flex;align-items:center;gap:18px;flex-wrap:wrap;padding:18px;border-radius:20px;background:linear-gradient(120deg,rgba(244,63,104,.12),rgba(128,95,234,.12));border:1px solid var(--border-color);margin-bottom:18px}
.profile-avatar-large{width:112px;height:112px;object-fit:cover;border-radius:50%;border:4px solid rgba(255,82,124,.7);box-shadow:0 12px 28px #0003}
.profile-avatar-fallback{display:grid;place-items:center;background:linear-gradient(135deg,#F43F68,#805FEA);font-size:2.8rem}
.profile-upload{display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:16px;border:1px dashed var(--border-strong);border-radius:17px;background:var(--bg-input)}
.profile-upload label{font-weight:900}.profile-upload small{width:100%;color:var(--text-secondary);font-size:.76rem}
.seller-mini-card{margin:18px 0;padding:18px;display:flex;align-items:center;gap:14px;flex-wrap:wrap}
.seller-mini-head{display:flex;align-items:center;gap:12px;flex:1;min-width:220px}
.seller-avatar{width:58px;height:58px;border-radius:50%;object-fit:cover;border:2px solid var(--bh-red-bright)}
.seller-avatar-fallback{display:grid;place-items:center;background:var(--bg-input);font-size:1.5rem}
.seller-mini-head h3{font-size:1rem}.seller-mini-head p,.seller-disclaimer,.admin-note{font-size:.76rem;color:var(--text-secondary)}
.seller-mini-card .seller-disclaimer{width:100%;margin:0}
.seller-products-grid{grid-template-columns:repeat(auto-fill,minmax(210px,1fr))}
.conversation-list{display:flex;flex-direction:column;gap:9px}
.conversation-card{display:flex;align-items:center;gap:12px;padding:13px;border:1px solid var(--border-color);border-radius:16px;background:var(--bg-card)}
.conversation-avatar{width:48px;height:48px;flex:0 0 48px;object-fit:cover;border-radius:50%;border:2px solid rgba(155,131,255,.35)}
.conversation-avatar-fallback{display:grid;place-items:center;background:var(--bg-input);font-size:1.4rem}
.conversation-main{display:flex;flex-direction:column;gap:3px;min-width:0;flex:1}.conversation-main strong{font-size:.9rem}.conversation-main span,.conversation-main small{font-size:.75rem;color:var(--text-secondary);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.conversation-side{display:flex;flex-direction:column;align-items:flex-end;gap:8px}.conversation-side small{font-size:.68rem;color:var(--text-secondary)}.conversation-unread{min-width:21px;height:21px;border-radius:50%;display:grid;place-items:center;background:linear-gradient(135deg,#ff315e,#a33fff);color:white;font-size:.7rem}
.wa-chat{display:flex;flex-direction:column;gap:10px;max-width:880px;margin:0 auto;padding:12px;border:1px solid var(--border-color);border-radius:22px;background:var(--bg-surface);box-shadow:var(--shadow-card)}
.wa-chat-head{display:flex;align-items:center;gap:11px;padding:10px;border-radius:16px;background:linear-gradient(120deg,rgba(244,63,104,.13),rgba(128,95,234,.12));border:1px solid var(--border-color)}
.chat-peer-avatar{width:48px;height:48px;flex:0 0 48px;object-fit:cover;border-radius:50%;border:2px solid var(--bh-red-bright)}
.chat-peer-fallback{display:grid;place-items:center;background:var(--bg-card);font-size:1.4rem}
.wa-chat-peer{display:flex;flex-direction:column;gap:3px;min-width:0;flex:1}.wa-chat-peer strong{font-size:.95rem}.wa-chat-peer span{font-size:.72rem;color:var(--text-secondary);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.wa-listing-link{font-size:.75rem;font-weight:800;color:var(--bh-red-bright);white-space:nowrap}
.wa-chat-safety{font-size:.7rem;color:var(--text-secondary);text-align:center;padding:7px 10px;border-radius:12px;background:var(--bg-input)}
.wa-chat-log{height:min(55vh,570px);min-height:280px;overflow:auto;display:flex;flex-direction:column;gap:9px;padding:15px;border-radius:16px;background:radial-gradient(circle at 10% 10%,rgba(69,217,245,.07),transparent 35%),var(--bg-input);scroll-behavior:smooth}
.wa-message{max-width:min(78%,520px);padding:9px 12px;border-radius:16px;border:1px solid var(--border-color);box-shadow:0 5px 14px #0001;overflow-wrap:anywhere}
.wa-message p{white-space:pre-wrap;line-height:1.7}.wa-mine{align-self:flex-start;border-bottom-right-radius:5px;background:linear-gradient(135deg,rgba(244,63,104,.2),rgba(128,95,234,.13))}
.wa-theirs{align-self:flex-end;border-bottom-left-radius:5px;background:var(--bg-card)}
.wa-message img{display:block;max-width:min(100%,330px);max-height:340px;object-fit:contain;border-radius:11px}
.wa-message-meta{display:flex;align-items:center;justify-content:flex-end;gap:7px;margin-top:5px;font-size:.65rem;color:var(--text-secondary)}
.wa-ticks{font-weight:900;letter-spacing:-2px;font-size:.85rem}.wa-ticks.sent,.wa-ticks.delivered{color:#9AA6BC}.wa-ticks.read{color:#38BDF8}
.wa-chat-status{min-height:17px;font-size:.73rem;color:var(--text-secondary)}
.wa-chat-compose{display:flex;align-items:flex-end;gap:8px;padding:9px;border:1px solid var(--border-color);border-radius:16px;background:var(--bg-card)}
.wa-chat-compose textarea{flex:1;min-width:0;resize:vertical;max-height:110px;min-height:42px;border:1px solid var(--border-color);border-radius:12px;padding:9px;background:var(--bg-input);color:var(--text-primary)}
.wa-chat-compose button,.chat-offer-form button{border:0;border-radius:12px;padding:10px 15px;color:white;background:linear-gradient(135deg,#F43F68,#805FEA);font-weight:900;cursor:pointer}
.wa-chat-compose .wa-attach{width:42px;height:42px;padding:0;background:var(--bg-input);border:1px solid var(--border-color);color:var(--text-primary);font-size:1.15rem}
.chat-offer-form{display:flex;gap:8px;flex-wrap:wrap;padding:12px;border-radius:15px;border:1px solid var(--border-color);background:var(--bg-input)}
.chat-offer-form input{flex:1;min-width:145px}
.wa-offer-card{min-width:min(250px,65vw);display:flex;flex-direction:column;gap:7px;padding:11px;border-radius:13px;background:var(--bg-input);border:1px solid rgba(255,200,87,.35)}
.wa-offer-card>b{font-size:1.2rem;color:var(--bh-gold)}.wa-offer-card p{font-size:.78rem;color:var(--text-secondary)}
.wa-offer-state{font-size:.72rem;font-weight:900}.wa-offer-state.accepted{color:var(--bh-green)}.wa-offer-state.rejected{color:var(--bh-red-bright)}
.wa-offer-actions{display:flex;gap:7px}.wa-offer-actions button{border:1px solid var(--border-color);border-radius:9px;padding:6px 12px;background:var(--bg-card);color:var(--text-primary);cursor:pointer}
.chat-review-form{display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding-top:10px;border-top:1px solid var(--border-color)}
.used-offer-panel{display:flex;align-items:center;gap:9px;flex-wrap:wrap;margin-top:16px;padding:14px;border:1px solid var(--border-color);border-radius:17px;background:linear-gradient(120deg,rgba(244,63,104,.08),rgba(128,95,234,.08))}
.used-offer-panel>div{width:100%}.used-offer-panel h3{font-size:1rem}.used-offer-panel p{font-size:.75rem;color:var(--text-secondary)}
.used-report-footnote{margin:22px 0 8px;padding:8px 4px;text-align:right;color:var(--text-muted);font-size:.72rem;opacity:.82}
.used-report-footnote details{max-width:560px;margin-right:auto}.used-report-footnote summary{cursor:pointer;text-decoration:underline;text-underline-offset:3px}
.used-report-footnote textarea{display:block;width:min(100%,460px);min-height:70px;margin:9px 0;padding:9px;border:1px solid var(--border-color);border-radius:10px;background:var(--bg-input);color:var(--text-primary);font:inherit}
.used-report-footnote button{font-size:.72rem;padding:6px 10px}.used-report-footnote span{margin-inline-start:9px}
.notification-page-list{display:flex;flex-direction:column;gap:9px}.notification-page-card{display:flex;gap:12px;padding:14px;border:1px solid var(--border-color);border-radius:16px;background:var(--bg-card)}
.notification-page-card.is-unread{border-color:rgba(244,63,104,.35);background:linear-gradient(110deg,rgba(244,63,104,.08),var(--bg-card))}
.notification-page-icon{width:42px;height:42px;flex:0 0 42px;border-radius:14px;display:grid;place-items:center;background:var(--bg-input);font-size:1.2rem}
.notification-page-copy{display:flex;flex-direction:column;gap:5px;min-width:0}.notification-page-copy p{white-space:pre-line;color:var(--text-secondary);font-size:.84rem}.notification-page-copy small{color:var(--text-muted);font-size:.7rem}
.admin-launchpad{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:11px;margin:18px 0 22px}
.admin-launch-card{display:flex;flex-direction:column;align-items:flex-start;gap:5px;text-align:right;padding:14px;border:1px solid var(--border-color);border-radius:17px;background:var(--bg-card);color:var(--text-primary);cursor:pointer}
.admin-launch-card>span{font-size:1.7rem;animation:seedaIconFloat 5s ease-in-out infinite}.admin-launch-card b{font-size:.88rem}.admin-launch-card small{font-size:.7rem;color:var(--text-secondary)}
.admin-launch-card.active{border-color:var(--bh-red-bright);background:linear-gradient(130deg,rgba(244,63,104,.15),rgba(128,95,234,.14));box-shadow:0 8px 22px rgba(244,63,104,.12)}
.admin-tab-panel{padding:16px;border:1px solid var(--border-color);border-radius:18px;background:var(--bg-card);animation:fadeUp .24s ease}
.admin-tab-panel[hidden]{display:none!important}.admin-panel-heading{margin-bottom:15px}.admin-panel-heading h2{font-size:1.2rem}.admin-panel-heading p{font-size:.78rem;color:var(--text-secondary)}
.admin-stat-grid,.admin-kpi-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:10px}
.admin-stat-card,.admin-kpi{padding:15px;border:1px solid var(--border-color);border-radius:15px;background:linear-gradient(145deg,var(--bg-input),rgba(128,95,234,.06));display:flex;flex-direction:column;gap:5px}
.admin-stat-card strong,.admin-kpi strong{font-size:1.55rem;font-weight:900;color:var(--bh-red-bright)}.admin-stat-card span,.admin-kpi span{font-size:.76rem;color:var(--text-secondary)}
.admin-quick-links{display:flex;gap:8px;flex-wrap:wrap;margin-top:16px}.admin-quick-links a{padding:9px 12px;border:1px solid var(--border-color);border-radius:12px;background:var(--bg-input);font-size:.78rem;font-weight:800}
.admin-subsection{margin:16px 0;padding:14px;border:1px solid var(--border-color);border-radius:15px;background:var(--bg-input)}
.admin-subsection h3{margin:8px 0;font-size:.95rem}.admin-inline-actions{display:flex;gap:6px;flex-wrap:wrap}.admin-inline-actions input{min-width:130px}
.admin-status-ok,.admin-status-off{display:inline-block;padding:4px 9px;border-radius:999px;font-size:.72rem;font-weight:900}
.admin-status-ok{color:#087f5b;background:rgba(45,212,167,.14)}.admin-status-off{color:#b45309;background:rgba(255,200,87,.16)}
.admin-login-card{max-width:440px;margin:50px auto;padding:28px;border:1px solid var(--border-color);border-radius:22px;background:var(--bg-card);text-align:center;box-shadow:var(--shadow-card)}
.admin-login-icon{font-size:2.5rem;margin-bottom:10px;animation:seedaIconFloat 3s ease-in-out infinite}
@media(max-width:700px){
  .seeda-notice-panel{position:fixed;top:78px;right:10px;left:10px;width:auto;max-height:70vh}
  .nav-user-chip{max-width:120px}.nav-user-chip span:last-child{max-width:70px}
  .wa-message{max-width:91%}.wa-chat{padding:7px}.wa-chat-head{flex-wrap:wrap}.wa-listing-link{margin-right:auto}
  .profile-avatar-large{width:88px;height:88px}.profile-upload{align-items:stretch}
  .admin-launchpad{grid-template-columns:repeat(2,minmax(0,1fr))}
  .admin-tab-panel{padding:10px}
}
@media(prefers-reduced-motion:reduce){
  *,*::before,*::after{scroll-behavior:auto!important;animation-duration:.01ms!important;animation-iteration-count:1!important;transition-duration:.01ms!important}
}

.admin-user-search{display:flex;gap:8px;flex-wrap:wrap;margin:12px 0 18px;padding:12px;border:1px solid var(--border-color);border-radius:14px;background:var(--bg-input)}
.admin-user-search input{flex:1;min-width:220px}
</style>
"""


CSS += r"""
<style id="seeda-v51-responsive-polish">
/* Compact mobile header: one icon strip, one search row, one swipeable navigation row. */
.product-image-link{display:flex;width:100%;height:100%;min-height:0;align-items:center;justify-content:center;overflow:hidden}
.product-image-link img{display:block;max-width:100%;max-height:100%;width:auto;height:auto;object-fit:contain}
.deal-title a{color:inherit;text-decoration:none}.deal-title a:hover{color:var(--bh-red-bright)}
.card-actions{display:grid;grid-template-columns:minmax(0,1fr) auto auto;align-items:stretch;gap:6px;flex-wrap:nowrap}
.card-actions>*{min-width:0;white-space:nowrap}
.card-actions .btn-buy{min-width:0;justify-content:center;padding-inline:8px}.btn-buy-short{display:none}
.card-actions .btn-hist{width:36px;min-width:36px;padding:5px 4px;justify-content:center}
.wishlist-match-card .deal-thumb{height:205px;background:#fff}
.wishlist-match-card .deal-thumb img{width:100%;height:100%;max-width:100%;max-height:100%;object-fit:contain;padding:12px}
.wishlist-star-decoration{position:absolute;z-index:3;top:8px;left:9px;font-size:1.1rem;pointer-events:none}
.used-detail-layout{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.08fr);gap:22px;align-items:start;margin:14px 0 24px;padding:clamp(14px,2.5vw,26px);border:1px solid var(--border-color);border-radius:24px;background:linear-gradient(145deg,var(--bg-surface),var(--bg-card));box-shadow:var(--shadow-card)}
.used-detail-gallery,.used-detail-info{min-width:0}
.used-detail-main-image{min-height:300px;height:clamp(280px,38vw,480px);display:grid;place-items:center;padding:14px;border-radius:18px;background:#fff;border:1px solid var(--border-color);overflow:hidden}
.used-detail-main-image img{display:block;max-width:100%;max-height:100%;width:auto;height:auto;object-fit:contain;border-radius:12px}
.used-detail-thumbnails{display:flex;gap:9px;flex-wrap:wrap;margin-top:11px}
.used-detail-thumbnails img{width:68px;height:68px;object-fit:contain!important;padding:3px;background:#fff;border:1px solid var(--border-color);border-radius:12px;cursor:pointer;transition:transform .2s,border-color .2s}
.used-detail-thumbnails img:hover{transform:translateY(-3px) scale(1.04);border-color:var(--bh-red-bright)}
.used-detail-info h1{font-size:clamp(1.25rem,2.2vw,1.8rem)!important;overflow-wrap:anywhere}
.used-detail-info .history-mini{display:flex;flex-direction:row;flex-wrap:wrap;gap:8px}
.used-detail-info .history-mini span{padding:7px 10px;border-radius:10px;background:var(--bg-input);border:1px solid var(--border-color)}
.seeda-product-page{margin:14px 0 34px}
.seeda-product-top{display:grid;grid-template-columns:minmax(240px,.86fr) minmax(0,1.14fr);gap:18px;align-items:stretch}
.seeda-product-image-panel,.seeda-product-info-panel,.seeda-product-history-panel{position:relative;min-width:0;padding:clamp(14px,2vw,22px);border:1px solid var(--border-color);border-radius:22px;background:linear-gradient(145deg,var(--bg-surface),var(--bg-card));box-shadow:var(--shadow-card)}
.seeda-product-image-panel{min-height:380px;display:grid;place-items:center;background:#fff;overflow:hidden}
.seeda-product-image-panel img{max-width:100%;max-height:420px;width:auto;height:auto;object-fit:contain}
.seeda-product-store{position:absolute;top:13px;right:13px;z-index:2;padding:6px 11px;border-radius:999px;background:#101a30;color:#fff;font-size:.76rem;font-weight:900}
.seeda-product-eyebrow{display:block;color:var(--bh-red-bright);font-size:.72rem;font-weight:900;letter-spacing:.06em}
.seeda-product-info-panel h1{font-size:clamp(1.25rem,2.2vw,1.85rem);line-height:1.45;font-weight:900;margin:6px 0;overflow-wrap:anywhere}
.seeda-product-category{color:var(--text-secondary);font-size:.82rem}
.seeda-product-current-price{margin:12px 0;color:var(--bh-red-bright);font-size:2rem;font-weight:900;line-height:1.2}
.seeda-product-current-price small{font-size:.9rem;color:var(--text-secondary)}
.seeda-product-stats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin:12px 0}
.seeda-product-stats>div{min-width:0;padding:10px 8px;border-radius:13px;background:var(--bg-input);border:1px solid var(--border-color);text-align:center}
.seeda-product-stats small{display:block;color:var(--text-secondary);font-size:.69rem}
.seeda-product-stats strong{display:block;margin-top:4px;font-size:.85rem;overflow-wrap:anywhere}
.seeda-product-verdict{padding:11px 13px;border-radius:13px;background:rgba(45,212,167,.09);border:1px solid rgba(45,212,167,.22);font-size:.82rem;line-height:1.7}
.seeda-product-verdict small{display:block;color:var(--text-secondary);font-size:.7rem}
.seeda-product-actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:14px}
.seeda-product-actions>*{flex:1 1 auto;min-width:112px}
.seeda-product-chart{height:220px;position:relative;margin-top:15px;padding:10px;border:1px solid var(--border-color);border-radius:15px;background:var(--bg-input)}
.seeda-chart-empty{margin-top:15px;padding:18px;border-radius:14px;background:var(--bg-input);color:var(--text-secondary);text-align:center;font-size:.82rem}
.seeda-product-history-panel{margin-top:18px}
.seeda-product-history-head{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:12px}
.seeda-product-history-head h2{font-size:1.12rem;font-weight:900}
.admin-action-status{display:block;flex-basis:100%;font-size:.76rem;color:var(--text-secondary);font-weight:800}
.admin-action-status.is-success{color:#2DD4A7}
.admin-row-reviewed{background:rgba(45,212,167,.035)}
/* Motion is deliberate and short; hover effects are enabled only on pointer devices. */
@keyframes seedaIconPop{0%,100%{transform:translateY(0) rotate(0) scale(1)}35%{transform:translateY(-4px) rotate(-10deg) scale(1.16)}70%{transform:translateY(0) rotate(9deg) scale(1.08)}}
@keyframes seedaGlowSweep{0%{transform:translateX(140%);opacity:0}30%{opacity:.45}100%{transform:translateX(-160%);opacity:0}}
.cat-badge-icon{animation:seedaFloat 4.8s ease-in-out infinite}.store-logo-img{animation:seedaFloat 5.4s ease-in-out infinite}.cat-card:nth-child(3n+2) .cat-badge-icon,.store-card:nth-child(odd) .store-logo-img{animation-delay:.8s}
.nav-action-btn{position:relative;overflow:hidden}
.nav-action-btn::after,.btn-primary::after,.btn-buy::after{content:"";position:absolute;inset:0 auto 0 -45%;width:35%;transform:skewX(-20deg);background:linear-gradient(90deg,transparent,rgba(255,255,255,.28),transparent);pointer-events:none}
@media(hover:hover) and (pointer:fine){
 .deal-card:hover .product-image-link img{animation:none!important;transform:scale(1.065) translateY(-2px);filter:drop-shadow(0 10px 14px rgba(0,0,0,.20)) saturate(1.08)}
 .cat-card:hover .cat-badge-icon,.nav-action-btn:hover .nav-action-icon,.nav-link:hover .live-dot,.store-card:hover .store-logo-img{animation:seedaIconPop .55s ease}
 .nav-action-btn:hover::after,.btn-primary:hover::after,.btn-buy:hover::after{animation:seedaGlowSweep .65s ease}
 .wishlist-match-card:hover .wishlist-star-decoration{animation:seedaIconPop .6s ease}
 .used-detail-thumbnails img:hover{transform:translateY(-3px) scale(1.045);box-shadow:0 8px 18px #0003}
 .used-detail-main-image:hover img{transform:scale(1.035);transition:transform .35s ease}
}
@media(max-width:920px){.used-detail-layout{grid-template-columns:1fr}.used-detail-main-image{height:clamp(250px,58vw,420px)}}
@media(max-width:640px){
 .navbar-inner{display:grid!important;grid-template-columns:minmax(76px,auto) minmax(0,1fr);grid-template-areas:"brand actions" "search search" "links links";align-items:center;gap:6px!important;padding:6px 0!important;min-height:0!important}
 .navbar-inner>.brand-link{grid-area:brand;display:flex;gap:5px;min-width:0;max-width:110px;flex:initial!important}
 .brand-logo-img{height:38px!important;max-width:40px!important;border-radius:9px!important}
 .brand-text{min-width:0}.brand-title{font-size:.95rem!important;white-space:nowrap}.brand-sub{display:none!important}
 .nav-actions{grid-area:actions;display:flex!important;flex-wrap:nowrap!important;justify-content:flex-start;align-items:center;gap:4px!important;width:100%;min-width:0;max-width:100%;overflow-x:auto;overflow-y:hidden;scrollbar-width:none;-webkit-overflow-scrolling:touch;padding:1px 0}
 .nav-actions::-webkit-scrollbar{display:none}.nav-actions>.seeda-notice-wrap{flex:0 0 34px;width:34px;min-width:34px}.nav-actions #seedaInstall{width:34px;height:34px;padding:0;font-size:0}.nav-actions #seedaInstall::before{content:"⬇";font-size:1rem}
 .nav-action-btn,.theme-btn,.seeda-notice-bell{width:34px!important;min-width:34px!important;height:34px!important;min-height:34px!important;padding:0!important;border-radius:10px!important;display:inline-flex!important;align-items:center;justify-content:center;flex:0 0 34px!important}
 .nav-action-label{display:none!important}.nav-action-icon{font-size:1rem;line-height:1}
 .nav-user-chip{width:34px!important;min-width:34px!important;max-width:34px!important;height:34px!important;padding:2px!important;justify-content:center;flex:0 0 34px!important}
 .nav-user-chip span:last-child{display:none!important}.nav-user-avatar{width:27px!important;height:27px!important;flex:0 0 27px!important}
 .nav-search{grid-area:search;order:initial!important;flex:initial!important;width:100%;max-width:none!important;min-width:0!important}
 .nav-search input{padding:8px 38px 8px 12px!important;font-size:.78rem!important}
 .nav-links{grid-area:links;order:initial!important;display:flex!important;flex-wrap:nowrap!important;overflow-x:auto;overflow-y:hidden;width:100%;min-width:0;max-width:100%;gap:5px!important;padding:2px 0 4px!important;scrollbar-width:none;-webkit-overflow-scrolling:touch}
 .nav-links::-webkit-scrollbar{display:none}.nav-link{padding:5px 9px!important;font-size:.73rem!important;flex:0 0 auto;white-space:nowrap}
 .navbar{box-shadow:0 5px 18px rgba(0,0,0,.2)}
 main{padding-top:14px!important;padding-bottom:76px!important}
 .container{padding-inline:9px!important}
 .products-grid{grid-template-columns:repeat(2,minmax(0,1fr))!important;gap:9px!important}
 .deal-card{border-radius:15px!important}.deal-thumb,.wishlist-match-card .deal-thumb{height:132px!important;padding:7px!important}
 .deal-body{padding:8px!important;gap:6px!important}.deal-title{font-size:.74rem!important;line-height:1.35!important;min-height:2.4em}
 .deal-cat{font-size:.63rem!important}.price-now{font-size:.85rem!important}.history-mini{font-size:.62rem!important}
 .card-actions{grid-template-columns:minmax(0,1fr) 30px 30px!important;gap:4px!important;flex-wrap:nowrap!important}
 .card-actions .btn-buy{font-size:.65rem!important;padding:5px 3px!important;min-height:30px!important}.btn-buy-full{display:none}.btn-buy-short{display:inline}
 .card-actions .btn-hist{width:30px!important;min-width:30px!important;height:30px!important;padding:3px!important;font-size:.75rem!important}
 .used-detail-layout{padding:11px!important;gap:13px!important;margin:10px 0 20px!important;border-radius:18px!important}
 .used-detail-main-image{min-height:230px;height:66vw;max-height:360px;padding:8px!important}
 .used-detail-info h1{font-size:1.15rem!important}.used-detail-info .history-mini{flex-direction:row!important}
 .seeda-product-top{grid-template-columns:1fr;gap:10px}
 .seeda-product-image-panel{min-height:240px;height:66vw;max-height:360px;padding:12px!important}
 .seeda-product-image-panel img{max-height:100%;max-width:100%}
 .seeda-product-info-panel,.seeda-product-history-panel{padding:13px!important;border-radius:17px!important}
 .seeda-product-current-price{font-size:1.7rem}.seeda-product-stats{gap:5px}.seeda-product-stats>div{padding:8px 4px}.seeda-product-stats small{font-size:.62rem}.seeda-product-stats strong{font-size:.72rem}
 .seeda-product-actions{gap:6px}.seeda-product-actions>*{min-width:calc(50% - 6px);font-size:.75rem!important;padding:8px 6px!important}
 .seeda-product-chart{height:190px;padding:7px}.seeda-product-history-panel{margin-top:10px}
 .float-tg{left:8px!important;bottom:calc(8px + env(safe-area-inset-bottom))!important;width:112px!important;height:38px!important;min-height:38px!important;padding:0 7px!important;display:flex!important;align-items:center;justify-content:center;gap:5px!important;font-size:.68rem!important;line-height:1!important;white-space:nowrap!important}
 .float-tg-label{display:none!important}.float-tg-short{display:inline!important}.float-tg-icon{font-size:.95rem}
 #seedaChatLaunch{right:8px!important;bottom:calc(8px + env(safe-area-inset-bottom))!important;width:112px!important;height:38px!important;min-height:38px!important}
 .toast-bar{bottom:58px!important;right:10px!important;left:10px!important;width:auto!important}
 .admin-inline-actions{align-items:stretch}.admin-inline-actions button{font-size:.72rem;padding:6px 8px}
}
.float-tg{width:152px;height:44px;min-height:44px;left:16px;bottom:16px;padding:0 10px;justify-content:center;gap:7px;font-size:.78rem;white-space:nowrap}
.float-tg-short{display:none}
@media(prefers-reduced-motion:reduce){.deal-card:hover .product-image-link img,.cat-card:hover .cat-badge-icon,.nav-action-btn:hover .nav-action-icon{animation:none!important;transform:none!important}}
</style>
"""

CSS += r"""
<style id="seeda-v62-unified-mobile-desktop">
/* One text-first action strip across desktop and mobile. */
#navActionsStrip.nav-actions{
  display:flex!important;align-items:center;justify-content:flex-start;flex-wrap:nowrap!important;
  flex:1 1 auto;min-width:0;max-width:100%;overflow-x:auto;overflow-y:hidden;
  gap:7px;padding:3px 2px;scrollbar-width:none;-webkit-overflow-scrolling:touch;
  overscroll-behavior-x:contain;scroll-snap-type:x proximity;touch-action:pan-x;cursor:grab;direction:rtl
}
#navActionsStrip.nav-actions::-webkit-scrollbar{display:none}
#navActionsStrip.nav-actions:active{cursor:grabbing}
#navActionsStrip.nav-actions>*{flex:0 0 auto!important;white-space:nowrap!important;scroll-snap-align:start}
#navActionsStrip .nav-action-icon,#navActionsStrip .nav-user-avatar{display:none!important}
#navActionsStrip .nav-action-label{display:inline!important;visibility:visible!important;font-size:.78rem;white-space:nowrap}
#navActionsStrip .nav-action-btn,#navActionsStrip .theme-btn,#navActionsStrip #seedaInstall{
  width:auto!important;min-width:max-content!important;height:38px!important;min-height:38px!important;
  padding:7px 12px!important;border-radius:12px!important;font-size:.78rem!important;
  display:inline-flex!important;align-items:center;justify-content:center;gap:6px!important
}
#navActionsStrip .theme-btn{font-weight:800}
#navActionsStrip .seeda-notice-wrap{width:auto!important;min-width:max-content!important;flex:0 0 auto!important}
#navActionsStrip .seeda-notice-bell{
  width:auto!important;min-width:max-content!important;height:38px!important;min-height:38px!important;
  padding:7px 12px!important;display:inline-flex!important;align-items:center;justify-content:center;
  border-radius:12px!important;font-size:.78rem!important;font-weight:800;white-space:nowrap
}
#navActionsStrip .seeda-notice-bell svg{display:none!important}
#navActionsStrip .seeda-notice-count{top:-5px;right:-5px}
#navActionsStrip .nav-user-chip{
  width:auto!important;min-width:max-content!important;max-width:210px!important;height:38px!important;
  padding:7px 12px!important;display:inline-flex!important;align-items:center;justify-content:center;
  border-radius:12px!important;font-size:.78rem!important;white-space:nowrap!important
}
#navActionsStrip .nav-user-chip span:last-child{display:inline!important;max-width:180px!important}
#navActionsStrip #seedaInstall{font-size:.78rem!important}

/* Keep the same design language and motion on touch devices. */
@media(hover:none), (pointer:coarse){
  .deal-card,.store-card,.cat-card,.stat-item,.btn-primary,.btn-outline,.btn-buy,.btn-hist,
  .nav-link,.nav-action-btn,.theme-btn,.seeda-notice-bell,.seeda-animated-orb{transition:transform .22s var(--seeda-motion),box-shadow .22s,border-color .22s,background .22s}
  .deal-card:active,.store-card:active,.cat-card:active,.stat-item:active{transform:translateY(-3px) scale(.992);box-shadow:0 12px 26px #0003;border-color:#ff375777}
  .deal-card:active .product-image-link img{animation:none!important;transform:scale(1.035);filter:drop-shadow(0 8px 12px rgba(0,0,0,.18))}
  .used-detail-main-image:active img{transform:scale(1.02)}
  .cat-card:active .cat-badge-icon,.store-card:active .store-logo-img,.nav-link:active .live-dot{animation:seedaIconPop .55s ease}
  .nav-action-btn:active::after,.btn-primary:active::after,.btn-buy:active::after{animation:seedaGlowSweep .65s ease}
  .btn-primary:active,.btn-outline:active,.btn-buy:active,.btn-hist:active,.nav-link:active,
  .nav-action-btn:active,.theme-btn:active,.seeda-notice-bell:active{transform:translateY(-2px) scale(.98)}
  .wishlist-match-card:active .wishlist-star-decoration{animation:seedaIconPop .6s ease}
  .used-detail-thumbnails img:active{transform:translateY(-2px) scale(1.035)}
  .seeda-animated-orb:active img{transform:scale(1.06)}
}
#navActionsStrip .seeda-notice-panel{position:fixed;top:clamp(78px,12vh,150px);right:12px;left:auto;width:min(370px,calc(100vw - 24px));z-index:10010}
html,body{max-width:100%;overflow-x:clip;touch-action:pan-x pan-y}main.container{min-width:0;overflow-x:clip}
@media(max-width:640px){
  #navActionsStrip.nav-actions{width:100%!important;max-width:100%!important;min-width:0!important;gap:5px!important;padding:2px 1px!important}
  #navActionsStrip .nav-action-btn,#navActionsStrip .theme-btn,#navActionsStrip #seedaInstall,
  #navActionsStrip .seeda-notice-bell,#navActionsStrip .nav-user-chip{
    width:auto!important;min-width:max-content!important;max-width:none!important;height:36px!important;min-height:36px!important;
    padding:6px 10px!important;flex:0 0 auto!important;font-size:.72rem!important;border-radius:10px!important
  }
  #navActionsStrip .nav-action-label{font-size:.72rem!important}
  #navActionsStrip .nav-user-chip span:last-child{max-width:160px!important}
  #navActionsStrip .seeda-notice-wrap{width:auto!important;min-width:max-content!important;flex:0 0 auto!important}
  #navActionsStrip #seedaInstall{font-size:.72rem!important}
  .float-tg{width:auto!important;min-width:112px!important;height:38px!important;padding:0 12px!important}
  .float-tg-label{display:inline!important}
  #seedaChatLaunch{width:112px!important;height:38px!important;min-height:38px!important}
}
@media(prefers-reduced-motion:reduce){
  .deal-card:active,.store-card:active,.cat-card:active,.stat-item:active,
  .btn-primary:active,.btn-outline:active,.nav-action-btn:active{transform:none!important}
}
</style>
"""

CSS += r"""
<style id="seeda-v62-profile-enhancements">
.profile-action-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:10px;margin:18px 0}
.profile-action-grid a{display:flex;flex-direction:column;gap:5px;padding:13px;border:1px solid var(--border-color);border-radius:15px;background:var(--bg-card);transition:transform .2s,border-color .2s,box-shadow .2s}
.profile-action-grid a:hover{transform:translateY(-3px);border-color:var(--bh-red-bright);box-shadow:0 10px 22px #0002}
.profile-action-grid strong{font-size:.83rem}.profile-action-grid small{font-size:.7rem;color:var(--text-secondary)}
.profile-settings-card{display:grid;grid-template-columns:minmax(0,.8fr) minmax(0,1.2fr);gap:18px;padding:18px;margin:18px 0;border:1px solid var(--border-color);border-radius:18px;background:var(--bg-card)}
.profile-details-form{display:grid;gap:8px}.profile-details-form label{font-size:.8rem;font-weight:900}
.profile-details-form input,.profile-details-form textarea{width:100%;padding:10px 12px;border:1px solid var(--border-color);border-radius:11px;background:var(--bg-input);color:var(--text-primary);font:inherit}
.profile-form-status{font-size:.78rem;color:var(--bh-green)}.seller-bio{color:var(--text-secondary);line-height:1.8}
@media(max-width:640px){.profile-settings-card{grid-template-columns:1fr;padding:13px}.profile-action-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
</style>
"""


CSS += r"""
<style id="seeda-v63-polish-responsive">
/* Product cards: a clean, non-mirroring premium motion. */
.deal-card{isolation:isolate;transform:translateZ(0);will-change:transform}.deal-thumb img,.product-image-link img{backface-visibility:hidden;transform-origin:center;transition:transform .38s cubic-bezier(.2,.75,.24,1),filter .38s ease}.deal-card:hover{box-shadow:0 20px 42px rgba(0,0,0,.26),0 0 0 1px rgba(255,55,87,.22)}.deal-card:hover .deal-thumb img{transform:scale(1.055);filter:saturate(1.08) contrast(1.025)}.deal-card:active .deal-thumb img{transform:scale(1.025)}
.store-card,.cat-card,.nav-action-btn,.theme-btn,.seeda-notice-bell{will-change:transform}.store-card:active,.cat-card:active{filter:brightness(1.06)}
.theme-btn,.seeda-notice-bell{width:40px!important;min-width:40px!important;height:40px!important;min-height:40px!important;padding:0!important;display:inline-flex!important;align-items:center;justify-content:center;flex:0 0 40px!important}.theme-icon{font-size:1.15rem;line-height:1}.seeda-bell-icon{display:block!important;width:21px;height:21px}.seeda-notice-bell .nav-action-label{display:none!important}
html,body{touch-action:pan-x pan-y;overscroll-behavior-x:none;-webkit-text-size-adjust:100%;max-width:100%;overflow-x:clip}
@media(max-width:640px){
  /* Compact 4-across directories on phones, instead of a long single column. */
  .stores-grid,.categories-grid{grid-template-columns:repeat(4,minmax(0,1fr))!important;gap:7px!important}
  .stores-grid .store-card,.categories-grid .cat-card{min-width:0!important;width:100%!important;min-height:112px!important;padding:8px 5px!important;border-radius:12px!important;gap:5px!important}
  .stores-grid .store-card{justify-content:flex-start!important}
  .store-icon-box{width:42px!important;height:42px!important;margin:0 auto 5px!important;border-radius:12px!important}
  .store-logo-img{max-width:38px!important;max-height:38px!important}
  .store-card strong,.store-card h3,.store-card .store-name{font-size:.62rem!important;line-height:1.28!important;white-space:normal!important;overflow-wrap:anywhere!important;text-align:center!important;min-height:2.5em}
  .store-card small,.store-card .store-meta{font-size:.52rem!important;line-height:1.2!important}
  .categories-grid .cat-card{flex-direction:column!important;justify-content:center!important;align-items:center!important;text-align:center!important}
  .categories-grid .cat-card>div{flex-direction:column!important;align-items:center!important;gap:5px!important;min-width:0!important;width:100%}
  .cat-badge-icon{width:36px!important;height:36px!important;font-size:1rem!important;border-radius:10px!important}
  .cat-card strong,.cat-card h3,.cat-card span{font-size:.61rem!important;line-height:1.25!important;white-space:normal!important;overflow-wrap:anywhere!important;text-align:center!important}
  .cat-arrow{display:none!important}
  /* Remove large decorative glow layers that can look like a white beam on iOS. */
  .hero-box::before,.hero-box::after{display:none!important;animation:none!important}
  .hero-box{background-image:linear-gradient(135deg,rgba(255,42,68,.10),var(--bg-surface) 70%)!important;overflow:hidden!important}
  input,textarea,select{font-size:16px!important}
}
@media(max-width:350px){.stores-grid,.categories-grid{grid-template-columns:repeat(2,minmax(0,1fr))!important}}
@media(prefers-reduced-motion:reduce){.deal-card:hover .deal-thumb img,.deal-card:active .deal-thumb img{transform:none!important;filter:none!important}}
</style>
"""


CSS += r"""
<style id="seeda-v63-icon-control-override">
#navActionsStrip .theme-btn,#navActionsStrip .seeda-notice-bell{width:40px!important;min-width:40px!important;max-width:40px!important;height:40px!important;min-height:40px!important;padding:0!important;flex:0 0 40px!important;border-radius:12px!important;display:inline-flex!important;align-items:center!important;justify-content:center!important}
#navActionsStrip .seeda-notice-bell svg.seeda-bell-icon{display:block!important;visibility:visible!important}
#navActionsStrip .seeda-notice-wrap{min-width:40px!important;width:40px!important;flex:0 0 40px!important}
#navActionsStrip .theme-btn .theme-icon{display:block!important;font-size:1.15rem!important;line-height:1}
</style>
"""

CSS += r"""
<style id="seeda-v7-mobile-gallery-notifications">
/* Keep the document inside the device viewport; only explicitly designed strips may scroll sideways. */
html,body{width:100%;max-width:100%;overflow-x:hidden!important;overscroll-behavior-x:none;-webkit-text-size-adjust:100%;touch-action:pan-y}
body{background-attachment:scroll!important}
.container,main.container,.navbar,.navbar-inner,main,.hero-box,.hero-showcase,.used-detail-layout,.used-detail-gallery,.used-detail-info{min-width:0;max-width:100%}
main.container{width:100%;overflow-x:clip}
.hero-box{grid-template-columns:minmax(0,1.45fr) minmax(0,1fr)}
.hero-box>*{min-width:0}
.nav-links,#navActionsStrip.nav-actions{touch-action:pan-x;overscroll-behavior-x:contain}
/* Used-market images carry a visible Seeda mark, including older listings. */
.used-photo-wrap{position:relative;display:block;min-width:0;overflow:hidden;border-radius:inherit}
.used-photo-wrap>img{display:block;width:100%;height:100%;object-fit:cover}
.used-photo-watermark{position:absolute;right:7px;bottom:7px;z-index:4;width:42px;height:42px;object-fit:contain!important;padding:2px;border-radius:8px;background:rgba(255,255,255,.84);box-shadow:0 2px 10px #0005;opacity:.94;pointer-events:none}
.used-photo-watermark.is-small{width:27px;height:27px;right:4px;bottom:4px;border-radius:6px}
.used-detail-main-image{position:relative;cursor:zoom-in;touch-action:pan-y}
.used-detail-main-image .used-photo-watermark{width:56px;height:56px;right:13px;bottom:13px}
.used-detail-thumbnails button{position:relative;display:block;width:68px;height:68px;padding:0;border:1px solid var(--border-color);border-radius:12px;overflow:hidden;background:#fff;cursor:pointer;flex:0 0 68px}
.used-detail-thumbnails button img{width:100%;height:100%;object-fit:contain!important;padding:3px}
.used-detail-thumbnails button[aria-current="true"]{border:2px solid var(--bh-red-bright);box-shadow:0 0 0 2px #ff375722}
.used-gallery-modal[hidden]{display:none!important}
.used-gallery-modal{position:fixed;inset:0;z-index:20050;display:grid;grid-template-rows:auto minmax(0,1fr) auto;gap:12px;padding:calc(12px + env(safe-area-inset-top)) 12px calc(12px + env(safe-area-inset-bottom));background:rgba(3,7,18,.96);color:#fff;overscroll-behavior:contain;touch-action:pan-y}
.used-gallery-toolbar{display:flex;align-items:center;justify-content:space-between;gap:8px}
.used-gallery-toolbar button,.used-gallery-nav button{min-width:42px;min-height:42px;border:1px solid #ffffff35;border-radius:12px;background:#ffffff18;color:#fff;font:800 14px Cairo,sans-serif;cursor:pointer}
.used-gallery-count{font-weight:900;font-size:.85rem;color:#e5e7eb}
.used-gallery-stage{position:relative;min-height:0;display:grid;place-items:center;overflow:hidden;touch-action:pan-y}
.used-gallery-stage img{max-width:100%;max-height:100%;width:auto;height:auto;object-fit:contain;transform:scale(1);transform-origin:center;transition:transform .2s ease;user-select:none;-webkit-user-drag:none}
.used-gallery-stage img.is-zoomed{transform:scale(2);cursor:zoom-out}
.used-gallery-nav{display:flex;align-items:center;justify-content:center;gap:12px}
.used-gallery-nav button{padding:0 16px}
/* Notification panel is placed above the page layer and stays clickable on touch screens. */
#seedaNoticePanel.seeda-notice-panel{position:fixed!important;top:88px;right:12px;left:auto;width:min(380px,calc(100vw - 24px));max-height:min(68dvh,540px);z-index:20040;overflow:hidden;pointer-events:auto;box-shadow:0 22px 70px #0008}
#seedaNoticePanel .seeda-notice-list{min-height:0;max-height:min(54dvh,430px);overflow-y:auto;overscroll-behavior:contain;-webkit-overflow-scrolling:touch}
#seedaNoticeBell{position:relative;z-index:2;pointer-events:auto;touch-action:manipulation}
/* iPhone Add-to-Home-Screen helper. */
.seeda-ios-install-backdrop[hidden]{display:none!important}
.seeda-ios-install-backdrop{position:fixed;inset:0;z-index:30000;display:grid;place-items:center;padding:18px;background:rgba(2,6,23,.72)}
.seeda-ios-install-card{width:min(420px,100%);padding:20px;border:1px solid var(--border-color);border-radius:22px;background:var(--bg-card);color:var(--text-primary);box-shadow:0 24px 70px #0008;direction:rtl}
.seeda-ios-install-card h2{font-size:1.15rem;font-weight:900;margin-bottom:8px}
.seeda-ios-install-card p,.seeda-ios-install-card li{color:var(--text-secondary);font-size:.86rem;line-height:1.8}
.seeda-ios-install-card ol{padding-inline-start:22px;margin:10px 0 16px}
.seeda-ios-install-card button{width:100%;min-height:44px;border:0;border-radius:12px;background:linear-gradient(135deg,#ce1126,#a10d24);color:#fff;font:900 14px Cairo,sans-serif}
@media(max-width:640px){
  html,body{overflow-x:hidden!important;touch-action:pan-y!important}
  body{background:var(--bg-main)!important;background-image:none!important;background-attachment:scroll!important}
  .container,main.container{width:100%!important;max-width:100%!important;min-width:0!important;padding-inline:10px!important}
  .hero-box{grid-template-columns:minmax(0,1fr)!important;overflow:hidden!important;background:linear-gradient(135deg,rgba(206,17,38,.10),var(--bg-surface) 72%)!important}
  .hero-box::before,.hero-box::after{display:none!important;content:none!important;animation:none!important}
  .hero-title,.hero-desc,.hero-showcase,.hero-stats{min-width:0;max-width:100%;overflow-wrap:anywhere}
  .categories-grid{grid-template-columns:repeat(3,minmax(0,1fr))!important;gap:8px!important}
  .categories-grid .cat-card{width:100%!important;min-width:0!important;min-height:100px!important;padding:8px 6px!important;gap:5px!important;overflow:hidden!important;display:flex!important;flex-direction:column!important;align-items:center!important;justify-content:center!important;text-align:center!important}
  .categories-grid .cat-card>div{width:100%!important;min-width:0!important;display:flex!important;flex-direction:column!important;align-items:center!important;gap:5px!important}
  .categories-grid .cat-card strong,.categories-grid .cat-card h3,.categories-grid .cat-card span{display:block!important;max-width:100%!important;font-size:clamp(.61rem,2.35vw,.75rem)!important;line-height:1.3!important;white-space:normal!important;overflow-wrap:anywhere!important;word-break:normal!important;text-align:center!important}
  .categories-grid .cat-badge-icon{width:34px!important;height:34px!important;flex:0 0 34px!important;font-size:.95rem!important}
  .categories-grid .cat-arrow{display:none!important}
  .stores-grid{grid-template-columns:repeat(4,minmax(0,1fr))!important;gap:7px!important}
  .stores-grid .store-card{min-width:0!important;width:100%!important;padding:7px 4px!important;overflow:hidden!important}
  .stores-grid .store-card strong,.stores-grid .store-card h3,.stores-grid .store-card .store-name{font-size:clamp(.56rem,2.15vw,.68rem)!important;line-height:1.25!important;white-space:normal!important;overflow-wrap:anywhere!important;text-align:center!important}
  .used-photo-watermark{width:34px;height:34px;right:5px;bottom:5px}
  .used-detail-main-image .used-photo-watermark{width:46px;height:46px;right:9px;bottom:9px}
  #seedaNoticePanel.seeda-notice-panel{top:76px;right:8px;left:8px;width:auto;max-height:66dvh}
}
@media(prefers-reduced-motion:reduce){.used-gallery-stage img{transition:none!important}}
</style>
"""


CSS += r"""
<style id="seeda-v7-mobile-gallery-notifications">
/* Keep the document inside the device viewport; only explicitly designed strips may scroll sideways. */
html,body{width:100%;max-width:100%;overflow-x:hidden!important;overscroll-behavior-x:none;-webkit-text-size-adjust:100%;touch-action:pan-y}
body{background-attachment:scroll!important}
.container,main.container,.navbar,.navbar-inner,main,.hero-box,.hero-showcase,.used-detail-layout,.used-detail-gallery,.used-detail-info{min-width:0;max-width:100%}
main.container{width:100%;overflow-x:clip}
.hero-box{grid-template-columns:minmax(0,1.45fr) minmax(0,1fr)}
.hero-box>*{min-width:0}
.nav-links,#navActionsStrip.nav-actions{touch-action:pan-x;overscroll-behavior-x:contain}
/* Used-market images carry a visible Seeda mark, including older listings. */
.used-photo-wrap{position:relative;display:block;min-width:0;overflow:hidden;border-radius:inherit}
.used-photo-wrap>img{display:block;width:100%;height:100%;object-fit:cover}
.used-photo-watermark{position:absolute;right:7px;bottom:7px;z-index:4;width:42px;height:42px;object-fit:contain!important;padding:2px;border-radius:8px;background:rgba(255,255,255,.84);box-shadow:0 2px 10px #0005;opacity:.94;pointer-events:none}
.used-photo-watermark.is-small{width:27px;height:27px;right:4px;bottom:4px;border-radius:6px}
.used-detail-main-image{position:relative;cursor:zoom-in;touch-action:pan-y}
.used-detail-main-image .used-photo-watermark{width:56px;height:56px;right:13px;bottom:13px}
.used-detail-thumbnails button{position:relative;display:block;width:68px;height:68px;padding:0;border:1px solid var(--border-color);border-radius:12px;overflow:hidden;background:#fff;cursor:pointer;flex:0 0 68px}
.used-detail-thumbnails button img{width:100%;height:100%;object-fit:contain!important;padding:3px}
.used-detail-thumbnails button[aria-current="true"]{border:2px solid var(--bh-red-bright);box-shadow:0 0 0 2px #ff375722}
.used-gallery-modal[hidden]{display:none!important}
.used-gallery-modal{position:fixed;inset:0;z-index:20050;display:grid;grid-template-rows:auto minmax(0,1fr) auto;gap:12px;padding:calc(12px + env(safe-area-inset-top)) 12px calc(12px + env(safe-area-inset-bottom));background:rgba(3,7,18,.96);color:#fff;overscroll-behavior:contain;touch-action:pan-y}
.used-gallery-toolbar{display:flex;align-items:center;justify-content:space-between;gap:8px}
.used-gallery-toolbar button,.used-gallery-nav button{min-width:42px;min-height:42px;border:1px solid #ffffff35;border-radius:12px;background:#ffffff18;color:#fff;font:800 14px Cairo,sans-serif;cursor:pointer}
.used-gallery-count{font-weight:900;font-size:.85rem;color:#e5e7eb}
.used-gallery-stage{position:relative;min-height:0;display:grid;place-items:center;overflow:hidden;touch-action:pan-y}
.used-gallery-stage img{max-width:100%;max-height:100%;width:auto;height:auto;object-fit:contain;transform:scale(1);transform-origin:center;transition:transform .2s ease;user-select:none;-webkit-user-drag:none}
.used-gallery-stage img.is-zoomed{transform:scale(2);cursor:zoom-out}
.used-gallery-nav{display:flex;align-items:center;justify-content:center;gap:12px}
.used-gallery-nav button{padding:0 16px}
/* Notification panel is placed above the page layer and stays clickable on touch screens. */
#seedaNoticePanel.seeda-notice-panel{position:fixed!important;top:88px;right:12px;left:auto;width:min(380px,calc(100vw - 24px));max-height:min(68dvh,540px);z-index:20040;overflow:hidden;pointer-events:auto;box-shadow:0 22px 70px #0008}
#seedaNoticePanel .seeda-notice-list{min-height:0;max-height:min(54dvh,430px);overflow-y:auto;overscroll-behavior:contain;-webkit-overflow-scrolling:touch}
#seedaNoticeBell{position:relative;z-index:2;pointer-events:auto;touch-action:manipulation}
/* iPhone Add-to-Home-Screen helper. */
.seeda-ios-install-backdrop[hidden]{display:none!important}
.seeda-ios-install-backdrop{position:fixed;inset:0;z-index:30000;display:grid;place-items:center;padding:18px;background:rgba(2,6,23,.72)}
.seeda-ios-install-card{width:min(420px,100%);padding:20px;border:1px solid var(--border-color);border-radius:22px;background:var(--bg-card);color:var(--text-primary);box-shadow:0 24px 70px #0008;direction:rtl}
.seeda-ios-install-card h2{font-size:1.15rem;font-weight:900;margin-bottom:8px}
.seeda-ios-install-card p,.seeda-ios-install-card li{color:var(--text-secondary);font-size:.86rem;line-height:1.8}
.seeda-ios-install-card ol{padding-inline-start:22px;margin:10px 0 16px}
.seeda-ios-install-card button{width:100%;min-height:44px;border:0;border-radius:12px;background:linear-gradient(135deg,#ce1126,#a10d24);color:#fff;font:900 14px Cairo,sans-serif}
@media(max-width:640px){
  html,body{overflow-x:hidden!important;touch-action:pan-y!important}
  body{background:var(--bg-main)!important;background-image:none!important;background-attachment:scroll!important}
  .container,main.container{width:100%!important;max-width:100%!important;min-width:0!important;padding-inline:10px!important}
  .hero-box{grid-template-columns:minmax(0,1fr)!important;overflow:hidden!important;background:linear-gradient(135deg,rgba(206,17,38,.10),var(--bg-surface) 72%)!important}
  .hero-box::before,.hero-box::after{display:none!important;content:none!important;animation:none!important}
  .hero-title,.hero-desc,.hero-showcase,.hero-stats{min-width:0;max-width:100%;overflow-wrap:anywhere}
  .categories-grid{grid-template-columns:repeat(3,minmax(0,1fr))!important;gap:8px!important}
  .categories-grid .cat-card{width:100%!important;min-width:0!important;min-height:100px!important;padding:8px 6px!important;gap:5px!important;overflow:hidden!important;display:flex!important;flex-direction:column!important;align-items:center!important;justify-content:center!important;text-align:center!important}
  .categories-grid .cat-card>div{width:100%!important;min-width:0!important;display:flex!important;flex-direction:column!important;align-items:center!important;gap:5px!important}
  .categories-grid .cat-card strong,.categories-grid .cat-card h3,.categories-grid .cat-card span{display:block!important;max-width:100%!important;font-size:clamp(.61rem,2.35vw,.75rem)!important;line-height:1.3!important;white-space:normal!important;overflow-wrap:anywhere!important;word-break:normal!important;text-align:center!important}
  .categories-grid .cat-badge-icon{width:34px!important;height:34px!important;flex:0 0 34px!important;font-size:.95rem!important}
  .categories-grid .cat-arrow{display:none!important}
  .stores-grid{grid-template-columns:repeat(4,minmax(0,1fr))!important;gap:7px!important}
  .stores-grid .store-card{min-width:0!important;width:100%!important;padding:7px 4px!important;overflow:hidden!important}
  .stores-grid .store-card strong,.stores-grid .store-card h3,.stores-grid .store-card .store-name{font-size:clamp(.56rem,2.15vw,.68rem)!important;line-height:1.25!important;white-space:normal!important;overflow-wrap:anywhere!important;text-align:center!important}
  .used-photo-watermark{width:34px;height:34px;right:5px;bottom:5px}
  .used-detail-main-image .used-photo-watermark{width:46px;height:46px;right:9px;bottom:9px}
  #seedaNoticePanel.seeda-notice-panel{top:76px;right:8px;left:8px;width:auto;max-height:66dvh}
}
@media(prefers-reduced-motion:reduce){.used-gallery-stage img{transition:none!important}}
</style>
"""

CSS += r"""
<style id="seeda-v7-used-photo-fit">
.deal-thumb.used-card-media{position:relative;overflow:hidden}
.deal-thumb.used-card-media .used-photo-wrap{position:absolute;inset:0;width:100%;height:100%;border-radius:inherit}
.deal-thumb.used-card-media .used-photo-wrap>img:first-child{width:100%;height:100%;object-fit:contain;background:#fff}
.used-detail-thumbnails button .used-photo-watermark{width:23px;height:23px;right:3px;bottom:3px}
.admin-edit-photo-preview .used-photo-wrap{width:90px;height:90px;flex:0 0 90px;border-radius:10px;background:#fff}
.admin-edit-photo-preview .used-photo-wrap>img:first-child{width:100%;height:100%;object-fit:contain}
</style>
"""

CSS += r"""
<style id="seeda-v7-category-touch">
html,body{touch-action:pan-x pan-y}
@media(max-width:640px){
  html,body{touch-action:pan-x pan-y!important}
  .cats-strip{max-width:100%;touch-action:pan-x pan-y;overscroll-behavior-x:contain}
  .cats-strip .cat-card{flex:0 0 clamp(148px,43vw,178px)!important;min-width:0!important;width:clamp(148px,43vw,178px)!important;padding:10px 9px!important;gap:7px!important}
  .cats-strip .cat-card>div{gap:7px!important;align-items:center!important}
  .cats-strip .cat-card>div>div:last-child{min-width:0!important;flex:1 1 auto!important}
  .cats-strip .cat-card>div>div:last-child>div:first-child{font-size:clamp(.68rem,2.8vw,.82rem)!important;line-height:1.25!important;white-space:normal!important;overflow:visible!important;text-overflow:clip!important;overflow-wrap:anywhere!important}
  .cats-strip .cat-card>div>div:last-child>div:last-child{font-size:clamp(.56rem,2.2vw,.67rem)!important;line-height:1.25!important;white-space:normal!important;overflow-wrap:anywhere!important}
  .categories-grid .cat-card>div{flex-direction:column!important;align-items:center!important;justify-content:center!important;gap:6px!important}
  .categories-grid .cat-card>div>div{min-width:0!important;width:100%!important}
  .categories-grid .cat-card>div>div>div:first-child{font-size:clamp(.68rem,2.8vw,.82rem)!important;line-height:1.25!important;white-space:normal!important;overflow:visible!important;text-overflow:clip!important;overflow-wrap:anywhere!important}
  .categories-grid .cat-card>div>div>div:last-child{font-size:clamp(.56rem,2.2vw,.67rem)!important;line-height:1.25!important;white-space:normal!important;overflow-wrap:anywhere!important}
}
</style>
"""

CSS += r"""
<style id="seeda-v7-ios-install-button">
@media(max-width:640px){.nav-actions #seedaInstall.ios-install{font-size:0!important;width:38px!important;min-width:38px!important;height:38px!important}.nav-actions #seedaInstall.ios-install::before{content:"＋"!important;font-size:1.25rem!important}}
</style>
"""

CSS += r"""
<style id="seeda-v7-watermark-size-override">
.used-photo-wrap>img.used-photo-watermark{width:42px!important;height:42px!important;object-fit:contain!important}
.used-photo-wrap>img.used-photo-watermark.is-small{width:27px!important;height:27px!important}
.deal-thumb.used-card-media .used-photo-wrap>img.used-photo-watermark{width:42px!important;height:42px!important}
.admin-edit-photo-preview .used-photo-wrap>img.used-photo-watermark{width:27px!important;height:27px!important}
.used-gallery-stage,.used-gallery-stage img{touch-action:pan-x pan-y pinch-zoom}
@media(max-width:640px){.used-photo-wrap>img.used-photo-watermark{width:34px!important;height:34px!important}.used-photo-wrap>img.used-photo-watermark.is-small{width:27px!important;height:27px!important}}
</style>
"""

CSS += r"""
<style id="seeda-v7-home-header-wrap">
/* The last home section has two inline action links; let them wrap so they never widen the mobile layout viewport. */
main.container>section:last-child{min-width:0;max-width:100%;overflow:hidden}
main.container>section:last-child .sec-head{min-width:0;max-width:100%;flex-wrap:wrap;gap:9px}
main.container>section:last-child .sec-head>div:first-child{min-width:0;flex:1 1 220px;max-width:100%}
main.container>section:last-child .sec-head>div:last-child{min-width:0;max-width:100%;width:100%;display:flex;flex-wrap:wrap!important;gap:8px!important}
main.container>section:last-child .sec-head>div:last-child a{flex:1 1 135px;min-width:0;max-width:100%;white-space:normal;text-align:center;line-height:1.35}
</style>
"""

CSS += r"""
<style id="seeda-v7-contained-button-effects">
/* Keep the animated shine pseudo-element inside its own button; otherwise it can enlarge the RTL layout viewport. */
.btn-primary,.btn-buy{position:relative;overflow:hidden;isolation:isolate}
.btn-primary::after,.btn-buy::after{pointer-events:none}
</style>
"""
