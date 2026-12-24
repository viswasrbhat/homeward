// The pieces that shop pages are built from.

import { picture } from "../art.js";
import { $, $$, calm, el, fill, icon, rupees } from "../ui.js";
import { cart, day, feeFor, off, on, shop } from "./store.js";

export const link = (href, text, className = "") => el("a", { href, className }, text);

// An item's drawing on the colour of its department.
export function tile(item, props = {}, ...more) {
  const node = el(props.href ? "a" : "div", { ...props, className: `tile ${props.className ?? ""} in-${item.category}` }, picture(item), ...more);
  node.style.setProperty("--tint", shop.categories.get(item.category).tint);
  return node;
}

export function stars(item, { link: linked = false } = {}) {
  const node = el(linked ? "a" : "p", { className: "stars", ...(linked && { href: "#reviews" }), "aria-label": `${item.stars} out of 5 from ${item.ratings.toLocaleString("en-IN")} ratings` },
    el("i", { "aria-hidden": "true" }), el("span", { "aria-hidden": "true" }, linked ? `${item.stars} from ${item.ratings.toLocaleString("en-IN")} ratings` : item.ratings.toLocaleString("en-IN")));
  node.style.setProperty("--n", item.stars);
  return node;
}

export function price(item, big = false) {
  const cut = off(item);
  return el("p", { className: big ? "price big-price" : "price" }, el("b", {}, el("span", { className: "rs" }, "₹"), item.price.toLocaleString("en-IN")),
    cut > 0 && el("s", { "aria-label": `Before ${rupees(item.was)}` }, rupees(item.was)), cut > 0 && el("span", { className: "cut" }, `${cut}% off`));
}

export function arrives(item, speed = "standard") {
  const fee = feeFor(item.price, speed);
  return el("p", { className: "when" }, fee ? `Delivery ${rupees(fee)}, ` : "Free delivery ", el("b", {}, day(shop.delivery.dates[speed])));
}

export function card(item) {
  const href = `/p/${item.id}`;
  return el("article", { className: "card" }, tile(item, { href, tabIndex: -1, "aria-hidden": "true" }),
    el("h3", {}, link(href, item.name)), stars(item), price(item), arrives(item), buy(item));
}

// ---------- the button that puts an item in the cart, and turns into a counter once it is there

export function live(node, draw) { // drawn again whenever the cart changes
  node.dataset.live = "";
  node.redraw = draw;
  draw();
  return node;
}
on("cart", () => $$("[data-live]").forEach((node) => node.redraw()));

export function buy(item) {
  const box = el("div", { className: "buy" });
  if (!shop.left[item.id]) { box.append(el("p", { className: "gone" }, "Sold out today")); return box; }
  if (item.sizes.length) { box.append(el("a", { className: "btn plain", href: `/p/${item.id}` }, "Choose a size")); return box; }
  let shown = null;
  return live(box, () => {
    const n = cart.qty(item.id);
    if (shown !== null && Boolean(shown) === Boolean(n)) { box.firstChild.set?.(n); shown = n; return; }
    const focused = box.contains(document.activeElement);
    shown = n;
    fill(box, n ? counter(item, "", n) : el("button", { className: "btn", onclick: () => { fly(box); cart.add(item.id); } }, "Add to cart"));
    if (focused) $("button:last-of-type", box)?.focus();
  });
}

export function counter(item, size, n) {
  const less = el("button", { onclick: () => cart.set(item.id, size, cart.qty(item.id, size) - 1) });
  const more = el("button", { "aria-label": `One more ${item.name}`, onclick: () => cart.add(item.id, size) }, icon("plus"));
  const count = el("span", { className: "n", role: "status" });
  const node = el("div", { className: "counter", role: "group", "aria-label": `How many: ${item.name}` }, less, count, more);
  node.set = (next) => {
    const before = Number(count.textContent);
    if (before && before !== next) flip(count, next > before);
    count.textContent = next;
    fill(less, icon(next > 1 ? "minus" : "bin"));
    less.setAttribute("aria-label", next > 1 ? `One less ${item.name}` : `Take ${item.name} out of the cart`);
    more.disabled = next >= cart.most(item.id);
  };
  node.set(n);
  return node;
}

export function flip(node, up = true) { // a number that changes rolls like the ones on the board
  if (!calm.matches) node.animate([{ transform: `translateY(${up ? 60 : -60}%)`, opacity: 0 }, { transform: "none", opacity: 1 }], { duration: 180, easing: "cubic-bezier(.23,1,.32,1)" });
}

// The item travels to the trolley at the top of the page.
export function fly(from) {
  const art = $(".art", from.closest(".card, .item-page, .pair, .kept") ?? document), to = $("#trolley");
  if (calm.matches || !art || !to) return;
  const a = art.getBoundingClientRect(), b = to.getBoundingClientRect(), size = Math.min(a.width, 170), ghost = art.cloneNode(true);
  ghost.classList.add("ghost");
  Object.assign(ghost.style, { left: `${a.left + (a.width - size) / 2}px`, top: `${a.top + (a.height - size) / 2}px`, width: `${size}px`, height: `${size}px` });
  document.body.append(ghost);
  const x = b.left + b.width / 2 - (a.left + a.width / 2), y = b.top + b.height / 2 - (a.top + a.height / 2);
  ghost.animate([
    { transform: "none", opacity: 1 },
    { transform: `translate(${x * 0.55}px, ${y * 0.7 - 40}px) scale(.55)`, opacity: 1, offset: 0.55 },
    { transform: `translate(${x}px, ${y}px) scale(${26 / size})`, opacity: 0.5 },
  ], { duration: 520, easing: "cubic-bezier(.45,.05,.35,1)" }).finished.catch(() => {}).then(() => {
    ghost.remove();
    to.animate([{ transform: "none" }, { transform: "translateX(5px) rotate(4deg)" }, { transform: "none" }], { duration: 260, easing: "ease-out" });
  });
}

// ---------- a row that scrolls sideways

export function shelf(title, items, more) { // more = [address, words]
  const row = el("div", { className: "shelf-row", tabIndex: 0, role: "group", "aria-label": title }, items.map(card));
  const go = (way) => row.scrollBy({ left: way * row.clientWidth * 0.86, behavior: calm.matches ? "auto" : "smooth" });
  const back = el("button", { className: "nudge back", "aria-label": "Back", onclick: () => go(-1) }, icon("left"));
  const next = el("button", { className: "nudge next", "aria-label": "More", onclick: () => go(1) }, icon("right"));
  const ends = () => { back.hidden = row.scrollLeft < 8; next.hidden = row.scrollLeft + row.clientWidth > row.scrollWidth - 8; };
  row.addEventListener("scroll", ends, { passive: true });
  new ResizeObserver(ends).observe(row);
  return el("section", { className: "shelf" }, el("div", { className: "shelf-head" }, el("h2", {}, title), more && link(more[0], more[1])), el("div", { className: "shelf-box" }, row, back, next));
}

// ---------- forms

export function field(name, label, props = {}, hint = "") {
  const id = `f-${name}`;
  const input = props.options
    ? el("select", { id, name, required: true, autocomplete: props.autocomplete }, el("option", { value: "" }, "Choose…"), props.options.map((o) => el("option", { value: o, selected: o === props.value }, o)))
    : el("input", { id, name, required: true, ...props });
  return el("p", { className: `field at-${name}` }, el("label", { htmlFor: id }, label), input, hint && el("small", {}, hint));
}

// Sends a form, holds its button meanwhile, and shows what is wrong next to the field it is about.
export function submits(form, send) {
  form.noValidate = true;
  form.addEventListener("input", () => { $(".wrong", form).textContent = ""; });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const button = $("button:not([type=button])", form), wrong = $(".wrong", form);
    wrong.textContent = "";
    $$("[aria-invalid]", form).forEach((x) => x.removeAttribute("aria-invalid"));
    button.disabled = true;
    button.classList.add("busy");
    try { await send(Object.fromEntries(new FormData(form))); }
    catch (error) {
      wrong.textContent = error.message;
      const at = error.field && form.elements[error.field];
      if (at) { at.setAttribute("aria-invalid", "true"); at.focus(); }
    }
    button.disabled = false;
    button.classList.remove("busy");
  });
  return form;
}

export const wrong = () => el("p", { className: "wrong", role: "alert" });

export const nothing = (title, text, href, words) => el("div", { className: "nothing" }, el("h1", {}, title), text && el("p", {}, text), href && el("a", { className: "btn", href }, words));
