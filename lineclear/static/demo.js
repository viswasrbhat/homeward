// Both sides on one screen, to watch a request leave the customer and reach the approver.

import { mountApprovals } from "./approvals.js";
import { ideas, mountChat, stub } from "./chat.js";
import { mountScene } from "./scene.js";
import { $, api, el, listen, ready, rupees, toast } from "./ui.js";

const main = $("#main"), scene = mountScene($("#scene")), pick = $("#who"), address = new URL(location);
let who = address.searchParams.get("as") || "asha", stream, loading;

const chat = mountChat($("#chat"), { base: "", photos: true });
const desk = mountApprovals({ list: $("#list"), done: $("#done"), work: $("#work"), scene, both: true, onChange, onName: lookAs });
const load = () => (loading ??= fetchAll().finally(() => { loading = null; }));

async function fetchAll() {
  const state = await ready("/api/desk/state", chat.say);
  const people = await api("/api/demo/people");
  if (!people.some((p) => p.id === who)) who = people[0].id;
  $("#brain").textContent = state.model || "no model key";
  $("#brain").title = state.model ? "Answers come from this model" : "Add GOOGLE_API_KEY to .env. Until then a basic planner answers.";
  pick.replaceChildren(...people.map((p) => el("option", { value: p.id }, p.name)));
  pick.value = who;
  $("#customer-title a").href = state.shop;
  desk.set(state);
  await drawChat();
}

async function drawChat() {
  const base = `/api/demo/as/${who}`;
  chat.from(base);
  const state = await api(`${base}/state`);
  const last = new Map(state.requests.map((r) => [r.order_id, r]));
  chat.draw(state.messages, ideas(state.orders, state.requests), state.orders.map((o) => stub(o, last.get(o.id))));
  if (stream?.url !== `${base}/events` || stream.closed) {
    stream?.close();
    stream = listen(`${base}/events`, { ready: load, step: chat.step, left: load, request: desk.request, refused: desk.refused, case: desk.case,
      message: (m) => m.customer_id === who && chat.add(m) }, load);
  }
}

async function lookAs(id) {
  show("customer");
  if (id === who) return;
  who = id;
  if ([...pick.options].some((o) => o.value === id)) { pick.value = id; await drawChat().catch((e) => toast(e.message)); }
  else await load(); // a guest who has only just written
  remember();
}

function onChange({ waiting, paid }) {
  $("#count").textContent = waiting ? `${waiting} waiting` : "All clear";
  $("#tab-count").textContent = waiting || "";
  $("#total").textContent = paid ? `${rupees(paid)} paid back today` : "";
}

pick.addEventListener("change", () => lookAs(pick.value));
$("#new-chat").addEventListener("click", async () => { await chat.fresh(); drawChat(); });
$("#reset").addEventListener("click", async ({ currentTarget: button }) => {
  const sure = button.textContent === "Clear everything?";
  button.textContent = sure ? "Reset demo" : "Clear everything?"; // it takes a second click
  if (sure) await api("/api/demo/reset", {}).catch((e) => toast(e.message));
  else setTimeout(() => { button.textContent = "Reset demo"; }, 4000);
});

// ---------- small screens show one side at a time

function show(side) {
  main.dataset.side = side;
  for (const name of ["customer", "approver"]) {
    $(`#tab-${name}`).setAttribute("aria-selected", String(name === side));
    $(`#tab-${name}`).tabIndex = name === side ? 0 : -1;
  }
  remember();
}

function remember() {
  who === "asha" ? address.searchParams.delete("as") : address.searchParams.set("as", who);
  main.dataset.side === "customer" ? address.searchParams.delete("side") : address.searchParams.set("side", "approver");
  history.replaceState(null, "", address);
}

for (const name of ["customer", "approver"]) $(`#tab-${name}`).addEventListener("click", () => show(name));
$(".tabs").addEventListener("keydown", (e) => {
  if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
  const side = main.dataset.side === "customer" ? "approver" : "customer";
  show(side);
  $(`#tab-${side}`).focus();
});

show(address.searchParams.get("side") === "approver" ? "approver" : "customer");
load();
