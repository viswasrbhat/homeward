// Buying: address, payment, then a last look. The page after it is the ticket.

import { $, api, el, fill, icon, rupees, toast, wait } from "../ui.js";
import { link, nothing, tile } from "./parts.js";
import { addressForm, shown } from "./places.js";
import { go } from "./router.js";
import { cart, day, feeFor, goodsOf, restock, serial, session, shop, signedIn, things } from "./store.js";

const WAYS = [["UPI", "Pay from any UPI app"], ["Credit card", ""], ["Debit card", ""], ["Net banking", ""]];
const token = () => [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, "0")).join("");

export function checkout({ query }) {
  const one = shop.items.get(query.get("buy")); // Buy now skips the cart
  const lines = one ? [{ product: one.id, size: query.get("size") ?? "", qty: Math.max(1, Math.min(Number(query.get("qty")) || 1, cart.most(one.id))) }] : cart.chosen.map(({ product, size, qty }) => ({ product, size, qty }));
  if (!lines.length || lines.some((x) => !shop.left[x.product])) return { go: "/cart" };

  const key = token(), goods = goodsOf(lines), box = el("div", { className: "steps-box" }), sum = el("aside", { className: "check-sum" });
  let step = 1, at = 0, adding = !session.me.addresses.length, paid = "UPI", speed = "standard", busy = false;
  const total = () => goods + feeFor(goods, speed), place = () => session.me.addresses[at];

  function draw(focus = true) {
    fill(box,
      stage(1, "Delivery address", step > 1 && shown(place()), whereTo),
      stage(2, "Payment", step > 2 && el("p", {}, paid), payWith),
      stage(3, "Items and delivery", null, lastLook));
    fill(sum,
      orderButton(), step < 3 && el("p", { className: "quiet-line" }, step === 1 ? "Choose an address to go on." : "Choose how to pay to go on."),
      el("h2", {}, "Order summary"),
      el("dl", {}, el("dt", {}, things(lines.reduce((n, x) => n + x.qty, 0))), el("dd", {}, rupees(goods)), el("dt", {}, "Delivery"), el("dd", {}, feeFor(goods, speed) ? rupees(feeFor(goods, speed)) : "Free"),
        el("dt", { className: "last" }, "Order total"), el("dd", { className: "last" }, rupees(total()))));
    if (focus) $(".stage.now h2", box)?.focus({ preventScroll: true });
  }

  function stage(n, title, done, body) {
    const now = step === n;
    return el("section", { className: `stage ${now ? "now" : step > n ? "behind" : ""}` }, el("i", { "aria-hidden": "true" }, step > n ? icon("pass") : n),
      el("div", {}, el("header", {}, el("h2", { tabIndex: -1 }, title), step > n && el("button", { className: "text-button", onclick: () => { step = n; adding = false; draw(); } }, "Change")), now ? body() : done));
  }

  // ---------- 1

  function whereTo() {
    const { addresses } = session.me;
    if (adding || !addresses.length) {
      return addressForm(null, async (typed) => {
        signedIn(await api("/api/me/addresses", [typed, ...addresses].slice(0, 6), "PUT"));
        at = 0; adding = false; step = 2;
        draw();
      }, addresses.length ? () => { adding = false; draw(); } : null, "Use this address");
    }
    return el("form", { className: "choose", onsubmit: (e) => { e.preventDefault(); step = 2; draw(); } },
      addresses.map((a, n) => el("label", { className: "option" }, el("input", { type: "radio", name: "at", checked: n === at, onchange: () => { at = n; } }), shown(a))),
      el("div", { className: "form-do" }, el("button", { className: "btn" }, "Use this address"), addresses.length < 6 && el("button", { type: "button", className: "text-button", onclick: () => { adding = true; draw(); } }, "Add address")));
  }

  // ---------- 2

  const payWith = () => el("form", { className: "choose", onsubmit: (e) => { e.preventDefault(); step = 3; draw(); } },
    WAYS.map(([way, more]) => el("label", { className: "option" }, el("input", { type: "radio", name: "paid", checked: way === paid, onchange: () => { paid = way; } }), el("span", {}, el("b", {}, way), more && el("small", {}, more)))),
    el("p", { className: "quiet-line" }, "This is a practice shop. We never ask for a card number, and nobody is charged."),
    el("div", { className: "form-do" }, el("button", { className: "btn" }, "Use this payment")));

  // ---------- 3

  function lastLook() {
    return el("div", { className: "last-look" },
      el("fieldset", { className: "choose" }, el("legend", {}, "Delivery speed"), ["standard", "express"].map((name) => {
        const fee = feeFor(goods, name);
        return el("label", { className: "option" }, el("input", { type: "radio", name: "speed", checked: name === speed, onchange: () => { speed = name; draw(false); $(`[name=speed]:checked`, box).focus(); } }),
          el("span", {}, el("b", {}, day(shop.delivery.dates[name], true)), el("small", {}, `${fee ? rupees(fee) : "Free"}, ${name === "express" ? "express" : "standard"} delivery`)));
      })),
      el("ul", { className: "mini-lines" }, lines.map((x) => {
        const item = shop.items.get(x.product);
        return el("li", {}, tile(item), el("p", {}, el("b", {}, item.name), el("small", {}, [x.size && `Size ${x.size}`, `Quantity ${x.qty}`].filter(Boolean).join(", "))), el("b", {}, rupees(item.price * x.qty)));
      })),
      !one && link("/cart", "Change items", "text-button"),
      el("div", { className: "form-do place-it" }, orderButton(), el("p", {}, "Order total ", el("b", {}, rupees(total())))));
  }

  // ---------- the order itself

  const orderButton = () => el("button", { className: "btn", disabled: step < 3 || busy, onclick: order }, "Place your order");

  async function order() {
    if (busy) return;
    busy = true;
    document.querySelectorAll(".checkout .btn").forEach((b) => { b.disabled = true; b.classList.add("busy"); });
    try {
      const bought = await api("/api/checkout", { token: key, lines, speed, paid_by: paid, address: place(), total: total() });
      if (!one) cart.bought(lines);
      go(`/thanks/${bought.id}`, { replace: true });
      restock();
    } catch (error) {
      busy = false;
      toast(error.message);
      await restock(); // it may have just sold out
      draw(false);
    }
  }

  draw(false);
  return { title: "Checkout", node: el("div", { className: "checkout" }, el("h1", {}, "Checkout"), el("div", { className: "checkout-in" }, box, sum)) };
}
checkout.mine = true;

// ---------- the ticket, printed and punched

export function thanks({ id }) {
  const node = el("div", { className: "thanks" });
  api("/api/orders").then(async (orders) => {
    const mine = orders.filter((o) => String(o.purchase_id) === id), [first] = mine;
    if (!first) return go("/orders", { replace: true });
    const { purchase } = first;
    const lift = el("div", { className: "lift" }, el("div", { className: "ticket" }, el("span", { className: "serial", "aria-hidden": "true" }, serial(purchase.id)),
      el("div", { className: "face" }, el("h1", {}, "Thank you, it's on the way"),
        el("p", { className: "arrives" }, "Arriving ", el("b", {}, day(first.expected_on, true))),
        el("ul", {}, mine.map((o) => el("li", {}, el("a", { className: "tile-link", href: `/orders/${o.id}`, "aria-label": `Track ${o.item}` }, tile(shop.items.get(o.product))), el("span", {}, el("b", {}, o.item), el("small", {}, `Order ${o.id}${o.qty > 1 ? `, quantity ${o.qty}` : ""}`))))),
        el("p", { className: "sent" }, `To ${purchase.address.name}, ${purchase.address.city}. Paid by ${purchase.paid_by}.`),
        el("p", { className: "sum" }, el("span", {}, "Total"), el("b", {}, rupees(purchase.total)))),
      el("span", { className: "serial", "aria-hidden": "true" }, serial(purchase.id))));
    fill(node, el("div", { className: "printer" }, el("div", { className: "slot", "aria-hidden": "true" }), el("div", { className: "paper" }, lift)),
      el("div", { className: "ways" }, el("a", { className: "btn", href: mine.length > 1 ? "/orders" : `/orders/${first.id}` }, mine.length > 1 ? "See your orders" : "Track package"), el("a", { className: "btn plain", href: "/" }, "Keep shopping")));
    await wait(900);
    lift.classList.add("punched");
  }, (error) => fill(node, nothing("Your order is safe", error.message, "/orders", "See your orders")));
  return { title: "Order placed", node };
}
thanks.mine = true;
