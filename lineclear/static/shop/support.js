// Help, one click away on every page. The icon at the side opens a chat; the shop stays behind it.

import { ideas, mountChat, stub } from "../chat.js";
import { mountScene } from "../scene.js";
import { $, api, calm, el, fill, icon, listen, rupees, wait } from "../ui.js";
import { on, session, signedIn, tell } from "./store.js";

// The station master, who also answers the bell.
const FACE = `<svg viewBox="0 0 64 64" aria-hidden="true"><circle cx="32" cy="32" r="32" fill="#ffc527"/>
  <g class="master"><path d="M12 64C12 52 20 47 32 47S52 52 52 64z" fill="#141a2e"/><path d="M27 47L32 55L37 47z" fill="#fff"/><path d="M32 51L30 58L32 62L34 58z" fill="#cf2a20"/>
  <path d="M19 27H45V35C45 43 39 48 32 48S19 43 19 35z" fill="#c98a5b"/><path d="M19 30C16 29 15 36 19 37M45 30C48 29 49 36 45 37" fill="#c98a5b" stroke="#b37547" stroke-width="1.200"/>
  <g class="eyes" fill="#17130a"><circle cx="26.500" cy="33.500" r="1.900"/><circle cx="37.500" cy="33.500" r="1.900"/></g>
  <path d="M32 39C28.500 37 24.500 38.500 23 42C26.500 43 30 42.500 32 41C34 42.500 37.500 43 41 42C39.500 38.500 35.500 37 32 39z" fill="#2a1c12"/>
  <g class="cap"><path d="M17 27C17 24 47 24 47 27L49 30C43 27 21 27 15 30z" fill="#0a0f22"/><path d="M18 26C15 17 22 12 32 12S49 17 46 26C38 23 26 23 18 26z" fill="#1c2d62"/><path d="M18.500 25.500C26 22.500 38 22.500 45.500 25.500L46 22.500C38 19.500 26 19.500 18 22.500z" fill="#cf2a20"/><circle cx="32" cy="18" r="3.200" fill="#ffc527"/></g></g></svg>`;

const s = { orders: [], requests: new Map(), said: false }; // what the chat knows about this customer
let open = false, wish = "", who = null, newest, chat, scene, stream, loading, hiding;
let root, button, dot, peek, panel, total, body, fresh;

const idOf = (me) => me?.email ?? "guest";

// What someone who is not signed in can ask. Everything about an order needs an account.
const GENERAL = ["How long do refunds take?", "What does delivery cost?", "How do I send an item back?", "Talk to a person"];
const signIn = () => {
  const here = /^\/(sign-|forgot)/.test(location.pathname) ? "/" : location.pathname + location.search;
  return el("a", { className: "btn", href: `/sign-in?next=${encodeURIComponent(here)}`, onclick: () => { if (innerWidth < 600) close(); } }, "Sign in");
};

export function startSupport() {
  root = $("#support");
  dot = el("i", { className: "help-dot", hidden: true });
  button = el("button", { className: "help", "aria-expanded": "false", "aria-controls": "help-panel", onclick: () => (open ? close() : openSupport()) });
  button.innerHTML = FACE;
  button.append(el("span", { className: "help-plate" }, "Support"), dot);
  peek = el("button", { className: "help-peek", hidden: true, onclick: () => openSupport() });
  total = el("p", { role: "status" });
  body = el("div", { className: "help-body" });
  fresh = el("button", { className: "quiet", onclick: async () => { await chat.fresh(); load(); } }, "New chat");
  panel = el("section", { className: "help-panel", id: "help-panel", role: "dialog", "aria-labelledby": "help-title", hidden: true, onkeydown: (e) => { if (e.key === "Escape") close(); } },
    el("div", { className: "help-line" }, el("div", { className: "scene" }), total),
    el("header", {}, el("h2", { id: "help-title" }, "How can we help?"), fresh, el("button", { className: "help-close", "aria-label": "Close support", onclick: close }, icon("close"))), body);
  root.append(panel, peek, button);
  who = idOf(session.me);
  on("me", changed);
  document.addEventListener("visibilitychange", () => { // a tab nobody is looking at gives its connection back
    if (document.hidden) { stream?.close(); stream = null; } else load();
  });
  load();
  if (new URL(location).searchParams.has("help")) openSupport();
}

function changed() { // someone signed in or out
  if (idOf(session.me) === who) return;
  who = idOf(session.me);
  stream?.close();
  stream = chat = newest = loading = null;
  Object.assign(s, { orders: [], requests: new Map(), said: false });
  notice(null);
  open ? openSupport(wish) : load();
}

// ---------- the panel

// `text` is put in the box, ready to send. The customer still sends it.
export function openSupport(text = "") {
  wish = text;
  notice(null);
  markRead();
  if (!open) {
    open = true;
    clearTimeout(hiding);
    panel.hidden = false;
    scene ??= mountScene($(".scene", panel));
    void panel.offsetWidth; // so it opens from its first position
    root.classList.add("open");
    button.setAttribute("aria-expanded", "true");
  }
  if (!chat) {
    const box = el("div", { className: "chat" });
    fill(body, box);
    fresh.hidden = true;
    chat = mountChat(box, session.me ? { base: "/api", photos: true, promise: "Answers are automated. A person approves every refund." } : {
      base: "/api", promise: "Answers are automated.", hint: "Ask a question…", signIn,
      door: () => el("div", { className: "stub help-door" }, el("p", {}, "Need help with an order?"), signIn()),
      sent: () => { if (!stream) load(); }, // the first question has started a chat, so replies can come in from now on
    });
    chat.say("One moment…");
    load();
  }
  if (wish) { chat.write(wish); wish = ""; }
  else if (matchMedia("(hover: hover)").matches) $("textarea", body).focus({ preventScroll: true });
}

function close() {
  open = false;
  root.classList.remove("open");
  button.setAttribute("aria-expanded", "false");
  button.focus({ preventScroll: true });
  hiding = setTimeout(() => { panel.hidden = true; }, calm.matches ? 0 : 180);
}

// ---------- what the server knows

const load = () => (loading ??= fetchAll().finally(() => { loading = null; }));

async function fetchAll() {
  if (document.hidden) return;
  const mine = who, state = await ask();
  if (!state || mine !== who) return;
  const member = Boolean(state.customer && !state.customer.guest);
  if (member !== Boolean(session.me)) return signedIn(await api("/api/me").catch(() => null)); // signed in or out in another tab
  const before = s.requests;
  Object.assign(s, { orders: state.orders, requests: new Map(state.requests.map((r) => [r.id, r])), said: state.messages.length > 0 });
  newest = state.messages.at(-1);
  const upTo = lastRead();
  if (open || upTo === null || newest?.role === "customer") markRead();
  else if (newest?.id > upTo) notice(newest); // it came while they were away
  chat?.draw(state.messages, starters(), tickets());
  fresh.hidden = !s.said;
  // Whatever was decided while the page was out of sight leaves the line now, so it is not missed.
  const decided = state.requests.filter((r) => r.status !== "pending" && before.get(r.id)?.status === "pending");
  decided.length ? decided.forEach(leave) : drawLine(true);
  if (!state.customer || (stream && !stream.closed)) return; // nothing said yet, so there is nothing to wait for
  stream = listen("/api/events", {
    ready: load, message: onMessage, step: (step) => chat?.step(step), refused: (r) => scene?.refuse(String(r.order_id)), request: onRequest, order: onOrder,
  }, () => { load(); tell("caught-up"); });
}

async function ask() {
  for (;;) {
    try { return await api("/api/state"); }
    catch (error) {
      chat?.say(error.status === 503 ? "Starting…" : error.message);
      await wait(1500);
      if (document.hidden) return null;
    }
  }
}

function onMessage(m) {
  s.said = true;
  fresh.hidden = false;
  chat?.add(m);
  newest = m;
  if (open || m.role === "customer") markRead();
  else notice(m);
}

// The last message this customer has seen, so an answer that comes while they are away is not missed.
const READ = "homeward-read";
function lastRead() {
  try { return JSON.parse(localStorage.getItem(READ))?.[who] ?? null; } catch { return null; }
}
function markRead() {
  try { localStorage.setItem(READ, JSON.stringify({ [who]: newest?.id ?? 0 })); } catch { /* a private window may refuse */ }
}

function onRequest(r) {
  const before = s.requests.get(r.id);
  s.requests.set(r.id, r);
  before?.status === "pending" && r.status !== "pending" ? leave(r) : drawLine();
}

function onOrder(o) {
  s.orders = s.orders.some((x) => x.id === o.id) ? s.orders.map((x) => (x.id === o.id ? o : x)) : [o, ...s.orders];
  if (!s.said) chat?.draw([], starters(), tickets());
  tell("order", o);
}

const starters = () => (session.me ? ideas(s.orders, [...s.requests.values()]) : GENERAL);
const last = () => new Map([...s.requests.values()].map((r) => [r.order_id, r]));
const tickets = () => s.orders.slice(0, 4).map((o) => el("button", { className: "pick-order", title: "Ask about this order", onclick: () => chat.write(`About order ${o.id}: `) }, stub(o, last().get(o.id))));

// ---------- the line at the top of the panel. Each request is a train, and only a person can let it go

const having = (status) => [...s.requests.values()].filter((r) => r.status === status).reduce((sum, r) => sum + r.amount, 0);

function drawLine(instant = false) {
  const waiting = having("pending"), paid = having("paid");
  total.textContent = waiting ? `${rupees(waiting)} waiting for a person` : paid ? `${rupees(paid)} paid back` : "";
  scene?.setWaiting([...s.requests.values()].filter((r) => r.status === "pending").map((r) => ({ key: `r${r.id}`, label: rupees(r.amount), tone: "wait" })), instant);
}

function leave(r) {
  if (!open || !scene) return drawLine(true);
  scene.leave(`r${r.id}`, r.status === "paid").then(() => drawLine());
}

// ---------- a message that arrives while the panel is shut

let quiet;
function notice(m) {
  dot.hidden = peek.hidden = !m;
  clearTimeout(quiet);
  if (!m) return;
  peek.textContent = m.role === "person" ? `${m.author}: ${m.text}` : m.text;
  quiet = setTimeout(() => { peek.hidden = true; }, 9000); // the dot stays
}
