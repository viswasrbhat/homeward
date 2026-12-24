// History: who did what, newest first. Nothing in it can be changed.

import { $, api, el, fill, rupees, toast } from "../ui.js";
import { when } from "./person.js";

const TONE = [[/paid back|approved/, "paid"], [/refused|rejected|stopped|wrong/, "blocked"], [/person|asked|sent a/, "pending"]];
const capital = (text) => text[0].toUpperCase() + text.slice(1);

export function mountHistory(frame) {
  const find = $("#find"), by = $("#by");
  let rows = [], ready = false, soon;

  async function load() {
    rows = (await api("/api/desk/history").catch((e) => toast(e.message))) ?? rows;
    const who = by.value, names = [...new Set(rows.map((r) => r.actor))].sort();
    fill(by, el("option", { value: "" }, "Everyone"), names.map((n) => el("option", { value: n }, capital(n))));
    by.value = names.includes(who) ? who : "";
    draw();
  }

  function draw() {
    const words = find.value.trim().toLowerCase();
    const found = rows.filter((r) => (!by.value || r.actor === by.value) && `${r.order_id ?? ""} ${r.customer ?? ""} ${r.actor} ${r.action}`.toLowerCase().includes(words));
    fill($("#rows"), found.length ? found.map(row) : el("tr", {}, el("td", { colSpan: 6 }, "Nothing found")));
  }

  const row = (r) => el("tr", { className: TONE.find(([test]) => test.test(r.action))?.[1] ?? "" },
    el("td", {}, when(r.at)), el("td", {}, capital(r.actor)),
    el("td", {}, el("i"), capital(r.action), r.detail && !/^(order |₹)/.test(r.detail) && el("small", {}, r.detail.replaceAll("_", " "))),
    el("td", {}, r.order_id),
    el("td", {}, r.customer_id && !/^guest-/.test(r.customer_id) ? el("a", { href: `/desk/customers#${r.customer_id}`, "data-view": "customers" }, r.customer) : r.customer),
    el("td", {}, r.amount && rupees(r.amount)));

  find.addEventListener("input", draw);
  by.addEventListener("change", draw);

  return {
    set: () => { ready = true; if (!$("#history").hidden) load(); },
    show: () => { if (ready) load(); },
    changed: () => { if (!$("#history").hidden) { clearTimeout(soon); soon = setTimeout(load, 300); } },
  };
}
