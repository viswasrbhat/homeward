// Signing in, signing up, and everything a customer can change about their account.

import { $, api, el, fill, googleButton, icon, toast } from "../ui.js";
import { field, link, submits, wrong } from "./parts.js";
import { addressForm, shown } from "./places.js";
import { go } from "./router.js";
import { cart, session, shop, signedIn } from "./store.js";
import { openSupport } from "./support.js";

export async function signOut() {
  await api("/api/sign-out", {}).catch(() => {});
  cart.empty(); // the next person at this computer starts with their own
  signedIn(null);
  go("/");
}

// ---------- the way in. Every one of these is a ticket at the counter

function counterTicket(title, ...inside) {
  return el("div", { className: "gate counter-gate" }, el("div", { className: "lift" }, el("div", { className: "ticket" },
    el("span", { className: "serial", "aria-hidden": "true" }, "Homeward"), el("div", { className: "face" }, el("h1", {}, title), inside), el("span", { className: "serial", "aria-hidden": "true" }, "Homeward"))));
}

const nextOf = (query) => { const next = query.get("next") ?? ""; return /^\/(?![/\\])/.test(next) ? next : "/"; }; // never off this site
const carry = (query) => (query.get("next") ? `?next=${encodeURIComponent(query.get("next"))}` : "");

function arrive(me, query, words) {
  signedIn(me);
  toast(words ?? `Hello, ${me.name.split(" ")[0]}`);
  go(nextOf(query), { replace: true });
}

// Google can sign someone in, but only the sign-up page makes an account.
function withGoogle(query, join = false) {
  const button = el("div", { className: "google" }), say = wrong();
  requestAnimationFrame(() => googleButton(shop.google, button, async ({ credential }) => {
    fill(say);
    try { arrive(await api("/api/google", { credential, join }), query); }
    catch (error) { fill(say, error.message, error.status === 404 && !join && [" ", link(`/sign-up${carry(query)}`, "Sign up")]); }
  }, join ? "signup_with" : "signin_with"));
  return el("div", { className: "other-ways" }, button, say);
}

export function signIn({ query }) {
  if (session.me) return { go: nextOf(query) };
  const form = submits(el("form", { className: "form" },
    field("email", "Email", { type: "email", autocomplete: "username", autocapitalize: "off", spellcheck: false }), field("password", "Password", { type: "password", autocomplete: "current-password" }), wrong(),
    el("button", { className: "big" }, "Sign in")), async (typed) => arrive(await api("/api/sign-in", typed), query));
  return { title: "Sign in", node: counterTicket("Sign in", form, link("/forgot-password", "Forgot password?", "swap"), withGoogle(query),
    el("p", { className: "foot-line" }, "New here? ", link(`/sign-up${carry(query)}`, "Sign up"))), shown: () => $("#f-email").focus() };
}

export function signUp({ query }) {
  if (session.me) return { go: nextOf(query) };
  const form = submits(el("form", { className: "form" },
    field("name", "Your name", { autocomplete: "name", maxLength: 60 }), field("email", "Email", { type: "email", autocomplete: "username", autocapitalize: "off", spellcheck: false }),
    field("password", "Password", { type: "password", autocomplete: "new-password", minLength: 8 }, "8 characters or more"), wrong(),
    el("button", { className: "big" }, "Sign up")), async (typed) => arrive(await api("/api/sign-up", typed), query, `Welcome, ${typed.name.trim().split(" ")[0]}`));
  return { title: "Sign up", node: counterTicket("Sign up", form, withGoogle(query, true),
    el("p", { className: "foot-line" }, "Have an account? ", link(`/sign-in${carry(query)}`, "Sign in"))), shown: () => $("#f-name").focus() };
}

export function forgot({ query }) {
  if (!shop.mail) {
    return { title: "Forgot password", node: counterTicket("Forgot password", el("p", {}, "This practice shop cannot send email yet, so a password cannot be reset."), el("a", { className: "big", href: "/sign-up" }, "Sign up again"), link("/sign-in", "Back to sign in", "swap")) };
  }
  const node = el("div");
  const ask = () => fill(node, counterTicket("Forgot password", el("p", { className: "hint" }, "We'll email you a code."),
    submits(el("form", { className: "form" }, field("email", "Email", { type: "email", autocomplete: "username" }), wrong(), el("button", { className: "big" }, "Send code")), async ({ email }) => {
      await api("/api/forgot-password", { email });
      change(email);
    }), link("/sign-in", "Back to sign in", "swap")));
  const change = (email) => {
    fill(node, counterTicket("Check your email", el("p", { className: "hint" }, `If ${email} has an account, a code is on its way.`),
      submits(el("form", { className: "form" }, field("code", "Code", { inputMode: "numeric", autocomplete: "one-time-code", maxLength: 20 }), field("password", "New password", { type: "password", autocomplete: "new-password", minLength: 8 }, "8 characters or more"), wrong(),
        el("button", { className: "big" }, "Save password")), async (typed) => arrive(await api("/api/new-password", { email, ...typed }), query, "Password saved")),
      el("button", { className: "swap", onclick: ask }, "Send another code")));
    $("#f-code").focus();
  };
  ask();
  return { title: "Forgot password", node };
}

// ---------- the account

const door = (name, href, title, text) => el(href ? "a" : "button", { className: "door", ...(href ? { href } : { onclick: () => openSupport() }) }, icon(name), el("span", {}, el("b", {}, title), el("small", {}, text)));

export function account() {
  const { me } = session;
  return { title: "Account", node: el("div", { className: "account" }, el("h1", {}, me.name),
    el("div", { className: "doors" },
      door("box", "/orders", "Your orders", "Track, return or buy again"), door("lock", "/account/login", "Login and security", "Name, email and password"),
      door("pin", "/account/addresses", "Your addresses", "Where parcels go"), door("chat", "", "Support", "Ask about an order")),
    el("div", { className: "account-do" }, el("button", { className: "btn plain", onclick: signOut }, "Sign out"), el("button", { className: "text-button danger", onclick: closing }, "Close account"))) };
}
account.mine = true;

function closing() {
  const { me } = session;
  const form = submits(el("form", { className: "form" }, el("h2", {}, "Close account?"), el("p", {}, "Your name, addresses and chats are deleted, and you can't undo it. Refunds that are waiting will not be decided."),
    me.password && field("password", "Your password", { type: "password", autocomplete: "current-password" }), wrong(),
    el("div", { className: "form-do" }, el("button", { className: "btn red" }, "Close account"), el("button", { type: "button", className: "btn plain", onclick: () => box.close() }, "Keep it"))), async ({ password = "" }) => {
    await api("/api/me/close", { password });
    box.close();
    cart.empty();
    signedIn(null);
    go("/");
    toast("Your account is closed");
  });
  const box = el("dialog", { className: "box", onclose: () => box.remove() }, form);
  document.body.append(box);
  box.showModal();
}

export function login() {
  const list = el("div", { className: "settings" });
  let open = "";
  const row = (name, title, value, parts, words, send) => el("section", { className: "setting" }, open === name
    ? submits(el("form", { className: "form" }, el("h2", {}, title), parts(), wrong(), el("div", { className: "form-do" }, el("button", { className: "btn" }, words), el("button", { type: "button", className: "text-button", onclick: () => turn("") }, "Cancel"))), async (typed) => {
      signedIn(await api("/api/me", send(typed), "PATCH"));
      toast(`${title} saved`);
      turn("");
    })
    : [el("div", {}, el("h2", {}, title), el("p", {}, value)), el("button", { className: "btn plain", onclick: () => turn(name), "aria-label": `Edit ${title.toLowerCase()}` }, "Edit")]);
  const current = () => session.me.password && field("current", "Current password", { type: "password", autocomplete: "current-password" });

  function turn(name) {
    const { me } = session;
    open = name;
    fill(list,
      row("name", "Name", me.name, () => field("name", "Name", { value: me.name, autocomplete: "name", maxLength: 60 }), "Save name", ({ name }) => ({ name })),
      me.google ? el("section", { className: "setting" }, el("div", {}, el("h2", {}, "Email"), el("p", {}, `${me.email}, from Google`)))
        : row("email", "Email", me.email, () => [field("email", "New email", { type: "email", autocomplete: "email" }), current()], "Save email", ({ email, current = "" }) => ({ email, current })),
      row("password", "Password", me.password ? "Saved" : "Not set. You sign in with Google.", () => [current(), field("password", "New password", { type: "password", autocomplete: "new-password", minLength: 8 }, "8 characters or more")], "Save password", ({ password, current = "" }) => ({ password, current })));
    if (name) $("input", list).focus();
  }
  turn("");
  return { title: "Login and security", node: el("div", { className: "account narrow" }, back(), el("h1", {}, "Login and security"), list, el("p", { className: "quiet-line" }, "A new password signs you out everywhere else.")) };
}
login.mine = true;

const back = () => el("nav", { className: "crumbs", "aria-label": "Where this is" }, link("/account", "Account"));

export function addresses() {
  const list = el("ul", { className: "places" });
  let editing = null; // a number, or "new"
  const save = async (all) => { signedIn(await api("/api/me/addresses", all, "PUT")); draw(); };

  function draw() {
    const all = session.me.addresses, put = (n) => async (typed) => { editing = null; await save(n === "new" ? [...all, typed] : all.map((a, i) => (i === n ? typed : a))); toast("Address saved"); };
    fill(list,
      ...(all.length < 6 ? [editing === "new" ? el("li", { className: "place-card wide" }, el("h2", {}, "New address"), addressForm(null, put("new"), () => { editing = null; draw(); }))
        : el("li", {}, el("button", { className: "place-add", onclick: () => { editing = "new"; draw(); $("input", list).focus(); } }, icon("plus"), "Add address"))] : []),
      ...all.map((a, n) => el("li", { className: `place-card ${editing === n ? "wide" : ""}` }, editing === n ? [el("h2", {}, "Edit address"), addressForm(a, put(n), () => { editing = null; draw(); })]
        : [n === 0 && all.length > 1 && el("p", { className: "first" }, "First choice"), shown(a), el("div", { className: "line-do" },
          el("button", { className: "text-button", onclick: () => { editing = n; draw(); $("input", list).focus(); } }, "Edit"),
          el("button", { className: "text-button", onclick: async () => { await save(all.filter((_, i) => i !== n)); toast("Address removed", ["Undo", () => save(all)]); } }, "Remove"),
          n > 0 && el("button", { className: "text-button", onclick: () => save([a, ...all.filter((_, i) => i !== n)]) }, "Use first"))])));
  }
  draw();
  return { title: "Your addresses", node: el("div", { className: "account" }, back(), el("h1", {}, "Your addresses"), list) };
}
addresses.mine = true;
