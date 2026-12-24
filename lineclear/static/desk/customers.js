// Customers: find someone by name, email or order number, and see everything they bought and asked for.

import { picture } from "../art.js";
import { standing } from "../chat.js";
import { $, api, el, fill, icon, rupees, toast } from "../ui.js";
import { day, facts, plural, roundel, when } from "./person.js";

const STOPS = ["Ordered", "Packed", "Shipped", "Out for delivery", "Delivered"];
const narrow = matchMedia("(max-width: 899px)");

export function mountCustomers(frame) {
  const page = $("#customers"), list = $("#people"), profile = $("#profile"), seek = $("#who-is");
  let found = [], open = "", wanted = "", ready = false, soon, asked = 0;

  async function search() {
    const mine = ++asked, words = seek.value.trim();
    const people = await api(`/api/desk/customers?q=${encodeURIComponent(words)}`).catch((e) => toast(e.message));
    if (!people || mine !== asked) return;
    found = people;
    draw();
    if (words && found.length === 1 && !narrow.matches) choose(found[0].id); // no need to click the only one
  }

  function draw() {
    fill(list, found.map((p) => {
      const node = el("button", { className: "talk", onclick: () => frame.go(`/desk/customers#${p.id}`) },
        roundel(p.name), el("b", {}, p.name), el("small", {}, p.orders ? plural(p.orders, "order") : ""), el("span", {}, p.email ?? "Sample customer"));
      if (p.id === open) node.setAttribute("aria-current", "true");
      return node;
    }), !found.length && el("p", { className: "quiet-line" }, seek.value.trim() ? "Nobody found. Try part of the name." : "No customers yet."));
  }

  async function choose(id) {
    open = id;
    page.toggleAttribute("data-open", Boolean(id));
    frame.opened("customers", id);
    draw();
    if (!id) return fill(profile, el("div", { className: "nobody" }, el("p", {}, "Choose a customer to see their orders.")));
    const them = await api(`/api/desk/customers/${id}`).catch((e) => { toast(e.message); if (e.status === 404) choose(""); });
    if (them && open === id) show(them);
  }

  function show(p) {
    const looked = seek.value.trim(), unfolded = new Set([...profile.querySelectorAll("details[open]")].map((d) => d.dataset.id));
    if (/^\d+$/.test(looked)) unfolded.add(looked); // they searched for this very order
    fill(profile, el("div", { className: "sheet-of" },
      el("header", { className: "who-head" }, el("button", { className: "back", "aria-label": "All customers", onclick: () => frame.go("/desk/customers") }, icon("left")), roundel(p.name),
        el("div", {}, el("h2", {}, p.name), el("p", {}, [p.email, facts(p)].filter(Boolean).join(". "))),
        p.messages.length > 0 && el("a", { className: "btn dark", href: `/desk/chats#${p.id}`, "data-view": "chats" }, "Open chat")),
      p.requests.length > 0 && [el("h3", {}, "Requests"), el("ul", { className: "asked" }, p.requests.map(request))],
      el("h3", {}, "Orders"), p.orders.length ? p.orders.map((o) => order(o, unfolded.has(String(o.id)))) : el("p", { className: "quiet-line" }, "Nothing bought yet.")));
  }

  const OUTCOME = { pending: "Waits for approval", approved: "Approved", rejected: "Not approved", paid: "Approved", blocked: "Stopped by the rules" };

  const request = (r) => el("li", { className: r.status }, el("i"), el("b", {}, `${r.kind === "refund" ? "Refund" : "Cancellation"} of ${r.order_id}`), el("span", {}, r.money),
    r.status === "pending" ? el("a", { href: `/desk#r${r.id}`, "data-view": "requests" }, "Decide now")
      : el("span", {}, `${OUTCOME[r.status]}${r.status === "blocked" ? "" : ` by ${r.decided_by}`}`, r.note && el("small", {}, r.note)), el("time", {}, when(r.decided_at ?? r.created_at)));

  function order(o, unfolded) {
    const [tone, text] = standing(o, o.request), shot = el("span", { className: "shot" }, o.picture && picture(o.picture));
    if (o.picture) shot.style.background = o.picture.tint;
    const size = [o.size && `size ${o.size}`, o.qty > 1 && `${o.qty} pieces`].filter(Boolean).join(", ");
    return el("details", { className: "bought", "data-id": o.id, open: unfolded },
      el("summary", {}, shot, el("span", {}, el("b", {}, o.item), el("small", {}, `${o.id}${size && `, ${size}`}`)), el("span", { className: `state ${tone}` }, el("i"), text), el("b", { className: "sum" }, rupees(o.amount)), icon("down")),
      el("div", { className: "inside" },
        el("ol", { className: "journey" }, STOPS.map((name, n) => el("li", { className: n <= o.stop ? "been" : "" }, name, el("small", {}, reached(o, n))))),
        o.purchase && el("p", {}, `Paid by ${o.purchase.paid_by}. ${sentTo(o.purchase.address)}`)));
  }

  const reached = (o, n) => (o.stops[n] ? when(o.stops[n]) : n === 0 ? day(o.ordered_on) : n === 4 ? (o.stop === 4 ? day(o.expected_on) : `due ${day(o.expected_on)}`) : "");
  const sentTo = (a) => (a.name ? `Sent to ${[a.name, a.line, a.area, `${a.city} ${a.pin}`].filter(Boolean).join(", ")}.` : "");

  seek.addEventListener("input", () => { clearTimeout(soon); soon = setTimeout(search, 180); });

  return {
    set() { ready = true; if (!page.hidden) this.show(wanted || open); },
    async show(key) {
      wanted = key;
      if (!ready) return;
      await search();
      if (wanted === key) choose(key || (narrow.matches ? "" : open || found[0]?.id || ""));
    },
    changed: (id) => { if (!page.hidden && id === open) choose(id); }, // a request of theirs has been decided
  };
}
