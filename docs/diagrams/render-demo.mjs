// Run from the repository root with Node.js, rsvg-convert and FFmpeg.
import { execFileSync as exec } from 'node:child_process';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const demo = JSON.parse(exec('./brain-messages', ['demo', '--json'], { encoding: 'utf8' }));
const { steps, notifications, returns } = demo;
if (!demo.verified || steps.length !== 10 || notifications.join(',') !== 'ask-a,ask-b'
    || returns.map(r => [r.chat, r.reply, r.request].join('/')).join(',') !== 'B/reply-b/ask-b,A/reply-a/ask-a') {
  throw Error('Review the scenario before rendering a new routing diagram');
}

const out = 'docs/diagrams';
const navy = '#101923', paper = '#F4F7FA', muted = '#9FB0BF', line = '#334659';
const blue = '#8CC8FF', mint = '#5AE0BE', gold = '#FFCA7A';
const lanes = [142, 390, 728, 1060];
const caption = [
  'Claude A writes a request with its session ID.',
  'Claude B sends a different request to the same bot.',
  'Hermes sends Grok only the first message ID.',
  'Grok accepts the second notification.',
  'Hermes verifies both sessions and reopens its journal.',
  'Grok answers the second request first.',
  'Hermes returns reply B to the original Claude B chat.',
  'Grok answers the first request.',
  'Claude A gets the answer to its own request.',
  'A duplicate answer never starts a second follow-up.',
];
const arrows = [
  [0, 2, notifications[0], blue], [1, 2, notifications[1], mint],
  [2, 3, 'wake / ' + notifications[0], blue], [2, 3, 'wake / ' + notifications[1], mint],
  null,
  [3, 2, returns[0].reply, mint], [2, 1, 'return to B', mint],
  [3, 2, returns[1].reply, blue], [2, 0, 'return to A', blue],
  [3, 2, 'duplicate B', gold]
];
function rect(x, y, w, h, fill, r=0, edge='none') {
  return '<rect x="'+x+'" y="'+y+'" width="'+w+'" height="'+h+'" rx="'+r+'" fill="'+fill+'" stroke="'+edge+'"/>';
}
function text(x, y, str, size=20, color=paper, weight=400, align='start', family='Arial, sans-serif') {
  const clean = str.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
  return '<text x="'+x+'" y="'+y+'" font-size="'+size+'" text-anchor="'+align+'" fill="'+color+'" font-family="'+family+'" font-weight="'+weight+'">'+clean+'</text>';
}
function path(d, stroke, width=2, extra='') {
  return '<path d="'+d+'" stroke="'+stroke+'" stroke-width="'+width+'" fill="none" stroke-linecap="round" stroke-linejoin="round" '+extra+'/>';
}
function render(step, poster=false) {
  let s = '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="720" viewBox="0 0 1200 720" role="img">';
  s += '<title>Two Claude chats receive out-of-order replies from Grok through GBrain and Hermes.</title>';
  s += rect(0,0,1200,720,navy);
  s += rect(44,34,11,11,mint,2) + rect(59,34,11,11,blue,2);
  s += text(84,46,'BRAIN MESSAGES   /   GBrain',18,muted,700);
  s += text(1154,46,'OFFLINE SIMULATION',16,muted,700,'end');
  s += text(43,100,'Two chats. Replies in reverse order.',44,paper,700);
  const names = ['Claude A', 'Claude B', 'GBrain + Hermes', 'Grok Bot'];
  lanes.forEach((x,i) => {
    const color = [blue,mint,paper,paper][i];
    const w = i === 2 ? 262 : 196;
    s += path('M'+x+' 187V622',line,1.8,'stroke-dasharray="4 7"');
    s += rect(x-w/2,135,w,52,'#1B2A38',12,line);
    s += text(x,169,names[i],23,color,700,'middle');
  });
  for (let i=0;i<step;i++) {
    const y=219+i*43;
    const active = !poster && step === i+1;
    if (i===4) {
      s+=path('M44 '+y+'H1156',line,1);
      s+=rect(378,y-17,444,34,navy);
      s+=text(600,y+6,'Both routes verified  /  journal reopened',18,muted,600,'middle');
      continue;
    }
    const [a,b,label,color] = arrows[i], dir=Math.sign(b-a);
    const x=lanes[a], end=lanes[b]-dir*6, cx=(x+end)/2;
    const w = label.length*11.7+35;
    s+=path('M'+x+' '+y+'H'+end,color,active?3.7:2.2);
    s+=path('M'+(end-dir*10)+' '+(y-7)+'L'+end+' '+y+'L'+(end-dir*10)+' '+(y+7),color,2.6);
    s+='<circle cx="'+x+'" cy="'+y+'" r="4.3" fill="'+color+'"/>';
    s+=rect(cx-w/2,y-15,w,30,active?color:navy,8);
    s+=text(cx,y+6,label,18,active?navy:color,700,'middle','Menlo, monospace');
    if(i===9) s+=text(690,y+6,'ignored',18,gold,600,'end');
  }
  s+=path('M44 641H1156',line,1.3);
  if(poster || step===10) {
    s+=text(44,687,'2 requests',23,paper,700);
    s+=text(290,687,'2 replies to the original chats',23,mint,700);
    s+=text(1156,687,'0 duplicate follow-ups',23,paper,700,'end');
  } else {
    s+=text(45,686,String(step).padStart(2,'0')+' / 10',19,mint,700);
    s+=text(168,686,caption[step-1],22,paper,600);
  }
  return s+'</svg>\n';
}

const temp = mkdtempSync(join(tmpdir(), 'brain-demo-'));
try {
  function raster(svg, file) {
    exec('rsvg-convert', ['-o',file], {input:svg});
  }
  const cover = render(10,true);
  writeFileSync(join(out,'routes.svg'),cover);
  raster(cover,join(out,'routes.png'));
  for (let i=1;i<=10;i++) raster(render(i),join(temp,'step-'+i+'.png'));
  for (let i=11;i<=13;i++) raster(cover,join(temp,'step-'+i+'.png'));
  exec('ffmpeg',['-hide_banner','-loglevel','error','-y','-framerate','2/3','-start_number','1',
    '-i',join(temp,'step-%d.png'),'-filter_complex',
    '[0:v]split[a][b];[a]palettegen=stats_mode=full[p];[b][p]paletteuse=dither=none:diff_mode=rectangle',
    '-loop','0',join(out,'routes.gif')]);
} finally {
  rmSync(temp,{recursive:true,force:true});
}
