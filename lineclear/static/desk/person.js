// A customer as the support team sees them: beside a request, beside a chat, and on their own page.

import { bubble } from "../chat.js";
import { el, rupees } from "../ui.js";

export const initials = (name) => (name.startsWith("Guest ") ? `G${name.slice(6)}` : name.split(/\s+/).slice(0, 2).map((w) => w[0]).join("").toUpperCase());
export const roundel = (name, tone = "") => el("i", { className: `roundel ${tone}`, "aria-hidden": "true" }, tone === "staff" ? name[0] : initials(name));

const local = (at) => new Date(at.length > 10 ? at : `${at}T00:00`);
export const day = (at) => local(at).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
export const time = (at) => at.slice(11, 16);
export const today = () => new Date().toLocaleDateString("en-CA");
export const when = (at) => (at.slice(0, 10) === today() ? time(at) : `${day(at)}, ${time(at)}`);

export const plural = (n, one, many = `${one}s`) => `${n || "No"} ${n === 1 ? one : many}`;

export function facts(p) {
  if (p.guest) return "Not signed in, so there are no orders to see";
  const back = p.requests.filter((r) => r.status === "paid").reduce((sum, r) => sum + r.amount, 0);
  return `${plural(p.orders.length, "order")}, ${back ? `${rupees(back)} paid back` : "nothing paid back yet"}`;
}

// The whole story, from their first chat to the last. A line marks where a new chat starts.
export function story(messages) {
  let chat = "";
  return messages.flatMap((m) => {
    const first = m.conversation !== chat;
    chat = m.conversation;
    return [first && el("p", { className: "break" }, when(m.at)), bubble(m)].filter(Boolean);
  });
}
