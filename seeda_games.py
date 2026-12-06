"""SEEDA V7.0 games hub: seven responsive games and a weekly account-based leaderboard."""
import re
import secrets
import time
from pathlib import Path
from datetime import datetime, timedelta, timezone

from fastapi import Request
from fastapi.responses import HTMLResponse


GAMES = {"memory", "2048", "price", "words", "reaction", "dash", "catch"}
MAX_SCORE = {
    "memory": 1000,
    "2048": 200000,
    "price": 10000,
    "words": 100000,
    "reaction": 1000,
    "dash": 100000,
    "catch": 10000,
}


def _week_start(now=None):
    current = datetime.fromtimestamp(now or time.time(), timezone.utc).date()
    return (current - timedelta(days=current.weekday())).isoformat()


def install(app, sf):
    @app.get('/play', response_class=HTMLResponse)
    def play_page(request: Request):
        body = r'''<section class="seeda-play-hub" id="seedaPlayHub">
          <div class="play-hero">
            <span class="eyebrow">🎮 ركن التحديات في صيدة</span>
            <h1>سلي وقتك… وتصدّر الأسبوع! 🏆</h1>
            <p>سبع ألعاب خفيفة وممتعة. العب، اجمع النقاط، ونافس باقي مستخدمين صيدة على لوحة الصدارة الأسبوعية.</p>
            <div class="play-hero-stats">
              <div><strong id="playTotalRounds">0</strong><small>جولة لعبتها على هالجهاز</small></div>
              <div><strong id="playStreak">0</strong><small>أيام متتالية</small></div>
              <div><strong id="playBestLabel">—</strong><small>أفضل إنجاز محلي</small></div>
            </div>
          </div>
          <section class="play-leaderboard" aria-labelledby="weeklyBoardTitle">
            <div class="play-section-heading"><div><span class="eyebrow">🏆 منافسة صيدة</span><h2 id="weeklyBoardTitle">أبطال الأسبوع</h2><p id="leaderboardWeek">ترتيب النقاط من يوم الاثنين إلى الأحد</p></div><button type="button" class="btn-outline" id="leaderboardRefresh">تحديث ↻</button></div>
            <div id="weeklyLeaderboard" class="leaderboard-list"><p class="muted">جاري تحميل لوحة الصدارة...</p></div>
            <p class="leaderboard-note" id="leaderboardNote">سجّل دخولك وشارك بنتيجتك عشان يظهر اسمك في المنافسة.</p>
          </section>
          <div class="play-section-heading"><div><h2>اختار لعبتك</h2><p>نفس التجربة على الموبايل والكمبيوتر</p></div><span class="play-live-pill">7 ألعاب جاهزة ✨</span></div>
          <div class="play-game-grid" id="playGameGrid">
            <button type="button" class="play-game-card" data-open-game="memory"><span class="play-game-art memory-art">🧠</span><strong>ذاكرة صيدة</strong><small>طابق الإيموجيات عبر مستويات متزايدة</small><span class="play-game-meta">تركيز · 2–4 دقائق</span><b>العب الآن ←</b></button>
            <button type="button" class="play-game-card" data-open-game="2048"><span class="play-game-art merge-art">🔢</span><strong>2048</strong><small>ادمج الأرقام ووصل للرقم 2048</small><span class="play-game-meta">ذكاء · بلا نهاية</span><b>العب الآن ←</b></button>
            <button type="button" class="play-game-card" data-open-game="price"><span class="play-game-art price-art">💰</span><strong>خمن السعر</strong><small>قدّر سعر منتج حقيقي من متاجر البحرين</small><span class="play-game-meta">تسوق · تخمين ونقاط</span><b>العب الآن ←</b></button>
            <button type="button" class="play-game-card" data-open-game="words"><span class="play-game-art word-art">🔤</span><strong>فك الشفرة</strong><small>رتّب الحروف واكتشف الكلمة الصحيحة</small><span class="play-game-meta">لغة · سرعة بديهة</span><b>العب الآن ←</b></button>
            <button type="button" class="play-game-card" data-open-game="reaction"><span class="play-game-art reaction-art">⚡</span><strong>سرعة رد الفعل</strong><small>اضغط في اللحظة الصح واختبر سرعتك</small><span class="play-game-meta">سرعة · أجزاء من الثانية</span><b>العب الآن ←</b></button>
            <button type="button" class="play-game-card game-card-featured" data-open-game="dash"><span class="play-game-art dash-art">🏃</span><strong>صيدة Dash</strong><small>اركض بين المسارات، تفادى الحواجز واجمع العملات</small><span class="play-game-meta">أكشن · تحكم بالأسهم والسحب</span><b>ابدأ السباق ←</b></button>
            <button type="button" class="play-game-card game-card-featured" data-open-game="catch"><span class="play-game-art catch-art">🧺</span><strong>صيّاد اللقطات</strong><small>التقط منتجات صيدة الحقيقية داخل سلة متحركة</small><span class="play-game-meta">مهارة · 45 ثانية</span><b>ابدأ التحدي ←</b></button>
          </div>
          <section class="play-stage" id="playStage" hidden>
            <div class="play-stage-head"><div><span class="eyebrow">تحدي صيدة</span><h2 id="playStageTitle">اللعبة</h2><p id="playStageDescription"></p></div><button type="button" class="btn-outline" id="playBackBtn">← كل الألعاب</button></div>
            <div id="playGameMount"></div>
          </section>
          <p class="play-privacy-note">النتائج المنشورة في لوحة الصدارة مرتبطة بحسابك وتُحدّث أسبوعياً. الأرقام الشخصية وسلسلة اللعب المحلية تبقى على جهازك.</p>
        </section>'''

        script = r'''<style id="seeda-v70-play-styles">
.seeda-play-hub{display:flex;flex-direction:column;gap:22px;margin:8px 0 34px;direction:rtl;min-width:0;width:100%;max-width:100%;overflow-x:clip}
.play-hero{position:relative;isolation:isolate;overflow:hidden;padding:clamp(22px,4vw,38px);border:1px solid rgba(244,63,104,.35);border-radius:26px;background:radial-gradient(circle at 8% 10%,rgba(244,63,104,.22),transparent 34%),linear-gradient(130deg,var(--bg-card),var(--bg-surface));box-shadow:var(--shadow-card)}
.play-hero:after{content:'🎮';position:absolute;left:5%;top:10%;font-size:clamp(4rem,10vw,8rem);opacity:.09;transform:rotate(-14deg);pointer-events:none;z-index:-1}
.play-hero h1{font-size:clamp(1.65rem,4vw,2.6rem);font-weight:900;margin:8px 0}.play-hero p{max-width:680px;color:var(--text-secondary);line-height:1.9}
.play-hero-stats{display:flex;gap:10px;flex-wrap:wrap;margin-top:22px}.play-hero-stats>div{min-width:112px;padding:12px 16px;border:1px solid var(--border-color);border-radius:15px;background:var(--bg-input);display:flex;flex-direction:column;gap:2px}.play-hero-stats strong{font-size:1.35rem;color:var(--bh-red-bright);font-weight:900}.play-hero-stats small{color:var(--text-secondary);font-size:.74rem}
.play-section-heading,.play-stage-head{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}.play-section-heading h2,.play-stage-head h2{font-size:1.25rem;font-weight:900}.play-section-heading p,.play-stage-head p{font-size:.78rem;color:var(--text-secondary)}.play-live-pill{border:1px solid rgba(45,212,167,.3);background:rgba(45,212,167,.1);color:#2dd4a7;padding:7px 12px;border-radius:999px;font-size:.75rem;font-weight:900}
.play-game-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:13px;min-width:0}.play-game-card{display:flex;flex-direction:column;align-items:flex-start;gap:8px;text-align:right;padding:16px;border:1px solid var(--border-color);border-radius:19px;background:var(--bg-card);color:var(--text-primary);cursor:pointer;min-height:215px;min-width:0;box-shadow:var(--shadow-card);transition:transform .24s cubic-bezier(.2,.75,.24,1),border-color .24s,box-shadow .24s;position:relative;overflow:hidden}.play-game-card:before{content:'';position:absolute;inset:0;background:linear-gradient(120deg,transparent 20%,rgba(255,255,255,.06),transparent 70%);transform:translateX(120%);transition:transform .6s;pointer-events:none}.play-game-card:hover:before{transform:translateX(-120%)}.play-game-card:hover{transform:translateY(-5px);border-color:var(--bh-red-bright);box-shadow:0 18px 34px #0003}.play-game-card:active{transform:scale(.985)}.play-game-art{width:58px;height:58px;display:grid;place-items:center;border-radius:17px;font-size:1.8rem;background:linear-gradient(135deg,rgba(244,63,104,.18),rgba(128,95,234,.2));animation:seedaIconFloat 4s ease-in-out infinite}.merge-art{background:linear-gradient(135deg,#fbbf24aa,#f97316aa)}.price-art{background:linear-gradient(135deg,#2dd4a766,#38bdf866)}.word-art{background:linear-gradient(135deg,#9b83ff66,#ec489966)}.reaction-art{background:linear-gradient(135deg,#f43f6866,#fbbf2466)}.dash-art{background:linear-gradient(135deg,#14b8a666,#2563eb77)}.catch-art{background:linear-gradient(135deg,#fbbf2477,#f43f6877)}.game-card-featured{border-color:rgba(45,212,167,.3);background:linear-gradient(145deg,rgba(45,212,167,.07),var(--bg-card) 55%)}.play-game-card strong{font-size:1rem;font-weight:900}.play-game-card small{color:var(--text-secondary);line-height:1.6}.play-game-meta{font-size:.7rem;color:var(--text-muted);margin-top:auto}.play-game-card b{font-size:.78rem;color:var(--bh-red-bright)}
.play-leaderboard{padding:18px;border:1px solid rgba(245,158,11,.28);border-radius:22px;background:radial-gradient(circle at 95% 0%,rgba(245,158,11,.11),transparent 36%),var(--bg-card);box-shadow:var(--shadow-card);min-width:0}.leaderboard-list{display:grid;gap:8px;margin-top:14px}.leaderboard-row{display:grid;grid-template-columns:42px minmax(0,1fr) auto;gap:10px;align-items:center;padding:10px 12px;border:1px solid var(--border-color);border-radius:13px;background:var(--bg-input);min-width:0}.leaderboard-row.is-me{border-color:rgba(45,212,167,.6);background:rgba(45,212,167,.08)}.leaderboard-rank{width:34px;height:34px;border-radius:11px;display:grid;place-items:center;background:linear-gradient(135deg,#f59e0b,#f97316);color:#1f2937;font-weight:900}.leaderboard-row:nth-child(n+4) .leaderboard-rank{background:var(--bg-card);color:var(--text-primary);border:1px solid var(--border-color)}.leaderboard-user{min-width:0;display:flex;flex-direction:column;gap:2px}.leaderboard-user strong{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.leaderboard-user small{color:var(--text-muted);font-size:.68rem}.leaderboard-points{font-weight:900;color:#2dd4a7;white-space:nowrap}.leaderboard-note{font-size:.72rem;color:var(--text-muted);margin-top:10px}.leaderboard-empty{padding:16px;border:1px dashed var(--border-color);border-radius:13px;color:var(--text-secondary);text-align:center}
.play-stage{padding:clamp(14px,3vw,24px);border:1px solid var(--border-color);border-radius:22px;background:var(--bg-card);box-shadow:var(--shadow-card);animation:fadeUp .25s ease;width:100%;max-width:100%;min-width:0;overflow:hidden}.play-stage[hidden]{display:none!important}.play-stage-head{padding-bottom:14px;margin-bottom:16px;border-bottom:1px solid var(--border-color)}.play-stage-head h2{margin:3px 0}.play-stage-head .eyebrow{font-size:.7rem;color:var(--bh-red-bright);font-weight:900}#playGameMount{width:100%;max-width:100%;min-width:0;overflow:hidden}.play-privacy-note{font-size:.72rem;color:var(--text-muted);text-align:center}
.play-game-panel{width:100%;max-width:820px;min-width:0;margin:0 auto;display:flex;flex-direction:column;align-items:center;gap:14px;overflow:hidden}.play-game-toolbar{display:flex;justify-content:center;gap:10px;flex-wrap:wrap;width:100%}.play-score-chip{padding:8px 13px;border:1px solid var(--border-color);border-radius:12px;background:var(--bg-input);font-size:.78rem;font-weight:900}.play-message{min-height:28px;text-align:center;color:var(--text-secondary);font-size:.84rem}.play-controls{display:flex;gap:8px;flex-wrap:wrap;justify-content:center}.play-controls button{min-width:42px;min-height:40px}
.memory-board{display:grid;grid-template-columns:repeat(4,minmax(54px,82px));gap:9px;justify-content:center;width:100%;max-width:380px}.memory-card{aspect-ratio:1;border:1px solid var(--border-color);border-radius:15px;background:linear-gradient(140deg,var(--bg-input),var(--bg-surface));color:var(--text-primary);font-size:clamp(1.5rem,5vw,2.25rem);cursor:pointer;box-shadow:0 6px 15px #0001;transition:transform .22s,background .22s,border-color .22s}.memory-card.is-open,.memory-card.is-matched{background:linear-gradient(135deg,rgba(244,63,104,.2),rgba(128,95,234,.18));border-color:var(--bh-red-bright);transform:scale(1.025)}.memory-card.is-matched{opacity:.65;cursor:default}
.board-2048{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:7px;padding:9px;border-radius:17px;background:#26344b;user-select:none;width:min(100%,350px);touch-action:none}.tile-2048{aspect-ratio:1;display:grid;place-items:center;border-radius:10px;background:#34445c;color:#fff;font-size:clamp(1rem,4vw,1.6rem);font-weight:900;min-width:0}.tile-2048[data-v="2"]{background:#64748b}.tile-2048[data-v="4"]{background:#0f766e}.tile-2048[data-v="8"]{background:#0d9488}.tile-2048[data-v="16"]{background:#2563eb}.tile-2048[data-v="32"]{background:#7c3aed}.tile-2048[data-v="64"]{background:#c026d3}.tile-2048[data-v="128"],.tile-2048[data-v="256"],.tile-2048[data-v="512"]{background:#e11d48}.tile-2048[data-v="1024"],.tile-2048[data-v="2048"]{background:#f59e0b;color:#1f2937}
.price-challenge-card{width:min(100%,560px);padding:16px;border:1px solid var(--border-color);border-radius:18px;background:var(--bg-input);display:grid;grid-template-columns:100px minmax(0,1fr);gap:14px;align-items:center}.price-challenge-card img{width:100px;height:100px;object-fit:contain;background:var(--bg-card);border-radius:13px}.price-challenge-card h3{font-size:.9rem;line-height:1.7}.price-challenge-card small{display:block;color:var(--text-secondary);margin-top:6px}.price-guess-form{display:flex;gap:8px;width:min(100%,420px)}.price-guess-form input,.word-answer{min-width:0;flex:1;padding:11px 13px;border:1px solid var(--border-color);border-radius:12px;background:var(--bg-input);color:var(--text-primary);font:inherit;font-size:16px}
.word-scramble{display:flex;gap:7px;flex-wrap:wrap;justify-content:center;direction:rtl}.word-letter{min-width:42px;height:48px;display:grid;place-items:center;border:1px solid var(--border-color);border-radius:12px;background:var(--bg-input);font-size:1.3rem;font-weight:900;unicode-bidi:isolate}.word-answer-wrap{display:flex;gap:8px;width:min(100%,420px)}.word-hint{color:var(--text-secondary);font-size:.82rem;text-align:center}
.reaction-pad{width:min(100%,520px);min-height:210px;border:0;border-radius:22px;background:linear-gradient(135deg,#334155,#1e293b);color:white;font:900 clamp(1.1rem,4vw,1.7rem) Cairo,sans-serif;cursor:pointer;box-shadow:0 12px 30px #0002;transition:background .15s,transform .15s}.reaction-pad.is-waiting{background:linear-gradient(135deg,#b45309,#92400e)}.reaction-pad.is-ready{background:linear-gradient(135deg,#059669,#0f766e)}.reaction-pad.is-result{background:linear-gradient(135deg,#2563eb,#4f46e5)}
.arcade-wrap{width:100%;max-width:900px;display:flex;flex-direction:column;align-items:center;gap:12px;min-width:0}.arcade-canvas{display:block;width:100%;height:clamp(290px,48vw,460px);max-height:70vh;border:1px solid rgba(148,163,184,.24);border-radius:20px;background:#071225;box-shadow:0 16px 40px #0004;touch-action:none;max-width:100%}.arcade-controls{display:flex;gap:8px;flex-wrap:wrap;justify-content:center}.arcade-controls button{min-width:52px;min-height:42px}.arcade-help{color:var(--text-secondary);font-size:.76rem;text-align:center;line-height:1.7}.arcade-result{padding:10px 15px;border-radius:13px;background:var(--bg-input);border:1px solid var(--border-color);font-weight:900}
@media(max-width:640px){.play-game-grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:9px}.play-game-card{padding:12px;min-height:205px}.play-game-art{width:48px;height:48px}.memory-board{grid-template-columns:repeat(4,minmax(0,68px));gap:7px}.board-2048{gap:6px;padding:7px}.tile-2048{border-radius:8px}.price-challenge-card{grid-template-columns:78px minmax(0,1fr);padding:11px;gap:10px}.price-challenge-card img{width:78px;height:78px}.price-guess-form,.word-answer-wrap{flex-direction:column}.play-stage-head{align-items:flex-start}.arcade-canvas{height:clamp(280px,76vw,390px);border-radius:14px}}
@media(hover:none){.play-game-card:active{transform:scale(.98);border-color:var(--bh-red-bright)}.memory-card:active{transform:scale(.96)}}
@media(prefers-reduced-motion:reduce){.play-game-card,.play-game-art{animation:none!important;transition:none!important}}

.play-game-panel{width:100%;max-width:900px}
.play-score-chip{border-color:rgba(148,163,184,.25);background:linear-gradient(145deg,var(--bg-card),var(--bg-input));box-shadow:0 4px 12px #0002}
.price-level-progress{width:min(100%,560px);height:8px;border-radius:99px;background:var(--bg-input);border:1px solid var(--border-color);overflow:hidden}
.price-level-progress span{display:block;height:100%;width:0;border-radius:inherit;background:linear-gradient(90deg,#2dd4a7,#38bdf8,#f59e0b);transition:width .25s ease}
.memory-board{grid-template-columns:repeat(4,minmax(0,1fr));width:min(100%,440px);gap:9px}
.memory-card{min-width:0;min-height:48px;background:linear-gradient(145deg,#17243a,#263b58);border:1px solid rgba(125,211,252,.2);box-shadow:0 7px 18px #0003;aspect-ratio:1;display:grid;place-items:center;font-size:clamp(1.45rem,5vw,2.35rem)}
.memory-card.is-open,.memory-card.is-matched{background:linear-gradient(145deg,#3b2354,#164e63);border-color:#2dd4bf;box-shadow:0 0 0 2px #2dd4bf22,0 8px 20px #0003}
.board-2048{width:min(100%,390px);gap:8px;padding:10px;border:1px solid rgba(148,163,184,.3);box-shadow:0 16px 35px #0004;background:linear-gradient(145deg,#253a58,#111c30)}
.tile-2048{font-variant-numeric:tabular-nums;box-shadow:inset 0 1px 0 #ffffff18,0 3px 7px #0002;transition:transform .12s ease,filter .12s ease}
.tile-2048:not(:empty){animation:seeda2048Pop .12s ease-out}
@keyframes seeda2048Pop{from{transform:scale(.9)}to{transform:scale(1)}}
.controls-2048{display:grid;grid-template-columns:repeat(4,minmax(48px,64px));justify-content:center}
.arcade-canvas{height:clamp(320px,52vw,500px);border-radius:22px;background:#071225;box-shadow:0 20px 48px #0005;touch-action:none}
.arcade-controls button{min-width:58px;min-height:46px;font-weight:900;touch-action:manipulation}
.dash-controls{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));width:min(100%,680px);gap:7px}
.dash-controls button{padding:8px 4px;font-size:clamp(.65rem,2.6vw,.86rem);white-space:nowrap}
.catch-controls{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));width:min(100%,460px)}
.catch-controls button{padding:9px 5px}
@media(max-width:640px){
 .play-game-grid{grid-template-columns:repeat(2,minmax(0,1fr))}
 .play-game-card{min-height:185px}
 .play-game-toolbar{gap:6px}
 .play-score-chip{font-size:.7rem;padding:7px 9px}
 .memory-board{gap:6px;max-width:100%}
 .memory-card{border-radius:11px;min-height:42px}
 .board-2048{width:min(100%,360px);gap:6px;padding:7px}
 .controls-2048{grid-template-columns:repeat(4,minmax(44px,58px))}
 .arcade-canvas{height:clamp(330px,92vw,440px);border-radius:15px}
 .dash-controls{grid-template-columns:repeat(3,minmax(0,1fr));max-width:390px}
 .dash-controls #dashStart{grid-column:2;grid-row:1}
 .dash-controls #dashLeft{grid-column:1;grid-row:1}
 .dash-controls #dashRight{grid-column:3;grid-row:1}
 .dash-controls #dashJump{grid-column:1 / 2;grid-row:2}
 .dash-controls #dashDuck{grid-column:3 / 4;grid-row:2}
 .catch-controls{max-width:390px}
}

</style>
<script>(()=>{
const $=id=>document.getElementById(id),grid=$('playGameGrid'),stage=$('playStage'),mount=$('playGameMount');let activeGame='',rounds=0,streak=0,gameSessionPromise=Promise.resolve(null),leaderboardUserId=null,activeGameCleanup=null;
const storage={get(k,d=''){try{return localStorage.getItem('seeda_play_'+k)??d}catch{return d}},set(k,v){try{localStorage.setItem('seeda_play_'+k,String(v))}catch{}}};
function today(){return new Date().toISOString().slice(0,10)}
function updateDaily(){const now=today(),last=storage.get('last_day',''),old=Number(storage.get('streak','0'));if(last!==now){const y=new Date(Date.now()-86400000).toISOString().slice(0,10);streak=last===y?old+1:1;storage.set('streak',streak);storage.set('last_day',now)}else streak=old;rounds=Number(storage.get('rounds','0'));$('playTotalRounds').textContent=rounds;$('playStreak').textContent=streak;let best=0;for(const id of ['2048','price','words','reaction','dash','catch'])best=Math.max(best,Number(storage.get('best_'+id,'0'))||0);$('playBestLabel').textContent=best||'—'}
function countRound(){rounds++;storage.set('rounds',rounds);$('playTotalRounds').textContent=rounds}
function leaderboardPoints(id,value,mode){const n=Number(value)||0;if(id==='memory')return Math.max(0,Math.min(1000,1000-Math.round(n*25)));if(id==='reaction')return Math.max(0,Math.min(1000,1000-Math.round(n)));return Math.max(0,Math.round(n))}
async function startScoreSession(id){try{const r=await fetch('/api/v63/games/session',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({game:id})});const d=await r.json();return d.ok?d.token:null}catch{return null}}
async function submitScore(id,value,mode='max'){const token=await gameSessionPromise;if(!token)return;const score=leaderboardPoints(id,value,mode);try{const r=await fetch('/api/v63/games/score',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token,game:id,score})});const d=await r.json();if(r.ok&&d.ok)loadLeaderboard()}catch(e){}}
function record(id,value,mode='max'){const key='best_'+id,old=Number(storage.get(key,mode==='min'?'999999':'0'));const better=mode==='min'?value<old:value>old;if(better)storage.set(key,value);submitScore(id,value,mode);updateDaily();return better}
async function loadLeaderboard(){const host=$('weeklyLeaderboard');if(!host)return;try{const r=await fetch('/api/v63/games/leaderboard',{cache:'no-store'});const d=await r.json();if(!r.ok||!d.ok)throw Error();leaderboardUserId=d.user_id||null;$('leaderboardWeek').textContent='أسبوع يبدأ '+d.week_start+' · مجموع أفضل نتائج كل لاعب';host.replaceChildren();if(!d.items.length){const p=document.createElement('div');p.className='leaderboard-empty';p.textContent='لسه ما في نتائج هالأسبوع… كن أول بطل في صيدة!';host.append(p)}else d.items.forEach((x,i)=>{const row=document.createElement('div');row.className='leaderboard-row'+(Number(x.user_id)===Number(leaderboardUserId)?' is-me':'');const rank=document.createElement('span');rank.className='leaderboard-rank';rank.textContent=i===0?'👑':i===1?'🥈':i===2?'🥉':String(i+1);const user=document.createElement('span');user.className='leaderboard-user';const name=document.createElement('strong');name.textContent=x.name||'لاعب صيدة';const meta=document.createElement('small');meta.textContent=String(x.games)+' ألعاب مسجلة';user.append(name,meta);const pts=document.createElement('b');pts.className='leaderboard-points';pts.textContent=Number(x.points).toLocaleString('ar-BH')+' نقطة';row.append(rank,user,pts);host.append(row)});if(d.me&&d.me.rank>10){const label=document.createElement('p');label.className='leaderboard-note';label.textContent='مركزك الحالي';host.append(label);const row=document.createElement('div');row.className='leaderboard-row is-me';const rank=document.createElement('span');rank.className='leaderboard-rank';rank.textContent=String(d.me.rank);const user=document.createElement('span');user.className='leaderboard-user';const name=document.createElement('strong');name.textContent='أنت';const meta=document.createElement('small');meta.textContent=String(d.me.games)+' ألعاب مسجلة';user.append(name,meta);const pts=document.createElement('b');pts.className='leaderboard-points';pts.textContent=Number(d.me.points).toLocaleString('ar-BH')+' نقطة';row.append(rank,user,pts);host.append(row)}$('leaderboardNote').textContent=d.logged_in?(d.me?'مركزك: '+d.me.rank+' · '+Number(d.me.points).toLocaleString('ar-BH')+' نقطة.':'العب وسجّل نتيجتك عشان يظهر ترتيبك الأسبوعي.'):'سجّل دخولك عشان تحفظ نتيجتك وتدخل المنافسة الأسبوعية.'}catch(e){host.textContent='تعذر تحميل لوحة الصدارة حالياً.'}}
$('leaderboardRefresh').onclick=loadLeaderboard;loadLeaderboard();
function addPanel(html){mount.innerHTML=html}
function openGame(id){if(activeGameCleanup){activeGameCleanup();activeGameCleanup=null}activeGame=id;updateDaily();stage.hidden=false;grid.hidden=true;countRound();const info={memory:['ذاكرة صيدة','طابق الإيموجيات وأنهِ مستويات أصعب تدريجياً.'],'2048':['2048','استخدم الأسهم أو أزرار التحكم أو اسحب اللوحة.'],price:['خمن السعر','قدّر السعر الحقيقي بالدينار البحريني.'],words:['فك الشفرة','رتّب الحروف واكتب الكلمة الصحيحة.'],reaction:['سرعة رد الفعل','انتظر اللون الأخضر ثم اضغط بأسرع ما تقدر.'],dash:['صيدة Dash','اجمع المنتجات بصورها، واقفز أو انخفض لتفادي الوحوش.'],catch:['صيّاد اللقطات','حرّك السلة والتقط المنتجات الحقيقية قبل انتهاء الوقت.']}[id];$('playStageTitle').textContent=info[0];$('playStageDescription').textContent=info[1];mount.replaceChildren();gameSessionPromise=startScoreSession(id);activeGameCleanup=({memory:startMemory,'2048':start2048,price:startPrice,words:startWords,reaction:startReaction,dash:startDash,catch:startCatch}[id])()||null;$('playStageTitle').focus({preventScroll:true})}
grid.addEventListener('click',ev=>{const b=ev.target.closest('[data-open-game]');if(b)openGame(b.dataset.openGame)});$('playBackBtn').onclick=()=>{if(activeGameCleanup){activeGameCleanup();activeGameCleanup=null}activeGame='';stage.hidden=true;grid.hidden=false;mount.replaceChildren();document.onkeydown=null;grid.focus?.({preventScroll:true})};
function startMemory(){
const symbols=['🍎','🍌','🍉','🍇','🍓','🍒','🍍','🥝','🥑','🍕','🍔','🍟','🌮','🍩','🍪','🍫','🍿','🥨','🧁','🍰','🐶','🐱','🐼','🦊','🐸','🦁','🐯','🐵','🐧','🐥','🦄','🐳','🐬','🦋','🐝','🐞','🦖','🐢','🐙','🦀','⚽','🏀','🏈','🎾','🎮','🎲','🎯','🎸','🎧','📱','💻','⌚','📷','🎁','🎈','🚗','🚕','🚀','✈️','🚲','🏆','💎','⭐','🌈','🌙','☀️','🌻','🌵','🌴','🏝️','🏰','🧸','🎀','👑','💡','🔑','🛍️','🧃','🧋','☕','🪴'];
let level=1,moves=0,deck=[],open=[],matched=new Set(),lock=false,mismatchTimer=null,pairs=8;
addPanel('<div class="play-game-panel"><div class="play-game-toolbar"><span class="play-score-chip">المستوى: <b id="memLevel">1</b></span><span class="play-score-chip">الحركات: <b id="memMoves">0</b></span><span class="play-score-chip">الأزواج: <b id="memPairs">0 / 8</b></span><span class="play-score-chip">أفضل نتيجة: <b id="memBest">—</b></span></div><div class="memory-board" id="memoryBoard"></div><p class="play-message" id="memMessage">اقلب الكروت وطابق الإيموجيات المتشابهة.</p><div class="play-controls"><button class="btn-outline" id="memRestart">إعادة من البداية</button><button class="btn-primary" id="memNext" hidden>المستوى التالي</button></div></div>');
const board=$('memoryBoard');$('memBest').textContent=storage.get('best_memory','—');
function shuffle(a){const out=a.slice();for(let i=out.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[out[i],out[j]]=[out[j],out[i]]}return out}
function draw(){board.replaceChildren();deck.forEach((sym,i)=>{const b=document.createElement('button');b.type='button';b.className='memory-card'+(matched.has(i)?' is-matched':'')+(open.includes(i)?' is-open':'');b.textContent=matched.has(i)||open.includes(i)?sym:'؟';b.setAttribute('aria-label',matched.has(i)||open.includes(i)?sym:'كارت مخفي');b.onclick=()=>flip(i);board.append(b)})}
function beginLevel(){if(mismatchTimer)clearTimeout(mismatchTimer);pairs=Math.min(8+(level-1)*2,18);const cols=level===1?4:level===2?5:6;const picked=shuffle(symbols).slice(0,pairs);deck=shuffle([...picked,...picked]);open=[];matched=new Set();moves=0;lock=false;board.style.gridTemplateColumns=`repeat(${cols},minmax(0,1fr))`;board.style.maxWidth=`min(100%,${cols*72}px)`;$('memLevel').textContent=level;$('memMoves').textContent='0';$('memPairs').textContent='0 / '+pairs;$('memMessage').textContent='المستوى '+level+' — طابق '+pairs+' زوجاً';$('memNext').hidden=true;draw()}
function flip(i){if(lock||matched.has(i)||open.includes(i))return;open.push(i);draw();if(open.length===2){moves++;$('memMoves').textContent=moves;const [a,b]=open;if(deck[a]===deck[b]){matched.add(a);matched.add(b);open=[];$('memPairs').textContent=(matched.size/2)+' / '+pairs;draw();if(matched.size===deck.length){record('memory',moves,'min');$('memMessage').textContent='ممتاز! خلصت المستوى '+level+' في '+moves+' حركة 🏆';$('memBest').textContent=storage.get('best_memory',moves);$('memNext').hidden=false}}else{lock=true;mismatchTimer=setTimeout(()=>{open=[];lock=false;draw()},720)}}}
$('memRestart').onclick=()=>{level=1;beginLevel()};$('memNext').onclick=()=>{level++;beginLevel()};beginLevel();return ()=>{if(mismatchTimer)clearTimeout(mismatchTimer)}
}
function start2048(){
let board,score=0,submitted=false,previous=null;const controller=new AbortController();
addPanel('<div class="play-game-panel"><div class="play-game-toolbar"><span class="play-score-chip">النقاط: <b id="s2048">0</b></span><span class="play-score-chip">أفضل نتيجة: <b id="b2048">0</b></span></div><div class="board-2048" id="board2048" aria-label="لوحة لعبة 2048" tabindex="0"></div><div class="play-controls controls-2048"><button class="btn-outline" data-dir="up">⬆️</button><button class="btn-outline" data-dir="right">➡️</button><button class="btn-outline" data-dir="down">⬇️</button><button class="btn-outline" data-dir="left">⬅️</button></div><div class="play-controls"><button class="btn-outline" id="undo2048">تراجع ↶</button><button class="btn-primary" id="restart2048">لعبة جديدة</button></div><p class="play-message" id="msg2048">اسحب اللوحة أو استخدم الأسهم. تقدر تتراجع عن آخر حركة.</p></div>');
const el=$('board2048');
function spawn(){const empty=[];board.forEach((r,y)=>r.forEach((v,x)=>{if(!v)empty.push([y,x])}));if(empty.length){const [y,x]=empty[Math.floor(Math.random()*empty.length)];board[y][x]=Math.random()<.9?2:4}}
function draw(){el.replaceChildren();board.flat().forEach(v=>{const cell=document.createElement('div');cell.className='tile-2048';cell.dataset.v=v||0;cell.textContent=v||'';el.append(cell)});$('s2048').textContent=score;$('b2048').textContent=storage.get('best_2048','0');$('undo2048').disabled=!previous}
function reset(){board=Array.from({length:4},()=>[0,0,0,0]);score=0;submitted=false;previous=null;spawn();spawn();draw();$('msg2048').textContent='ابدأ الدمج!'}
function compress(line){let a=line.filter(Boolean),g=0;for(let i=0;i<a.length-1;i++){if(a[i]===a[i+1]){a[i]*=2;g+=a[i];a.splice(i+1,1)}}while(a.length<4)a.push(0);return {line:a,g}}
function canMove(){if(board.flat().some(v=>!v))return true;for(let y=0;y<4;y++)for(let x=0;x<4;x++)if((x<3&&board[y][x]===board[y][x+1])||(y<3&&board[y][x]===board[y+1][x]))return true;return false}
function move(dir){const before=board.map(r=>r.slice()),beforeScore=score;let gained=0;for(let n=0;n<4;n++){let coords=[];for(let k=0;k<4;k++){if(dir==='left')coords.push([n,k]);if(dir==='right')coords.push([n,3-k]);if(dir==='up')coords.push([k,n]);if(dir==='down')coords.push([3-k,n])}const line=coords.map(([y,x])=>board[y][x]),res=compress(line);gained+=res.g;coords.forEach(([y,x],i)=>board[y][x]=res.line[i])}if(JSON.stringify(board)===JSON.stringify(before))return;previous={board:before,score:beforeScore};score+=gained;spawn();draw();if(board.flat().some(v=>v>=2048)){$('msg2048').textContent='وصلت 2048! بطل صيدة 🏆';if(!submitted){record('2048',score);submitted=true}}if(!canMove()){$('msg2048').textContent='انتهت الحركات! نتيجتك '+score+' — ابدأ جولة جديدة.';if(!submitted){record('2048',score);submitted=true}}}
function undo(){if(!previous)return;board=previous.board.map(r=>r.slice());score=previous.score;previous=null;submitted=false;draw();$('msg2048').textContent='رجعنا آخر حركة. كمل!'}
$('restart2048').onclick=reset;$('undo2048').onclick=undo;mount.querySelectorAll('[data-dir]').forEach(b=>b.onclick=()=>move(b.dataset.dir));
window.addEventListener('keydown',ev=>{if(activeGame!=='2048'||/INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName||''))return;const map={ArrowLeft:'left',ArrowRight:'right',ArrowUp:'up',ArrowDown:'down'};if(map[ev.key]){ev.preventDefault();move(map[ev.key])}},{signal:controller.signal});
let sx=0,sy=0,dragging=false;el.addEventListener('pointerdown',e=>{sx=e.clientX;sy=e.clientY;dragging=true;el.setPointerCapture?.(e.pointerId)});el.addEventListener('pointerup',e=>{if(!dragging)return;dragging=false;const dx=e.clientX-sx,dy=e.clientY-sy;if(Math.max(Math.abs(dx),Math.abs(dy))<18)return;move(Math.abs(dx)>Math.abs(dy)?(dx>0?'right':'left'):(dy>0?'down':'up'))});el.addEventListener('pointercancel',()=>dragging=false);reset();return ()=>controller.abort()
}
function startPrice(){
let challenge='',total=0,cancelled=false,level=1,roundInLevel=0,imageFailures=0;addPanel('<div class="play-game-panel"><div class="play-game-toolbar"><span class="play-score-chip">المستوى: <b id="priceLevel">1</b></span><span class="play-score-chip">المنتج: <b id="priceRound">1 / 4</b></span><span class="play-score-chip">النقاط: <b id="pricePoints">0</b></span><span class="play-score-chip">أفضل نتيجة: <b id="priceBest">0</b></span></div><div class="price-level-progress"><span id="priceProgress"></span></div><div class="price-challenge-card"><img id="priceImage" src="/favicon.svg" alt="منتج من البحرين"><div><h3 id="priceName">جاري تحميل منتج...</h3><small id="priceStore">متجر بحريني</small></div></div><form id="priceForm" class="price-guess-form"><input id="priceGuess" type="number" min="0.001" step="0.001" required placeholder="توقع السعر بالدينار"><button class="btn-primary">اعتماد التخمين</button></form><p class="play-message" id="priceMessage"></p><button class="btn-outline" id="priceNext" hidden>المنتج التالي</button></div>');
$('priceBest').textContent=storage.get('best_price','0');
function updateProgress(){$('priceLevel').textContent=level;$('priceRound').textContent=(roundInLevel+1)+' / 4';$('priceProgress').style.width=(roundInLevel*25)+'%'}
async function next(){if(cancelled)return;$('priceName').textContent='جاري اختيار منتج بصورته...';$('priceMessage').textContent='';$('priceNext').hidden=true;$('priceForm').hidden=true;updateProgress();try{const r=await fetch('/api/v5/play/price',{cache:'no-store'}),d=await r.json();if(!r.ok||!d.ok)throw Error(d.error||'تعذر تحميل المنتج');if(cancelled)return;challenge=d.challenge_id;$('priceName').textContent=d.name;$('priceStore').textContent=d.store_label||'متجر بحريني';const photo=$('priceImage');photo.onerror=()=>{if(cancelled)return;imageFailures++;$('priceMessage').textContent='الصورة لم تفتح، جاري اختيار منتج آخر…';if(imageFailures<6)setTimeout(next,180);else $('priceMessage').textContent='تعذر تحميل صور المنتجات حالياً. جرّب لاحقاً.'};photo.onload=()=>{imageFailures=0};photo.src=d.image;$('priceForm').hidden=false;$('priceGuess').value='';$('priceGuess').focus({preventScroll:true})}catch(e){$('priceMessage').textContent=e.message}}
$('priceForm').onsubmit=async ev=>{ev.preventDefault();const guess=Number($('priceGuess').value);if(!Number.isFinite(guess)||guess<=0)return;const btn=$('priceForm').querySelector('button');btn.disabled=true;try{const r=await fetch('/api/v5/play/price/'+encodeURIComponent(challenge),{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({guess})}),d=await r.json();if(!r.ok||!d.ok)throw Error(d.error||'تعذر حساب النتيجة');total+=d.points;roundInLevel++;$('pricePoints').textContent=total;$('priceProgress').style.width=(roundInLevel*25)+'%';$('priceMessage').textContent=d.message+' السعر الحقيقي: '+Number(d.actual_price).toFixed(3)+' د.ب — '+d.points+' نقطة';record('price',total);$('priceForm').hidden=true;$('priceNext').hidden=false;if(roundInLevel>=4){$('priceMessage').textContent+=' · اكتمل المستوى '+level+' 🎉';$('priceNext').textContent='ابدأ المستوى التالي';$('priceNext').onclick=()=>{level++;roundInLevel=0;updateProgress();next()}}else{$('priceNext').textContent='المنتج التالي';$('priceNext').onclick=next}}catch(e){$('priceMessage').textContent=e.message}finally{btn.disabled=false}};updateProgress();next();return ()=>{cancelled=true}
}
function normWord(v){return String(v||'').toLowerCase().normalize('NFC').replace(/[\u064b-\u065f\u0670ـ]/g,'').replace(/[أإآ]/g,'ا').replace(/ة/g,'ه').replace(/ى/g,'ي').replace(/[\s\-]/g,'')}
function startWords(){
const bank=[
['لابتوب','جهاز محمول للعمل والدراسة'],['سماعة','تسمع بها الموسيقى والمكالمات'],['شاشة','تعرض الصور والمحتوى'],['محفظة','تحفظ فيها نقودك وبطاقاتك'],['حقيبة','تحمل فيها أغراضك'],['ساعة','تلبسها في معصمك'],['عطر','رائحة جميلة'],['طابعة','تخرج بها الأوراق'],['لوحة','تكتب بها على الكمبيوتر'],['شاحن','يعيد الطاقة لهاتفك'],['مصباح','ينير المكان'],['كتاب','تقرأ منه المعلومات'],['كرسي','تجلس عليه'],['مفتاح','تفتح به الباب'],['نظارة','تساعدك على الرؤية'],['سيارة','وسيلة نقل بأربع عجلات'],['دراجة','وسيلة نقل بعجلتين'],['ثلاجة','تحفظ الطعام بارداً'],['مروحة','تحرك الهواء'],['قميص','قطعة ملابس للجزء العلوي'],['حذاء','تلبسه في القدم'],['ميزان','تقيس به الوزن'],['كاميرا','تلتقط بها الصور'],['هاتف','تتصل وتتصفح به'],['ميكروفون','يسجل صوتك بوضوح'],['سماعات','تسمع منها الصوت'],['ماوس','تحرك به المؤشر'],['كيبورد','تكتب به على الكمبيوتر'],['بطارية','تخزن الطاقة'],['مكيف','يبرد هواء الغرفة'],['غسالة','تنظف الملابس'],['فرن','تخبز وتسخن فيه الطعام'],['خلاط','يمزج المكونات'],['غلاية','تسخن الماء'],['مكواة','تزيل تجاعيد الملابس'],['مكنسة','تنظف الأرضية'],['وسادة','تضع رأسك عليها'],['بطانية','تتغطى بها في البرد'],['ستارة','تغطي النافذة'],['مرآة','ترى انعكاسك فيها'],['سجادة','تفرش على الأرض'],['طاولة','تضع عليها الأشياء'],['رف','ترتب عليه الأغراض'],['درج','تخزن فيه الأشياء'],['طبق','تضع فيه الطعام'],['كوب','تشرب منه'],['ملعقة','تأكل بها الحساء'],['شوكة','تأكل بها الطعام'],['سكين','تقطع بها الطعام'],['زجاجة','تحفظ فيها الشراب'],['حافظة','تحمي بها جهازك'],['جراب','يغطي الهاتف ويحميه'],['شاحن لاسلكي','يشحن الهاتف دون كابل'],['ساعة ذكية','تتابع بها الوقت والنشاط'],['جهاز لوحي','شاشة لمس أكبر من الهاتف'],['راوتر','يوزع اتصال الإنترنت'],['طابعة صور','تطبع الصور الورقية'],['فلاش','تخزن عليه الملفات'],['قرص صلب','يحفظ الملفات والبيانات'],['ذاكرة','تخزن المعلومات مؤقتاً'],['معالج','ينفذ أوامر الكمبيوتر'],['مقعد','تجلس عليه'],['مصعد','ينقلك بين الطوابق'],['نافذة','تدخل الضوء والهواء'],['باب','تدخل وتخرج منه'],['مظلة','تحميك من المطر'],['حزام','يثبت الملابس أو الأمان'],['قبعة','تغطي بها الرأس'],['جوارب','تلبسها في القدم'],['قلم','تكتب به'],['دفتر','تسجل فيه الملاحظات'],['مسطرة','تقيس بها الطول'],['مقص','تقص به الورق'],['لاصق','يثبت الأشياء معاً'],['حقيبة ظهر','تحملها على ظهرك'],['حافظة طعام','تحفظ الطعام ساخناً'],['صندوق','تضع فيه الأغراض'],['هدية','تقدمها لشخص تحبه'],['زهرة','نبات جميل الرائحة'],['شجرة','نبات له جذع وفروع'],['حديقة','مكان مليء بالنباتات'],['بحر','ماء مالح واسع'],['شاطئ','رمال بجانب البحر'],['سفينة','مركب كبير'],['طائرة','تطير في السماء'],['قطار','وسيلة نقل على قضبان'],['حافلة','تنقل مجموعة من الناس'],['دراجة نارية','مركبة بمحرك وعجلتين'],['إشارة','تنظم حركة المرور'],['خريطة','توضح الطرق والأماكن'],['تذكرة','تسمح لك بالدخول أو السفر'],['جواز','وثيقة للسفر'],['مفتاح سيارة','يفتح ويشغل المركبة'],['مصباح يدوي','ينير في الظلام'],['ساعة حائط','تعرض الوقت على الحائط'],['منبه','يوقظك في موعدك'],['مروحة سقف','تحرك الهواء من السقف'],['مبرد','يخفض درجة الحرارة'],['مصفاة','تفصل السائل عن الطعام'],['قدر','تطبخ فيه الطعام'],['مقلاة','تقلي فيها الطعام'],['إبريق','تصب منه المشروبات'],['صينية','تحمل عليها الأطباق'],['منشفة','تجفف بها الماء'],['فرشاة','تنظف بها الأسنان أو الشعر'],['مشط','ترتب به الشعر'],['صابون','تنظف به اليدين'],['شامبو','تغسل به الشعر'],['معجون','تنظف به الأسنان'],['مناديل','تستخدمها للتنظيف'],['علاقة','تعلق عليها الملابس'],['حذاء رياضي','تلبسه أثناء الرياضة'],['كرة','تلعب بها ألعاباً كثيرة'],['مضرب','تضرب به الكرة'],['خوذة','تحمي الرأس'],['قفاز','يغطي اليد'],['قفل','يحمي الباب أو الصندوق'],['جرس','يصدر صوت التنبيه'],['مصباح مكتب','ينير مكان العمل'],['شاحن متنقل','يشحن الهاتف خارج المنزل'],['حامل هاتف','يثبت الهاتف أمامك'],['عدسة','تساعد الكاميرا على التصوير'],['سوار','إكسسوار يلبس في المعصم'],['خاتم','حلية تلبس في الإصبع'],['قلادة','حلية تلبس حول الرقبة'],['قرط','حلية تلبس في الأذن'],['نظارة شمسية','تحمي العين من الشمس'],['مكبر صوت','يرفع مستوى الصوت'],['جهاز ألعاب','تلعب عليه ألعاب الفيديو'],['يد تحكم','تتحكم بها في اللعبة'],['شاشة ألعاب','تعرض اللعب بجودة عالية'],['ميكروويف','يسخن الطعام بسرعة'],['مكنسة روبوت','تنظف الأرض تلقائياً'],['كاميرا مراقبة','تتابع المكان'],['جرس باب','ينبهك عند وصول زائر'],['كاشف دخان','ينبه عند وجود دخان'],['حساس حركة','يرصد الحركة حوله'],['مصباح ذكي','تتحكم به عن بعد'],['قابس','توصّل به الأجهزة بالكهرباء'],['سلك','ينقل الكهرباء أو البيانات'],['وصلة','تربط جهازين معاً'],['موزع','يوصل عدة أجهزة'],['حامل شاشة','يثبت الشاشة على المكتب'],['منظم','يرتب الأدوات'],['سلة','تجمع فيها الأشياء'],['حاوية','تخزن فيها المواد'],['علبة','تحفظ فيها الأشياء الصغيرة'],['زهرية','تضع فيها الزهور'],['شمعة','تعطي ضوءاً ورائحة'],['ساعة رملية','تقيس الوقت بالرمل'],['بوصلة','تحدد الاتجاهات'],['منظار','ترى به الأشياء البعيدة'],['تلسكوب','ترصد به النجوم'],['مجهر','تكبر به الأشياء الدقيقة'],['آلة حاسبة','تجري بها العمليات الحسابية'],['مجلد','تجمع فيه الأوراق'],['ملف','تحفظ فيه المستندات'],['بطاقة','تستخدمها للتعريف أو الدفع'],['محفظة رقمية','تحفظ بها بطاقات الدفع'],['سماعة رأس','تضعها على الأذنين'],['حامل كاميرا','يثبت الكاميرا أثناء التصوير'],['حامل ثلاثي','يثبت الكاميرا بثلاث أرجل'],['مقعد سيارة','يجلس عليه الراكب'],['مرآة سيارة','تساعد السائق على الرؤية'],['مصباح سيارة','ينير الطريق'],['إطار','يلتف حول عجلة السيارة'],['مفتاح ربط','يشد ويفك الصواميل'],['مطرقة','تدق بها المسامير'],['مفك','تربط به البراغي'],['كماشة','تمسك وتثني الأشياء'],['متر','تقيس به المسافات'],['ميزان حرارة','يقيس درجة الحرارة'],['ميزان مطبخ','يقيس وزن المكونات'],['ترمس','يحافظ على حرارة الشراب'],['حافظة ماء','تحمل فيها الماء'],['زلاجة','تنزلق بها على الجليد'],['لوح تزلج','تتحرك عليه بالعجلات'],['حبل','تربط به الأشياء'],['شبكة','تلتقط بها الكرة أو السمك'],['ميدالية','تعلق بها المفاتيح'],['علبة نظارات','تحفظ النظارة وتحميها'],['غطاء','يحمي الشيء من الغبار'],['وسادة سفر','تريح الرقبة أثناء السفر'],['حقيبة سفر','تحمل فيها أغراض الرحلة'],['مروحة مكتب','تحرك الهواء حولك'],['مبرد مياه','يوفر ماء بارداً'],['فلتر','ينقي الماء أو الهواء'],['جهاز تنقية','يحسن جودة الهواء'],['جهاز عرض','يعرض الصور على الحائط'],['سبورة','تكتب عليها الشرح'],['طباشير','تكتب بها على السبورة'],['حافظة أقلام','ترتب فيها الأقلام'],['مبراة','تسن بها القلم'],['ممحاة','تمسح بها الكتابة'],['وردة','زهرة جميلة'],['تفاحة','فاكهة حمراء أو خضراء'],['موزة','فاكهة صفراء'],['برتقالة','فاكهة حمضية'],['فراولة','فاكهة حمراء صغيرة'],['بطيخ','فاكهة كبيرة مليئة بالماء'],['عنب','ثمار صغيرة في عناقيد'],['مانجو','فاكهة صيفية حلوة'],['تمر','ثمرة حلوة مشهورة في الخليج'],['قهوة','مشروب ساخن مشهور'],['شاي','مشروب ساخن'],['عصير','مشروب من الفاكهة'],['حليب','مشروب أبيض مغذٍ'],['خبز','طعام يصنع من الدقيق'],['جبن','طعام من الحليب'],['أرز','حبوب تطبخ مع الطعام'],['سكر','يضيف مذاقاً حلواً'],['ملح','يضيف مذاقاً للطعام'],['عسل','مادة حلوة يصنعها النحل']
];
let level=1,correctInLevel=0,score=0,attempts=0,word='',deck=[],cursor=0,advanceTimer=null;let finished=false;
addPanel('<div class="play-game-panel"><div class="play-game-toolbar"><span class="play-score-chip">المستوى: <b id="wordLevel">1</b></span><span class="play-score-chip">الصحيح: <b id="wordProgress">0 / 4</b></span><span class="play-score-chip">النقاط: <b id="wordScore">0</b></span><span class="play-score-chip">المحاولات: <b id="wordAttempts">0 / 2</b></span></div><div class="price-level-progress"><span id="wordProgressBar"></span></div><div class="word-scramble" id="wordScramble"></div><p class="word-hint" id="wordHint"></p><form class="word-answer-wrap" id="wordForm"><input class="word-answer" id="wordAnswer" required autocomplete="off" placeholder="اكتب الكلمة الصحيحة"><button class="btn-primary">تحقق</button></form><p class="play-message" id="wordMessage"></p><button class="btn-outline" id="wordNext" hidden>الكلمة التالية</button></div>');
function shuffle(a){const out=a.slice();for(let i=out.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[out[i],out[j]]=[out[j],out[i]]}return out}
function takeWord(){if(cursor>=deck.length){deck=shuffle(bank);cursor=0}return deck[cursor++]}
function update(){ $('wordLevel').textContent=level;$('wordProgress').textContent=correctInLevel+' / 4';$('wordProgressBar').style.width=(correctInLevel*25)+'%';$('wordScore').textContent=score;$('wordAttempts').textContent=attempts+' / 2'}
function nextWord(){if(advanceTimer){clearTimeout(advanceTimer);advanceTimer=null}finished=false;attempts=0;const item=takeWord();word=item[0];const box=$('wordScramble');box.replaceChildren();let chars=Array.from(word.replace(/\s+/g,'')),mixed=shuffle(chars);if(normWord(mixed.join(''))===normWord(word)&&mixed.length>1)mixed.push(mixed.shift());mixed.forEach(ch=>{const el=document.createElement('span');el.className='word-letter';el.dir='rtl';el.textContent=ch;box.append(el)});$('wordHint').textContent='تلميح: '+item[1];$('wordMessage').textContent='رتّب الحروف واكتب الكلمة.';$('wordAnswer').value='';$('wordForm').hidden=false;$('wordNext').hidden=true;update()}
function nextLevel(){if(advanceTimer){clearTimeout(advanceTimer);advanceTimer=null}level++;correctInLevel=0;update();nextWord();$('wordMessage').textContent='🎉 دخلت المستوى '+level+' — أربع كلمات صحيحة جديدة!'}
$('wordForm').onsubmit=ev=>{ev.preventDefault();if(finished)return;if(normWord($('wordAnswer').value)===normWord(word)){finished=true;correctInLevel++;score+=10;update();$('wordMessage').textContent='إجابة صحيحة! +10 نقاط 🎉';$('wordForm').hidden=true;$('wordNext').hidden=false;if(correctInLevel>=4){record('words',score);$('wordMessage').textContent='🏆 ممتاز! أكملت 4 كلمات صحيحة في المستوى '+level+'. المستوى التالي بعد لحظات…';$('wordNext').textContent='ابدأ المستوى التالي';$('wordNext').onclick=nextLevel;advanceTimer=setTimeout(()=>{if(activeGame==='words')nextLevel()},1500)}else{$('wordNext').textContent='الكلمة التالية';$('wordNext').onclick=nextWord}}else{attempts++;update();if(attempts<2){$('wordMessage').textContent='إجابة غير صحيحة — دي المحاولة 1 من 2. جرّب تاني.';$('wordAnswer').focus()}else{finished=true;$('wordForm').hidden=true;$('wordMessage').textContent='❌ خطأ وفشلت في الكلمة. الإجابة الصحيحة: '+word+' — هننتقل تلقائياً للكلمة التالية.';$('wordNext').hidden=true;advanceTimer=setTimeout(()=>{if(activeGame==='words')nextWord()},1500)}}};
deck=shuffle(bank);nextWord();return ()=>{if(advanceTimer)clearTimeout(advanceTimer)}
}
function startReaction(){addPanel('<div class="play-game-panel"><div class="play-game-toolbar"><span class="play-score-chip">أفضل وقت: <b id="reactionBest">—</b></span></div><button type="button" class="reaction-pad" id="reactionPad">اضغط للبدء</button><p class="play-message" id="reactionMessage">اضغط الزر، انتظر اللون الأخضر، ثم اضغط فوراً.</p><button type="button" class="btn-outline" id="reactionAgain">جولة جديدة</button></div>');const pad=$('reactionPad');let phase='idle',timer=null,start=0;$('reactionBest').textContent=storage.get('best_reaction','—')+' ms';function reset(){clearTimeout(timer);phase='idle';pad.className='reaction-pad';pad.textContent='اضغط للبدء';$('reactionMessage').textContent='اضغط الزر، انتظر اللون الأخضر، ثم اضغط فوراً.'}pad.onclick=()=>{if(phase==='idle'){phase='waiting';pad.className='reaction-pad is-waiting';pad.textContent='استنى…';$('reactionMessage').textContent='لا تضغط قبل ما يتغير اللون!';timer=setTimeout(()=>{if(phase!=='waiting')return;phase='ready';start=performance.now();pad.className='reaction-pad is-ready';pad.textContent='اضغط الآن!'},1500+Math.random()*3000)}else if(phase==='waiting'){clearTimeout(timer);phase='idle';pad.className='reaction-pad';pad.textContent='ضغطت بدري!';$('reactionMessage').textContent='استنى الإشارة الخضراء وحاول تاني.'}else if(phase==='ready'){const ms=Math.round(performance.now()-start);phase='result';pad.className='reaction-pad is-result';pad.textContent=ms+' ms';const best=record('reaction',ms,'min');$('reactionBest').textContent=storage.get('best_reaction',ms)+' ms';$('reactionMessage').textContent=(best?'رقم قياسي جديد! 🏆 ':'')+(ms<220?'رد فعل خارق!':ms<320?'سريع جداً!':ms<450?'أداء جيد!':'حاول تكسر الرقم ده.')}else reset()};$('reactionAgain').onclick=reset;return ()=>clearTimeout(timer)}
function fitCanvas(canvas,height){const ratio=Math.min(window.devicePixelRatio||1,4),rect=canvas.getBoundingClientRect(),actualHeight=rect.height||height;canvas.width=Math.max(1,Math.round(rect.width*ratio));canvas.height=Math.max(1,Math.round(actualHeight*ratio));const ctx=canvas.getContext('2d');ctx.setTransform(ratio,0,0,ratio,0,0);return {ctx,w:rect.width,h:actualHeight,ratio}}
async function getGameProducts(){try{const r=await fetch('/api/v7/games/products?limit=32',{cache:'no-store'}),d=await r.json();if(!r.ok||!d.ok)throw Error();const items=(d.items||[]).filter(p=>p.image).map(p=>{const img=new Image();img.decoding='async';img.src=p.image;return {...p,img}});await Promise.all(items.map(p=>new Promise(resolve=>{if(p.img.complete){resolve();return}let done=false;const finish=()=>{if(done)return;done=true;resolve()};p.img.addEventListener('load',finish,{once:true});p.img.addEventListener('error',finish,{once:true});setTimeout(finish,4500)})));return items.filter(p=>p.img.naturalWidth>0)}catch{return []}}

function startDash(){
addPanel('<div class="arcade-wrap"><div class="play-game-toolbar"><span class="play-score-chip">النقاط: <b id="dashScore">0</b></span><span class="play-score-chip">المنتجات: <b id="dashCoins">0</b></span><span class="play-score-chip">السرعة: <b id="dashSpeed">1.0x</b></span><span class="play-score-chip">أفضل نتيجة: <b id="dashBest">0</b></span></div><canvas id="dashCanvas" class="arcade-canvas" aria-label="صيدة Dash"></canvas><div class="arcade-controls dash-controls"><button type="button" class="btn-outline" id="dashLeft">⬅️ يسار</button><button type="button" class="btn-outline" id="dashJump">⬆️ اقفز</button><button type="button" class="btn-primary" id="dashStart">ابدأ السباق</button><button type="button" class="btn-outline" id="dashDuck">⬇️ انخفض</button><button type="button" class="btn-outline" id="dashRight">يمين ➡️</button></div><p class="arcade-help">اسحب يميناً ويساراً لتغيير المسار، واسحب لأعلى للقفز ولأسفل للانخفاض. اجمع المنتجات التي تظهر بصورها وتفادى الوحوش.</p><p class="arcade-result" id="dashResult">حمّل المنتجات، وبعدها ابدأ السباق!</p></div>');
const canvas=$('dashCanvas'),ctx=canvas.getContext('2d');let w=0,h=0,player=1,objects=[],running=false,score=0,products=0,speed=260,spawn=0,last=0,raf=0,roadOffset=0,jumpUntil=0,duckUntil=0,productPool=[],productIndex=0,loading=true;const controller=new AbortController();
function resize(){const fit=fitCanvas(canvas,Math.max(300,Math.min(500,canvas.clientWidth*.58)));ctx.setTransform(fit.ratio,0,0,fit.ratio,0,0);w=fit.w;h=fit.h}
resize();const laneX=(lane,y)=>{const t=Math.max(0,Math.min(1,y/h));const left=w*(.40-.15*t),right=w*(.60+.15*t);return left+(right-left)*(lane/2)};
function roundRect(x,y,ww,hh,r){ctx.beginPath();ctx.roundRect?ctx.roundRect(x,y,ww,hh,r):(ctx.rect(x,y,ww,hh));}
function drawProduct(o,x,y,size){ctx.save();ctx.translate(x,y);ctx.rotate(Math.sin(o.y*.025)*.035);ctx.shadowColor='#fbbf24';ctx.shadowBlur=16;const g=ctx.createLinearGradient(-size,-size,size,size);g.addColorStop(0,'#fff7d6');g.addColorStop(1,'#fbbf24');ctx.fillStyle=g;roundRect(-size/2,-size/2,size,size,10);ctx.fill();ctx.shadowBlur=0;ctx.save();roundRect(-size/2+3,-size/2+3,size-6,size-6,8);ctx.clip();if(o.product.img?.complete&&o.product.img.naturalWidth){const im=o.product.img,ratio=Math.min((size-8)/im.width,(size-8)/im.height),iw=im.width*ratio,ih=im.height*ratio;ctx.drawImage(im,-iw/2,-ih/2,iw,ih)}else{ctx.fillStyle='#fff';ctx.font='28px sans-serif';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText('📦',0,0)}ctx.restore();ctx.strokeStyle='#fff5cc';ctx.lineWidth=2;roundRect(-size/2,-size/2,size,size,10);ctx.stroke();ctx.restore()}
function draw(){const sky=ctx.createLinearGradient(0,0,0,h);sky.addColorStop(0,'#07172b');sky.addColorStop(.5,'#143b57');sky.addColorStop(1,'#071525');ctx.fillStyle=sky;ctx.fillRect(0,0,w,h);const sun=ctx.createRadialGradient(w*.5,h*.2,5,w*.5,h*.2,h*.45);sun.addColorStop(0,'rgba(56,189,248,.22)');sun.addColorStop(1,'rgba(56,189,248,0)');ctx.fillStyle=sun;ctx.fillRect(0,0,w,h*.7);
for(let i=0;i<28;i++){const bw=20+(i*17%38),bh=35+(i*29%90),x=((i*73-roadOffset*.12)%(w+bw)+w+bw)%(w+bw)-bw;ctx.fillStyle=i%2?'#183b50':'#102b42';ctx.fillRect(x,h*.38-bh,bw,bh);ctx.fillStyle='rgba(125,211,252,.28)';for(let yy=h*.38-bh+8;yy<h*.38-6;yy+=15)for(let xx=x+5;xx<x+bw-3;xx+=12)ctx.fillRect(xx,yy,4,5)}
ctx.beginPath();ctx.moveTo(w*.38,45);ctx.lineTo(w*.62,45);ctx.lineTo(w*.97,h);ctx.lineTo(w*.03,h);ctx.closePath();const road=ctx.createLinearGradient(0,45,0,h);road.addColorStop(0,'#33475d');road.addColorStop(1,'#101a2b');ctx.fillStyle=road;ctx.fill();ctx.fillStyle='rgba(45,212,191,.18)';ctx.fillRect(0,h*.72,w,h*.28);ctx.strokeStyle='rgba(125,211,252,.7)';ctx.lineWidth=3;ctx.beginPath();ctx.moveTo(w*.38,45);ctx.lineTo(w*.03,h);ctx.moveTo(w*.62,45);ctx.lineTo(w*.97,h);ctx.stroke();
for(let lane=1;lane<=2;lane++){for(let y=-80+(roadOffset%100);y<h;y+=100){const t=Math.max(0,y/h),xx=laneX(lane,y);ctx.fillStyle='rgba(238,248,255,.55)';ctx.fillRect(xx-2,y,Math.max(2,3+t*2),30+t*18)}}
for(let i=0;i<12;i++){const y=((i*95+roadOffset*1.2)%(h+80))-40;const x=(i%2? w*.09:w*.91)+(i%3-1)*8;ctx.fillStyle='rgba(251,191,36,.55)';ctx.beginPath();ctx.arc(x,y,2+(y/h)*3,0,Math.PI*2);ctx.fill()}
objects.forEach(o=>{const x=laneX(o.lane,o.y),scale=.55+Math.max(0,o.y/h)*.7;if(o.kind==='product'){drawProduct(o,x,o.y,38*scale)}else{ctx.save();ctx.shadowColor='#fb315d';ctx.shadowBlur=18;if(o.variant==='overhead'){ctx.fillStyle='#f97316';ctx.font=(35*scale)+'px system-ui,Apple Color Emoji,sans-serif';ctx.textAlign='center';ctx.fillText('🕸️',x,o.y);ctx.fillStyle='#fb7185';ctx.fillRect(x-26*scale,o.y-28*scale,52*scale,6*scale)}else{ctx.font=(43*scale)+'px system-ui,Apple Color Emoji,sans-serif';ctx.textAlign='center';ctx.fillText(o.monster,x,o.y+12*scale)}ctx.restore()}});
const now=performance.now(),jumping=now<jumpUntil,ducking=now<duckUntil,px=laneX(player,h-65),py=h-58-(jumping?Math.sin(Math.PI*(1-(jumpUntil-now)/650))*72:0);ctx.save();ctx.shadowColor='#2dd4bf';ctx.shadowBlur=20;ctx.font=(ducking?'43px':'49px')+' system-ui,Apple Color Emoji,sans-serif';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText(ducking?'🧎':'🏃',px,py);ctx.restore();ctx.fillStyle='rgba(255,255,255,.88)';ctx.font='900 12px Cairo,sans-serif';ctx.textAlign='center';ctx.fillText('SEEDA DASH',w/2,24)}
function finish(){running=false;cancelAnimationFrame(raf);$('dashStart').textContent='إعادة السباق';$('dashResult').textContent='انتهى السباق! جمعت '+products+' منتجاً وحققت '+Math.floor(score)+' نقطة.';record('dash',Math.floor(score));$('dashBest').textContent=storage.get('best_dash','0')}
function frame(ts){if(!running)return;const dt=Math.min(.04,(ts-last)/1000||0);last=ts;score+=dt*10;speed=Math.min(620,260+score*.62);roadOffset+=speed*dt;spawn-=dt;if(spawn<=0){let lane=Math.floor(Math.random()*3);const kind=productPool.length&&Math.random()<.59?'product':'monster';if(kind==='product'){const product=productPool[productIndex++%productPool.length];objects.push({kind,lane,y:-35,product})}else objects.push({kind,lane,y:-35,variant:Math.random()<.48?'overhead':'ground',monster:['👾','🐲','👹','👻','🦖'][Math.floor(Math.random()*5)]});spawn=Math.max(.66,1.18-speed/1300)+Math.random()*.22}
objects.forEach(o=>o.y+=speed*dt);const playerY=h-88,now=performance.now();objects=objects.filter(o=>{if(o.lane===player&&o.y>playerY-20&&o.y<playerY+26){if(o.kind==='product'){products++;score+=25;$('dashCoins').textContent=products;return false}const safe=o.variant==='ground'?now<jumpUntil:now<duckUntil;if(safe){score+=12;return false}finish();return false}return o.y<h+60});$('dashScore').textContent=Math.floor(score);$('dashSpeed').textContent=(speed/260).toFixed(1)+'x';draw();if(running)raf=requestAnimationFrame(frame)}
function start(){if(loading||!productPool.length){$('dashResult').textContent='جاري تحميل منتجات صيدة ذات الصور…';return}cancelAnimationFrame(raf);player=1;objects=[];running=true;score=0;products=0;speed=260;spawn=.7;roadOffset=0;jumpUntil=0;duckUntil=0;$('dashScore').textContent='0';$('dashCoins').textContent='0';$('dashSpeed').textContent='1.0x';$('dashResult').textContent='اجمع المنتجات واقفز فوق الوحوش وانخفض تحت العوائق!';$('dashStart').textContent='السباق شغال';last=performance.now();raf=requestAnimationFrame(frame)}
function move(d){if(!running)return;player=Math.max(0,Math.min(2,player+d));draw()}function jump(){if(running){duckUntil=0;jumpUntil=performance.now()+650;draw()}}function duck(){if(running){jumpUntil=0;duckUntil=performance.now()+650;draw()}}
$('dashStart').onclick=start;$('dashLeft').onclick=()=>move(-1);$('dashRight').onclick=()=>move(1);$('dashJump').onclick=jump;$('dashDuck').onclick=duck;let sx=0,sy=0;canvas.addEventListener('pointerdown',e=>{sx=e.clientX;sy=e.clientY;canvas.setPointerCapture?.(e.pointerId)},{signal:controller.signal});canvas.addEventListener('pointerup',e=>{const dx=e.clientX-sx,dy=e.clientY-sy;if(Math.max(Math.abs(dx),Math.abs(dy))<22)return;if(Math.abs(dx)>Math.abs(dy))move(dx>0?1:-1);else if(dy<0)jump();else duck()},{signal:controller.signal});window.addEventListener('keydown',e=>{if(activeGame!=='dash'||!running)return;if(['ArrowLeft','a','A'].includes(e.key)){e.preventDefault();move(-1)}if(['ArrowRight','d','D'].includes(e.key)){e.preventDefault();move(1)}if(['ArrowUp',' ','w','W'].includes(e.key)){e.preventDefault();jump()}if(['ArrowDown','s','S'].includes(e.key)){e.preventDefault();duck()}},{signal:controller.signal});window.addEventListener('resize',()=>{resize();draw()},{signal:controller.signal});$('dashBest').textContent=storage.get('best_dash','0');draw();getGameProducts().then(items=>{if(!items.length){$('dashResult').textContent='ما لقينا منتجات بصور جاهزة للعبة حالياً.';loading=false;return}productPool=items;loading=false;$('dashResult').textContent='جاهز! عندك '+items.length+' منتج بصورته. ابدأ السباق.';$('dashStart').disabled=false});return ()=>{running=false;cancelAnimationFrame(raf);controller.abort()}
}
function startCatch(){
addPanel('<div class="arcade-wrap"><div class="play-game-toolbar"><span class="play-score-chip">النقاط: <b id="catchScore">0</b></span><span class="play-score-chip">الوقت: <b id="catchTime">45</b> ث</span><span class="play-score-chip">المجموع: <b id="catchCount">0</b> منتج</span></div><canvas id="catchCanvas" class="arcade-canvas" aria-label="لعبة صياد اللقطات"></canvas><div class="arcade-controls catch-controls"><button type="button" class="btn-outline" id="catchLeft">⬅️ يسار</button><button type="button" class="btn-primary" id="catchStart">ابدأ التحدي</button><button type="button" class="btn-outline" id="catchRight">يمين ➡️</button></div><p class="arcade-help">اسحب السلة بإصبعك أو حرّكها بالأزرار. المنتجات تنزل بوقت كافٍ للحاق بها، وكل منتج تلتقطه يضيف 10 نقاط.</p><p class="arcade-result" id="catchResult">حمّل المنتجات المصوّرة واستعد للصيد!</p></div>');
const canvas=$('catchCanvas'),ctx=canvas.getContext('2d');let w=0,h=0,x=0,targetX=0,items=[],running=false,score=0,caught=0,timeLeft=45,spawn=0,last=0,raf=0,clock=0,productPool=[],productIndex=0,loading=true,dragging=false;const controller=new AbortController();
function resize(){const fit=fitCanvas(canvas,Math.max(300,Math.min(500,canvas.clientWidth*.58)));ctx.setTransform(fit.ratio,0,0,fit.ratio,0,0);w=fit.w;h=fit.h;x=targetX=w/2}resize();
function roundRect(x,y,ww,hh,r){ctx.beginPath();if(ctx.roundRect)ctx.roundRect(x,y,ww,hh,r);else ctx.rect(x,y,ww,hh)}
function draw(){const bg=ctx.createLinearGradient(0,0,0,h);bg.addColorStop(0,'#0b1834');bg.addColorStop(.55,'#1b3153');bg.addColorStop(1,'#091327');ctx.fillStyle=bg;ctx.fillRect(0,0,w,h);for(let i=0;i<26;i++){const xx=(i*73+clock*12)%(w+20),yy=(i*47)%(h*.65);ctx.fillStyle='rgba(255,255,255,.28)';ctx.beginPath();ctx.arc(xx,yy,(i%3)+.6,0,Math.PI*2);ctx.fill()}for(let i=0;i<9;i++){const bw=24+(i*19%38),bh=45+(i*31%90),xx=i*w/9;ctx.fillStyle=i%2?'#1a3553':'#142943';ctx.fillRect(xx,h*.62-bh,bw,bh);ctx.fillStyle='rgba(125,211,252,.24)';ctx.fillRect(xx+6,h*.62-bh+12,5,7)}
items.forEach(o=>{ctx.save();ctx.translate(o.x,o.y);ctx.rotate(Math.sin(o.y*.025)*.06);ctx.shadowColor='#fbbf24';ctx.shadowBlur=18;const g=ctx.createLinearGradient(-o.size/2,-o.size/2,o.size/2,o.size/2);g.addColorStop(0,'#fff9df');g.addColorStop(1,'#fbbf24');ctx.fillStyle=g;roundRect(-o.size/2,-o.size/2,o.size,o.size,11);ctx.fill();ctx.shadowBlur=0;ctx.save();roundRect(-o.size/2+3,-o.size/2+3,o.size-6,o.size-6,8);ctx.clip();if(o.product.img?.complete&&o.product.img.naturalWidth){const im=o.product.img,ratio=Math.min((o.size-8)/im.width,(o.size-8)/im.height),iw=im.width*ratio,ih=im.height*ratio;ctx.drawImage(im,-iw/2,-ih/2,iw,ih)}else{ctx.fillStyle='#fff';ctx.font='30px sans-serif';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText('📦',0,0)}ctx.restore();ctx.strokeStyle='#fff4c2';ctx.lineWidth=2;roundRect(-o.size/2,-o.size/2,o.size,o.size,11);ctx.stroke();ctx.restore()});
// A dimensional woven shopping basket with a reinforced rim and handle.
const by=h-52;ctx.save();ctx.strokeStyle='#d6a56d';ctx.lineWidth=8;ctx.beginPath();ctx.arc(x,by-4,39,Math.PI,Math.PI*2);ctx.stroke();const basket=ctx.createLinearGradient(x-55,by-18,x+55,by+34);basket.addColorStop(0,'#f5c77e');basket.addColorStop(.5,'#bd7b3f');basket.addColorStop(1,'#70411f');ctx.fillStyle=basket;ctx.beginPath();ctx.moveTo(x-53,by-19);ctx.lineTo(x+53,by-19);ctx.lineTo(x+38,by+34);ctx.quadraticCurveTo(x,by+48,x-38,by+34);ctx.closePath();ctx.fill();ctx.save();ctx.beginPath();ctx.moveTo(x-53,by-19);ctx.lineTo(x+53,by-19);ctx.lineTo(x+38,by+34);ctx.quadraticCurveTo(x,by+48,x-38,by+34);ctx.closePath();ctx.clip();ctx.strokeStyle='rgba(255,238,190,.48)';ctx.lineWidth=3;for(let k=-45;k<=45;k+=12){ctx.beginPath();ctx.moveTo(x+k,by-20);ctx.lineTo(x+k*.68,by+40);ctx.stroke()}ctx.strokeStyle='rgba(70,35,15,.38)';for(let yy=by-10;yy<by+38;yy+=10){ctx.beginPath();ctx.moveTo(x-52,yy);ctx.lineTo(x+52,yy);ctx.stroke()}ctx.restore();ctx.strokeStyle='#ffe1a9';ctx.lineWidth=3;ctx.stroke();ctx.fillStyle='rgba(255,255,255,.88)';ctx.font='900 12px Cairo,sans-serif';ctx.textAlign='center';ctx.fillText('SEEDA SHOPPING',w/2,23);ctx.restore()}
function finish(){running=false;cancelAnimationFrame(raf);$('catchStart').textContent='العب مرة ثانية';$('catchResult').textContent='انتهى الصيد! التقطت '+caught+' منتجاً وجمعت '+score+' نقطة.';record('catch',score)}
function frame(ts){if(!running)return;const dt=Math.min(.05,(ts-last)/1000||0);last=ts;clock+=dt;timeLeft=Math.max(0,45-Math.floor(clock));$('catchTime').textContent=timeLeft;x+=(targetX-x)*Math.min(1,dt*12);spawn-=dt;if(spawn<=0&&productPool.length){const product=productPool[productIndex++%productPool.length];const spread=w*.25;const xx=Math.max(42,Math.min(w-42,targetX+(Math.random()-.5)*spread*2));items.push({x:xx,y:-65,size:58,product,vy:105+Math.random()*35});spawn=1.05+Math.random()*.28}items=items.filter(o=>{o.y+=o.vy*dt;if(o.y>h-118&&o.y<h-65&&Math.abs(o.x-x)<74){score+=10;caught++;$('catchScore').textContent=score;$('catchCount').textContent=caught;return false}return o.y<h+80});draw();if(timeLeft<=0){finish();return}raf=requestAnimationFrame(frame)}
function start(){if(loading||!productPool.length){$('catchResult').textContent='جاري تحميل المنتجات المصوّرة…';return}cancelAnimationFrame(raf);x=targetX=w/2;items=[];running=true;score=0;caught=0;timeLeft=45;clock=0;spawn=.25;$('catchScore').textContent='0';$('catchCount').textContent='0';$('catchTime').textContent='45';$('catchResult').textContent='امسك المنتجات داخل السلة!';$('catchStart').textContent='التحدي شغال';last=performance.now();raf=requestAnimationFrame(frame)}
function move(d){if(!running)return;targetX=Math.max(48,Math.min(w-48,targetX+d*w*.2))}function setTarget(e){const r=canvas.getBoundingClientRect();targetX=Math.max(48,Math.min(w-48,e.clientX-r.left))}
$('catchStart').onclick=start;$('catchLeft').onclick=()=>move(-1);$('catchRight').onclick=()=>move(1);canvas.addEventListener('pointerdown',e=>{if(!running)return;dragging=true;canvas.setPointerCapture?.(e.pointerId);setTarget(e)},{signal:controller.signal});canvas.addEventListener('pointermove',e=>{if(dragging&&running)setTarget(e)},{signal:controller.signal});canvas.addEventListener('pointerup',()=>dragging=false,{signal:controller.signal});canvas.addEventListener('pointercancel',()=>dragging=false,{signal:controller.signal});window.addEventListener('keydown',e=>{if(activeGame!=='catch'||!running)return;if(['ArrowLeft','a','A'].includes(e.key)){e.preventDefault();move(-1)}if(['ArrowRight','d','D'].includes(e.key)){e.preventDefault();move(1)}},{signal:controller.signal});window.addEventListener('resize',()=>{resize();draw()},{signal:controller.signal});draw();getGameProducts().then(items=>{if(!items.length){$('catchResult').textContent='ما لقينا منتجات بصور جاهزة للعبة حالياً.';loading=false;return}productPool=items;loading=false;$('catchResult').textContent='جاهز! التقط المنتجات بصورها داخل السلة.'});return ()=>{running=false;cancelAnimationFrame(raf);controller.abort()}
}
updateDaily();
})();</script>'''
        return sf.page(request, 'سلي وقتك', body, 'play', script)

    @app.post('/api/v63/games/session')
    async def create_game_session(request: Request):
        if not sf.same_origin(request):
            return sf.error('طلب غير مسموح.', 403)
        try:
            payload = await request.json()
            game = str(payload.get('game') or '')
        except Exception:
            return sf.error('طلب غير صالح.', 400)
        if game not in GAMES:
            return sf.error('اللعبة غير معروفة.', 400)
        user_id = sf.user_id(request)
        if not user_id:
            return {'ok': True, 'token': None, 'logged_in': False}
        token = secrets.token_hex(16)
        now = time.time()
        with sf.database() as (db, cursor):
            sf.sql(db, cursor, 'DELETE FROM v63_game_sessions WHERE expires_at<?', (now - 86400,))
            sf.sql(db, cursor, 'INSERT INTO v63_game_sessions(id,user_id,game,started_at,expires_at) VALUES (?,?,?,?,?)',
                   (token, user_id, game, now, now + 3 * 3600))
            db.commit()
        return {'ok': True, 'token': token, 'logged_in': True}

    @app.post('/api/v63/games/score')
    async def submit_game_score(request: Request):
        user_id = sf.user_id(request)
        if not user_id or not sf.same_origin(request):
            return sf.error('سجّل دخولك عشان تحفظ نتيجتك.', 401)
        try:
            payload = await request.json()
            token = str(payload.get('token') or '')
            game = str(payload.get('game') or '')
            score = int(payload.get('score'))
        except Exception:
            return sf.error('بيانات النتيجة غير صالحة.', 400)
        if game not in GAMES or not re.fullmatch(r'[a-f0-9]{32}', token):
            return sf.error('جلسة اللعبة غير صالحة.', 400)
        if score < 0 or score > MAX_SCORE[game]:
            return sf.error('قيمة النتيجة خارج النطاق المسموح.', 400)
        now = time.time()
        week_start = _week_start(now)
        with sf.database() as (db, cursor):
            sf.sql(db, cursor, 'SELECT * FROM v63_game_sessions WHERE id=? AND user_id=? AND game=?',
                   (token, user_id, game))
            session = cursor.fetchone()
            if not session or float(session['expires_at']) < now or float(session['started_at']) > now - 3:
                return sf.error('انتهت جلسة اللعبة. ابدأ جولة جديدة.', 409)
            if session.get('submissions', 0) >= 120:
                return sf.error('وصلت للحد الأقصى من تحديثات النتيجة في هالجولة.', 429)
            if session.get('last_submit_at') and now - float(session['last_submit_at']) < .75:
                return sf.error('انتظر لحظة قبل تحديث النتيجة.', 429)
            sf.sql(db, cursor, 'UPDATE v63_game_sessions SET last_submit_at=?,submissions=submissions+1 WHERE id=?',
                   (now, token))
            sf.sql(db, cursor, '''INSERT INTO v63_game_scores(user_id,game,week_start,best_score,updated_at)
                VALUES (?,?,?,?,?) ON CONFLICT(user_id,game,week_start) DO UPDATE SET
                best_score=CASE WHEN excluded.best_score>v63_game_scores.best_score THEN excluded.best_score ELSE v63_game_scores.best_score END,
                updated_at=CASE WHEN excluded.best_score>v63_game_scores.best_score THEN excluded.updated_at ELSE v63_game_scores.updated_at END''',
                   (user_id, game, week_start, score, now))
            db.commit()
        return {'ok': True, 'score': score, 'week_start': week_start}

    @app.get('/api/v63/games/leaderboard')
    def game_leaderboard(request: Request):
        week_start = _week_start()
        user_id = sf.user_id(request)
        with sf.database() as (db, cursor):
            sf.sql(db, cursor, '''SELECT s.user_id,
                MAX(COALESCE(NULLIF(p.display_name,''),NULLIF(u.name,''),'لاعب صيدة')) AS name,
                SUM(s.best_score) AS points,COUNT(*) AS games,MAX(s.updated_at) AS updated_at
                FROM v63_game_scores s JOIN users u ON u.id=s.user_id
                LEFT JOIN v5_profiles p ON p.user_id=s.user_id
                WHERE s.week_start=? GROUP BY s.user_id ORDER BY points DESC,updated_at ASC''', (week_start,))
            rows = cursor.fetchall()
        all_items = [{'user_id': int(r['user_id']), 'name': str(r.get('name') or 'لاعب صيدة'),
                      'points': int(r.get('points') or 0), 'games': int(r.get('games') or 0)} for r in rows]
        me = None
        if user_id:
            for rank, item in enumerate(all_items, 1):
                if item['user_id'] == int(user_id):
                    me = {'rank': rank, 'points': item['points'], 'games': item['games']}
                    break
        return {'ok': True, 'week_start': week_start, 'items': all_items[:10], 'me': me,
                'user_id': user_id, 'logged_in': bool(user_id)}

    def game_product_image(sf, row):
        raw = str(row.get('image_url') or '').strip()
        if raw.startswith('/static/'):
            try:
                local = Path(sf.A.STATIC_DIR) / raw[len('/static/'):]
                if local.is_file() and local.stat().st_size > 100:
                    return raw
            except Exception:
                pass
        elif raw.startswith('/uploads/'):
            try:
                root = getattr(sf.A, 'UPLOAD_ROOT', None)
                local = (Path(root) / raw[len('/uploads/'):]) if root else None
                if local and local.is_file() and local.stat().st_size > 100:
                    return raw
            except Exception:
                pass
        elif raw:
            safe = sf.safe_url(raw)
            if safe:
                return safe
        try:
            return sf.A.resolve_local_product_image(row.get('sku'), row.get('store')) or ''
        except Exception:
            return ''

    @app.get('/api/v7/games/products')
    def game_products(request: Request):
        try:
            limit = max(8, min(40, int(request.query_params.get('limit') or 24)))
        except (TypeError, ValueError):
            limit = 24
        with sf.database() as (db, cursor):
            sf.sql(db, cursor, '''SELECT sku,name,image_url,store,current_price FROM products
                WHERE COALESCE(in_stock,1)=1 AND current_price>0 AND name IS NOT NULL
                ORDER BY RANDOM() LIMIT 500''')
            rows = cursor.fetchall()
        items=[]; seen=set()
        for row in rows:
            image = game_product_image(sf, row)
            if not image:
                continue
            key=str(row.get('sku') or row.get('name') or '')
            if key in seen:
                continue
            seen.add(key)
            store = str(row.get('store') or '')
            items.append({'sku':key,'name':str(row.get('name') or 'منتج من صيدة')[:140],
                          'image':image,'store_label':sf.A.STORE_META.get(store,{}).get('label',store or 'متجر بحريني')})
            if len(items)>=limit:
                break
        return {'ok':True,'items':items}

    @app.get('/api/v5/play/price')
    def play_price_challenge(request: Request):
        with sf.database() as (db, cursor):
            sf.sql(db, cursor, 'DELETE FROM v5_game_challenges WHERE created_at<?', (time.time() - 3600,))
            sf.sql(db, cursor, '''SELECT sku,name,current_price,image_url,store FROM products
                WHERE COALESCE(in_stock,1)=1 AND current_price>0 AND name IS NOT NULL
                ORDER BY RANDOM() LIMIT 500''')
            candidates = cursor.fetchall()
            row = None
            image = ''
            for candidate in candidates:
                candidate_image = game_product_image(sf, candidate)
                if candidate_image:
                    row = candidate
                    image = candidate_image
                    break
            if not row:
                db.commit()
                return sf.error('لا توجد منتجات بصور صالحة للعبة حالياً.', 404)
            challenge_id = secrets.token_hex(16)
            sf.sql(db, cursor, 'INSERT INTO v5_game_challenges(id,price,created_at) VALUES (?,?,?)',
                   (challenge_id, float(row['current_price']), time.time()))
            db.commit()
        store_label = sf.A.STORE_META.get(str(row.get('store') or ''), {}).get('label', str(row.get('store') or 'متجر بحريني'))
        return {'ok': True, 'challenge_id': challenge_id, 'name': str(row.get('name') or 'منتج من صيدة')[:300],
                'image': image, 'store_label': store_label}

    @app.post('/api/v5/play/price/{challenge_id}')
    async def play_price_answer(challenge_id: str, request: Request):
        if not re.fullmatch(r'[a-f0-9]{32}', challenge_id) or not sf.same_origin(request):
            return sf.error('جولة غير صالحة.', 400)
        try:
            payload = await request.json()
            guess = float(payload.get('guess'))
            if not (0.001 <= guess <= 1000000):
                raise ValueError()
        except Exception:
            return sf.error('اكتب سعراً صحيحاً بالدينار البحريني.', 400)
        with sf.database() as (db, cursor):
            sf.sql(db, cursor, 'SELECT price,created_at,consumed_at FROM v5_game_challenges WHERE id=?', (challenge_id,))
            row = cursor.fetchone()
            if not row or row.get('consumed_at') is not None or float(row['created_at']) < time.time() - 3600:
                return sf.error('انتهت صلاحية الجولة أو تم استخدامها. ابدأ جولة جديدة.', 409)
            sf.sql(db, cursor, 'UPDATE v5_game_challenges SET consumed_at=? WHERE id=? AND consumed_at IS NULL',
                   (time.time(), challenge_id))
            if cursor.rowcount != 1:
                return sf.error('تم استخدام الجولة بالفعل.', 409)
            db.commit()
        actual = float(row['price'])
        difference = abs(guess - actual)
        relative = difference / max(actual, 0.001)
        points = max(0, min(100, round(100 - relative * 100)))
        if relative <= 0.03:
            message = 'يا سلام! تخمين قريب جداً 🔥'
        elif relative <= 0.10:
            message = 'تخمين ممتاز 👏'
        elif relative <= 0.25:
            message = 'قريب! تقدر تجيبها أدق 🎯'
        else:
            message = 'بعيد شوية… جرّب منتج تاني 😄'
        return {'ok': True, 'actual_price': round(actual, 3), 'difference': round(difference, 3),
                'points': points, 'close': relative <= 0.15, 'message': message}
