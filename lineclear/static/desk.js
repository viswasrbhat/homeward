// Homeward Support, the approvers' site. This file holds the frame: the line map at the side, and live updates.
// The five pages are in desk/.

import { mountChats } from "./desk/chats.js";
import { mountCustomers } from "./desk/customers.js";
import { mountHistory } from "./desk/history.js";
import { mountInsights } from "./desk/insights.js";
import { roundel } from "./desk/person.js";
import { mountRequests } from "./desk/requests.js";
import { $, $$, api, el, listen, ready } from "./ui.js";

const PATHS = { requests: "/desk", chats: "/desk/chats", customers: "/desk/customers", insights: "/desk/insights", history: "/desk/history" };
const NAMES = Object.keys(PATHS), LABELS = { requests: "Requests", chats: "Chats", customers: "Customers", insights: "Insights", history: "History" };
const tab = Math.random().toString(36).slice(2); // how the server tells this tab from the others
const frame = { go, opened, count, request: (r) => pages.requests.request(r), get name() { return me; } };
const pages = { requests: mountRequests(frame), chats: mountChats(frame), customers: mountCustomers(frame), insights: mountInsights(), history: mountHistory(frame) };
const waiting = { requests: 0, chats: 0 };
let me = "", now = "requests", people = [], stream, loading, told, soon;

// ---------- what the server knows

const load = () => (loading ??= fetchAll().finally(() => { loading = null; }));

async function fetchAll() {
  const state = await ready("/api/desk/state", (text) => { $("#waiting").textContent = text; });
  me = state.name;
  $("#who").textContent = me;
  $("#own-login").hidden = Boolean(state.email); // until then they need their staff code every time
  $("#to-shop").href = state.shop;
  $("#to-demo").hidden = $("#to-results").hidden = !state.demo;
  for (const name of NAMES) pages[name].set?.(state);
  onShift({ people: state.shift });
  if (!stream || stream.closed) {
    stream = listen(`/api/desk/events?tab=${tab}`, {
      hello: () => look(true), ready: load, left: load, shift: onShift, chat: pages.chats.row,
      message: (m) => { pages.requests.said(m); pages.chats.message(m); },
      request: (r) => { pages.requests.request(r); pages.customers.changed(r.customer_id); changed(); },
      refused: (r) => { pages.requests.refused(r); changed(); },
      case: changed,
    }, load);
  }
}

const changed = () => { pages.insights.changed(); pages.history.changed(); };

// ---------- the line map

function go(path) {
  if (path !== location.pathname + location.hash) history.pushState(null, "", path);
  route();
}

function route() {
  now = NAMES.find((name) => PATHS[name] === location.pathname) ?? "requests";
  for (const name of NAMES) {
    $(`#${name}`).hidden = name !== now;
    const stop = $(`#line [data-view="${name}"]`);
    name === now ? stop.setAttribute("aria-current", "page") : stop.removeAttribute("aria-current");
  }
  $("#line").style.setProperty("--at", NAMES.indexOf(now));
  pages[now].show(decodeURIComponent(location.hash.slice(1)));
  title();
  look();
}

// A page has opened one request, chat or customer. The address then links to exactly that.
function opened(page, key) {
  if (page === now) history.replaceState(null, "", `${PATHS[page]}${key ? `#${encodeURIComponent(key)}` : ""}`);
  look();
}

function count(page, n) {
  waiting[page] = n;
  const badge = $(`#n-${page}`);
  badge.hidden = !n;
  badge.textContent = n;
  badge.setAttribute("aria-label", `${n} waiting`);
  title();
}

function title() {
  const n = waiting.requests + waiting.chats;
  document.title = `${n ? `(${n}) ` : ""}${LABELS[now]}, Homeward Support`;
}

document.addEventListener("click", (e) => {
  const link = e.target.closest("a[data-view]");
  if (!link || e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
  e.preventDefault();
  go(link.getAttribute("href"));
});
addEventListener("popstate", route);

// ---------- who else is here

function look(again = false) { // tells the others what is open in this tab
  clearTimeout(soon);
  soon = setTimeout(() => {
    const at = pages[now].at?.() ?? "";
    if (!stream || (at === told && !again)) return;
    told = at;
    api("/api/desk/looking", { tab, at }).catch(() => {});
  }, 250);
}

function onShift(shift) {
  people = shift.people;
  pages.requests.shift(people);
  pages.chats.shift(people);
  const others = people.filter((p) => p.name !== me).sort((a, b) => a.name.localeCompare(b.name));
  const crew = $("#crew"), here = new Map([...crew.children].map((li) => [li.dataset.name, li]));
  const list = [{ name: me, at: [] }, ...others].filter((p) => p.name);
  for (const [name, li] of here) if (!list.some((p) => p.name === name)) li.remove();
  list.forEach((p, i) => { // whoever is already listed stays put, so only a newcomer slides in
    let li = here.get(p.name);
    if (!li) crew.insertBefore(li = el("li", { "data-name": p.name }, roundel(p.name, "staff"), el("span", {}, p.name, el("small"))), crew.children[i] ?? null);
    $("small", li).textContent = p.name === me ? "You" : doing(p.at);
  });
}

function doing(at) {
  const request = at.find((key) => /^r\d+$/.test(key)), chat = at.find((key) => key.startsWith("chat:"));
  if (request && pages.requests.about(request)) return `Order ${pages.requests.about(request).order_id}`;
  return chat && pages.chats.nameOf(chat.slice(5)) ? `Chat with ${pages.chats.nameOf(chat.slice(5)).split(" ")[0]}` : "";
}

$("#sign-out").addEventListener("click", async () => { await api("/api/desk/sign-out", {}).catch(() => {}); location.replace("/desk/sign-in"); });
if (!$$("#line a").some((a) => a.pathname === location.pathname)) history.replaceState(null, "", "/desk");

route();
load();
