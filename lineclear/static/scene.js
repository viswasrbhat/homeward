// The railway line at the top of a page. It is a live picture of what waits:
// every request is a train, the siding is where the rules send refusals, and
// the signal only moves when a person approves.

import { calm, wait } from "./ui.js";

const MAIN = 286; // rail height on the main line, in scene units
const START = -20; // just out of sight on the left
const STOP = 982; // where the first train waits, just before the signal
const GAP = 232;
const LEAST = 262; // the signal and the rails need this much height
const SIDING = [[-20, 0], [452, 0], [546, 40], [776, 40]];

const stars = () => {
  let seed = 7;
  const next = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  return Array.from({ length: 126 }, (_, i) => {
    const r = next() < 0.12 ? 1.5 : 0.8;
    return `<circle cx="${(next() * 2600).toFixed()}" cy="${(next() * 150).toFixed()}" r="${r}" opacity="${(0.25 + next() * 0.6).toFixed(2)}"${i % 9 === 0 ? ' class="twinkle"' : ""}/>`;
  }).join("");
};

const sleepers = (from, to, y) =>
  Array.from({ length: Math.floor((to - from) / 15) }, (_, i) => `<rect x="${from + i * 15}" y="${y + 3}" width="8" height="4" rx="1"/>`).join("");

const pine = (x, y, s) =>
  `<path transform="translate(${x} ${y}) scale(${s})" d="M0 0V-6H-11L-4 -18H-9L-3 -29H-7L0 -44L7 -29H3L9 -18H4L11 -6H0"/>`;

const SVG = `
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1440 360" preserveAspectRatio="xMidYMax slice" aria-hidden="true" focusable="false">
  <defs>
    <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#0d1738"/><stop offset=".17" stop-color="#1c2d62"/>
      <stop offset=".31" stop-color="#4a5290"/><stop offset=".42" stop-color="#a9738c"/><stop offset=".52" stop-color="#f3a66d"/><stop offset=".62" stop-color="#ffcf8a"/>
    </linearGradient>
    <linearGradient id="ground" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1a2342"/><stop offset="1" stop-color="#0a0f22"/></linearGradient>
    <linearGradient id="mist" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffcf9c" stop-opacity="0"/><stop offset="1" stop-color="#ffcf9c" stop-opacity=".34"/></linearGradient>
    <linearGradient id="beam" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff0c2" stop-opacity=".75"/><stop offset="1" stop-color="#fff0c2" stop-opacity="0"/></linearGradient>
    <radialGradient id="warm"><stop offset="0" stop-color="#ffdf9a" stop-opacity=".8"/><stop offset=".3" stop-color="#ffdf9a" stop-opacity=".32"/><stop offset=".65" stop-color="#ffdf9a" stop-opacity=".07"/><stop offset="1" stop-color="#ffdf9a" stop-opacity="0"/></radialGradient>
    <radialGradient id="stop"><stop offset="0" stop-color="#ff4a3a" stop-opacity=".9"/><stop offset=".35" stop-color="#ff4a3a" stop-opacity=".32"/><stop offset="1" stop-color="#ff4a3a" stop-opacity="0"/></radialGradient>
    <radialGradient id="go"><stop offset="0" stop-color="#3dff9b" stop-opacity=".95"/><stop offset=".35" stop-color="#22d67b" stop-opacity=".36"/><stop offset="1" stop-color="#22d67b" stop-opacity="0"/></radialGradient>
    <radialGradient id="moonlight"><stop offset="0" stop-color="#fff4d6" stop-opacity=".55"/><stop offset=".3" stop-color="#fff4d6" stop-opacity=".2"/><stop offset=".62" stop-color="#fff4d6" stop-opacity=".05"/><stop offset="1" stop-color="#fff4d6" stop-opacity="0"/></radialGradient>
    <clipPath id="until-tunnel"><rect x="-400" y="0" width="1741" height="360"/></clipPath>
    <symbol id="wheel" viewBox="-11 -11 22 22" overflow="visible">
      <circle r="10" fill="#0b1126"/><circle r="8.4" fill="none" stroke="#c7d1ec" stroke-width="1.6"/>
      <path d="M0 -8V8M-8 0H8M-5.6 -5.6L5.6 5.6M-5.6 5.6L5.6 -5.6" stroke="#8d9bc4" stroke-width="1"/><circle r="2.2" fill="#ffc527"/>
    </symbol>
  </defs>

  <rect width="2600" height="360" fill="url(#sky)"/>
  <g fill="#fff">${stars()}</g>
  <g id="moon"><circle cx="742" cy="86" r="110" fill="url(#moonlight)"/><circle cx="742" cy="86" r="19" fill="#fff3d3"/>
  <g fill="#e9d6ac" opacity=".55"><circle cx="736" cy="80" r="4"/><circle cx="748" cy="92" r="3"/><circle cx="747" cy="79" r="1.8"/></g></g>

  <path d="M0 214C90 176 160 160 240 178S380 140 470 128 610 168 700 172 840 120 940 112 1090 158 1180 160 1340 120 1440 132 1660 170 1800 160 2100 116 2260 122 2500 150 2600 144V300H0Z" fill="#5a4f83"/>
  <path d="M0 238C120 204 200 222 300 212S470 172 580 184 740 230 860 220 1040 172 1150 186 1330 186 1440 172 1700 196 1860 200 2160 170 2320 176 2520 196 2600 190V300H0Z" fill="#37386f"/>
  <rect y="150" width="2600" height="136" fill="url(#mist)"/>
  <path d="M0 262C160 238 260 258 400 249S640 244 780 255 1080 238 1200 242 1380 234 1440 238 1760 254 1920 248 2240 240 2400 250 2560 244 2600 246V300H0Z" fill="#1c2751"/>
  <g fill="none" stroke="#3a497f" stroke-width="1" opacity=".55">
    <path d="M0 268C160 245 260 264 400 256S640 251 780 262 1080 246 1200 250 1380 243 1440 246"/>
    <path d="M0 275C160 254 260 271 400 264S640 260 780 270 1080 256 1200 259"/>
  </g>
  <g fill="#111a38">${[[392, 286, 1.15], [416, 286, 0.85], [596, 286, 0.95], [618, 286, 1.3], [640, 286, 0.8], [838, 286, 1.05], [860, 286, 0.75], [2060, 286, 1.2], [2086, 286, 0.85], [2330, 286, 1]].map((p) => pine(...p)).join("")}</g>

  <g stroke="#0e1631" stroke-width="3" fill="none"><path d="M500 286V138M740 286V138M940 286V138"/><path d="M488 146H512M491 156H509M728 146H752M731 156H749M928 146H952M931 156H949" stroke-width="2"/></g>
  <g stroke="#0e1631" stroke-width="1" fill="none" opacity=".75"><path d="M250 150Q380 168 490 145T730 145 930 145 1190 150"/><path d="M250 160Q380 178 493 155T733 155 933 155 1190 160"/></g>

  <!-- tunnel -->
  <path d="M1196 286C1216 250 1246 176 1322 152S1424 148 1440 154 1580 168 1660 196 1830 286 1960 286Z" fill="#131c3e"/>
  <g fill="#0c1430">${[[1252, 206, 0.9], [1276, 184, 1.1], [1404, 152, 1.1], [1428, 154, 0.8], [1562, 176, 1], [1588, 182, 0.75], [1742, 236, 0.95]].map((p) => pine(...p)).join("")}</g>
  <path d="M1290 286V236A50 50 0 0 1 1390 236V286Z" fill="#8b93b3"/>
  <path d="M1304 286V237A36 36 0 0 1 1376 237V286Z" fill="#050915"/>
  <path d="M1290 262H1304M1376 262H1390M1291 240H1304M1376 240H1389M1301 212L1312 221M1379 212L1368 221M1322 194L1328 206M1358 194L1352 206M1340 188V201" stroke="#5b6388" stroke-width="1.5"/>

  <!-- platform at the left -->
  <path d="M0 266H352L364 286H0Z" fill="#39456f"/><path d="M0 266H352" stroke="#aab6db" stroke-width="2"/><path d="M0 271H354" stroke="#ffc527" stroke-width="2.5"/>
  <g><circle cx="324" cy="182" r="64" fill="url(#warm)"/><path d="M334 266V186M334 186Q334 176 324 176" stroke="#0e1631" stroke-width="3.5" fill="none"/><path d="M316 178H332L329 171H319Z" fill="#0e1631"/><circle cx="324" cy="180" r="3.6" fill="#ffe9b0"/></g>

  <!-- main line -->
  <rect y="286" width="2600" height="74" fill="url(#ground)"/>
  <g fill="#3b4467">${sleepers(0, 1304, MAIN)}</g>
  <path d="M0 287H1306" stroke="#c9d3f2" stroke-width="2.4"/>

  <!-- siding, closed by a buffer stop -->
  <path d="M452 287C486 287 512 327 546 327H800" stroke="#7f8bb5" stroke-width="2.4" fill="none"/>
  <g fill="#2e3658">${sleepers(548, 800, 326)}</g>

  <!-- signal cabin -->
  <g>
    <rect x="1086" y="226" width="112" height="60" fill="#5a3340"/><path d="M1086 236H1198M1086 246H1198M1086 256H1198M1086 266H1198M1086 276H1198" stroke="#432430" stroke-width="1"/>
    <rect x="1130" y="246" width="22" height="40" fill="#2a1822"/>
    <circle cx="1142" cy="198" r="86" fill="url(#warm)" opacity=".5"/>
    <rect x="1078" y="172" width="128" height="56" fill="#efe6d2"/><rect x="1084" y="178" width="116" height="38" fill="#ffd888"/>
    <g id="person" fill="#33203a"><circle cx="1152" cy="191" r="6.4"/><path d="M1141 216V206C1141 200 1146 198 1152 198S1163 200 1163 206V216Z"/><path id="arm" d="M1145 203L1126 204" stroke="#33203a" stroke-width="4" stroke-linecap="round"/></g>
    <g stroke="#33203a" stroke-width="2.6" stroke-linecap="round"><path d="M1094 216L1098 199"/><path d="M1104 216L1108 199"/><path id="lever" d="M1124 218L1124 200"/></g>
    <path d="M1113 178V216M1171 178V216M1084 197H1200" stroke="#efe6d2" stroke-width="2.4" opacity=".85"/>
    <path d="M1068 172L1084 154H1200L1216 172Z" fill="#232c52"/><rect x="1174" y="140" width="9" height="16" fill="#432430"/>
    <path d="M1206 228L1226 286M1212 246H1220M1217 262H1226" stroke="#0e1631" stroke-width="2.5"/>
  </g>

  <g clip-path="url(#until-tunnel)"><g id="line"></g></g>

  <!-- the signal -->
  <g>
    <circle cx="1022" cy="288" r="46" fill="url(#stop)" class="lamp red" opacity=".35"/><circle cx="1022" cy="288" r="46" fill="url(#go)" class="lamp green" opacity=".35"/>
    <path d="M1020 288L1021.500 104H1026.500L1028 288Z" fill="#f4efe2"/><path d="M1018 288H1030V280H1018Z" fill="#0e1631"/>
    <path d="M1024 104L1020 98H1028ZM1024 98V90" stroke="#f4efe2" stroke-width="2" fill="#f4efe2"/>
    <path d="M1034 288V118M1042 288V118M1034 130H1042M1034 146H1042M1034 162H1042M1034 178H1042M1034 194H1042M1034 210H1042M1034 226H1042M1034 242H1042M1034 258H1042M1034 274H1042" stroke="#7a85ad" stroke-width="1.4"/>
    <circle cx="1040" cy="118" r="42" fill="url(#stop)" class="lamp red"/><circle cx="1040" cy="118" r="42" fill="url(#go)" class="lamp green"/>
    <g id="semaphore">
      <rect x="954" y="110" width="66" height="15" rx="1.500" fill="#e8372c"/><rect x="966" y="110" width="9" height="15" fill="#fff"/>
      <path d="M1018 112H1036Q1048 112 1048 122T1036 132L1018 124Z" fill="#101830"/>
    </g>
    <circle cx="1040" cy="118" r="5.500" fill="#ff5a48" class="lamp red"/><circle cx="1040" cy="118" r="5.500" fill="#4dffa6" class="lamp green"/>
    <circle cx="1024" cy="117.500" r="4" fill="#101830"/>
  </g>

  <g id="siding"></g>
  <g>
    <path d="M808 330V304M824 330V304M800 330H832" stroke="#8b93b3" stroke-width="4"/><rect x="796" y="302" width="10" height="17" rx="1" fill="#e8372c"/><path d="M806 306H828M806 314H828" stroke="#8b93b3" stroke-width="3"/>
    <circle cx="816" cy="296" r="20" fill="url(#stop)"/><circle cx="816" cy="297" r="4" fill="#ff5a48"/>
  </g>
</svg>`;

const TRAIN = `
  <path class="beam" d="M-6 -52L190 -78V6H60L-6 -44Z" fill="url(#beam)"/>
  <g class="smoke" fill="#e6e9f7"><circle cx="-25" cy="-70" r="6"/><circle cx="-25" cy="-70" r="8"/><circle cx="-25" cy="-70" r="7"/></g>
  <g class="coach">
    <rect x="-214" y="-46" width="86" height="34" rx="3" fill="#f6ecd3"/><rect x="-214" y="-24" width="86" height="12" class="paint"/>
    <path d="M-218 -46Q-171 -58 -124 -46Z" class="paint-dark"/><rect x="-216" y="-13" width="90" height="4" fill="#0b1126"/>
    <text x="-171" y="-29" text-anchor="middle" class="load"></text>
  </g>
  <path d="M-128 -12H-116" stroke="#0b1126" stroke-width="4"/>
  <g class="engine">
    <rect x="-112" y="-54" width="34" height="42" rx="2" class="paint"/><rect x="-106" y="-47" width="20" height="15" rx="2" fill="#ffd888"/><path d="M-118 -54H-72" class="line-dark" stroke-width="6" stroke-linecap="round"/>
    <rect x="-80" y="-40" width="62" height="24" rx="4" class="paint-light"/><path d="M-78 -36H-20" class="line-shine" stroke-width="2" stroke-linecap="round" opacity=".7"/><path d="M-60 -40V-16M-42 -40V-16" stroke="#ffc527" stroke-width="2.200"/>
    <rect x="-20" y="-42" width="15" height="28" rx="3" fill="#16223f"/><path d="M-32 -40V-55H-35V-60H-15V-55H-18V-40Z" fill="#16223f"/><path d="M-56 -40Q-56 -50 -49 -50T-42 -40Z" fill="#ffc527"/>
    <circle cx="-5" cy="-48" r="8" fill="url(#warm)"/><circle cx="-6" cy="-48" r="3.400" fill="#fff6d8"/>
    <rect x="-114" y="-16" width="112" height="5" fill="#0b1126"/><path d="M-2 -13H4V-4H-8Z" fill="#e8372c"/>
  </g>
  ${[-200, -142, -98, -72, -46].map((x) => `<g transform="translate(${x} -9)"><g class="wheel"><use href="#wheel" x="-10" y="-10" width="20" height="20"/></g></g>`).join("")}
  <g transform="translate(-17 -6.500)"><g class="wheel"><use href="#wheel" x="-6.500" y="-6.500" width="13" height="13"/></g></g>
  <path class="rod" d="M-98 -9H-46" stroke="#dfe6fb" stroke-width="2.600" stroke-linecap="round"/>`;

export function mountScene(host) {
  host.append(document.importNode(new DOMParser().parseFromString(SVG, "image/svg+xml").documentElement, true));
  const $ = (q) => host.querySelector(q);

  // Always keep the signal and the cabin in the picture. app.css works out the same scale as --u.
  const svg = $("svg");
  new ResizeObserver(() => {
    if (!host.clientHeight) return; // out of sight
    const w = (host.clientWidth / host.clientHeight) * 360;
    const high = Math.min(360, Math.max(LEAST, (1440 / w) * 360)); // a wide, short window shows less sky, and more to the right
    const below = Math.min(24, 360 - high); // take a little of that from the ground
    $("#moon").style.transform = `translateY(${Math.min(360 - high - below, 62)}px)`;
    svg.setAttribute("viewBox", w >= 1440 ? `0 ${360 - high - below} ${(w * high) / 360} ${high}` : `${Math.max((1440 - w) / 2, 1216 - w)} 0 ${w} 360`);
    host.style.setProperty("--below", below);
  }).observe(host);
  const line = $("#line"), siding = $("#siding"), semaphore = $("#semaphore"), lever = $("#lever"), arm = $("#arm");
  const trains = new Map(); // key -> { el, x }
  let latest = 0;

  const make = (layer, label, tone) => {
    const el = document.createElementNS("http://www.w3.org/2000/svg", "g");
    el.setAttribute("class", `train ${tone}`);
    const doc = new DOMParser().parseFromString(`<svg xmlns="http://www.w3.org/2000/svg">${TRAIN}</svg>`, "image/svg+xml");
    el.append(...[...doc.documentElement.childNodes].map((n) => document.importNode(n, true)));
    el.querySelector(".load").textContent = label;
    layer.prepend(el); // trains ahead are drawn over the headlight behind them
    return el;
  };
  const place = (el, x, y = 0) => { el.style.transform = `translate(${x}px, ${MAIN + y}px)`; };

  async function drive(el, points, ms, easing) {
    const at = ([x, y]) => `translate(${x}px, ${MAIN + y}px)`;
    const end = points.at(-1);
    if (calm.matches || document.hidden) return place(el, ...end);
    let far = 0;
    const steps = points.map((p, i) => (far += i ? Math.hypot(p[0] - points[i - 1][0], p[1] - points[i - 1][1]) : 0));
    el.classList.add("moving");
    el.classList.toggle("reverse", end[0] < points[0][0]);
    const motion = (el.motion = el.animate(points.map((p, i) => ({ transform: at(p), offset: steps[i] / far })), { duration: ms, easing }));
    place(el, ...end);
    await motion.finished.catch(() => {});
    if (el.motion === motion) el.classList.remove("moving", "reverse"); // unless it has been sent on already
  }

  const onLine = () => [...trains.values()].filter((t) => !t.leaving);
  const drop = (key) => { trains.get(key).el.remove(); trains.delete(key); };

  // Trains waiting for a person, first in line nearest the signal.
  async function setWaiting(items, instant = false) {
    const mine = ++latest, line3 = items.slice(0, 3); // a fourth would stand behind the board
    const now = line3.map((item) => trains.get(item.key)?.x ?? START);

    // Trains cannot pass each other, so a change of order is a short fade.
    const passing = now.some((x, i) => i && x > now[i - 1]);
    if (passing) {
      onLine().forEach((t) => t.el.classList.add("gone"));
      if (!calm.matches && !document.hidden) await wait(260);
      if (mine !== latest) return; // the line has changed again meanwhile
    }
    for (const [key, t] of trains) if (!t.leaving && !line3.some((item) => item.key === key)) drop(key);
    line3.forEach((item, i) => {
      const x = STOP - i * GAP;
      let t = trains.get(item.key);
      if (t?.leaving) return;
      if (!t) {
        t = { el: make(line, item.label, item.tone), x: instant || passing ? x : START };
        trains.set(item.key, t);
        place(t.el, t.x);
      }
      if (passing) {
        t.el.motion?.cancel();
        line.prepend(t.el);
        place(t.el, (t.x = x));
      }
      t.el.classList.remove("gone");
      if (t.x !== x) { const from = t.x; t.x = x; drive(t.el, [[from, 0], [x, 0]], 900 + Math.abs(x - from) * 2.5, "cubic-bezier(.35,0,.2,1)"); }
    });
  }

  function pull(amount) { // 0 = stop, 1 = clear
    host.style.setProperty("--clear", amount);
    semaphore.style.transform = `rotate(${-44 * amount}deg)`;
    lever.style.transform = `rotate(${-34 * amount}deg)`;
    arm.style.transform = `rotate(${6 * amount}deg)`;
  }

  async function leave(key, forward) {
    const t = trains.get(key);
    if (!t || t.leaving) return;
    t.leaving = true;
    if (onLine().some((other) => (forward ? other.x > t.x : other.x < t.x))) { t.el.classList.add("gone"); await wait(260); pull(0); } // others are in its way
    else if (forward) { pull(1); await drive(t.el, [[t.x, 0], [1610, 0]], 3000, "cubic-bezier(.5,0,.8,.7)"); pull(0); }
    else await drive(t.el, [[t.x, 0], [START, 0]], 3200, "cubic-bezier(.45,0,.3,1)");
    drop(key);
  }

  // The rules said no: the train is sent into the siding and stops at the buffers.
  async function refuse(label) {
    const el = make(siding, label, "no");
    place(el, ...SIDING[0]);
    await drive(el, SIDING, 3000, "cubic-bezier(.35,0,.25,1)");
    await wait(4200);
    el.classList.add("gone");
    setTimeout(() => el.remove(), 700);
  }

  const hold = (on) => host.classList.toggle("holding", on); // while held, the arm follows the finger

  pull(0);
  return { setWaiting, pull, hold, leave, refuse };
}
