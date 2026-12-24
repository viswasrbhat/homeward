// Chats: everyone who has written, with the ones who need a person on top. Anyone on the team can step in.

import { bubble, stub } from "../chat.js";
import { $, ago, api, el, fill, glide, icon, toast } from "../ui.js";
import { facts, roundel, story } from "./person.js";

const GROUPS = [["needs", "Need a person"], ["person", "With a person"], ["ai", "With the AI"]];
const stateOf = (r) => (!r.case ? "ai" : !r.case.replied || r.case.since.length ? "needs" : "person");
const first = (r) => (r.guest ? r.customer : r.customer.split(" ")[0]);
const narrow = matchMedia("(max-width: 899px)");

export function mountChats(frame) {
  const page = $("#chats"), list = $("#talks"), thread = $("#thread"), beside = $("#chat-beside");
  const rows = new Map(), nodes = new Map(), drafts = new Map(); // drafts keep a half-typed answer while someone looks elsewhere
  let open = "", wanted = "", people = [], ready = false;

  const log = el("div", { className: "log", tabIndex: 0, role: "log", "aria-label": "Messages" });
  const head = el("header", { className: "thread-head" }), note = el("div", { className: "note" }), holder = el("div", { className: "holder" });
  const box = el("textarea", { id: "answer", rows: 1, maxLength: 1000, autocomplete: "off", enterkeyhint: "send", placeholder: "Write an answer…",
    oninput: () => drafts.set(open, box.value), onkeydown: (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } } });
  const form = el("form", { className: "say", onsubmit: (e) => { e.preventDefault(); send(); } },
    el("label", { className: "hidden", htmlFor: "answer" }, "Your answer"), box, el("button", { "aria-label": "Send" }, icon("send")));

  // ---------- the list

  function draw() {
    const all = [...rows.values()].sort((a, b) => b.id - a.id), groups = Object.fromEntries(GROUPS.map(([name]) => [name, all.filter((r) => stateOf(r) === name)]));
    groups.needs.sort((a, b) => a.case.created_at.localeCompare(b.case.created_at)); // whoever waits longest is first
    fill(list, GROUPS.map(([name, label]) => groups[name].length > 0 && el("section", { className: name }, el("h2", {}, label), groups[name].map(line))),
      !all.length && ready && el("p", { className: "quiet-line" }, "Nobody has written yet."));
    frame.count("chats", groups.needs.length);
  }

  function line(r) {
    if (!nodes.has(r.customer_id)) nodes.set(r.customer_id, el("button", { className: "talk", onclick: () => frame.go(`/desk/chats#${r.customer_id}`) }));
    const node = nodes.get(r.customer_id), state = stateOf(r);
    r.customer_id === open ? node.setAttribute("aria-current", "true") : node.removeAttribute("aria-current");
    const waits = state === "needs", words = waits ? r.case.since.at(-1) ?? (r.case.said.split("\n").at(-1) || r.text) : r.text;
    fill(node, roundel(r.customer, state), el("b", {}, r.customer), el("small", {}, ago(waits ? r.case.created_at : r.at)),
      el("span", {}, !waits && r.role === "person" && `${r.author === frame.name ? "You" : r.author}: `, words));
    return node;
  }

  function order() { // as on the screen
    return [...list.querySelectorAll(".talk")].map((node) => [...nodes].find(([, n]) => n === node)[0]);
  }

  // ---------- one chat

  async function choose(id) {
    const changed = id !== open;
    open = id;
    page.toggleAttribute("data-open", Boolean(id));
    draw();
    frame.opened("chats", id);
    if (!id) { beside.hidden = true; return fill(thread, el("div", { className: "nobody" }, el("p", {}, "Chats with customers show up here."))); }
    if (changed) {
      fill(log);
      box.value = drafts.get(id) ?? "";
      fill(thread, head, note, log, el("footer", {}, holder, form));
      if (matchMedia("(hover: hover)").matches) box.focus({ preventScroll: true });
    }
    drawAround();
    const them = await api(`/api/desk/customers/${id}`).catch((e) => toast(e.message));
    if (!them || open !== id) return;
    fill(log, ...story(them.messages));
    log.scrollTop = log.scrollHeight;
    head.querySelector("p").textContent = them.email ?? facts(them);
    besideThem(them);
  }

  function drawAround() { // everything about the chat that is not a message
    const r = rows.get(open), c = r?.case, state = r && stateOf(r);
    if (!r) return;
    const known = head.dataset.of === open ? head.querySelector("p").textContent : "";
    head.dataset.of = open;
    fill(head, el("button", { className: "back", "aria-label": "All chats", onclick: () => frame.go("/desk/chats") }, icon("left")), roundel(r.customer, state),
      el("h2", {}, r.customer), el("p", {}, known), el("span", { className: "also", role: "status" }));
    drawOthers();
    note.hidden = !c || c.reason === "joined";
    if (!note.hidden) fill(note, el("dl", {}, [["Wants", c.summary.wants], ["Found", c.summary.found], !c.replied && ["Next", c.summary.next]].filter(Boolean).map(([k, v]) => [el("dt", {}, k), el("dd", {}, v)])),
      c.may_send && el("button", { className: "btn dark", type: "button", onclick: (e) => sendForApproval(c, e.currentTarget) }, `${c.may_send.kind === "refund" ? "Refund" : "Cancel"} this order`));
    const who = c?.replied === frame.name ? "You have" : `${c?.replied} has`;
    holder.className = `holder ${state}`;
    fill(holder, el("p", {}, el("i"), { ai: "The AI has this chat. Your answer takes it over.", person: `${who} this chat, and the AI stays quiet.`,
      needs: c?.replied ? `${first(r)} has written again.` : `${first(r)} waits for a person.` }[state]),
      c && el("button", { className: "quiet", type: "button", onclick: handBack }, "Hand back to the AI"));
  }

  function drawOthers() {
    const line = head.querySelector(".also"), names = people.filter((p) => p.name !== frame.name && p.at.includes(`chat:${open}`)).map((p) => p.name);
    if (line) line.textContent = names.length ? `${new Intl.ListFormat("en-IN").format(names)} ${names.length > 1 ? "are" : "is"} here too` : "";
  }

  function besideThem(them) {
    const waits = them.requests.filter((r) => r.status === "pending");
    beside.hidden = false;
    fill(beside, el("header", {}, el("h2", {}, them.guest ? "Not signed in" : "Orders"), !them.guest && el("a", { className: "quiet", href: `/desk/customers#${them.id}`, "data-view": "customers" }, "See everything")),
      el("div", { className: "log" }, waits.map((r) => el("a", { className: "waits", href: `/desk#r${r.id}`, "data-view": "requests" }, el("i"), `${r.kind === "refund" ? "Refund" : "Cancellation"} of ${r.money} waits for approval`)),
        them.orders.length ? el("ul", { className: "tickets" }, them.orders.map((o) => el("li", {}, stub(o, o.request)))) : el("p", { className: "quiet-line" }, them.guest ? "They get general answers until they sign in." : "Nothing bought yet.")));
  }

  async function send() {
    const text = box.value.trim(), to = open;
    if (!text) return box.focus();
    box.value = "";
    drafts.delete(to);
    try { message(await api(`/api/desk/customers/${to}/reply`, { text })); }
    catch (error) { drafts.set(to, text); if (open === to) box.value = text; toast(error.message); }
  }

  // The request opens on the Requests page, where people approve it.
  async function sendForApproval(c, button) {
    button.disabled = true;
    try {
      const r = await api(`/api/desk/cases/${c.id}/request`, {});
      frame.request(r);
      frame.go(`/desk#r${r.id}`);
    } catch (error) { button.disabled = false; toast(error.message); }
  }

  async function handBack() {
    const { customer } = rows.get(open);
    try { await api(`/api/desk/customers/${open}/hand-back`, {}); toast(`The AI answers ${customer} again`); } catch (error) { toast(error.message); }
  }

  function message(m) {
    if (m.customer_id !== open || log.querySelector(`[data-id="${m.id}"]`)) return;
    log.append(bubble(m));
    log.scrollTo({ top: log.scrollHeight, behavior: glide() });
  }

  setInterval(() => { if (!document.hidden && !page.hidden) draw(); }, 30000); // ages move on

  return {
    set(state) {
      ready = true;
      rows.clear();
      for (const r of state.chats) rows.set(r.customer_id, r);
      draw();
      if (!page.hidden) this.show(wanted || open);
    },
    row(r) {
      r.gone ? rows.delete(r.customer_id) : rows.set(r.customer_id, r);
      draw();
      if (r.customer_id !== open) return;
      if (r.gone) return choose(narrow.matches ? "" : order()[0] ?? "");
      drawAround();
    },
    show(key) {
      wanted = key;
      if (!ready) return;
      wanted = "";
      choose(rows.has(key) ? key : narrow.matches ? "" : rows.has(open) ? open : order()[0] ?? "");
    },
    message,
    shift(list) { people = list; drawOthers(); },
    nameOf: (id) => rows.get(id)?.customer,
    at: () => (open ? `chat:${open}` : ""),
  };
}
