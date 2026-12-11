const $=(s,r=document)=>r.querySelector(s);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const r2=n=>Math.round((n+Number.EPSILON)*100)/100;
const inr=n=>'₹'+Number(n).toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2});
const inr0=n=>'₹'+Math.round(n).toLocaleString('en-IN');
const cap=s=>s.charAt(0).toUpperCase()+s.slice(1);
const fmtDT=d=>d.toLocaleString('en-IN',{day:'2-digit',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit',hour12:true}).replace(/\b(am|pm)\b/,m=>m.toUpperCase());
const P={
 home:'<path d="M3 11l9-8 9 8v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z"/>',
 cart:'<circle cx="9" cy="20" r="1.5"/><circle cx="18" cy="20" r="1.5"/><path d="M2 3h3l2.7 12.4a1 1 0 0 0 1 .8h8.7a1 1 0 0 0 1-.8L20 7H6"/>',
 doc:'<path d="M6 2h8l5 5v15H6z"/><path d="M14 2v5h5M9 13h7M9 17h7M9 9h2"/>',
 boxes:'<path d="M3 8l9-5 9 5v8l-9 5-9-5z"/><path d="M3 8l9 5 9-5M12 13v8"/>',
 truck:'<path d="M2 6h12v10H2zM14 9h4l4 4v3h-8"/><circle cx="7" cy="18" r="2"/><circle cx="17" cy="18" r="2"/>',
 users:'<circle cx="9" cy="8" r="3.5"/><path d="M2 21c0-4 3-6.5 7-6.5s7 2.5 7 6.5"/><circle cx="17.5" cy="9" r="2.5"/><path d="M18 14.5c2.5.4 4 2.3 4 5.5"/>',
 user:'<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4.5 3.5-7 8-7s8 2.5 8 7"/>',
 chart:'<path d="M3 3v18h18"/><path d="M8 17v-5M13 17V8M18 17v-9"/>',
 spark:'<path d="M11 2l2.2 6.3L19 10l-5.8 1.7L11 18l-2.2-6.3L3 10l5.8-1.7zM19 15l.9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9z"/>',
 gear:'<circle cx="12" cy="12" r="3"/><circle cx="12" cy="12" r="8" stroke-dasharray="3.4 2.2"/>',
 power:'<path d="M12 3v9"/><path d="M6.3 6.8a8 8 0 1 0 11.4 0"/>',
 chev:'<path d="M9 6l6 6-6 6"/>',arrow:'<path d="M5 12h14M13 6l6 6-6 6"/>',
 cal:'<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
 pause:'<circle cx="12" cy="12" r="9"/><path d="M10 9v6M14 9v6"/>',
 ret:'<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/>',
 uplus:'<circle cx="9" cy="8" r="3.5"/><path d="M2 21c0-4 3-6.5 7-6.5s7 2.5 7 6.5M19 8v6M16 11h6"/>',
 tag:'<path d="M3 12V3h9l9 9-9 9z"/><circle cx="7.5" cy="7.5" r="1.3"/>',
 note:'<path d="M5 3h14v18H5z"/><path d="M9 8h6M9 12h6M9 16h3"/>',
 print:'<path d="M7 9V3h10v6M7 17H4v-7h16v7h-3M7 14h10v7H7z"/>',
 wa:'<path d="M3 21l1.6-4.6A9 9 0 1 1 8 19.5z"/><path d="M9 8.5c0 3.5 3 6.5 6.5 6.5l1-1.5-2-1-1 .8c-1-.5-2-1.5-2.5-2.5l.8-1-1-2z"/>',
 plus:'<path d="M12 5v14M5 12h14"/>',
 shield:'<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="M8.5 12l2.5 2.5 4.5-5"/>',
 bolt:'<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
 trash:'<path d="M4 7h16M9 7V4h6v3M6 7l1 14h10l1-14M10 11v6M14 11v6"/>',
 warn:'<path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18v.01"/>',
 info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.01"/>',
 cash:'<rect x="2" y="6" width="20" height="12" rx="2"/><circle cx="12" cy="12" r="3"/>',
 qr:'<rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/><path d="M14 14h3v3h-3zM20 14v7h-4M14 20v1"/>',
 card:'<rect x="2" y="5" width="20" height="14" rx="2"/><path d="M2 10h20M6 15h4"/>',
 wallet:'<path d="M3 7h16a2 2 0 0 1 2 2v10H5a2 2 0 0 1-2-2zM3 7l2-3h12M16 14h2"/>',
 dots:'<circle cx="5" cy="12" r="1.3"/><circle cx="12" cy="12" r="1.3"/><circle cx="19" cy="12" r="1.3"/>',
 check:'<path d="M5 12l5 5 9-10"/>',clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
 x:'<path d="M6 6l12 12M18 6L6 18"/>',heart:'<path d="M12 21s-8-5-8-11a4.5 4.5 0 0 1 8-2.5A4.5 4.5 0 0 1 20 10c0 6-8 11-8 11z"/>',
 pill:'<path d="M10.5 3.5a5 5 0 0 1 7 7l-7 7a5 5 0 0 1-7-7zM8 11l5 5"/>',
 flask:'<path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-9V3"/>',
 leaf:'<path d="M5 19c0-9 5-14 15-14 0 10-5 15-14 15M5 19c2-5 5-8 9-10"/>',
 lock:'<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
 list:'<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
};
const ic=(n,cls='')=>`<svg class="ico ${cls}" viewBox="0 0 24 24" aria-hidden="true">${P[n]||''}</svg>`;

/* ---------- illustrations (original, drawn in SVG) ---------- */
const capsule=(a,b,w=80,rot=0,sty='')=>`<svg viewBox="0 0 80 32" width="${w}" height="${w*.4}" style="transform:rotate(${rot}deg);${sty}" aria-hidden="true"><rect width="80" height="32" rx="16" fill="${a}"/><path d="M40 0h24a16 16 0 0 1 0 32H40z" fill="${b}"/><rect x="9" y="5" width="46" height="5" rx="2.5" fill="#fff" opacity=".5"/></svg>`;
const tablet=(c='#fff',w=34,sty='')=>`<svg viewBox="0 0 40 40" width="${w}" height="${w}" style="${sty}" aria-hidden="true"><circle cx="20" cy="20" r="17" fill="${c}" stroke="#C9DAE5" stroke-width="1.5"/><path d="M7 20h26" stroke="#B5C9D8" stroke-width="2"/><ellipse cx="14" cy="12" rx="6" ry="3" fill="#fff" opacity=".6"/></svg>`;
const blister=(w=170)=>{let o='';for(let r=0;r<3;r++)for(let c=0;c<4;c++){const x=26+c*34,y=22+r*28;o+=(r+c)%2?`<rect x="${x-13}" y="${y-8}" width="26" height="16" rx="8" fill="#FFB98A"/><rect x="${x-13}" y="${y-8}" width="13" height="16" rx="8" fill="#F28B5A"/>`:`<circle cx="${x}" cy="${y}" r="11" fill="#fff" stroke="#BDD0DC"/><path d="M${x-8} ${y}h16" stroke="#BDD0DC"/>`;}
 return `<svg viewBox="0 0 160 100" width="${w}" aria-hidden="true"><rect x="2" y="2" width="156" height="96" rx="14" fill="#E4EDF3" stroke="#C3D3DE"/>${o}</svg>`};
function shelf(w,h,seed){let s=seed;const rnd=()=>(s=s*16807%2147483647)/2147483647;const cols=['#BFE3EE','#DDF3EC','#FFE2C2','#E3D4FF','#CFE6FF','#FFFFFF','#A8D8D0','#F8CFCF','#9CCFE0'];
 let o=`<svg viewBox="0 0 ${w} ${h}" width="100%" height="100%" preserveAspectRatio="xMidYMid slice" aria-hidden="true"><rect width="${w}" height="${h}" fill="#EEF7FA"/>`;const rows=4,rh=h/rows;
 for(let r=0;r<rows;r++){const base=(r+1)*rh-8;let x=6;while(x<w){const t=rnd(),c=cols[Math.floor(rnd()*cols.length)],bw=14+rnd()*26,bh=22+rnd()*(rh-40);
  if(t<.38)o+=`<rect x="${x}" y="${base-bh}" width="${bw}" height="${bh}" rx="3" fill="${c}"/><rect x="${x+3}" y="${base-bh*.6}" width="${bw-6}" height="${bh*.28}" fill="#fff" opacity=".75"/>`;
  else if(t<.72)o+=`<rect x="${x+bw*.3}" y="${base-bh}" width="${bw*.4}" height="${bh*.22}" rx="2" fill="#5C8FA3" opacity=".7"/><rect x="${x}" y="${base-bh*.8}" width="${bw}" height="${bh*.8}" rx="${bw/3}" fill="${c}"/><rect x="${x+2}" y="${base-bh*.5}" width="${bw-4}" height="${bh*.25}" fill="#fff" opacity=".7"/>`;
  else o+=`<rect x="${x}" y="${base-bh*.6}" width="${bw*1.1}" height="${bh*.6}" rx="2" fill="${c}"/><rect x="${x}" y="${base-bh*.6}" width="${bw*1.1}" height="${bh*.14}" fill="#2E8FA3" opacity=".5"/>`;
  x+=bw+4+rnd()*8}
  o+=`<rect x="0" y="${base}" width="${w}" height="8" fill="#FFFFFF"/><rect x="0" y="${base+7}" width="${w}" height="2" fill="#C9DCE6"/>`}
 return o+'</svg>'}
let _lg=0;const logo=(s=46)=>{const g='lg'+(++_lg);return `<svg viewBox="0 0 64 64" width="${s}" height="${s}" aria-hidden="true"><defs><linearGradient id="${g}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#16A7C9"/><stop offset="1" stop-color="#1FB58A"/></linearGradient></defs><path d="M24 4h16a4 4 0 0 1 4 4v12h12a4 4 0 0 1 4 4v16a4 4 0 0 1-4 4H44v12a4 4 0 0 1-4 4H24a4 4 0 0 1-4-4V44H8a4 4 0 0 1-4-4V24a4 4 0 0 1 4-4h12V8a4 4 0 0 1 4-4z" fill="url(#${g})"/><path d="M14 46c4-12 12-20 28-24-4 6-3 11-9 15-5 3-11 3-19 9z" fill="#fff" opacity=".92"/></svg>`};
const pharmacist=()=>`<svg viewBox="0 0 230 310" aria-hidden="true"><path d="M18 310V240q0-48 52-60h90q52 12 52 60v70z" fill="#fff" stroke="#D3E3EC" stroke-width="2"/><path d="M92 180l18 56 18-56z" fill="#1FA3A8"/><path d="M92 180l-22 8 22 52M128 180l22 8-22 52" fill="none" stroke="#D3E3EC" stroke-width="2"/><rect x="102" y="150" width="26" height="34" rx="12" fill="#E6AE88"/><ellipse cx="115" cy="104" rx="42" ry="50" fill="#EDB993"/><path d="M71 98c-4-52 30-66 52-64 30 2 50 22 46 62-8-30-28-38-48-38-22 0-42 8-50 40z" fill="#2B1D1A"/><ellipse cx="170" cy="120" rx="12" ry="34" fill="#2B1D1A"/><ellipse cx="99" cy="106" rx="4" ry="5.5" fill="#2B1D1A"/><ellipse cx="131" cy="106" rx="4" ry="5.5" fill="#2B1D1A"/><path d="M92 94q7-6 14-2M124 92q7-4 14 2" stroke="#2B1D1A" stroke-width="3" fill="none" stroke-linecap="round"/><path d="M100 126q15 14 30 0" stroke="#B5524B" stroke-width="3.5" fill="#fff" stroke-linejoin="round"/><circle cx="90" cy="120" r="6" fill="#F1A08E" opacity=".5"/><circle cx="140" cy="120" r="6" fill="#F1A08E" opacity=".5"/><path d="M34 292Q46 214 160 232" stroke="#D3E3EC" stroke-width="34" stroke-linecap="round" fill="none"/><path d="M34 292Q46 214 160 232" stroke="#fff" stroke-width="30" stroke-linecap="round" fill="none"/><path d="M196 292Q184 214 70 232" stroke="#D3E3EC" stroke-width="34" stroke-linecap="round" fill="none"/><path d="M196 292Q184 214 70 232" stroke="#fff" stroke-width="30" stroke-linecap="round" fill="none"/><ellipse cx="160" cy="232" rx="10" ry="12" fill="#EDB993"/><ellipse cx="70" cy="232" rx="10" ry="12" fill="#EDB993"/><rect x="54" y="190" width="28" height="10" rx="3" fill="#1FA3A8"/></svg>`;
const robot=()=>`<svg viewBox="0 0 150 170" width="140" aria-hidden="true"><path d="M75 8v18" stroke="#6BC3CF" stroke-width="4" stroke-linecap="round"/><circle cx="75" cy="8" r="6" fill="#2EC4B6"/><rect x="25" y="26" width="100" height="72" rx="30" fill="#fff" stroke="#CFE3EC" stroke-width="2"/><rect x="36" y="42" width="78" height="40" rx="20" fill="#1B3A57"/><ellipse cx="58" cy="62" rx="9" ry="8" fill="none" stroke="#5DE6E6" stroke-width="4"/><ellipse cx="92" cy="62" rx="9" ry="8" fill="none" stroke="#5DE6E6" stroke-width="4"/><circle cx="19" cy="62" r="11" fill="#2FA5C7"/><circle cx="131" cy="62" r="11" fill="#2FA5C7"/><rect x="42" y="102" width="66" height="60" rx="24" fill="#fff" stroke="#CFE3EC" stroke-width="2"/><circle cx="75" cy="132" r="16" fill="#1FB58A"/><path d="M75 124v16M67 132h16" stroke="#fff" stroke-width="4" stroke-linecap="round"/><path d="M110 118q24-6 26-26" stroke="#CFE3EC" stroke-width="12" stroke-linecap="round" fill="none"/><path d="M110 118q24-6 26-26" stroke="#fff" stroke-width="9" stroke-linecap="round" fill="none"/></svg>`;
const swoosh=(w=250)=>`<svg viewBox="0 0 250 12" width="${w}" height="12" aria-hidden="true"><path d="M3 8C60 2 140 2 247 6" stroke="#1FB5A5" stroke-width="4" fill="none" stroke-linecap="round"/></svg>`;
const thumb=(cat,w=30)=>{const h=w*1.25;const m={
 tablets:`<rect x="3" y="4" width="26" height="32" rx="4" fill="#fff" stroke="#BCD2E0"/><path d="M3 24h26v8a4 4 0 0 1-4 4H7a4 4 0 0 1-4-4z" fill="#3E92E0"/><rect x="8" y="9" width="16" height="9" rx="2" fill="#DCEEFF"/><circle cx="22" cy="30" r="3" fill="#fff"/>`,
 capsules:`<rect x="3" y="4" width="26" height="32" rx="4" fill="#fff" stroke="#BCD2E0"/><rect x="3" y="24" width="26" height="12" rx="4" fill="#27A36F"/><g transform="rotate(-35 16 16)"><rect x="6" y="11" width="20" height="9" rx="4.5" fill="#F6C945"/><path d="M16 11h5a4.5 4.5 0 0 1 0 9h-5z" fill="#27A36F"/></g>`,
 syrups:`<rect x="12" y="2" width="9" height="6" rx="1.5" fill="#6B4A2F"/><rect x="11" y="8" width="11" height="4" fill="#D79A55"/><rect x="5" y="12" width="23" height="25" rx="6" fill="#E9A257"/><rect x="8" y="20" width="17" height="11" rx="2" fill="#fff"/><path d="M11 24h11M11 27h8" stroke="#E9A257" stroke-width="1.5"/>`,
 injections:`<rect x="9" y="3" width="15" height="6" rx="2" fill="#8E5CD6"/><rect x="10" y="9" width="13" height="26" rx="4" fill="#fff" stroke="#BCA6E5" stroke-width="1.5"/><rect x="10" y="20" width="13" height="15" rx="4" fill="#CDB6F3"/><path d="M13 15h7" stroke="#8E5CD6" stroke-width="1.5"/>`,
 otc:`<rect x="3" y="4" width="26" height="32" rx="4" fill="#fff" stroke="#BCD2E0"/><path d="M8 28c0-8 5-12 14-12 0 8-5 13-12 12z" fill="#27A36F"/><path d="M9 28c2-4 4-6 8-8" stroke="#fff" stroke-width="1.4" fill="none"/>`}[cat]||'';
 return `<svg viewBox="0 0 32 40" width="${w}" height="${h}" aria-hidden="true">${m}</svg>`};
const catIcon=c=>({
 all:`<svg viewBox="0 0 40 40" width="38" height="38"><rect x="5" y="5" width="13" height="13" rx="3" fill="#2F7FD1"/><rect x="22" y="5" width="13" height="13" rx="3" fill="#2F7FD1"/><rect x="5" y="22" width="13" height="13" rx="3" fill="#2F7FD1"/><rect x="22" y="22" width="13" height="13" rx="3" fill="#2F7FD1"/></svg>`,
 tablets:`<svg viewBox="0 0 40 40" width="38" height="38"><circle cx="15" cy="23" r="11" fill="#fff" stroke="#6FA8E0" stroke-width="2"/><path d="M7 23h16" stroke="#6FA8E0" stroke-width="2"/><circle cx="26" cy="14" r="9" fill="#4C9BE8"/><path d="M19 14h14" stroke="#fff" stroke-width="2"/></svg>`,
 capsules:`<svg viewBox="0 0 40 40" width="38" height="38"><g transform="rotate(-40 20 20)"><rect x="3" y="12" width="34" height="16" rx="8" fill="#F6C945"/><path d="M20 12h9a8 8 0 0 1 0 16h-9z" fill="#27A36F"/><rect x="7" y="15" width="16" height="3" rx="1.5" fill="#fff" opacity=".55"/></g></svg>`,
 syrups:`<svg viewBox="0 0 40 40" width="38" height="38"><rect x="15" y="3" width="10" height="6" rx="2" fill="#6B4A2F"/><rect x="14" y="9" width="12" height="4" fill="#D79A55"/><rect x="8" y="13" width="24" height="25" rx="6" fill="#E9A257"/><rect x="11" y="21" width="18" height="11" rx="2" fill="#fff"/><path d="M14 25h12M14 28h8" stroke="#E9A257" stroke-width="1.6"/></svg>`,
 injections:`<svg viewBox="0 0 40 40" width="38" height="38"><g transform="rotate(45 20 20)"><rect x="17" y="2" width="6" height="5" rx="1" fill="#8E5CD6"/><rect x="12" y="7" width="16" height="4" rx="2" fill="#8E5CD6"/><rect x="14" y="11" width="12" height="18" rx="2" fill="#fff" stroke="#8E5CD6" stroke-width="2"/><rect x="14" y="19" width="12" height="10" fill="#CDB6F3"/><path d="M20 29v9" stroke="#8E5CD6" stroke-width="2" stroke-linecap="round"/></g></svg>`,
 otc:`<svg viewBox="0 0 40 40" width="38" height="38"><path d="M20 36V18" stroke="#1B8A62" stroke-width="3" stroke-linecap="round"/><path d="M20 20C8 20 6 10 8 5c8 0 14 4 12 15z" fill="#27A36F"/><path d="M20 24c10 0 13-8 11-14-8 0-14 4-11 14z" fill="#5CC595"/></svg>`
}[c]);
function packArt(m){const c={tablets:['#3E92E0','#DCEEFF'],capsules:['#27A36F','#D5F2E7'],syrups:['#E9A257','#FFE5C9'],injections:['#8E5CD6','#E9DCFF'],otc:['#27A36F','#D8F3E8']}[m.cat];
 const nm=esc(m.short.length>13?m.short.slice(0,12)+'…':m.short);
 let extra='';
 if(m.cat==='tablets')extra=`<g transform="translate(112 88)">${tablet('#fff',34)}</g><g transform="translate(138 100)">${tablet('#F4F8FB',28)}</g>`;
 if(m.cat==='capsules')extra=`<g transform="translate(104 92) rotate(-18)">${capsule('#F6C945','#27A36F',58)}</g>`;
 if(m.cat==='syrups')return `<svg viewBox="0 0 200 150" aria-hidden="true"><ellipse cx="100" cy="140" rx="70" ry="7" fill="#17324D" opacity=".08"/><rect x="78" y="8" width="44" height="22" rx="5" fill="#6B4A2F"/><rect x="82" y="30" width="36" height="14" fill="#D79A55"/><rect x="58" y="44" width="84" height="94" rx="18" fill="#E9A257"/><rect x="66" y="66" width="68" height="52" rx="8" fill="#fff"/><text x="100" y="88" text-anchor="middle" font-size="11" font-weight="800" fill="#17324D" font-family="Plus Jakarta Sans,sans-serif">${nm}</text><text x="100" y="104" text-anchor="middle" font-size="9" fill="#566C83" font-family="Plus Jakarta Sans,sans-serif">${esc(m.str)}</text></svg>`;
 if(m.cat==='injections')return `<svg viewBox="0 0 200 150" aria-hidden="true"><ellipse cx="100" cy="140" rx="70" ry="7" fill="#17324D" opacity=".08"/><rect x="24" y="40" width="110" height="92" rx="8" fill="#fff" stroke="#CDB6F3" stroke-width="2"/><rect x="24" y="96" width="110" height="36" rx="8" fill="#8E5CD6"/><text x="79" y="70" text-anchor="middle" font-size="12" font-weight="800" fill="#17324D" font-family="Plus Jakarta Sans,sans-serif">${nm}</text><text x="79" y="86" text-anchor="middle" font-size="9" fill="#566C83" font-family="Plus Jakarta Sans,sans-serif">${esc(m.str)}</text><rect x="132" y="38" width="44" height="14" rx="4" fill="#CDB6F3"/><rect x="138" y="52" width="32" height="76" rx="10" fill="#fff" stroke="#8E5CD6" stroke-width="2"/><rect x="138" y="86" width="32" height="42" rx="10" fill="#E9DCFF"/><path d="M146 66h16" stroke="#8E5CD6" stroke-width="2"/></svg>`;
 return `<svg viewBox="0 0 200 150" aria-hidden="true"><ellipse cx="100" cy="142" rx="80" ry="7" fill="#17324D" opacity=".08"/><path d="M126 26l36 12v92l-36-8z" fill="${c[1]}" stroke="#BCD2E0"/><rect x="26" y="26" width="100" height="96" rx="6" fill="#fff" stroke="#BCD2E0"/><path d="M26 96c20-14 40 8 62-4 14-8 26-6 38-2v32H26z" fill="${c[0]}"/><path d="M26 104c24-12 44 6 64-4 14-6 24-4 36 0v22H26z" fill="#fff" opacity=".25"/><text x="76" y="54" text-anchor="middle" font-size="13" font-weight="800" fill="#17324D" font-family="Plus Jakarta Sans,sans-serif">${nm}</text><text x="76" y="70" text-anchor="middle" font-size="10.5" font-weight="700" fill="${c[0]}" font-family="Plus Jakarta Sans,sans-serif">${esc(m.str)}</text><rect x="46" y="76" width="60" height="4" rx="2" fill="${c[1]}"/>${extra}</svg>`}

