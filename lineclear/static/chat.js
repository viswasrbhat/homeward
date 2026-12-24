// One customer's chat, used by the customer page and the demo.
// The demo also shows what the agent did, because only there does the server send the steps.

import { api, el, glide, icon, photo, rupees, shrink, stepName, toast } from "./ui.js";

export function mountChat(root, { base, promise, hint = "Ask about an order…", door, signIn, sent, photos = false }) {
  let live = null, pending = null, sending = null, busy = false, where = base;

  const log = el("div", { className: "log", role: "log", "aria-live": "polite", tabIndex: 0, "aria-label": "Messages" });
  const box = el("textarea", { id: "text", name: "message", rows: 1, maxLength: 1000, placeholder: hint, autocomplete: "off", enterkeyhint: "send",
    oninput: () => fit(), onkeydown: (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(box.value); } } });
  const file = el("input", { type: "file", accept: "image/jpeg,image/png,image/webp", hidden: true, onchange: () => { sendPhoto(file.files[0]); file.value = ""; } });
  const attach = photos ? () => file.click() : null;
  root.append(log, el("form", { className: `say ${photos ? "with-photo" : ""}`, onsubmit: (e) => { e.preventDefault(); send(box.value); } },
    el("label", { className: "hidden", htmlFor: "text" }, "Message"),
    photos && [file, el("button", { type: "button", className: "camera", "aria-label": "Send a photo", title: "Send a photo", onclick: attach }, icon("camera"))], box, el("button", { "aria-label": "Send" }, icon("send"))));

  const fit = () => { if (!CSS.supports("field-sizing", "content")) { box.style.height = "auto"; box.style.height = `${box.scrollHeight + 3}px`; } };
  const toEnd = () => log.scrollTo({ top: log.scrollHeight, behavior: glide() });
  const began = () => root.classList.toggle("empty", !log.querySelector(".m"));

  function put(node) {
    const near = log.scrollHeight - log.scrollTop - log.clientHeight < 160;
    log.querySelectorAll(".try, .tickets, .empty, .promise, .help-door").forEach((x) => x.remove());
    log.append(node);
    began();
    if (near || node.classList.contains("customer")) toEnd();
  }

  function answered() { // once a photo is here, the button that asked for it goes
    const last = [...log.querySelectorAll(".m.customer .photo")].at(-1);
    for (const ask of log.querySelectorAll(".add-photo")) if (last && ask.compareDocumentPosition(last) & Node.DOCUMENT_POSITION_FOLLOWING) ask.remove();
  }

  // With nothing said yet, it offers a few things to say.
  function draw(messages, ideas, tickets = []) {
    if (busy && !messages.length) return; // the first message is still on its way
    live = pending = null;
    log.replaceChildren(...messages.map((m) => bubble(m, send, signIn, attach)));
    answered();
    if (!messages.length) {
      log.append(...(tickets.length ? [el("ul", { className: "tickets", "aria-label": "Orders" }, tickets.map((t) => el("li", {}, t)))] : []),
        el("div", { className: "try" }, ideas.map((t) => el("button", { className: "chip", onclick: () => send(t) }, t))),
        door?.() ?? "", promise ? el("p", { className: "promise" }, promise) : "");
    }
    began();
    log.scrollTop = messages.length ? log.scrollHeight : 0;
  }

  function add(m) {
    if (log.querySelector(`[data-id="${m.id}"]`)) {
      if (m.role === "agent" && !busy) { live?.node.remove(); live = null; } // a step that arrived after its reply
      return;
    }
    if (m.extra?.photo) { sending?.remove(); sending = null; }
    else if (m.role === "customer" && pending) { pending.dataset.id = m.id; pending = null; return; }
    const node = bubble(m, send, signIn, attach);
    if (m.role === "agent" && live) { live.node.replaceWith(node); live = null; toEnd(); }
    else put(node);
    answered();
  }

  function thinking() {
    live = { node: el("div", { className: "m agent" }, el("div", { className: "steps" }, lamp("running", "Reading"))), steps: new Map() };
    put(live.node);
  }

  function step(s) {
    if (!live) thinking();
    if (s.doing) return live.node.replaceChildren(el("div", { className: "steps" }, lamp("running", s.doing)));
    live.steps.set(s.n, s);
    const steps = [...live.steps.values()];
    // One lamp stays lit until the reply is here, so a slow model never looks stuck.
    const working = steps.some((x) => x.state === "running");
    live.node.replaceChildren(el("div", { className: "steps" }, steps.map((x) => lamp(x.state, stepName(x.tool, x.args, x.state))), !working && lamp("running", "Reading")));
  }

  async function send(text) {
    text = text.trim();
    if (!text || busy) return;
    busy = true;
    box.value = "";
    fit();
    put(pending = bubble({ role: "customer", text }));
    const mine = pending, asked = where;
    thinking();
    try {
      const answer = await api(`${asked}/chat`, { text });
      if (asked !== where) return; // the demo has moved on to another customer
      add(answer);
      if (answer.role === "customer") { live?.node.remove(); live = null; } // a person is answering this chat
      sent?.();
    } catch (error) {
      toast(error.message);
      if (asked !== where) return;
      live?.node.remove();
      mine.remove();
      live = pending = null;
      box.value = text;
      fit();
      began();
    } finally { busy = false; }
  }

  async function sendPhoto(chosen) {
    if (!chosen || busy) return;
    busy = true;
    const asked = where, mine = sending = el("div", { className: "m customer" }, "Sending your photo…");
    put(mine);
    try {
      const said = await api(`${asked}/chat/photo`, await shrink(chosen));
      if (asked !== where) return;
      said.forEach(add);
      sent?.();
    } catch (error) { toast(error.message); }
    finally { mine.remove(); sending = null; busy = false; began(); }
  }

  return {
    draw, add, step, send,
    from: (next) => { where = next; },
    say: (text) => { log.replaceChildren(el("p", { className: "empty" }, text)); },
    fresh: () => api(`${where}/chat/new`, {}).catch((e) => toast(e.message)),
    write: (text) => { box.value = text; fit(); box.focus(); },
  };
}

// ---------- one message

export function bubble(m, send, signIn, attach) {
  const node = el("div", { className: `m ${m.role}`, title: m.at?.slice(11, 16) });
  if (m.id) node.dataset.id = m.id;
  if (m.extra?.photo) { node.classList.add("shows"); node.append(photo(m.extra.photo, "Photo from the customer")); }
  else if (m.role === "person") {
    node.append(el("b", {}, m.author), m.text);
    if (attach && m.extra.photo_for) node.append(el("button", { className: "add-photo", onclick: attach }, icon("camera"), "Add a photo"));
  }
  else if (m.role === "update") node.append(icon(m.extra.status === "paid" ? "tick" : "cross"), el("span", {}, m.text));
  else if (m.role === "agent") {
    if (m.extra.steps?.length) node.append(...stepRow(m.extra.steps));
    node.append(el("div", {}, m.text));
    if (signIn && m.extra.sign_in) node.append(signIn());
    if (send && m.extra.choices?.length) node.append(el("div", { className: "choices" }, m.extra.choices.map((o) =>
      el("button", { className: "choice", onclick: () => send(`Order ${o.order_id}`) }, el("b", {}, o.item), el("small", {}, `${o.order_id}, ${o.amount}`)))));
  } else node.append(m.text);
  return node;
}

const lamp = (state, text) => el("span", { className: `step ${state}` }, el("i"), text);

// What the agent did, as a row of lamps. Each one opens to show the call itself.
function stepRow(steps) {
  const detail = el("pre", { className: "detail", hidden: true, tabIndex: 0 });
  const row = el("div", { className: "steps" }, steps.map((step) => {
    const button = el("button", { className: `step ${step.state}`, "aria-expanded": "false", onclick: () => {
      const open = button.getAttribute("aria-expanded") === "true";
      row.querySelectorAll("button").forEach((b) => b.setAttribute("aria-expanded", "false"));
      detail.hidden = open;
      button.setAttribute("aria-expanded", String(!open));
      detail.textContent = `${step.tool}(${Object.entries(step.args).map(([k, v]) => `${k}=${JSON.stringify(v)}`).join(", ")})\n${JSON.stringify(step.result, null, 2)}`;
    } }, el("i"), stepName(step.tool, step.args, step.state));
    return button;
  }));
  return [row, detail];
}

// ---------- things worth trying first

export function ideas(orders, requests) {
  const now = new Date(), today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  const age = (o) => (today - Date.parse(o.ordered_on)) / 864e5; // whole days, the way the rules count them
  const waiting = new Set(requests.filter((r) => r.status === "pending").map((r) => r.order_id));
  const has = (test) => orders.find((o) => !waiting.has(o.id) && test(o))?.id;
  const good = has((o) => o.status === "delivered" && age(o) <= 30 && o.amount <= 10000 && !o.final_sale);
  const unsent = has((o) => o.status === "processing" && o.amount <= 10000);
  const late = has((o) => o.status === "shipped" && Date.parse(o.expected_on) < today);
  return [good && `Refund order ${good}`, unsent && `Cancel order ${unsent}`, late && `Where is order ${late}?`, "How long do refunds take?", "Talk to a person"]
    .filter(Boolean).slice(0, 4);
}

// ---------- an order, as a small ticket

export function stub(o, request) {
  const [tone, text] = standing(o, request);
  return el("span", { className: `stub ${tone}` },
    el("b", { className: "no" }, o.id), el("span", { className: "item" }, o.item, el("small", {}, el("i"), text)), el("b", { className: "price" }, rupees(o.amount)));
}

export function standing(o, request) {
  const refund = request?.kind === "refund" ? "Refund" : "Cancellation";
  if (request?.status === "pending" || request?.status === "approved") return ["wait", "Waiting for approval"];
  if (o.status === "refunded" || o.status === "cancelled") return ["done", o.status === "refunded" ? "Refunded" : "Cancelled"];
  if (request?.status === "rejected") return ["no", `${refund} not approved`];
  const on = new Date(`${o.expected_on}T00:00`), when = on.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
  if (o.status === "delivered") return ["here", `Delivered ${when}`];
  return on < new Date().setHours(0, 0, 0, 0) ? ["wait", `Late, was due ${when}`] : ["way", `Arriving ${when}`];
}
