// What every shop page shares: the items, who is signed in, and the cart.

import { api } from "../ui.js";

const hearers = {};
export const on = (name, run) => { (hearers[name] ??= new Set()).add(run); return () => hearers[name].delete(run); };
export const tell = (name, data) => hearers[name]?.forEach((run) => run(data));

export const shop = { items: new Map(), categories: new Map(), left: {}, delivery: {} };
export const session = { me: null };

export async function open() {
  const [window_, me] = await Promise.all([api("/api/shop"), whoAmI()]);
  Object.assign(shop, window_, { items: new Map(window_.items.map((i) => [i.id, i])), categories: new Map(window_.categories.map((c) => [c.id, c])) });
  session.me = me;
  tidy();
}

async function whoAmI() {
  for (;;) {
    try { return await api("/api/me"); }
    catch (error) {
      if (error.status !== 503) return null;
      await new Promise((r) => setTimeout(r, 600)); // still starting
    }
  }
}

export function signedIn(me) {
  session.me = me;
  tell("me");
}

export async function restock() {
  const { left } = await api("/api/shop").catch(() => shop);
  shop.left = left;
}

// ---------- the cart. It lives in this browser, so it is there before anyone signs in

const KEY = "homeward", EMPTY = { cart: [], later: [], seen: [] };
let kept = read();

function read() {
  try { return { ...EMPTY, ...JSON.parse(localStorage.getItem(KEY)) }; } catch { return { ...EMPTY }; }
}

function save() {
  try { localStorage.setItem(KEY, JSON.stringify(kept)); } catch { /* a private window may refuse */ }
  tell("cart");
}

function tidy() { // items leave the shop, and a cart may be weeks old
  const real = (x) => shop.items.has(x.product);
  kept = { cart: kept.cart.filter(real), later: kept.later.filter(real), seen: kept.seen.filter((id) => shop.items.has(id)) };
}

addEventListener("storage", (e) => { if (e.key === KEY) { kept = read(); tidy(); tell("cart"); } }); // changed in another tab

const same = (product, size) => (x) => x.product === product && x.size === size;

export const cart = {
  get lines() { return kept.cart; },
  get later() { return kept.later; },
  get chosen() { return kept.cart.filter((x) => x.on && shop.left[x.product] > 0); },
  get count() { return kept.cart.reduce((n, x) => n + x.qty, 0); },
  qty: (product, size = "") => kept.cart.find(same(product, size))?.qty ?? 0,
  most: (product) => Math.min(shop.delivery.most, shop.left[product] ?? 0),

  set(product, size, qty) {
    const line = kept.cart.find(same(product, size));
    if (qty < 1) kept.cart = kept.cart.filter((x) => x !== line);
    else if (line) line.qty = Math.min(qty, cart.most(product));
    else kept.cart.unshift({ product, size, qty: Math.min(qty, cart.most(product)), on: true });
    save();
  },
  add: (product, size = "", qty = 1) => cart.set(product, size, cart.qty(product, size) + qty),
  choose(product, size, on) { kept.cart.find(same(product, size)).on = on; save(); },
  chooseAll(on) { kept.cart.forEach((x) => { x.on = on; }); save(); },
  put(line, at) { kept.cart.splice(at, 0, line); save(); }, // undo
  keep(product, size) {
    kept.cart = kept.cart.filter((x) => !same(product, size)(x));
    if (!kept.later.some(same(product, size))) kept.later.unshift({ product, size });
    save();
  },
  bringBack(product, size) { cart.forget(product, size); cart.add(product, size); },
  forget(product, size) { kept.later = kept.later.filter((x) => !same(product, size)(x)); save(); },
  bought(lines) { kept.cart = kept.cart.filter((x) => !lines.some((l) => same(l.product, l.size)(x))); save(); },
  empty() { kept = { ...EMPTY, cart: [], later: [], seen: [] }; save(); },
};

export const seen = {
  get ids() { return kept.seen; },
  add(id) { kept.seen = [id, ...kept.seen.filter((x) => x !== id)].slice(0, 12); save(); },
};

// ---------- sums and dates

export const goodsOf = (lines) => lines.reduce((sum, x) => sum + shop.items.get(x.product).price * x.qty, 0);
export const feeFor = (goods, speed = "standard") => (speed === "express" ? shop.delivery.express : goods > shop.delivery.free_above ? 0 : shop.delivery.standard);
export const off = (item) => (item.was > item.price ? Math.round((1 - item.price / item.was) * 100) : 0);
export const DEAL = 30; // per cent off that makes an item one of today's deals
export const day = (iso, long = false) => new Date(`${iso.slice(0, 10)}T00:00`).toLocaleDateString("en-IN", long
  ? { weekday: "long", day: "numeric", month: "long" } : { weekday: "short", day: "numeric", month: "short" });
export const time = (iso) => new Date(iso).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });
export const things = (n) => `${n} item${n === 1 ? "" : "s"}`;
export const serial = (id) => String(id).padStart(6, "0"); // a purchase number, as printed on a ticket
