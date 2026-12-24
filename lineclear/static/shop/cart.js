// The cart: what is in it, what is kept for later, and how far it is to free delivery.

import { $, el, fill, rupees, toast } from "../ui.js";
import { counter, flip, link, live, shelf, tile } from "./parts.js";
import { go } from "./router.js";
import { cart, day, feeFor, goodsOf, off, restock, seen, session, shop, tell, things } from "./store.js";

const keyOf = (line) => `${line.product}/${line.size}`;
const MOST_LINES = 20; // the same as in shop.py

export function basket() {
  const rows = new Map(), kept = new Map();
  const list = el("ul", { className: "lines" }), later = el("ul", { className: "later-list" });
  const laterBox = el("section", { className: "later" }, el("h2", {}, "Saved for later"), later);
  const all = el("button", { className: "text-button", onclick: () => cart.chooseAll(cart.chosen.length < sellable().length) });
  const sum = el("b"), pieces = el("span"), under = el("p", { className: "under-sum" }), bar = el("i"), free = el("div", { className: "free" }), buy = el("button", { className: "btn", onclick: () => go("/checkout") }, "Proceed to buy");
  const full = el("div", { className: "cart-in" },
    el("section", { className: "cart-list" }, el("header", {}, el("h1", {}, "Shopping cart"), all), list, under),
    el("aside", { className: "cart-sum" }, free, el("p", { className: "sum" }, pieces, sum), buy));
  const empty = el("div", { className: "cart-empty" }, el("div", { className: "cart-empty-art", "aria-hidden": "true" }),
    el("div", {}, el("h1", {}, "Your cart is empty"), el("p", {}, "The trolley is waiting. Put something on it."),
      el("div", { className: "ways" }, el("a", { className: "btn", href: "/search?deals=1" }, "See today's deals"), !session.me && el("a", { className: "btn plain", href: "/sign-in?next=/cart" }, "Sign in"))));
  $(".cart-empty-art", empty).append(document.getElementById("trolley").cloneNode(true));
  $("svg", empty).removeAttribute("id");
  $("text", empty)?.remove();

  const sellable = () => cart.lines.filter((x) => shop.left[x.product] > 0);
  let shown = 0;

  function draw() {
    const { lines, chosen } = cart, goods = goodsOf(chosen), n = chosen.reduce((sum_, x) => sum_ + x.qty, 0), short = shop.delivery.free_above + 1 - goods;
    empty.hidden = lines.length > 0;
    full.hidden = !lines.length;
    same(list, rows, lines, row);
    same(later, kept, cart.later, laterRow);
    laterBox.hidden = !cart.later.length;
    all.hidden = sellable().length < 2;
    all.textContent = chosen.length < sellable().length ? "Select all" : "Deselect all";
    pieces.textContent = `Subtotal, ${things(n)}`;
    if (sum.textContent && shown !== goods) flip(sum, goods > shown);
    shown = goods;
    sum.textContent = rupees(goods);
    fill(under, `Subtotal, ${things(n)}: `, el("b", {}, rupees(goods)));
    const many = chosen.length > MOST_LINES;
    buy.disabled = !n || many;
    fill(free,
      el("p", {}, many ? `You can buy ${MOST_LINES} different items at a time. Deselect ${chosen.length - MOST_LINES}.` : !n ? "Select what you want to buy." : short > 0 ? ["Add ", el("b", {}, rupees(short)), " more for free delivery."] : "Free delivery on this order."),
      el("div", { className: "free-line", "aria-hidden": "true" }, bar));
    bar.style.transform = `scaleX(${Math.min(1, goods / (shop.delivery.free_above + 1))})`;
  }

  const node = el("div", { className: "cart" }, full, empty, laterBox);
  const looked = seen.ids.filter((id) => !cart.qty(id)).map((id) => shop.items.get(id));
  if (looked.length > 2) node.append(shelf("Keep looking", looked));
  live(full, draw);
  restock().then(() => { // others may have bought some meanwhile
    for (const line of cart.lines) {
      const most = cart.most(line.product), { name } = shop.items.get(line.product);
      if (most && line.qty > most) { cart.set(line.product, line.size, most); toast(`Only ${most} left: ${name}. We changed the quantity.`); }
    }
    tell("cart");
  });
  return { title: "Cart", node };
}

// Keeps the rows that are still there, so a click never loses its place.
function same(list, rows, lines, make) {
  const now = new Set(lines.map(keyOf));
  for (const [key, node] of rows) if (!now.has(key)) { node.remove(); rows.delete(key); }
  lines.forEach((line, n) => {
    const key = keyOf(line);
    if (!rows.has(key)) rows.set(key, make(line));
    const node = rows.get(key);
    if (list.children[n] !== node) list.insertBefore(node, list.children[n] ?? null);
    node.update?.(line);
  });
}

function row(line) {
  const { product, size } = line, item = shop.items.get(product), href = `/p/${product}`;
  const box = el("input", { type: "checkbox", "aria-label": `Buy ${item.name} now`, onchange: (e) => cart.choose(product, size, e.target.checked) });
  const many = counter(item, size, line.qty), stock = el("p"), when = el("p", { className: "when" }), total = el("b"), each = el("small");
  const node = el("li", { className: "line plays" }, el("label", { className: "line-tick" }, box), tile(item, { href, tabIndex: -1, "aria-hidden": "true" }),
    el("div", { className: "line-in" }, el("h3", {}, link(href, item.name)), size && el("p", {}, `Size ${size}`), stock, when,
      el("div", { className: "line-do" }, many,
        el("button", { className: "text-button", onclick: remove }, "Delete"),
        el("button", { className: "text-button", onclick: () => cart.keep(product, size) }, "Save for later"),
        link(`/c/${item.category}`, "See more like this", "text-button"))),
    el("p", { className: "line-price" }, total, each));
  function remove() {
    const at = cart.lines.findIndex((x) => keyOf(x) === keyOf(line)), gone = { ...cart.lines[at] };
    cart.set(product, size, 0);
    toast(`Removed ${item.name}`, ["Undo", () => cart.put(gone, at)]);
  }
  node.update = ({ qty, on }) => {
    const left = shop.left[product];
    box.checked = on && left > 0;
    box.disabled = many.hidden = !left;
    many.set(qty);
    stock.className = `stock ${left ? left <= 5 ? "few" : "" : "gone"}`;
    stock.textContent = left ? left <= 5 ? `Only ${left} left` : "In stock" : "Sold out today";
    fill(when, ...(left ? [feeFor(goodsOf(cart.chosen)) ? "Delivery " : "Free delivery ", el("b", {}, day(shop.delivery.dates.standard))] : []));
    total.textContent = rupees(item.price * qty);
    each.textContent = qty > 1 ? `${rupees(item.price)} each` : off(item) ? `${off(item)}% off` : "";
  };
  return node;
}

function laterRow({ product, size }) {
  const item = shop.items.get(product), left = shop.left[product];
  return el("li", { className: "card kept" }, tile(item, { href: `/p/${product}` }), el("h3", {}, link(`/p/${product}`, item.name)), size && el("p", {}, `Size ${size}`),
    el("p", { className: "price" }, el("b", {}, rupees(item.price))),
    left ? el("button", { className: "btn plain", onclick: () => cart.bringBack(product, size) }, "Move to cart") : el("p", { className: "gone" }, "Sold out today"),
    el("button", { className: "text-button", onclick: () => cart.forget(product, size) }, "Delete"));
}
