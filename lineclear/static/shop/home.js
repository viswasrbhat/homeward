// The front page: the station at night, a board of deals, and the departments.

import { picture } from "../art.js";
import { mountScene } from "../scene.js";
import { calm, el, fill, rupees } from "../ui.js";
import { link, shelf, tile } from "./parts.js";
import { DEAL, off, seen, shop } from "./store.js";

const QUADS = [
  ["Make better chai", "electric-kettle assam-tea-500-g chai-glasses-set-of-6 ceramic-mug", "/c/kitchen", "See kitchen"],
  ["Set up a desk", "desk-lamp mechanical-keyboard office-chair fountain-pen", "/c/furniture", "See furniture"],
  ["Pack for the night train", "cabin-suitcase pullover-hoodie power-bank-20-000-mah the-last-train-to-mysuru", "/c/shoes-bags", "See shoes and bags"],
  ["Play on Sunday", "cricket-bat football badminton-racket carrom-board", "/c/sports", "See sports"],
];

export function home() {
  const all = [...shop.items.values()].filter((i) => shop.left[i.id]);
  const deals = all.filter((i) => off(i) >= DEAL && i.category !== "festive").sort((a, b) => off(b) - off(a) || b.ratings - a.ratings);
  const day = Math.floor(Date.now() / 864e5) % Math.max(1, Math.floor(deals.length / 4)) * 4; // starts with other ones tomorrow
  const looked = seen.ids.map((id) => shop.items.get(id));
  const host = el("div", { className: "scene" }), scene = mountScene(host), board = departures([...deals.slice(day), ...deals.slice(0, day)]);
  return {
    node: el("div", { className: "home" },
      el("section", { className: "hero" }, host, el("div", { className: "hero-in" },
        el("div", { className: "hero-say" }, headline(), el("p", { className: "promise-line" }, `Free delivery above ${rupees(shop.delivery.free_above)}. Returns for 30 days.`)), board.node)),
      el("div", { className: "quads" }, QUADS.map(quad)),
      shelf("Today's deals", deals.slice(0, 14), ["/search?deals=1", "See all deals"]),
      signs(),
      looked.length > 2 && shelf("Keep looking", looked),
      shelf("Loved by almost everyone", all.filter((i) => i.stars >= 4.6 && i.category !== "festive").sort((a, b) => b.ratings - a.ratings).slice(0, 14), ["/search?best=1", "See all"]),
      el("div", { className: "night" }, shelf("Lights, lamps and rangoli", all.filter((i) => i.category === "festive"), ["/c/festive", "See festive"])),
      shelf("Under ₹500", all.filter((i) => i.price < 500 && i.category !== "festive").sort((a, b) => b.ratings - a.ratings).slice(0, 14), ["/search?price=0-499", "See all"])),
    shown() { board.turn(); scene.setWaiting([{ key: "parcels", label: "Parcels", tone: "wait" }], true); },
  };
}

// ---------- "trained" is a train: a letter in each carriage, and it pulls in when the page opens

const ENGINE = `<svg viewBox="0 0 74 60" aria-hidden="true"><g class="puffs" fill="#dfe5f7"><circle cx="55" cy="4" r="5"/><circle cx="55" cy="4" r="5"/><circle cx="55" cy="4" r="5"/></g>
  <path d="M4 12H30V44H4z" fill="#b3261c"/><path d="M0 7H34V13H0z" fill="#e23a2e"/><path d="M9 18H25V29H9z" fill="#ffe9ad"/><path d="M30 24H57A10 10 0 0 1 67 34V44H30z" fill="#e23a2e"/><path d="M30 29H64" stroke="#ff9a8c" stroke-width="2.500"/>
  <path d="M50 24L48 10H62L60 24z" fill="#141a2e"/><path d="M46.500 7.500H63.500V11.500H46.500z" fill="#ffc527"/><circle cx="67" cy="32" r="4" fill="#fff8df"/><path d="M2 42H68V48H2z" fill="#141a2e"/><path d="M67 48H74L67 40z" fill="#ffc527"/>
  <g fill="#141a2e" stroke="#ffc527" stroke-width="2.200"><g class="w"><circle cx="14" cy="50" r="8.500"/><path d="M14 42v16M6 50h16"/></g><g class="w"><circle cx="36" cy="51.500" r="7"/><path d="M36 45v13M29.500 51.500h13"/></g><g class="w"><circle cx="54" cy="51.500" r="7"/><path d="M54 45v13M47.500 51.500h13"/></g></g></svg>`;

function headline() {
  const engine = el("span", { className: "engine" }), train = el("span", { className: "train-word" }, [..."TRAINED"].map((letter) => el("span", { className: "wagon" }, letter, el("i"), el("i"))), engine);
  engine.innerHTML = ENGINE;
  train.addEventListener("animationend", (e) => { if (e.target === train) train.classList.add("in"); });
  return el("h1", {}, el("span", { className: "hidden" }, "Everything, trained to your door"), el("span", { "aria-hidden": "true" }, "Everything, ", el("span", { className: "tunnel" }, train), " to your door"));
}

function quad([title, ids, href, words]) {
  return el("section", { className: "quad" }, el("h2", {}, title),
    el("div", { className: "quad-in" }, ids.split(" ").map((id) => {
      const item = shop.items.get(id);
      return el("a", { className: "small", href: `/p/${id}` }, tile(item), el("span", {}, item.name.replace(/, .*/, "")), el("b", {}, rupees(item.price)));
    })), link(href, words));
}

// ---------- a split-flap board, like the ones over a platform

const ROWS = 4;

function departures(items) {
  const rows = Array.from({ length: ROWS }, () => el("a", {}, ["name", "was", "now", "cut"].map((part) => el("span", { className: `flap flap-${part}`, "aria-hidden": "true" }))));
  let at = -ROWS;
  function turn() {
    at = (at + ROWS) % (Math.floor(items.length / ROWS) * ROWS);
    rows.forEach((row, n) => {
      const item = items[at + n], words = [item.name, rupees(item.was), rupees(item.price), `${off(item)}% off`];
      row.href = `/p/${item.id}`;
      row.setAttribute("aria-label", `${item.name}, ${rupees(item.price)}, ${off(item)}% off`);
      [...row.children].forEach((flap, m) => roll(flap, words[m], n * 70 + m * 45));
    });
  }
  return { turn, node: el("div", { className: "departures" },
    el("div", { className: "departures-head" }, el("h2", {}, "Today's deals"), el("button", { onclick: turn }, "Next four")), el("ul", {}, rows.map((row) => el("li", {}, row)))) };
}

function roll(node, text, delay) {
  const before = node.shows ?? "";
  node.shows = text;
  if (calm.matches || document.hidden) { node.textContent = text; return; }
  const half = (side, words, more = "") => el("span", { className: `half ${side} ${more}` }, words);
  const falls = half("upper", before, "leaf"), lands = half("lower", text, "leaf");
  fill(node, half("upper", text), half("lower", before), falls, lands);
  const flat = "perspective(400px) rotateX(0deg)";
  falls.animate([{ transform: flat }, { transform: "perspective(400px) rotateX(-90deg)" }], { duration: 130, delay, easing: "ease-in", fill: "both" });
  lands.animate([{ transform: "perspective(400px) rotateX(90deg)" }, { transform: flat }], { duration: 190, delay: delay + 130, easing: "cubic-bezier(.3,1.3,.6,1)", fill: "both" })
    .finished.then(() => { if (falls.isConnected) node.textContent = text; }, () => {});
}

// ---------- every department has a name board on its own platform

function signs() {
  return el("section", { className: "signs", "aria-labelledby": "signs-title" }, el("h2", { id: "signs-title" }, "Departments"),
    el("ul", {}, [...shop.categories.values()].map((c) => el("li", {}, el("a", { className: "sign", href: `/c/${c.id}` },
      el("span", { className: "sign-board" }, el("span", { lang: "kn", "aria-hidden": "true" }, c.kn), el("strong", {}, c.name), el("span", { lang: "hi", "aria-hidden": "true" }, c.hi)),
      el("span", { className: "sign-item" }, picture(shop.items.get(c.sign))))))));
}
