// Shared by every page of both sites.

export const $ = (q, root = document) => root.querySelector(q);
export const $$ = (q, root = document) => [...root.querySelectorAll(q)];
export const wait = (ms) => new Promise((r) => setTimeout(r, ms));

export const calm = matchMedia("(prefers-reduced-motion: reduce)");
export const glide = () => (calm.matches ? "auto" : "smooth");

const inr = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
export const rupees = (n) => inr.format(n);

export function el(tag, props = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (k in node && !k.startsWith("aria")) node[k] = v;
    else node.setAttribute(k, v === true ? "" : v);
  }
  node.append(...real(kids));
  return node;
}

// Parts may be nested, or left out with a condition.
const real = (kids) => kids.flat(3).filter((k) => k !== null && k !== undefined && k !== false && k !== "");
export const fill = (node, ...kids) => node.replaceChildren(...real(kids));

const line = (d, width = 2) => `<path d="${d}" fill="none" stroke="currentColor" stroke-width="${width}" stroke-linecap="round" stroke-linejoin="round"/>`;
const SHAPES = {
  tick: '<circle cx="12" cy="12" r="11" fill="#0b8a4b"/><path d="M7 12.500l3.500 3.500L17 8.500" fill="none" stroke="#fff" stroke-width="2.600" stroke-linecap="round" stroke-linejoin="round"/>',
  cross: '<circle cx="12" cy="12" r="11" fill="#cf2a20"/><path d="M8 8l8 8M16 8l-8 8" fill="none" stroke="#fff" stroke-width="2.600" stroke-linecap="round"/>',
  pass: line("M4 12.500l5 5L20 6.500", 3),
  send: line("M5 12h13M12 5l7 7-7 7", 2.4),
  camera: line("M4 8h3.500l1.700-2.500h5.600L16.500 8H20v11H4zM12 16.500a3.300 3.300 0 1 0 0-6.600a3.300 3.300 0 0 0 0 6.600z"),
  search: line("M10.500 4a6.500 6.500 0 1 1 0 13a6.500 6.500 0 0 1 0-13zM15.500 15.500L20.500 20.500", 2.6),
  menu: line("M4 6.500h16M4 12h16M4 17.500h16", 2.4),
  close: line("M6 6l12 12M18 6L6 18", 2.4),
  pin: line("M12 21c-4.500-5-6.500-8-6.500-11a6.500 6.500 0 0 1 13 0c0 3-2 6-6.500 11zM12 12.300a2.300 2.300 0 1 0 0-4.600a2.300 2.300 0 0 0 0 4.600z"),
  person: line("M12 11.500a4 4 0 1 0 0-8a4 4 0 0 0 0 8zM4.500 20.500c.6-4 3.500-6 7.500-6s6.900 2 7.500 6"),
  down: line("M6 9.500l6 6 6-6", 2.6),
  left: line("M15 5l-7 7 7 7", 2.6),
  right: line("M9 5l7 7-7 7", 2.6),
  plus: line("M12 5.500v13M5.500 12h13", 2.6),
  minus: line("M5.500 12h13", 2.6),
  bin: line("M5 7h14M10 7V4.500h4V7M7 7l.8 12.500h8.400L17 7M10.300 10.500v5.500M13.700 10.500v5.500", 1.9),
  filter: line("M4 7h9M17 7h3M4 17h3M11 17h9M15 9.500a2.500 2.500 0 1 0 0-5a2.500 2.500 0 0 0 0 5zM9 19.500a2.500 2.500 0 1 0 0-5a2.500 2.500 0 0 0 0 5z"),
  box: line("M4 8l8-4 8 4v8.500l-8 4-8-4zM4 8l8 4 8-4M12 12v8.500"),
  lock: line("M6 10.500h12v9.500H6zM8.500 10.500V8a3.500 3.500 0 0 1 7 0v2.500"),
  home: line("M4 11l8-7 8 7M6.500 9.500V20h11V9.500M10 20v-5.500h4V20"),
  out: line("M10 4H5v16h5M14.500 8l4 4-4 4M18 12H9.500"),
  chat: line("M4.500 5h15v11h-8l-4.500 4v-4H4.500z"),
  print: line("M7 9V4h10v5M7 17H4.500V9.500h15V17H17M7 14h10v6H7z"),
  star: '<path d="M12 2.500l2.900 6.100 6.700.900-4.900 4.600 1.200 6.600L12 17.500l-5.900 3.200 1.200-6.600L2.400 9.500l6.700-.900z" fill="currentColor"/>',
};

export function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("class", "icon");
  svg.innerHTML = SHAPES[name];
  return svg;
}

// ---------- talking to the server

export async function api(path, body, method = "POST") {
  const options = body === undefined ? {} : body instanceof Blob ? { method, headers: { "content-type": body.type }, body } : { method, headers: { "content-type": "application/json" }, body: JSON.stringify(body) };
  const reply = await fetch(path, options).catch(() => { throw new Error("No connection. Try again."); });
  if (reply.ok) return reply.status === 204 ? null : reply.json();
  if (reply.status === 401 && /^\/api\/(desk|demo)\//.test(path)) location.replace(`/desk/sign-in?next=${location.pathname}${location.hash}`); // and back to the same request
  const { detail, field } = await reply.json().catch(() => ({}));
  throw Object.assign(new Error(typeof detail === "string" ? detail : "That did not work. Try again."), { status: reply.status, field });
}

// Ask until the app has started, then hand over what the page should show.
export async function ready(path, say) {
  for (;;) {
    try {
      const state = await api(path);
      if (state.ready) return state;
      say(state.problem || "Starting…");
      await wait(700);
    } catch (error) {
      if (error.status === 401) {
        document.body.classList.add("signed-out"); // staff are on their way to the sign-in page
        await new Promise(() => {});
      }
      say(error.status === 503 ? "Starting…" : error.message);
      await wait(1500);
    }
  }
}

// Live updates. `caughtUp` runs when the line is back after a drop, because something may have been missed.
export function listen(url, handlers, caughtUp) {
  const stream = new EventSource(url);
  let first = true, late;
  const lost = (yes) => { clearTimeout(late); if (yes) late = setTimeout(() => $("#lost").hidden = false, 1200); else $("#lost").hidden = true; };
  stream.addEventListener("hello", () => { lost(false); if (!first) caughtUp(); first = false; });
  stream.addEventListener("error", () => { lost(true); if (stream.readyState === EventSource.CLOSED) setTimeout(caughtUp, 1500); });
  for (const [name, handle] of Object.entries(handlers)) stream.addEventListener(name, (e) => handle(JSON.parse(e.data)));
  return { url, close: () => { lost(false); stream.close(); }, get closed() { return stream.readyState === EventSource.CLOSED; } };
}

// How long ago something happened, by the server's clock. This computer's own may be wrong.
let skew = 0;
export const setClock = (now) => { skew = Date.parse(now) - Date.now(); };
export function ago(at) {
  const min = Math.max(0, Math.floor((Date.now() + skew - Date.parse(at)) / 60000));
  return min < 1 ? "Now" : min < 60 ? `${min} min` : min < 1440 ? `${Math.floor(min / 60)} h` : `${Math.floor(min / 1440)} d`;
}

let timer;
export function toast(text, action) { // action = [words, what it does]
  const box = $("#toast");
  box.replaceChildren(text, ...(action ? [el("button", { onclick: () => { box.classList.remove("on"); action[1](); } }, action[0])] : []));
  box.classList.add("on");
  clearTimeout(timer);
  timer = setTimeout(() => box.classList.remove("on"), action ? 6000 : 3600);
}

// ---------- photos

// Small enough to send quickly, also from a phone on a slow line.
export async function shrink(file, side = 1280) {
  const photo = await createImageBitmap(file).catch(() => null);
  if (!photo) return file; // the server says what is wrong with it
  const scale = Math.min(1, side / Math.max(photo.width, photo.height));
  const canvas = el("canvas", { width: Math.round(photo.width * scale), height: Math.round(photo.height * scale) });
  canvas.getContext("2d").drawImage(photo, 0, 0, canvas.width, canvas.height);
  return new Promise((done) => canvas.toBlob((small) => done(small ?? file), "image/jpeg", 0.85));
}

// Opens in full size in a new tab. Staff and customers each have their own address for it.
export function photo(id, alt) {
  const from = /^\/(desk|demo)/.test(location.pathname) ? "/api/desk/photos/" : "/api/photos/";
  return el("a", { className: "photo", href: from + id, target: "_blank", rel: "noopener", title: "See it in full size" }, el("img", { src: from + id, alt }));
}

// ---------- signing in

// Google's own button, where the shop has a Google client ID. Its script loads only then.
export function googleButton(client, host, done, text = "signin_with") {
  if (!client) return;
  host.classList.add("set-up"); // keeps the place free, so nothing jumps when the button appears
  const draw = () => {
    google.accounts.id.initialize({ client_id: client, callback: done, ux_mode: "popup" });
    google.accounts.id.renderButton(host, { theme: "outline", size: "large", text, width: Math.min(400, host.clientWidth || 320) }); // Google draws nothing wider than 400
  };
  if (window.google?.accounts) return draw();
  document.head.append(el("script", { src: "https://accounts.google.com/gsi/client", async: true, onload: draw }));
}

// ---------- words

// What a tool call did, in a few plain words.
export function stepName(tool, args, state) {
  if (tool.startsWith("create_")) {
    const what = tool.includes("refund") ? "Refund" : "Cancel";
    return `${what} ${args.order_id}${{ waiting: " needs approval", refused: " refused", person: " needs a person" }[state] ?? ""}`;
  }
  return { list_orders: "Orders", get_order: `Order ${args.order_id}`, search_policy: "Policy", search_past_answers: "Help pages",
    escalate: "Passed to a person" }[tool];
}
