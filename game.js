'use strict';
const $=q=>document.querySelector(q), cv=$('#cv'), g=cv.getContext('2d');
const store=(k,v)=>{try{if(v===undefined)return localStorage.getItem(k);localStorage.setItem(k,v)}catch(e){}return null};
let pid=store('tid');if(!pid){pid=Math.random().toString(36).slice(2)+Date.now().toString(36);store('tid',pid)}
let want={},ws=null,room='',you=0,S=null,prev={},map='',mv=-1,at=0,span=66,menu=false,lastEv=0,booms=[],retry;
let dir=-1,fire=false,latch=false;
const invite=new URLSearchParams(location.search).get('room');
$('#name').value=store('name')||'';const show=id=>{for(const s of document.querySelectorAll('.scr'))s.hidden=s.id!==id;if(id==='home')$('#home h1').after($('#name'));if(id==='bycode')$('#join').before($('#name'))};
if(invite){$('#join').value=invite.toUpperCase();show('bycode')}

function send(o){if(ws&&ws.readyState===1)ws.send(JSON.stringify(o))}
function sync(){send({type:'input',f:fire||latch});latch=false}
function connect(type){
 clearTimeout(retry);if(ws){ws.onclose=null;ws.close()}
 const name=$('#name').value.trim()||'Игрок';store('name',name);
 ws=new WebSocket((location.protocol==='https:'?'wss://':'ws://')+location.host+'/ws');
 $('#err').textContent='Подключение…';
 ws.onopen=()=>send({type,progress:store('progress'),...want,code:room||want.code,id:pid,name});
 ws.onmessage=ev=>{const n=JSON.parse(ev.data);
  if(n.type==='error'){leave(n.text);return}
  if(n.type==='joined'){room=n.code;you=n.you;mv=-1;S=null;history.replaceState(0,'','?room='+room);return}
  const now=performance.now();at=now;
  if(n.pong){ping=Math.round(now-n.pong);$('#ping').textContent='Ping '+ping+' мс'}
  if(n.map){map=n.map}
  if(n.md){const a=[...map];for(const i of n.md)a[i]='.';map=a.join('')}
  const old=S;n.t&&(S=Object.assign({},S,n));
  if(!old||n.run!==old.run){buf=[];booms=[];lastEv=0;P.me=null;off=1e15}
  const lag=now-n.ts,gap=buf.length?n.ts-buf[buf.length-1].ts:50;
  off=Math.min(off+.3,lag);jit+=(lag-off-jit)*.1;
  delay+=(Math.max(40,Math.min(200,gap+2*jit+8))-delay)*.05;
  buf.push(n);if(buf.length>30)buf.shift();
  if(n.me)predAck(P,n.me,map,n.t.filter(o=>o[0]!==n.me[5]));else P.me=null;
  if(n.save&&S.host===you&&parseInt(n.save)>(parseInt(store('progress'))||0))store('progress',n.save);
  for(const e of n.e)if(e[0]>lastEv){lastEv=e[0];booms.push({x:e[1],y:e[2],big:e[3],t:now})}
  if(n.p||!old||n.st!==old.st||n.left!==old.left)ui()};
 ws.onclose=()=>{if(!room){$('#err').textContent='Сервер не отвечает. Подождите минуту и повторите.';return}
  S=null;show();$('#over').style.display='flex';$('#msg').textContent='Связь потеряна. Переподключаемся…';
  retry=setTimeout(()=>connect('join'),2000)};
}
function leave(text){
 send({type:'leave'});clearTimeout(retry);if(ws){ws.onclose=null;ws.close()}
 ws=null;room='';S=null;menu=false;history.replaceState(0,'',location.pathname);
 show('home');$('#err').textContent=text||'';
}
function ui(){
 const st=S.st,host=S.host===you;
 show(st==='lobby'?'lobby':'');$('#err').textContent='';
 const c=S.cfg;
 for(const k of['level','lives','diff','max','public']){const el=$('#c_'+k);el.disabled=!host;
  if(k==='level'&&el.options.length!==S.unlocked+1)el.replaceChildren(...Array.from({length:S.unlocked+1},(_,i)=>new Option(i+1,i)));
  if(document.activeElement!==el)el.value=String(c[k])}
 $('#record').textContent='Рекорд комнаты: '+S.record;$('#tolobby').hidden=!host;
 $('#code').textContent=room;
 $('#list').replaceChildren(...S.p.map(p=>{const d=document.createElement('div');d.style.color=COL[p[0]-1][0];d.textContent=`${p[0]}. ${p[1]}${p[0]===you?' (вы)':''}${p[2]?'':' — отключён'}`;return d}));
 $('#start').hidden=!host;$('#hint').textContent=host?'Когда все соберутся, нажмите «Начать».':'Ждём, пока ведущий начнёт игру.';
 $('#hud').textContent=`Комната ${room}\nУровень ${S.lv+1}/50\nВрагов ${S.left}\n`+S.p.map(p=>`${p[0]} ${p[1].slice(0,7)} ${p[2]?'♥'+p[3]:'✕'} ${p[4]}`).join('\n');
 const m={over:'ИГРА ОКОНЧЕНА',win:'ПОБЕДА!',clear:'УРОВЕНЬ ПРОЙДЕН'}[st]||'';
 $('#over').style.display=m||menu?'flex':'none';$('#msg').textContent=m||'Меню (игра продолжается)';
 $('#again').hidden=!host||st==='clear';$('#back').hidden=!menu;
}
$('#create').onclick=()=>{room='';want={code:$('#newcode').value,password:$('#newpass').value,public:$('#newpublic').checked};connect('create')};
const enter=(code,password)=>{room='';want={code,password};connect('join')};
$('#enter').onclick=()=>enter($('#join').value,$('#pass').value);
for(const b of document.querySelectorAll('[data-go]'))b.onclick=()=>{$('#err').textContent='';show(b.dataset.go)};
function item(text,fn){const e=document.createElement(fn?'button':'div');e.className=fn?'b':'';e.textContent=text;if(fn)e.onclick=fn;return e}
async function list(url,opt,render){
 show('browse');$('#rows').replaceChildren(item('Загрузка…'));
 try{const a=await(await fetch(url,opt)).json();$('#rows').replaceChildren(...(a.length?a.map(render):[item('Пока пусто')]))}
 catch(e){$('#rows').replaceChildren(item('Сервер не отвечает'))}
}
const rooms=()=>list('/rooms',{},r=>item(`${r.locked?'🔒 ':''}${r.code} · ${r.players}/${r.max} · ур. ${r.level}${r.started?' · идёт':''}`,()=>{
 if(r.locked){$('#join').value=r.code;show('bycode')}else enter(r.code,'')}));
$('#rooms').onclick=$('#refresh').onclick=()=>{$('#title').textContent='Комнаты';$('#refresh').hidden=false;rooms()};
$('#history').onclick=()=>{$('#title').textContent='Мои матчи';$('#refresh').hidden=true;
 list('/history',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:pid})},
 m=>item(`${new Date(m.time*1000).toLocaleString('ru')} · ${m.room} · ур. ${m.level} · ${m.result} · ${m.score} очк.`))};
for(const k of['level','lives','diff','max','public'])$('#c_'+k).onchange=e=>{const v=e.target.value;send({type:'cfg',key:k,value:k==='diff'?v:k==='public'?v==='true':+v});e.target.blur()};
$('#tolobby').onclick=()=>{send({type:'lobby'});menu=false};
const size=v=>{for(const q of['#pad','#fire'])$(q).style.transform=`scale(${v})`;store('size',v)};
$('#size').value=store('size')||'1';size($('#size').value);$('#size').onchange=e=>size(e.target.value);
$('#start').onclick=()=>send({type:'start'});
$('#again').onclick=()=>{send({type:'restart'});menu=false};
$('#back').onclick=()=>{menu=false;if(S)ui()};
$('#menu').onclick=()=>{menu=!menu;if(S)ui()};
for(const b of document.querySelectorAll('.exit'))b.onclick=()=>leave();
$('#copy').onclick=async()=>{const url=location.href;try{if(navigator.share)await navigator.share({url});else{await navigator.clipboard.writeText(url);$('#hint').textContent='Ссылка скопирована'}}catch(e){}};
setInterval(()=>send({type:'ping',t:performance.now()}),1000);
setInterval(()=>{if(fire)sync()},500); // повтор только пока огонь зажат
setInterval(()=>{if(S&&ws&&ws.readyState===1&&!document.hidden&&performance.now()-at>4000){at=performance.now();ws.close()}},1000);

/* свой танк: фиксированный шаг 30 Гц, повтор неподтверждённых команд поверх ответа сервера */
let buf=[],off=1e15,delay=80,jit=0,ping=0,acc=0,frameAt=0;
/*sim*/
function free(t,x,y,map,others){
 if(!(x>=0&&x<=192&&y>=0&&y<=192))return false;
 for(let ty=Math.floor(y/8);ty<=Math.floor((y+15.9)/8);ty++)for(let tx=Math.floor(x/8);tx<=Math.floor((x+15.9)/8);tx++)if('BSWE'.includes(map[ty*26+tx]))return false;
 return!others.some(o=>Math.abs(o[1]-x)<16&&Math.abs(o[2]-y)<16&&Math.abs(o[1]-x)+Math.abs(o[2]-y)<Math.abs(o[1]-t.x)+Math.abs(o[2]-t.y));
}
const even=v=>{const f=Math.floor(v),d=v-f;return d>.5||d===.5&&f%2?f+1:f}; // как round() в Python
function step(t,d,speed,map,others){
 if((d-t.d+4)%2){let{x,y}=t;if(d%2===0)x=even(x/8)*8;else y=even(y/8)*8;if(free(t,x,y,map,others)){t.x=x;t.y=y}}
 t.d=d;const dx=[0,1,0,-1][d],dy=[-1,0,1,0][d];
 for(const s of[speed,.5]){const x=t.x+dx*s,y=t.y+dy*s;if(free(t,x,y,map,others)){t.x=x;t.y=y;return}}
}
const TICK=1000/30;
function drive(t,d,map,others){if(d>=0)step(t,d,1.6,map,others)}
const newPred=()=>({me:null,pend:[],seq:0,ex:0,ey:0});
function predTick(p,d,map,others){
 if(d<0)return null;
 const c=[++p.seq,d];drive(p.me,d,map,others);p.pend.push(c);if(p.pend.length>90)p.pend.shift();return c;
}
function predAck(p,m,map,others){
 const[ack,x,y,d,star,id]=m;
 if(!p.me||p.me.id!==id){p.me={id,x,y,d,star};p.pend=[];p.ex=p.ey=0;return 0}
 const ox=p.me.x,oy=p.me.y;
 p.pend=p.pend.filter(c=>c[0]>ack);Object.assign(p.me,{x,y,d,star});
 for(const c of p.pend)drive(p.me,c[1],map,others);
 const dx=ox-p.me.x,dy=oy-p.me.y,err=Math.hypot(dx,dy);
 if(err>.01){p.ex+=dx;p.ey+=dy;if(Math.hypot(p.ex,p.ey)>24)p.ex=p.ey=0}
 return err;
}
/*end*/
const P=newPred();
/* свои пули считаются на телефоне и сразу сообщаются серверу */
let shots=[],shotId=0,cool=0,view=null;const gone=new Set(),DX=[0,1,0,-1],DY=[-1,0,1,0];
function shoot(){
 const t=P.me,b={i:++shotId,d:t.d,x:t.x+8+DX[t.d]*6,y:t.y+8+DY[t.d]*6,v:t.star?3:2};
 shots.push(b);send({type:'shot',...b});sfx('shot');cool=t.star>1?5:8;
}
function moveShots(){
 shots=shots.filter(b=>{for(let n=0;n<2;n++){
  b.x+=DX[b.d]*b.v;b.y+=DY[b.d]*b.v;
  let hit=!(b.x>=0&&b.x<208&&b.y>=0&&b.y<208),target=0,bb=0;
  const cells=[];
  for(const o of[-4,3]){const x=b.x+(b.d%2?0:o),y=b.y+(b.d%2?o:0);
   if(x>=0&&x<208&&y>=0&&y<208){const i=Math.floor(y/8)*26+Math.floor(x/8);if('BSE'.includes(map[i])){hit=true;cells.push(i)}}}
  for(const t of(view?view.t:[]))if(!hit&&t[4]>10&&!gone.has('t'+t[0])&&Math.abs(b.x-t[1]-8)<9&&Math.abs(b.y-t[2]-8)<9){hit=true;target=t[0];if(t[5]<2)gone.add('t'+t[0])}
  for(const q of(view?view.b:[]))if(!hit&&!q[4]&&!gone.has(q[0])&&Math.abs(b.x-q[1])<6&&Math.abs(b.y-q[2])<6){hit=true;bb=q[0];gone.add(bb)}
  if(hit){
   const a=[...map];for(const i of cells)if(a[i]==='B'||a[i]==='S'&&P.me&&P.me.star>2)a[i]='.';map=a.join('');
   booms.push({x:b.x,y:b.y,big:0,t:performance.now()});sfx(target?'boom':'tick');
   send({type:'hit',i:b.i,t:target,bb,x:b.x,y:b.y,d:b.d});return false}
 }return true});
}
function predict(now){
 const dt=Math.min(100,now-frameAt);frameAt=now;
 if(!P.me)return null;
 const others=S.t.filter(o=>o[0]!==P.me.id),live=S.st==='play'&&now-at<500;
 if(live){acc=Math.min(acc+dt,TICK*3);while(acc>=TICK){acc-=TICK;const c=predTick(P,dir,map,others);if(c)send({type:'m',s:c[0],d:c[1]})}}
 const next={...P.me};if(live)drive(next,dir,map,others);
 const k=Math.exp(-dt/80),a=Math.min(1,acc/TICK);P.ex*=k;P.ey*=k;
 return{id:P.me.id,x:P.me.x+(next.x-P.me.x)*a+P.ex,y:P.me.y+(next.y-P.me.y)*a+P.ey,d:next.d};
}
document.addEventListener('visibilitychange',()=>{dir=-1;fire=false;sync()});

/* управление */
function hold(el,move,end){
 el.addEventListener('pointerdown',e=>{e.preventDefault();el.setPointerCapture(e.pointerId);move(e,true)});
 el.addEventListener('pointermove',e=>{if(el.hasPointerCapture(e.pointerId))move(e)});
 for(const n of['pointerup','pointercancel','lostpointercapture'])el.addEventListener(n,end);
}
function setDir(d){if(d===dir)return;dir=d;['u','r','d','l'].forEach((n,i)=>$('#'+n).classList.toggle('on',i===d));acc=TICK} // команда уйдёт в ближайшем кадре
hold($('#pad'),e=>{const r=$('#pad').getBoundingClientRect(),x=e.clientX-r.left-r.width/2,y=e.clientY-r.top-r.height/2;
 if(Math.hypot(x,y)>12)setDir(Math.abs(x)>Math.abs(y)?(x>0?1:3):(y>0?2:0))},()=>setDir(-1));
function setFire(v,first){fire=v;if(v&&first)latch=true;$('#fire').classList.toggle('on',v);if(first||!v)sync()}
hold($('#fire'),(e,f)=>{if(f)setFire(true,true)},()=>{if(fire)setFire(false)});
const keys={ArrowUp:0,ArrowRight:1,ArrowDown:2,ArrowLeft:3};
onkeydown=e=>{if(e.key in keys)setDir(keys[e.key]);if(e.key===' '&&!e.repeat)setFire(true,true)};
onkeyup=e=>{if(keys[e.key]===dir)setDir(-1);if(e.key===' ')setFire(false)};
for(const n of['touchmove','gesturestart','dblclick','contextmenu','selectstart'])document.addEventListener(n,e=>{const t=e.target;if(t.closest&&t.closest('#app')&&!t.closest('#over'))e.preventDefault()},{passive:false});

/* масштаб */
function fit(){
 const w=innerWidth,h=innerHeight;
 const s=Math.floor(w>h?Math.min(h-24,w-360):Math.min(w-12,h-250));
 cv.style.width=cv.style.height=Math.max(208,s)+'px';
}
addEventListener('resize',fit);fit();

/* графика */
const R=(c,x,y,w,h)=>{g.fillStyle=c;g.fillRect(x,y,w,h)};
function tile(c,x,y,f){
 if(c==='B'){R('#c84c0c',x,y,8,8);R('#000',x,y+3,8,1);R('#000',x,y+7,8,1);R('#000',x+5,y,1,3);R('#000',x+1,y+4,1,3);R('#fc9838',x,y,5,1)}
 if(c==='S'){R('#bcbcbc',x,y,8,8);R('#fcfcfc',x,y,7,1);R('#fcfcfc',x,y,1,7);R('#747474',x+1,y+7,7,1);R('#747474',x+7,y+1,1,7);R('#fcfcfc',x+2,y+2,4,4)}
 if(c==='W'){R('#2038ec',x,y,8,8);R('#5c94fc',x+(f?1:4),y+2,3,1);R('#5c94fc',x+(f?5:0),y+6,3,1)}
 if(c==='I'){R('#bcbcbc',x,y,8,8);for(let i=0;i<4;i++){R('#fcfcfc',x+3-i,y+i,1,1);R('#fcfcfc',x+7-i,y+4+i,1,1)}}
 if(c==='F'){for(const[a,b]of[[0,0],[4,1],[1,4],[5,5]]){R('#005000',x+a,y+b,4,3);R('#80d010',x+a,y+b,2,2)}}
}
const COL=[['#fcd848','#a87000'],['#80e868','#007828'],['#6888fc','#0000bc'],['#f878f8','#940084'],['#3cecd8','#007060'],['#fca044','#a84000'],['#d8b8f8','#6844fc'],['#f8f8a0','#587800']];
const FOE={11:['#e8e8e8','#747474'],12:['#a4e4fc','#0070a0'],13:['#fc9880','#a81000']};
const color=k=>FOE[k]||COL[k-1];
function tank(x,y,d,k,hp,f){
 let[a,b]=color(k);if(k===13&&hp<3)[a,b]=color(hp===2?1:3);
 g.save();g.translate(x+8,y+8);g.rotate(d*Math.PI/2);g.translate(-8,-8);
 R('#000',0,1,5,15);R('#000',11,1,5,15);
 R(b,1,2,3,13);R(b,12,2,3,13);
 for(let i=f?2:3;i<15;i+=3){R(a,1,i,3,1);R(a,12,i,3,1)}
 R('#000',4,4,8,10);R(b,5,5,6,8);R(a,5,5,5,6);R('#000',6,7,4,4);R(a,6,7,3,3);
 R('#000',6,0,4,7);R(a,7,0,2,8);g.restore();
}
const EAGLE=['X......XX......X','XX....XXXX....XX','XXX...XX.X...XXX','XXXX..XXXX..XXXX','.XXXX..XX..XXXX.','..XXXXXXXXXXXX..','...XXXXXXXXXX...','..XXXXXXXXXXXX..','....XXXXXXXX....','.....XXXXXX.....','......XXXX......','.....XXXXXX.....','....XX.XX.XX....','...XX..XX..XX...'];
function draw(now){
 requestAnimationFrame(draw);R('#000',0,0,208,208);
 if(!S||!map)return;
 const f=(now/300|0)%2,k=Math.min(1,(now-at)/span),trees=[];
 for(let i=0;i<676;i++){const c=map[i],x=i%26*8,y=(i/26|0)*8;c==='F'?trees.push([x,y]):tile(c,x,y,f)}
 EAGLE.forEach((row,j)=>[...row].forEach((c,i)=>{if(c==='X')R(S.base?'#bcbcbc':'#503000',96+i,193+j,1,1)}));
 if(!S.base){R('#b01800',98,199,12,3)}
 const own=predict(now);
 // чужие объекты показываем с задержкой с адаптивной задержкой и интерполируем
 const rt=now-off-delay;let i=buf.length-1;while(i>0&&buf[i-1].ts>rt)i--;
 const B=buf[i]||S,A=buf[i-1]||B,q=Math.max(0,Math.min(1,(rt-A.ts)/(B.ts-A.ts||1)));
 const pos=(o,key)=>{const b=B[key].find(q=>q[0]===o[0])||o,a=A[key].find(q=>q[0]===o[0])||b;return[Math.round(a[1]+(b[1]-a[1])*q),Math.round(a[2]+(b[2]-a[2])*q),b[3],a[1]!==b[1]||a[2]!==b[2]]};
 for(const t of S.t){let[x,y,d,moving]=pos(t,'t');if(own&&t[0]===own.id){x=Math.round(own.x);y=Math.round(own.y);d=own.d;moving=dir>=0}
  tank(x,y,d,t[4],t[5],moving&&(now/80|0)%2);
  if(t[6]){g.strokeStyle=f?'#fcfcfc':'#5c94fc';g.strokeRect(x-.5,y-.5,17,17)}
  const p1=S.p.find(q=>q[0]===t[4]);if(p1){g.font='6px monospace';g.textAlign='center';g.fillStyle=t[4]===you?'#fcd848':'#fff';g.fillText(p1[1].slice(0,8),x+8,y-1)}}
 for(const b of S.b){const[x,y]=pos(b,'b');R('#fcfcfc',x-2,y-2,4,4)}
 for(const[x,y]of trees)tile('F',x,y);
 booms=booms.filter(e=>now-e.t<400);
 for(const e of booms){const q=(now-e.t)/400,r=(e.big?18:7)*q+2;
  for(let i=0;i<12;i++){const a=i*Math.PI/6,m=i%2?r:r*.55,s=e.big?3:2;
   R(['#fcfcfc','#fcd848','#fc7460'][(i+(q*3|0))%3],Math.round(e.x+Math.cos(a)*m-1),Math.round(e.y+Math.sin(a)*m-1),s,s)}}
}
requestAnimationFrame(draw);
