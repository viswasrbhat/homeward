// One item: its picture, sizes and price, the box to buy it, what goes with it, and what people wrote.

import { picture } from "../art.js";
import { $, api, calm, el, fill, icon, rupees, toast } from "../ui.js";
import { arrives, buy, counter, fly, link, live, price, shelf, stars, tile } from "./parts.js";
import { go } from "./router.js";
import { cart, day, seen, session, shop, tell } from "./store.js";

export function item({ id }) {
  const it = shop.items.get(id);
  if (!it) return { go: "/" };
  const place = shop.categories.get(it.category), similar = el("div"), pair = el("div"), reviews = el("section", { className: "reviews", id: "reviews" });
  let size = "", qty = 1;
  setTimeout(() => seen.add(id)); // after this page is drawn, so it does not list itself

  // ---------- the picture follows the pointer
  const view = el("div", { className: `view tile in-${it.category}` }, picture(it));
  view.style.setProperty("--tint", place.tint);
  const art = $(".art", view);
  view.addEventListener("pointermove", (e) => {
    if (e.pointerType !== "mouse" || calm.matches) return;
    const box = view.getBoundingClientRect();
    art.style.transformOrigin = `${((e.clientX - box.left) / box.width) * 100}% ${((e.clientY - box.top) / box.height) * 100}%`;
    art.style.transform = "scale(1.7)";
  });
  view.addEventListener("pointerleave", () => { art.style.transform = ""; });
  view.addEventListener("click", () => { view.classList.remove("play"); void view.offsetWidth; view.classList.add("play"); });

  // ---------- sizes
  const sizes = it.sizes.length > 0 && el("fieldset", { className: "sizes" }, el("legend", {}, "Size"),
    it.sizes.map((s) => el("label", {}, el("input", { type: "radio", name: "size", value: s, onchange: () => { size = s; sizes.classList.remove("missing"); draw(); } }), el("span", {}, s))));

  function sized() {
    if (!sizes || size) return true;
    sizes.classList.add("missing");
    sizes.scrollIntoView({ block: "center", behavior: calm.matches ? "auto" : "smooth" });
    if (!calm.matches) sizes.animate([0, -7, 6, -4, 2, 0].map((x) => ({ transform: `translateX(${x}px)` })), { duration: 320 });
    $("input", sizes).focus({ preventScroll: true });
    return false;
  }

  // ---------- the box to buy it
  const box = el("div", { className: "buybox" });
  let shown;
  const draw = () => {
    const n = cart.qty(id, size), left = shop.left[id], most = cart.most(id), now = JSON.stringify([Boolean(n), size, left]);
    if (now === shown) { $(".counter", box)?.set(n); return; }
    shown = now;
    const many = el("select", { id: "qty", onchange: (e) => { qty = Number(e.target.value); } }, Array.from({ length: most }, (_, i) => el("option", { value: i + 1, selected: i + 1 === qty }, i + 1)));
    fill(box,
      el("div", { className: "price" }, el("b", {}, el("span", { className: "rs" }, "₹"), it.price.toLocaleString("en-IN"))), arrives(it),
      link("/account/addresses", session.me?.addresses[0] ? `Deliver to ${session.me.addresses[0].city} ${session.me.addresses[0].pin}` : "Add an address", "to"),
      el("p", { className: `stock ${left ? left <= 5 ? "few" : "" : "gone"}` }, left ? left <= 5 ? `Only ${left} left` : "In stock" : "Sold out today. Back tomorrow."),
      left > 0 && (n
        ? el("div", { className: "in-cart" }, counter(it, size, n), el("a", { className: "btn", href: "/cart" }, "Go to cart"))
        : [el("p", { className: "many" }, el("label", { htmlFor: "qty" }, "Quantity"), many), el("button", { className: "btn", onclick: () => { if (sized()) { fly(box); cart.add(id, size, qty); } } }, "Add to cart")]),
      left > 0 && el("button", { className: "btn dark", onclick: () => { if (sized()) go(`/checkout?${new URLSearchParams({ buy: id, qty: n || qty, ...(size && { size }) })}`); } }, "Buy now"),
      el("p", { className: "terms" }, it.final_sale ? "Final sale. It cannot be returned unless it arrives damaged." : "Free returns for 30 days after you order."));
  };
  live(box, draw);

  const node = el("div", {}, el("nav", { className: "crumbs", "aria-label": "Where this is" }, link("/", "Homeward"), link(`/c/${place.id}`, place.name)), el("div", { className: "item-page" },
    view,
    el("div", { className: "about" }, el("h1", {}, it.name), el("p", { className: "blurb" }, it.blurb), stars(it, { link: true }), price(it, true), sizes,
      el("ul", { className: "facts" }, it.facts.map((f) => el("li", {}, icon("pass"), f)))),
    box), el("div", { className: "item-more" }, pair, similar, reviews));

  drawReviews(null);
  api(`/api/items/${id}`).then((more) => {
    shop.left[id] = more.left;
    tell("cart");
    const others = more.with.map((x) => shop.items.get(x));
    if (others.length === 2) pair.replaceWith(together(it, others, () => sized() && size));
    if (more.similar.length) similar.replaceWith(shelf("Similar items", more.similar.map((x) => shop.items.get(x)), [`/c/${place.id}`, `See ${place.name.toLowerCase()}`]));
    drawReviews(more.reviews);
  }, () => drawReviews([]));

  function drawReviews(list) {
    fill(reviews, el("h2", {}, "Ratings and reviews"),
      el("div", { className: "score" }, el("b", {}, it.stars), el("div", {}, stars(it), el("p", {}, "Bought it? Tell others how it is."), link(`/orders?review=${id}`, "Write a review", "btn plain"))),
      list && (list.length ? el("ul", {}, list.map((r) => {
        const mark = el("p", { className: "stars", "aria-label": `${r.stars} out of 5` }, el("i"));
        mark.style.setProperty("--n", r.stars);
        return el("li", {}, el("b", {}, r.mine ? `${r.name} (you)` : r.name), mark, el("p", {}, r.text), el("small", {}, day(r.at)));
      })) : el("p", { className: "quiet-line" }, "Nobody has written about it yet.")));
  }

  return { title: it.name, node, item: id };
}

// ---------- three that belong together, in one click. The others need no size, or are chosen on their own page

function together(it, others, sizeOf) {
  const all = [it, ...others], open = all.filter((x) => shop.left[x.id] && (x === it || !x.sizes.length)), taken = new Set(open);
  const words = el("span"), sum = el("b"), button = el("button", { className: "btn", onclick: add });
  function add() {
    const size = taken.has(it) && it.sizes.length ? sizeOf() : "";
    if (size === false) return;
    fly(button);
    taken.forEach((x) => cart.add(x.id, x === it ? size : ""));
    toast(taken.size === 1 ? `${[...taken][0].name} is in your cart` : `${taken.size} items are in your cart`, ["Go to cart", () => go("/cart")]);
  }
  function draw() {
    words.textContent = taken.size > 1 ? "Together " : "Price ";
    sum.textContent = rupees([...taken].reduce((n, x) => n + x.price, 0));
    button.textContent = { 3: "Add all three", 2: "Add both" }[taken.size] ?? "Add to cart";
    button.disabled = !taken.size;
  }
  draw();
  return el("section", { className: "pair" }, el("h2", {}, "Goes well with it"),
    el("div", { className: "pair-in" }, all.map((x) => el("div", { className: "small plays" }, tile(x, { href: `/p/${x.id}` }),
      open.includes(x)
        ? el("label", { className: "tick" }, el("input", { type: "checkbox", checked: true, onchange: (e) => { e.target.checked ? taken.add(x) : taken.delete(x); draw(); } }), x === it ? "This item" : x.name)
        : el("span", {}, x.name), el("b", {}, rupees(x.price)), !open.includes(x) && (shop.left[x.id] ? link(`/p/${x.id}`, "Choose a size", "text-button") : el("span", { className: "gone" }, "Sold out")))),
      open.length > 0 && el("div", { className: "pair-sum" }, el("p", {}, words, sum), button)));
}
