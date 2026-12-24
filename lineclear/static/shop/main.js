// Starts the shop and runs the header, the drawer and the footer around every page.

import { picture } from "../art.js";
import { $, calm, el, fill, icon, rupees } from "../ui.js";
import { account, addresses, forgot, login, signIn, signOut, signUp } from "./account.js";
import { browse } from "./browse.js";
import { basket } from "./cart.js";
import { checkout, thanks } from "./checkout.js";
import { home } from "./home.js";
import { item } from "./item.js";
import { invoice, orders, track } from "./orders.js";
import { flip, link } from "./parts.js";
import { go, start } from "./router.js";
import { cart, on, open, session, shop } from "./store.js";
import { openSupport, startSupport } from "./support.js";

const ROUTES = [
  [/^\/$/, home], [/^\/(?:search|c\/([\w-]+))$/, browse], [/^\/p\/([\w-]+)$/, item],
  [/^\/cart$/, basket], [/^\/checkout$/, checkout], [/^\/thanks\/(\d+)$/, thanks],
  [/^\/orders$/, orders], [/^\/orders\/(\d+)$/, track], [/^\/orders\/(\d+)\/invoice$/, invoice],
  [/^\/account$/, account], [/^\/account\/login$/, login], [/^\/account\/addresses$/, addresses],
  [/^\/sign-in$/, signIn], [/^\/sign-up$/, signUp], [/^\/forgot-password$/, forgot],
];

// ---------- who is here, and where their parcels go

const leaveButton = () => el("button", { onclick: signOut }, "Sign out");

function greet() {
  const { me } = session, first = me?.name.split(" ")[0], place = me?.addresses[0];
  $("#hello").textContent = me ? `Hello, ${first}` : "Hello, sign in";
  $("#place").textContent = place ? `${place.city} ${place.pin}` : "Add an address";
  $("#who > a").href = me ? "/account" : "/sign-in";
  fill($("#who-menu"), ...(me
    ? [link("/account", "Your account"), link("/orders", "Your orders"), link("/account/addresses", "Your addresses"), link("/account/login", "Login and security"), leaveButton()]
    : [el("a", { className: "btn", href: "/sign-in" }, "Sign in"), el("p", {}, "New here? ", link("/sign-up", "Sign up"))]));
}

// ---------- the cart in the header: a suitcase on the trolley, with the number on it

let counted = null;
function count() {
  const n = cart.count, text = $("#count");
  $("#to-cart").classList.toggle("full", n > 0);
  $("#to-cart").setAttribute("aria-label", n ? `Cart, ${n} item${n === 1 ? "" : "s"}` : "Cart, empty");
  text.textContent = n > 99 ? "99" : n || "";
  if (counted !== null && counted !== n && n) flip(text, n > counted);
  counted = n;
}

// ---------- search, with items as you type

const find = $("#find"), box = $("#find-text"), list = $("#ideas"), within = $("#find-in");
let picked = -1;

function suggest() {
  const words = box.value.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
  picked = -1;
  const hits = !words.length ? [] : [...shop.items.values()].filter((i) => (!within.value || i.category === within.value)
    && words.every((w) => i.name.toLowerCase().split(/[^a-z0-9]+/).some((part) => part.startsWith(w)))).sort((a, b) => b.ratings - a.ratings).slice(0, 7);
  fill(list, ...hits.map((i, n) => {
    const row = el("a", { href: `/p/${i.id}`, tabIndex: -1 }, el("span", { className: "idea-art" }, picture(i)), el("span", {}, i.name), el("b", {}, rupees(i.price)));
    $(".idea-art", row).style.background = shop.categories.get(i.category).tint;
    return el("li", { role: "option", id: `idea-${n}`, "aria-selected": "false" }, row);
  }));
  show(hits.length > 0);
}

function show(yes) {
  list.hidden = !yes;
  box.setAttribute("aria-expanded", String(yes));
  if (!yes) { picked = -1; box.removeAttribute("aria-activedescendant"); }
}

function pick(step) {
  const rows = [...list.children];
  if (!rows.length) return;
  show(true);
  picked = (picked + step + rows.length + 1) % (rows.length + 1); // one extra stop: back in the box
  rows.forEach((row, n) => row.setAttribute("aria-selected", String(n === picked)));
  picked < rows.length ? box.setAttribute("aria-activedescendant", `idea-${picked}`) : box.removeAttribute("aria-activedescendant");
}

function search() {
  box.addEventListener("input", suggest);
  box.addEventListener("focus", () => box.value && suggest());
  box.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); pick(e.key === "ArrowDown" ? 1 : -1); }
    else if (e.key === "Escape" && !list.hidden) { e.preventDefault(); show(false); }
  });
  find.addEventListener("focusout", (e) => { if (!find.contains(e.relatedTarget)) show(false); });
  list.addEventListener("pointerdown", (e) => e.preventDefault()); // keeps the box focused until the click has landed
  list.addEventListener("click", () => { show(false); box.blur(); });
  within.addEventListener("change", size);
  find.addEventListener("submit", (e) => {
    e.preventDefault();
    const row = list.children[picked], q = box.value.trim(), c = within.value;
    show(false);
    box.blur();
    if (row) { box.value = ""; go($("a", row).getAttribute("href")); }
    else if (q) go(`/search?${new URLSearchParams({ q, ...(c && { c }) })}`);
    else if (c) go(`/c/${c}`);
    else box.focus();
  });
}

const size = () => { within.style.width = `${within.selectedOptions[0].textContent.length * 0.52 + 2.6}em`; }; // as wide as its word

// ---------- around the page

const top = () => scrollTo({ top: 0, behavior: calm.matches ? "auto" : "smooth" });

function frame() {
  const kinds = [...shop.categories.values()];
  within.append(...kinds.map((c) => el("option", { value: c.id }, c.name)));
  size();
  $("#nav").append(el("button", { onclick: drawer }, icon("menu"), "All"), link("/search?deals=1", "Today's deals"), ...kinds.map((c) => link(`/c/${c.id}`, c.name)));
  $("#open-drawer").addEventListener("click", drawer);
  $("#to-top").addEventListener("click", top);
  $("#foot").append(
    el("div", {}, el("h2", {}, "Shop"), link("/search?deals=1", "Today's deals"), link("/c/festive", "Festive"), link("/c/books", "Books and study"), link("/c/pantry", "Pantry")),
    el("div", {}, el("h2", {}, "Your account"), link("/orders", "Your orders"), link("/account/addresses", "Your addresses"), link("/account/login", "Login and security")),
    el("div", {}, el("h2", {}, "Help"), el("button", { onclick: () => openSupport() }, "Talk to support"), el("button", { onclick: () => openSupport("How do refunds work?") }, "How refunds work"),
      shop.approvers && el("a", { href: shop.approvers, target: "_blank", rel: "noopener" }, "Approvers sign in here")),
    el("div", { className: "foot-brand" }, $(".logo").cloneNode(true)));
  $("#drawer").addEventListener("click", (e) => { if (e.target === e.currentTarget || e.target.closest("a, button")) e.currentTarget.close(); });
}

function drawer() {
  const { me } = session;
  fill($("#drawer"), 
    el("div", { className: "drawer-in" },
      el("div", { className: "drawer-head" }, icon("person"), me ? `Hello, ${me.name.split(" ")[0]}` : link("/sign-in", "Hello, sign in"), el("button", { "aria-label": "Close" }, icon("close"))),
      link("/search?deals=1", "Today's deals", "drawer-row"),
      el("h2", {}, "Departments"),
      [...shop.categories.values()].map((c) => el("a", { className: "drawer-row", href: `/c/${c.id}` }, c.name, el("small", { lang: "kn" }, c.kn), el("small", { lang: "hi" }, c.hi))),
      el("h2", {}, "You"),
      link("/orders", "Your orders", "drawer-row"), link("/account", "Account", "drawer-row"),
      el("button", { className: "drawer-row", onclick: () => openSupport() }, "Support"),
      me && el("button", { className: "drawer-row", onclick: signOut }, "Sign out")));
  $("#drawer").showModal();
}

function mark() { // which department the page belongs to
  for (const a of $("#nav").querySelectorAll("a")) {
    a.pathname + a.search === location.pathname + location.search ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current");
  }
  $("#nav [aria-current]")?.scrollIntoView({ block: "nearest", inline: "nearest" });
  const query = new URLSearchParams(location.search);
  if (location.pathname === "/search") { box.value = query.get("q") ?? ""; within.value = query.get("c") ?? ""; }
  else { box.value = ""; within.value = location.pathname.match(/^\/c\/(.+)/)?.[1] ?? ""; }
  size();
}

try {
  await open();
  frame();
  search();
  greet();
  count();
  on("me", greet);
  on("cart", count);
  on("page", mark);
  startSupport();
  start(ROUTES);
} catch (error) {
  console.error(error);
  fill($("#page"), el("div", { className: "nothing" }, el("h1", {}, "The shop did not open"), el("p", {}, "Check that the app is running, then try again."), el("button", { className: "btn", onclick: () => location.reload() }, "Try again")));
}
