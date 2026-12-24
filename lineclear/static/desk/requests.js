// Requests: money that waits for a person. One decision at a time, with the customer's chat beside it.

import { mountApprovals } from "../approvals.js";
import { mountScene } from "../scene.js";
import { $, api, el, glide, rupees, toast } from "../ui.js";
import { bubble } from "../chat.js";
import { facts, roundel, story } from "./person.js";

const REST = `<svg viewBox="0 0 220 120" aria-hidden="true"><circle cx="172" cy="30" r="15" fill="#ffe7a6"/><path d="M8 103H212" stroke="#8b95b3" stroke-width="4" stroke-linecap="round"/>
<path d="M22 109h12M50 109h12M78 109h12M106 109h12M134 109h12M162 109h12M190 109h12" stroke="#b8c0d6" stroke-width="5" stroke-linecap="round"/>
<g transform="translate(62 14) scale(1.42)"><path d="M42 9H49V21H42z" fill="#8f1f17"/><path d="M10.500 26.500V48A6 6 0 0 0 16.500 54H47.500A6 6 0 0 0 53.500 48V26.500L32 8.500z" fill="#ffc527"/><path d="M5.500 28.500L32 6.500L58.500 28.500" fill="none" stroke="#e23a2e" stroke-width="6.400" stroke-linecap="round" stroke-linejoin="round"/><circle cx="32" cy="21.500" r="4.700" fill="#fff8df" stroke="#141a2e" stroke-width="2.400"/><path d="M15.500 31.500A2 2 0 0 1 17.500 29.500H26V40H15.500zM38 29.500H46.500A2 2 0 0 1 48.500 31.500V40H38z" fill="#141a2e"/><path d="M28.500 54V34.500A3.500 3.500 0 0 1 35.500 34.500V54z" fill="#e23a2e"/><circle cx="19.500" cy="47.300" r="2.500" fill="#fff8df"/><circle cx="44.500" cy="47.300" r="2.500" fill="#fff8df"/><circle cx="20" cy="58" r="5" fill="#141a2e"/><circle cx="44" cy="58" r="5" fill="#141a2e"/></g></svg>`;

export function mountRequests(frame) {
  const beside = $("#beside"), log = el("div", { className: "log", tabIndex: 0, "aria-label": "Their chat" });
  let open = null;

  const desk = mountApprovals({
    list: $("#list"), done: $("#done"), work: $("#work"), scene: mountScene($("#scene")), onOpen,
    onName: (cid) => frame.go(`/desk/customers#${cid}`), nameTitle: "See this customer",
    empty: () => { const box = el("div", { className: "clear rest" }); box.innerHTML = REST; box.append(el("h2", {}, "Nothing waits"), el("p", {}, "New requests pull in here by themselves.")); return box; },
    onChange: ({ waiting, paid }) => {
      $("#waiting").textContent = waiting ? `${waiting} waiting` : "All clear";
      $("#paid").textContent = `${rupees(paid)} paid back today`;
      $("#settled").hidden = !$("#done").children.length;
      frame.count("requests", waiting);
    },
  });

  function onOpen(row, key) {
    open = row && { key, customer: row.customer_id };
    beside.hidden = !row;
    frame.opened("requests", key);
    if (!row) return;
    beside.replaceChildren(el("header", {}, roundel(row.customer), el("h2", {}, row.customer), el("p", {})), log);
    log.replaceChildren();
    read();
  }

  async function read() {
    const { key, customer } = open;
    const them = await api(`/api/desk/customers/${customer}`).catch((e) => toast(e.message));
    if (!them || open?.key !== key) return;
    beside.querySelector("header p").textContent = facts(them);
    log.replaceChildren(...story(them.messages));
    log.scrollTop = log.scrollHeight;
  }

  return {
    ...desk,
    set(state) { desk.set(state); if (open) read(); }, // something may have been said while the line was down
    show(key) { if (/^r\d+$/.test(key) && key !== desk.active) desk.open(key); else frame.opened("requests", desk.active); },
    at: () => desk.active ?? "",
    said(m) {
      if (m.customer_id !== open?.customer || log.querySelector(`[data-id="${m.id}"]`)) return;
      log.append(bubble(m));
      log.scrollTo({ top: log.scrollHeight, behavior: glide() });
    },
  };
}
