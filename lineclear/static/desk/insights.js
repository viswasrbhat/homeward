// Insights: how much the agent does alone, how fast people decide, and why customers ask.

import { $, api, el, fill, rupees, toast } from "../ui.js";
import { day, plural } from "./person.js";

const long = (s) => (s === null ? "None yet" : s < 60 ? `${s} sec` : s < 3600 ? `${Math.round(s / 60)} min` : s < 172800 ? `${Math.round(s / 3600)} h` : `${Math.round(s / 86400)} days`);
const ticks = (most) => { const step = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000].find((n) => most / n <= 4) ?? Math.ceil(most / 4); return Array.from({ length: Math.max(1, Math.ceil(most / step)) }, (_, i) => (i + 1) * step); };

export function mountInsights() {
  const page = $("#insights"), box = $("#figures"), span = $("#span");
  let ready = false, soon, asked = 0;

  async function load() {
    const mine = ++asked;
    box.classList.add("loading");
    const r = await api(`/api/desk/insights?days=${span.value}`).catch((e) => toast(e.message));
    if (mine !== asked) return;
    box.classList.remove("loading");
    if (r) draw(r);
  }

  function draw(r) {
    const chats = r.alone + r.passed, { approved, rejected, refused } = r.outcomes;
    fill(box,
      el("dl", { className: "timetable" },
        figure("Answered by the AI alone", chats ? `${Math.round((r.alone / chats) * 100)}%` : "None yet", chats ? `${r.alone} of ${plural(chats, "chat")}` : ""),
        figure("Usual wait for a decision", long(r.wait), approved + rejected ? plural(approved + rejected, "decision") : ""),
        figure("Paid back", rupees(r.paid), plural(approved, "approved request"))),
      el("section", { className: "card wide" }, el("header", {}, el("h2", {}, "Chats each day"), key()), chats ? columns(r.chats) : none("No chats in these days."), chats > 0 && table(r.chats)),
      el("section", { className: "card" }, el("h2", {}, "Why customers want refunds"), ranked(r.refunds, "No refund requests in these days.")),
      el("section", { className: "card" }, el("h2", {}, "Why chats go to a person"), ranked(r.handed, "No chat went to a person.")),
      el("section", { className: "card" }, el("h2", {}, "What became of requests"),
        ranked(approved + rejected + refused ? [{ label: "Approved", n: approved }, { label: "Rejected", n: rejected }, { label: "Refused by the rules", n: refused }] : [], "Nothing decided in these days.")));
  }

  const figure = (label, big, small) => el("div", {}, el("dt", {}, label), el("dd", {}, big, small && el("small", {}, small)));
  const none = (text) => el("p", { className: "quiet-line" }, text);
  const key = () => el("ul", { className: "legend" }, el("li", {}, el("i", { className: "alone" }), "AI alone"), el("li", {}, el("i", { className: "passed" }), "With a person"));

  // Each day is a column. A day opens its numbers on hover, touch or focus.
  function columns(days) {
    const marks = ticks(Math.max(...days.map((d) => d.alone + d.passed))), top = marks.at(-1), every = days.length > 10 ? 5 : 1;
    const tip = el("div", { className: "tip", hidden: true, "aria-hidden": "true" });
    const plot = el("div", { className: "plot", role: "group", "aria-label": "Chats each day" },
      marks.map((n) => { const line = el("span", { className: "mark" }, el("small", {}, n)); line.style.bottom = `${(n / top) * 100}%`; return line; }),
      el("div", { className: "days" }, days.map((d, i) => {
        const all = d.alone + d.passed, part = (n, name) => { if (!n) return null; const bar = el("i", { className: name }); bar.style.height = `${(n / top) * 100}%`; return bar; };
        const show = () => {
          fill(tip, el("b", {}, day(d.day)), el("span", {}, el("i", { className: "alone" }), el("strong", {}, d.alone), "AI alone"), el("span", {}, el("i", { className: "passed" }), el("strong", {}, d.passed), "With a person"));
          tip.hidden = false;
          tip.style.left = `${((i + 0.5) / days.length) * 100}%`;
          tip.dataset.side = i > days.length / 2 ? "left" : "right";
        };
        return el("div", { className: "day", role: "img", tabIndex: all ? 0 : -1, "aria-label": `${day(d.day)}: ${d.alone} by the AI alone, ${d.passed} with a person`,
          onpointerenter: show, onfocus: show, onpointerleave: () => { tip.hidden = true; }, onblur: () => { tip.hidden = true; } },
          el("div", { className: "stack" }, part(d.passed, "passed"), part(d.alone, "alone")), el("small", {}, (days.length - 1 - i) % every === 0 && day(d.day)));
      }), tip));
    return plot;
  }

  const table = (days) => el("details", { className: "as-table" }, el("summary", {}, "Show as a table"),
    el("table", {}, el("thead", {}, el("tr", {}, ["Day", "AI alone", "With a person"].map((t) => el("th", { scope: "col" }, t)))),
      el("tbody", {}, days.filter((d) => d.alone + d.passed).map((d) => el("tr", {}, el("td", {}, day(d.day)), el("td", {}, d.alone), el("td", {}, d.passed))))));

  function ranked(rows, empty) {
    const most = Math.max(...rows.map((r) => r.n));
    return rows.length ? el("ul", { className: "ranked" }, rows.map((r) => {
      const bar = el("i");
      bar.style.width = `${(r.n / most) * 100}%`;
      return el("li", {}, el("span", {}, r.label), el("b", {}, r.n), el("div", { "aria-hidden": "true" }, r.n > 0 && bar));
    })) : none(empty);
  }

  span.addEventListener("change", load);

  return {
    set: () => { ready = true; if (!page.hidden) load(); },
    show: () => { if (ready) load(); },
    changed: () => { if (!page.hidden) { clearTimeout(soon); soon = setTimeout(load, 400); } },
  };
}
