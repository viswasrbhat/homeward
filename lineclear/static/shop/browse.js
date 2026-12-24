// A department, a search or a list of deals, with filters at the side.

import { picture } from "../art.js";
import { $, api, el, fill, icon } from "../ui.js";
import { card, link } from "./parts.js";
import { DEAL, off, shop, things } from "./store.js";

const PRICES = [["Under ₹500", "0-499"], ["₹500 to ₹1,000", "500-1000"], ["₹1,000 to ₹2,500", "1000-2500"], ["₹2,500 to ₹10,000", "2500-10000"], ["Above ₹10,000", "10001-"]];
const SORTS = [["", "Best match"], ["low", "Price, low to high"], ["high", "Price, high to low"], ["stars", "Customer rating"], ["off", "Biggest discount"]];
const ORDER = {
  low: (a, b) => a.price - b.price, high: (a, b) => b.price - a.price, off: (a, b) => off(b) - off(a), stars: (a, b) => b.stars - a.stars || b.ratings - a.ratings,
};

export function browse({ id, query }) {
  const words = (query.get("q") ?? "").trim(), set = Object.fromEntries(["price", "stars", "deals", "best", "stock", "sort"].map((k) => [k, query.get(k) ?? ""]));
  let inside = id ?? query.get("c") ?? "", found = null, gone = false;
  const place = shop.categories.get(inside);
  const title = words ? `Results for “${words}”` : set.deals && !id ? "Today's deals" : set.best && !id ? "Loved by almost everyone" : place?.name ?? "Everything";

  const count = el("p", { className: "tally", role: "status" }), hint = el("p", { className: "meant" }), grid = el("div", { className: "grid" }), side = el("div", { className: "filters-in" });
  const wide = matchMedia("(min-width: 900px)"), filters = el("details", { className: "filters", open: wide.matches }, el("summary", {}, icon("filter"), "Filters"), side);
  const widen = () => { filters.open = wide.matches; };
  wide.addEventListener("change", widen);

  const base = () => (found ? found.map((slug) => shop.items.get(slug)) : [...shop.items.values()].sort((a, b) => b.ratings - a.ratings));
  const passes = {
    department: (i) => !inside || i.category === inside,
    price: (i) => { if (!set.price) return true; const [from, to] = set.price.split("-").map(Number); return i.price >= from && (!to || i.price <= to); },
    stars: (i) => !set.stars || i.stars >= 4.5,
    best: (i) => !set.best || i.stars >= 4.6,
    deals: (i) => !set.deals || off(i) >= DEAL,
    stock: (i) => !set.stock || shop.left[i.id] > 0,
  };
  const matching = (except = "") => base().filter((i) => Object.entries(passes).every(([name, test]) => name === except || test(i)));

  function change(key, value) {
    if (key === "c") inside = value; else set[key] = value;
    const now = new URLSearchParams({ ...(words && { q: words }), ...(!id && inside && { c: inside }), ...Object.fromEntries(Object.entries(set).filter(([, v]) => v)) });
    history.replaceState(history.state, "", `${location.pathname}${String(now) && `?${now}`}`);
    draw();
  }

  const tick = (key, label, on) => el("label", { className: "tick" }, el("input", { type: "checkbox", checked: Boolean(set[key]), onchange: (e) => change(key, e.target.checked ? on : "") }), label);
  const choice = (group, value, label, now, n) => el("label", { className: "tick" }, el("input", { type: "radio", name: group, checked: now === value, onchange: () => change(group, value) }), label, n !== undefined && el("small", {}, n));

  function drawSide() {
    const near = matching("department"), focused = document.activeElement?.closest?.(".tick")?.textContent;
    const departments = [...shop.categories.values()].map((c) => [c, near.filter((i) => i.category === c.id).length]).filter(([c, n]) => n || c.id === inside);
    fill(side,
      el("fieldset", {}, el("legend", {}, "Department"), id
        ? [...shop.categories.values()].map((c) => el("a", { className: "pick-place", href: `/c/${c.id}`, ...(c.id === id && { "aria-current": "page" }) }, c.name))
        : [choice("c", "", "All", inside), ...departments.map(([c, n]) => choice("c", c.id, c.name, inside, n))]),
      el("fieldset", {}, el("legend", {}, "Price"), choice("price", "", "Any price", set.price), PRICES.filter(([, range]) => set.price === range || matching("price").some((i) => fits(i, range))).map(([label, range]) => choice("price", range, label, set.price))),
      el("fieldset", {}, el("legend", {}, "Show only"), tick("stars", "4.5 stars and up", "1"), tick("deals", `${DEAL}% off or more`, "1"), tick("stock", "In stock", "1")));
    if (focused) [...side.querySelectorAll(".tick")].find((t) => t.textContent.replace(/\d+$/, "") === focused.replace(/\d+$/, ""))?.querySelector("input").focus();
  }

  function draw() {
    const items = matching();
    if (ORDER[set.sort]) items.sort(ORDER[set.sort]);
    drawSide();
    count.textContent = things(items.length);
    grid.className = items.length ? "grid" : "grid none";
    fill(grid, ...(items.length ? items.map(card) : [empty()]));
  }

  function empty() {
    const elsewhere = inside && !id ? matching("department").length : 0;
    if (elsewhere) { // the words fit, only not in this department
      return el("div", { className: "nothing" }, el("h2", {}, `Nothing in ${shop.categories.get(inside).name}`), el("p", {}, `Other departments have ${things(elsewhere)}.`),
        el("button", { className: "btn", onclick: () => change("c", "") }, "Show all departments"));
    }
    const filtered = inside && !id || ["price", "stars", "deals", "stock", "best"].some((k) => set[k]);
    return el("div", { className: "nothing" }, el("h2", {}, filtered ? "Nothing matches these filters" : "Nothing found"), el("p", {}, filtered ? "Take one away to see more." : "Try a shorter word, or open a department."),
      filtered ? el("button", { className: "btn", onclick: () => { ["price", "stars", "deals", "stock", "best"].forEach((k) => { set[k] = ""; }); change("c", id ?? ""); } }, "Clear filters")
        : el("div", { className: "ways" }, [...shop.categories.values()].slice(0, 8).map((c) => link(`/c/${c.id}`, c.name, "chip"))));
  }

  async function look() {
    fill(grid, ...Array.from({ length: 8 }, () => el("div", { className: "card ghosted", "aria-hidden": "true" }, el("div", { className: "tile" }), el("i"), el("i"))));
    try {
      const { items, meant } = await api(`/api/search?${new URLSearchParams({ q: words })}`);
      found = items;
      if (meant) fill(hint, "Showing results for ", el("b", {}, meant), ".");
    } catch { // the plain way still works while search is busy
      const parts = words.toLowerCase().split(/\s+/);
      found = [...shop.items.values()].filter((i) => parts.every((w) => `${i.name} ${i.blurb}`.toLowerCase().includes(w))).map((i) => i.id);
    }
    if (!gone) draw();
  }

  const sort = el("select", { id: "sort", onchange: (e) => change("sort", e.target.value) }, SORTS.map(([value, label]) => el("option", { value, selected: value === set.sort }, label)));
  const node = el("div", { className: "browse" },
    el("header", { className: `browse-head ${place && id ? "with-sign" : ""}` },
      place && id && el("span", { className: "sign-item" }, picture(shop.items.get(place.sign))),
      el("div", {}, el("h1", {}, title), hint, count),
      el("p", { className: "sort" }, el("label", { htmlFor: "sort" }, "Sort by"), sort)),
    filters, grid);
  if (place && id) $(".browse-head", node).style.setProperty("--tint", place.tint);
  $(".browse-head", node).classList.toggle("dark", id === "festive");
  words ? look() : draw();
  return { title, node, leave: () => { gone = true; wide.removeEventListener("change", widen); } };
}

const fits = (i, range) => { const [from, to] = range.split("-").map(Number); return i.price >= from && (!to || i.price <= to); };
