// What waits for a person, and the tools to decide. Used by the Requests page and the demo.

import { picture } from "./art.js";
import { $, ago, api, el, glide, icon, setClock, toast, wait } from "./ui.js";

const HOLD_MS = 800;
const CONTACT = ["Contact them", "We will contact you about it."];
const REASONS = {
  refund: [["Ask for a photo", "Please send a photo of the item first."], ["Item was used", "The item shows signs of use."], CONTACT],
  cancel: [["Already packed", "It is already packed. You can return it once it arrives."], CONTACT],
};

// `list` shows what waits and `done` what was settled today.
// With `both`, chats that need a person wait in the same line, and the open item stays out of the list.
export function mountApprovals({ list, done, work, scene, both = false, empty, onChange = () => {}, onOpen = () => {}, onName, nameTitle = "Open their chat" }) {
  const s = { name: "", policy: {}, requests: new Map(), cases: new Map(), refused: [], active: null, moving: new Set(), people: [] };
  const slips = new Map(); // one node per waiting item, kept so that focus survives a redraw
  let shown = "", opened = null;

  // ---------- what the server tells us

  function set(state) {
    Object.assign(s, { name: state.name, policy: state.policy, refused: state.refused });
    setClock(state.now);
    s.requests = new Map(state.requests.map((r) => [r.id, r]));
    s.cases = new Map(state.cases.map((c) => [c.id, c]));
    shown = "";
    draw(true);
  }

  function request(r) {
    const before = s.requests.get(r.id), key = `r${r.id}`;
    s.requests.set(r.id, r);
    if (s.moving.has(key)) return; // decided in this tab, which is already showing it
    if (before?.status === "pending" && r.status !== "pending") {
      if (s.active === key && r.decided_by !== s.name) toast(`${r.decided_by} ${r.status === "paid" ? "approved" : "rejected"} it first`);
      scene.leave(key, r.status === "paid").then(() => draw());
    }
    draw();
  }

  // ---------- the list

  const waiting = () => [
    ...[...s.requests.values()].filter((r) => r.status === "pending").map((r) => ({ key: `r${r.id}`, at: r.created_at, request: r })),
    ...[...s.cases.values()].filter((c) => both && c.status === "open").map((c) => ({ key: `c${c.id}`, at: c.created_at, case: c })),
  ].sort((a, b) => a.at.localeCompare(b.at)); // oldest first

  function draw(instant = false) {
    if (s.moving.size) return; // drawn again when the ticket has gone
    const all = waiting();
    const active = all.find((q) => q.key === s.active) ?? all[0];
    s.active = active?.key ?? null;
    const queue = active ? [active, ...all.filter((q) => q !== active)] : [];

    // The train at the signal is always the one on the table.
    scene.setWaiting(queue.map((q) => q.request
      ? { key: q.key, label: q.request.money, tone: "wait" }
      : { key: q.key, label: q.case.customer.split(" ")[0], tone: "person" }), instant);

    // Rebuild the open item only when it changed, so a half-typed reply is never lost.
    const stamp = active ? JSON.stringify([active.key, active.case?.summary, active.case?.replied, active.case?.since]) : "none";
    if (stamp !== shown) {
      shown = stamp;
      const typed = $(".answer input", work)?.value, old = $(".open, .clear", work);
      const node = !active ? empty?.() ?? el("p", { className: "clear" }, "Nothing needs a person") : active.request ? ticket(active.request) : handover(active.case);
      old ? old.replaceWith(node) : work.prepend(node);
      if (typed && active?.case && opened === active.key) $(".answer input", node).value = typed;
    }
    drawList(both ? queue.slice(1) : all);
    done.replaceChildren(...finished());
    drawOthers();

    const paid = [...s.requests.values()].filter((r) => r.status === "paid").reduce((sum, r) => sum + r.amount, 0);
    onChange({ waiting: all.length, paid });
    if (opened !== s.active) {
      opened = s.active;
      const slip = slips.get(opened);
      if (slip?.isConnected) slip.scrollIntoView({ block: "nearest", inline: "nearest", behavior: glide() });
      onOpen(active ? active.request ?? active.case : null, active?.key);
    }
  }

  const open = (key) => { s.active = key; if (s.name) draw(); }; // before the first load it is only remembered

  function drawList(items) {
    const nodes = items.map((q) => {
      const r = q.request, c = q.case;
      if (!slips.has(q.key)) slips.set(q.key, el("button", { className: `slip ${r ? "" : "note"}`, onclick: () => open(q.key) }));
      const node = slips.get(q.key);
      q.key === s.active ? node.setAttribute("aria-current", "true") : node.removeAttribute("aria-current");
      node.replaceChildren(el("b", {}, r ? r.money : c.customer.split(" ")[0]), el("span", {}, r ? r.item : c.summary.wants),
        el("small", {}, r ? r.customer : "Reply"), el("small", {}, ago(q.at)));
      return node;
    });
    if (nodes.length !== list.children.length || nodes.some((n, i) => n !== list.children[i])) list.replaceChildren(...nodes);
  }

  // Two people should not weigh the same request without knowing.
  function drawOthers() {
    const line = $(".others", work), names = s.people.filter((p) => p.name !== s.name && p.at.includes(s.active)).map((p) => p.name);
    if (line) line.textContent = names.length ? `${new Intl.ListFormat("en-IN").format(names)} ${names.length > 1 ? "have" : "has"} this open too` : "";
  }

  function finished() {
    const rows = [
      ...[...s.requests.values()].filter((r) => ["paid", "rejected", "blocked"].includes(r.status)).map((r) => ({ at: r.decided_at, tone: r.status, lead: r.money, what: r.item,
        by: { paid: `Approved by ${r.decided_by}`, rejected: `Rejected by ${r.decided_by}`, blocked: "Stopped by the rules" }[r.status] })),
      ...[...s.cases.values()].filter((c) => both && c.status === "closed").map((c) => ({ at: c.closed_at, tone: "closed", lead: c.customer.split(" ")[0], what: c.summary.wants, by: `Closed by ${c.closed_by}` })),
      ...s.refused.map((r) => ({ at: r.at, tone: "blocked", lead: r.order_id, what: r.label, by: "Refused by the rules" })),
    ];
    return rows.sort((a, b) => b.at.localeCompare(a.at)).slice(0, both ? 6 : 30).map((d) =>
      el("div", { className: `row ${d.tone}` }, el("i"), el("b", {}, d.lead), el("span", {}, d.what), el("span", {}, d.by)));
  }

  // ---------- a refund or a cancellation

  // A name opens that customer: their chat in the demo, everything about them on the Requests page.
  const person = (row) => el("button", { className: "quiet name", title: nameTitle, onclick: () => onName(row.customer_id) }, row.customer);

  function ticket(r) {
    const rule = el("p", { className: "rule", id: `rule-${r.id}`, hidden: true });
    const checks = r.checks.filter((c) => c.key !== "owner").map((c) => {
      const button = el("button", { "aria-expanded": "false", "aria-controls": rule.id, onclick: () => {
        const wasOpen = button.getAttribute("aria-expanded") === "true";
        node.querySelectorAll(".checks button").forEach((b) => b.setAttribute("aria-expanded", "false"));
        button.setAttribute("aria-expanded", String(!wasOpen));
        rule.hidden = wasOpen;
        const lines = s.policy[c.section].text.split(/(?<=\.)\s+/);
        rule.textContent = (c.key === "delivered" && lines.find((x) => x.includes("marked as delivered"))) || lines[0];
      } }, icon("pass"), c.label);
      return el("li", {}, button);
    });
    const other = el("input", { id: `why-${r.id}`, name: "reason", maxLength: 200, autocomplete: "off", placeholder: "Another reason…" });
    const why = el("div", { className: "why", hidden: true },
      REASONS[r.kind].map(([label, note]) => el("button", { className: "chip", title: note, onclick: () => decide(r, false, note) }, label)),
      el("form", { onsubmit: (e) => { e.preventDefault(); const note = other.value.trim(); note ? decide(r, false, note) : other.focus(); } },
        el("label", { className: "hidden", htmlFor: other.id }, "Another reason, sent to the customer"), other, el("button", {}, "Send")));
    const node = el("article", { className: "open", "aria-label": `${r.kind === "refund" ? "Refund" : "Cancellation"} of ${r.money}` },
      !both && el("p", { className: "others", role: "status" }),
      el("div", { className: "lift" }, el("div", { className: "ticket" },
        el("span", { className: "serial", "aria-hidden": "true" }, r.order_id),
        el("div", { className: "face" },
          el("div", { className: "head" }, el("p", { className: "money" }, r.money),
            el("p", { className: "what" }, el("b", {}, r.kind === "refund" ? "Refund" : "Cancel"), r.item, r.size && `, ${r.size}`, r.qty > 1 && ` x ${r.qty}`, el("br"), person(r)),
            r.picture && el("div", { className: "shot" }, picture(r.picture))),
          el("p", { className: "quote" }, r.said.split("\n").map((x) => `“${x}”`).join(" ")),
          el("ul", { className: "checks" }, checks), rule),
        el("span", { className: "serial", "aria-hidden": "true" }, r.order_id))),
      el("div", { className: "act" }, holdButton(r), el("button", { className: "big reject", "aria-expanded": "false", onclick: (e) => {
        why.hidden = !why.hidden;
        e.currentTarget.setAttribute("aria-expanded", String(!why.hidden));
        if (!why.hidden) $("button", why).focus();
      } }, "Reject")), why);
    return node;
  }

  // Approving takes a deliberate hold, and the signal arm follows your finger.
  function holdButton(r) {
    let start = 0, frame = 0, armed = 0;
    const label = el("span", {}, `Hold to approve ${r.money}`);
    const step = (now) => {
      const p = Math.min((now - start) / HOLD_MS, 1);
      button.style.setProperty("--hold", p);
      scene.pull(p);
      if (p < 1) frame = requestAnimationFrame(step);
      else { stop(true); decide(r, true); }
    };
    const begin = () => { if (button.disabled || start) return; start = performance.now(); scene.hold(true); button.classList.add("on"); frame = requestAnimationFrame(step); };
    const stop = (done = false) => {
      if (!start) return;
      const quick = performance.now() - start < 250;
      start = 0;
      cancelAnimationFrame(frame);
      scene.hold(false);
      button.classList.remove("on");
      if (!done) { button.style.setProperty("--hold", 0); scene.pull(0); if (quick) toast("Keep holding until the signal clears"); }
    };
    const isKey = (e) => e.key === " " || e.key === "Enter";
    const button = el("button", { className: "big approve",
      onpointerdown: (e) => { if (e.button === 0) { button.setPointerCapture(e.pointerId); begin(); } },
      onpointerup: () => stop(), onpointercancel: () => stop(), onblur: () => stop(),
      onkeydown: (e) => { if (isKey(e)) { e.preventDefault(); if (!e.repeat) begin(); } },
      onkeyup: (e) => { if (isKey(e)) { e.preventDefault(); stop(); } },
      oncontextmenu: (e) => e.preventDefault(),
      // Screen readers send a bare click, so they confirm with a second one instead.
      onclick: (e) => {
        if (e.detail !== 0) return;
        if (Date.now() - armed < 6000) decide(r, true);
        else { armed = Date.now(); label.textContent = `Press again to approve ${r.money}`; }
      } }, label);
    return button;
  }

  async function decide(r, approve, note = "") {
    const key = `r${r.id}`, node = $(".open", work);
    if (s.moving.has(key)) return;
    s.moving.add(key);
    node.querySelectorAll("button, input").forEach((b) => (b.disabled = true));
    try {
      const result = await api(`/api/desk/requests/${r.id}/decision`, { approve, digest: r.digest, note }), paid = result.status === "paid";
      s.requests.set(r.id, result);
      if (navigator.userActivation?.hasBeenActive) navigator.vibrate?.(approve ? 25 : 10);
      if (result.status === "blocked") toast(result.note);
      node.classList.add("punched");
      if (paid) scene.pull(1);
      await wait(420);
      const gone = scene.leave(key, paid);
      node.classList.add("off", paid ? "paid" : "rejected");
      await wait(520);
      s.moving.delete(key);
      draw();
      await gone;
    } catch (error) {
      scene.pull(0);
      $(".approve", node).style.setProperty("--hold", 0); // green only ever means approved
      s.moving.delete(key);
      toast(error.message);
      const now = await api("/api/desk/state").catch(() => null);
      if (now?.ready) set(now);
      else node.querySelectorAll("button, input").forEach((b) => (b.disabled = false));
    }
  }

  // ---------- a chat the agent handed over

  function handover(c) {
    const reply = async (e) => {
      e.preventDefault();
      const input = $("input", e.target), text = input.value.trim();
      if (!text) return input.focus();
      input.value = "";
      try { await api(`/api/desk/cases/${c.id}/reply`, { text }); $(".answer input", work)?.focus(); }
      catch (error) { input.value = text; toast(error.message); }
    };
    const name = `reply-${c.id}`;
    return el("article", { className: "open letter daylight", "aria-label": `Handover from ${c.customer}` },
      el("div", { className: "head" }, el("h3", {}, person(c)), c.order_id && el("span", {}, `Order ${c.order_id}`)),
      el("dl", {}, [["Wants", c.summary.wants], ["Found", c.summary.found], ["Next", c.summary.next]].flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, v)])),
      c.since.length > 0 && el("p", { className: "quote" }, c.since.map((x) => `“${x}”`).join(" ")),
      el("form", { className: "answer", onsubmit: reply },
        el("label", { className: "hidden", htmlFor: name }, `Reply to ${c.customer}`),
        el("input", { id: name, name: "reply", autocomplete: "off", maxLength: 1000, placeholder: c.replied ? "Reply again…" : `Reply as ${s.name}…` }),
        el("button", {}, "Send"),
        el("button", { type: "button", className: "plain", onclick: async () => {
          const key = `c${c.id}`;
          if (s.moving.has(key)) return;
          s.moving.add(key);
          try { s.cases.set(c.id, await api(`/api/desk/cases/${c.id}/close`, {})); scene.leave(key, false); }
          catch (error) { toast(error.message); }
          s.moving.delete(key);
          draw();
        } }, "Close")));
  }

  setInterval(() => { if (!document.hidden && !work.contains(document.activeElement)) draw(); }, 30000); // ages move on

  return {
    set, request, open,
    case: (c) => { s.cases.set(c.id, c); draw(); },
    refused: (r) => { s.refused.push(r); scene.refuse(String(r.order_id)); draw(); },
    shift: (people) => { s.people = people; drawOthers(); },
    about: (key) => s.requests.get(Number(key.slice(1))),
    get name() { return s.name; },
    get active() { return s.active; },
  };
}
