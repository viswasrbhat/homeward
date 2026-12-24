// What a customer has bought: the list, one parcel on its way, and the invoice.

import { $, api, calm, el, fill, icon, rupees, toast } from "../ui.js";
import { link, nothing, submits, tile, wrong } from "./parts.js";
import { shown } from "./places.js";
import { go } from "./router.js";
import { cart, day, on, serial, shop, tell, things, time } from "./store.js";
import { openSupport } from "./support.js";

const STOPS = ["Ordered", "Packed", "Shipped", "Out for delivery", "Delivered"];
const HOME = STOPS.length - 1;
const today = () => new Date(Date.now() - new Date().getTimezoneOffset() * 6e4).toISOString().slice(0, 10);
const waiting = (o) => ["pending", "approved"].includes(o.request?.status);
const over = (o) => ["refunded", "cancelled"].includes(o.status);

// How an order stands, in a few words, and whether it needs attention.
function standing(o) {
  const refund = o.request?.kind === "refund";
  if (waiting(o)) return [refund ? "Refund waiting for approval" : "Cancellation waiting for approval", "few"];
  if (o.status === "refunded") return ["Refunded"];
  if (o.status === "cancelled") return ["Cancelled"];
  if (o.status === "delivered") return [`Delivered ${o.expected_on === today() ? "today" : day(o.expected_on)}`];
  if (o.expected_on < today()) return [`Late, was due ${day(o.expected_on)}`, "gone"];
  if (o.stop === 3) return ["Out for delivery"];
  return [`Arriving ${day(o.expected_on)}`];
}

function told(o) { // what came of the last request, where the status does not say it
  if (o.request?.status !== "rejected") return "";
  return `${o.request.kind === "refund" ? "Refund" : "Cancellation"} not approved`;
}

// ---------- what can be done with an order

function doing(o, { tracking = false } = {}) {
  const item = shop.items.get(o.product), list = [], button = (words, run, className = "btn plain") => el("button", { className, onclick: run }, words);
  if (!tracking && !over(o) && o.status !== "delivered") list.push(el("a", { className: "btn", href: `/orders/${o.id}` }, "Track package"));
  if (waiting(o)) list.push(button("See the chat", () => openSupport()));
  else if (o.status === "processing") list.push(button("Cancel order", () => openSupport(`Cancel order ${o.id}`)));
  else if (o.status === "shipped") list.push(button("Get help", () => openSupport(`Where is order ${o.id}?`)));
  else if (o.status === "delivered") list.push(button("Return or refund", () => openSupport(`Refund order ${o.id}`)));
  if (item && (o.status === "delivered" || over(o))) {
    if (shop.left[o.product]) list.push(button("Buy it again", () => again(o), over(o) ? "btn" : "btn plain"));
    if (o.status !== "cancelled") list.push(button("Write a review", () => reviewBox(item)));
  }
  return list;
}

function again(o) {
  const { sizes } = shop.items.get(o.product);
  if (sizes.length && !sizes.includes(o.size)) return go(`/p/${o.product}`);
  cart.add(o.product, o.size);
  toast(`${o.item} is in your cart`, ["Go to cart", () => go("/cart")]);
}

const art = (o, href) => (shop.items.has(o.product) ? tile(shop.items.get(o.product), { href, tabIndex: -1, "aria-hidden": "true" }) : el("div", { className: "tile" }));
const more = (o) => [o.size && `Size ${o.size}`, o.qty > 1 && `Quantity ${o.qty}`].filter(Boolean).join(", ");

// ---------- the list

const TABS = [["", "All"], ["way", "On the way"], ["back", "Refunded or cancelled"]];

export function orders({ query }) {
  const list = el("div", { className: "bought" }), find = el("input", { type: "search", placeholder: "Search your orders", "aria-label": "Search your orders", oninput: () => draw() });
  let all = null, tab = "";
  const tabs = el("div", { className: "order-tabs", role: "group", "aria-label": "Show" }, TABS.map(([value, label]) => el("button", { value, "aria-pressed": String(value === tab), onclick: () => { tab = value; draw(); } }, label)));
  const node = el("div", { className: "my-orders" }, el("header", {}, el("h1", {}, "Your orders"), find), tabs, list);

  const load = () => api("/api/orders").then((found) => { all = found; draw(); }, (error) => fill(list, el("p", { className: "quiet-line" }, error.message)));

  function draw() {
    for (const b of tabs.children) b.setAttribute("aria-pressed", String(b.value === tab));
    const words = find.value.trim().toLowerCase();
    const fits = (o) => (!tab || (tab === "back" ? over(o) : !over(o) && o.status !== "delivered")) && (!words || `${o.id} ${o.item}`.toLowerCase().includes(words));
    const groups = new Map();
    for (const o of all.filter(fits)) {
      const key = o.purchase ? `p${o.purchase.id}` : `o${o.id}`;
      groups.set(key, [...(groups.get(key) ?? []), o]);
    }
    tabs.hidden = find.hidden = !all.length;
    fill(list, ...(groups.size ? [...groups.values()].map(group) : [all.length ? el("p", { className: "quiet-line" }, "No orders like that.")
      : nothing("Nothing ordered yet", "Your orders and where they are will show here.", "/search?deals=1", "See today's deals")]));
  }

  function group(items) {
    const [{ purchase, ordered_on: on_, id }] = items, total = purchase?.total ?? items.reduce((n, o) => n + o.amount, 0);
    return el("section", { className: "purchase" },
      el("header", {}, el("p", {}, el("small", {}, "Ordered"), day(on_, true)), el("p", {}, el("small", {}, "Total"), rupees(total)), purchase && el("p", { className: "sent-to" }, el("small", {}, "Sent to"), purchase.address.name),
        el("p", { className: "papers" }, el("small", {}, items.length > 1 ? `Orders ${items.map((o) => o.id).join(", ")}` : `Order ${id}`), link(`/orders/${id}/invoice`, "Invoice"))),
      items.map((o) => {
        const [words, tone = ""] = standing(o), not = told(o);
        return el("article", { className: "one plays" }, art(o, `/orders/${o.id}`),
          el("div", { className: "one-in" }, el("h2", { className: tone }, words), link(`/orders/${o.id}`, o.item, "one-name"), more(o) && el("small", {}, more(o)), not && el("small", { className: "gone" }, not)),
          el("div", { className: "one-do" }, doing(o)));
      }));
  }

  load();
  const review = shop.items.get(query.get("review")), offs = [on("order", (o) => { all = all?.map((x) => (x.id === o.id ? o : x)); all && draw(); }), on("caught-up", load)];
  return { title: "Your orders", node, leave: () => offs.forEach((off) => off()), shown: () => review && reviewBox(review) };
}
orders.mine = true;

// ---------- a review

function reviewBox(item) {
  const names = ["Bad", "Poor", "Fine", "Good", "Great"];
  const form = submits(el("form", { className: "form" }, el("div", { className: "review-item" }, tile(item), el("h2", {}, item.name)),
    el("fieldset", { className: "rate" }, el("legend", {}, "Your rating"), names.map((name, n) => el("label", { title: name }, el("input", { type: "radio", name: "stars", value: n + 1, "aria-label": `${n + 1} of 5, ${name}` }), icon("star")))),
    el("p", { className: "field" }, el("label", { htmlFor: "f-text" }, "What was it like?"), el("textarea", { id: "f-text", name: "text", rows: 4, maxLength: 1000 })), wrong(),
    el("div", { className: "form-do" }, el("button", { className: "btn" }, "Post review"), el("button", { type: "button", className: "text-button", onclick: () => box.close() }, "Cancel"))), async ({ stars, text }) => {
    if (!stars) throw Object.assign(new Error("Choose a rating."), { field: "" });
    await api(`/api/items/${item.id}/review`, { stars: Number(stars), text });
    box.close();
    toast("Thanks for the review", ["See it", () => go(`/p/${item.id}`)]);
  });
  const box = el("dialog", { className: "box", onclose: () => box.remove() }, form);
  document.body.append(box);
  box.showModal();
}

// ---------- one parcel

const TRAIN = `<svg viewBox="0 0 132 54" aria-hidden="true">
  <g class="puffs" fill="#8b95b3"><circle cx="106" cy="8" r="4"/><circle cx="106" cy="8" r="4"/><circle cx="106" cy="8" r="4"/></g>
  <path d="M50 38H62" stroke="#141a2e" stroke-width="3"/>
  <rect x="4" y="33" width="50" height="7" rx="2" fill="#141a2e"/><path d="M12 33V13H46V33" fill="#d9a066"/><path d="M12 13H46V18H12z" fill="#c48a50"/><path d="M26 13H32V33H26z" fill="#f3d9a8"/>
  <rect x="60" y="33" width="66" height="7" rx="2" fill="#141a2e"/><path d="M62 33V10H84V33" fill="#1d3f85"/><path d="M59 6H87V11H59z" fill="#ffc527"/><rect x="66" y="15" width="13" height="9" rx="1.500" fill="#ffe9ad"/>
  <path d="M84 18H112A9 9 0 0 1 121 27V33H84z" fill="#2f6bd0"/><path d="M84 22H118" stroke="#8fb6ff" stroke-width="2.500"/><path d="M101 18L103 9H110L112 18z" fill="#141a2e"/><path d="M121 40L130 40L123 32z" fill="#cf2a20"/>
  <g fill="#141a2e" stroke="#ffc527" stroke-width="2"><g class="w"><circle cx="17" cy="43" r="7"/><path d="M17 36v14M10 43h14"/></g><g class="w"><circle cx="41" cy="43" r="7"/><path d="M41 36v14M34 43h14"/></g><g class="w"><circle cx="72" cy="43" r="7"/><path d="M72 36v14M65 43h14"/></g><g class="w"><circle cx="93" cy="43" r="7"/><path d="M93 36v14M86 43h14"/></g><g class="w"><circle cx="113" cy="43" r="7"/><path d="M113 36v14M106 43h14"/></g></g></svg>`;

function railway() {
  const done = el("i"), train = el("div", { className: "rail-train" }), stops = STOPS.map((name) => el("li", {}, el("i", { "aria-hidden": "true" }), el("b", {}, name), el("small")));
  train.innerHTML = TRAIN;
  const node = el("div", { className: "rail" }, el("div", { className: "rail-line", "aria-hidden": "true" }, done), train, el("ol", {}, stops));
  let at = null;
  return { node, to(o) {
    if (at !== null && at !== o.stop && !calm.matches) {
      train.classList.add("rolling");
      train.addEventListener("transitionend", () => train.classList.remove("rolling"), { once: true });
    }
    at = o.stop;
    train.style.transform = `translateX(${o.stop * 20 + 10}%)`;
    done.style.transform = `scaleX(${o.stop / HOME})`;
    node.classList.toggle("over", over(o));
    stops.forEach((li, n) => {
      li.className = n < o.stop ? "behind" : n === o.stop ? "now" : "";
      n === o.stop ? li.setAttribute("aria-current", "step") : li.removeAttribute("aria-current");
      const when = o.stops[n];
      $("small", li).textContent = !when ? "" : when.slice(0, 10) === today() ? time(when) : day(when);
    });
  } };
}

export function track({ id }) {
  const rail = railway(), title = el("h1"), note = el("div"), told_ = el("div", { className: "track-do" }), facts = el("div", { className: "track-facts" }), skip = el("div", { className: "hurry" });
  const node = el("div", { className: "track" });

  function draw(o) {
    if (!title.isConnected) {
      fill(node, el("nav", { className: "crumbs", "aria-label": "Where this is" }, link("/orders", "Your orders")), title, note, rail.node, skip,
        el("div", { className: "track-in plays" }, art(o, `/p/${o.product}`), el("div", { className: "one-in" }, link(`/p/${o.product}`, o.item, "one-name"), el("small", {}, [`Order ${o.id}`, more(o)].filter(Boolean).join(", ")), el("b", {}, rupees(o.amount))), told_), facts);
      fill(facts, ...[o.purchase && el("section", {}, el("h2", {}, "Sent to"), shown(o.purchase.address)), o.purchase && el("section", {}, el("h2", {}, "Payment"), el("p", {}, o.purchase.paid_by), el("p", {}, `${rupees(o.purchase.total)} for the whole order`)),
        el("section", {}, el("h2", {}, "Papers"), link(`/orders/${o.id}/invoice`, "Invoice"))].filter(Boolean));
    }
    const [words, tone = ""] = standing(o), late = tone === "gone";
    title.textContent = waiting(o) || over(o) || late ? words : o.status === "delivered" ? `Delivered ${o.expected_on === today() ? "today" : day(o.expected_on, true)}` : o.stop === 3 ? "Out for delivery" : `Arriving ${day(o.expected_on, true)}`;
    title.className = tone;
    const not = told(o);
    fill(note, waiting(o) ? el("p", { className: "quiet-line" }, `One of our people looks at it before any money moves.${o.status === "delivered" ? "" : " The parcel waits meanwhile."}`)
      : not && el("p", { className: "gone" }, `${not}. The chat says why.`));
    rail.to(o);
    fill(told_, ...doing(o, { tracking: true }));
    fill(skip, ...(shop.demo && o.moving ? [el("p", {}, "Practice deliveries take about two minutes."), el("button", { className: "btn plain", onclick: async (e) => {
      e.target.disabled = true;
      try { tell("order", await api(`/api/orders/${o.id}/hurry`, {})); } catch (error) { toast(error.message); e.target.disabled = false; }
    } }, "Skip ahead")] : []));
  }

  const load = () => api("/api/orders").then((all) => {
    const o = all.find((x) => String(x.id) === id);
    o ? draw(o) : fill(node, nothing("We can't find that order", "It may belong to another account.", "/orders", "See your orders"));
  }, (error) => fill(node, nothing("Something went wrong", error.message, "/orders", "See your orders")));
  load();
  const offs = [on("order", (o) => String(o.id) === id && draw(o)), on("caught-up", load)];
  return { title: `Order ${id}`, node, leave: () => offs.forEach((off) => off()) };
}
track.mine = true;

// ---------- the invoice

export function invoice({ id }) {
  const node = el("div", { className: "invoice" });
  api("/api/orders").then((all) => {
    const o = all.find((x) => String(x.id) === id);
    if (!o) return fill(node, nothing("We can't find that order", "It may belong to another account.", "/orders", "See your orders"));
    const lines = o.purchase ? all.filter((x) => x.purchase_id === o.purchase_id).sort((a, b) => a.id - b.id) : [o];
    const fee = o.purchase?.delivery ?? lines.reduce((n, x) => n + (x.delivery ?? 0), 0), goods = (x) => x.amount - (x.delivery ?? 0);
    fill(node,
      el("div", { className: "invoice-bar" }, link("/orders", "Your orders"), el("button", { className: "btn", onclick: () => print() }, icon("print"), "Print")),
      el("article", { className: "paper-sheet" },
        el("header", {}, el("div", { className: "invoice-logo" }, el("img", { src: "/static/logo.svg", alt: "", width: 52, height: 52 }), el("p", {}, "Homeward")), el("div", {}, el("h1", {}, "Invoice"), el("p", {}, o.purchase ? `Number ${serial(o.purchase.id)}` : `Order ${o.id}`), el("p", {}, day(o.ordered_on, true)))),
        o.purchase && el("section", {}, el("h2", {}, "Sold to"), shown(o.purchase.address), el("p", {}, `Paid by ${o.purchase.paid_by}`)),
        el("table", {}, el("thead", {}, el("tr", {}, ["Order", "Item", "Quantity", "Amount"].map((t) => el("th", { scope: "col" }, t)))),
          el("tbody", {}, lines.map((x) => el("tr", {}, el("td", {}, x.id), el("td", {}, x.item, x.size && `, size ${x.size}`), el("td", {}, x.qty), el("td", {}, rupees(goods(x)))))),
          el("tfoot", {}, el("tr", {}, el("th", { colSpan: 3, scope: "row" }, "Delivery"), el("td", {}, fee ? rupees(fee) : "Free")), el("tr", { className: "last" }, el("th", { colSpan: 3, scope: "row" }, `Total for ${things(lines.reduce((n, x) => n + x.qty, 0))}`), el("td", {}, rupees(o.purchase?.total ?? lines.reduce((n, x) => n + x.amount, 0)))))),
        lines.some(over) && el("p", {}, lines.filter(over).map((x) => `Order ${x.id} was ${x.status}.`).join(" ")),
        el("p", { className: "quiet-line" }, "A practice invoice. No money was paid.")));
  }, (error) => fill(node, nothing("Something went wrong", error.message, "/orders", "See your orders")));
  return { title: `Invoice for order ${id}`, node };
}
invoice.mine = true;
