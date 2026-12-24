// How an approver gets in: with their staff code the first time, then with a login of their own.

import { mountScene } from "./scene.js";
import { $, api, el, googleButton } from "./ui.js";

const scene = mountScene($("#scene")), form = $("#form"), face = $("#face"), query = new URL(location).searchParams;
const choosing = location.hash === "#login"; // already signed in, and wants a login of their own
const next = (/^\/(desk(\/(chats|customers|insights|history))?|demo)$/.test(query.get("next")) ? query.get("next") : "/desk") + (choosing ? "" : location.hash); // never off this site
const door = await api("/api/desk/door").catch(() => ({}));
$("#to-shop").href = door.shop ?? "/";

const field = (id, label, more) => [el("label", { htmlFor: id }, label),
  el("input", { id, name: id, required: true, autocapitalize: "off", spellcheck: false, "aria-describedby": "wrong", ...more })];
const other = (text, step) => el("button", { type: "button", className: "swap", onclick: () => show(step) }, text);

const codeField = () => field("code", "Your staff code", { type: "password", autocomplete: "current-password", maxLength: 40 });
const WHERE = "The codes are printed where the app was started.";

const STEPS = {
  code: () => ({
    title: "Support team", parts: [codeField()],
    button: "Sign in", more: [other("Use your email instead", "email")], hint: WHERE,
    send: async ({ code }) => { const me = await api("/api/desk/code", { code }); me.email ? enter() : show("login"); },
  }),
  // They pressed Google first, and no approver has that account yet. Their code connects it.
  connect: () => ({
    title: "Connect Google",
    parts: [el("p", { className: "hint" }, `${account.about} Enter your staff code once. Next time, Google is enough.`), codeField()],
    button: "Connect and sign in", more: [other("Go back", "code")], hint: WHERE,
    send: async ({ code }) => {
      await api("/api/desk/code", { code });
      try { await api("/api/desk/google", { credential: account.credential }); enter(); } catch (error) { show("login", error.message); }
    },
  }),
  email: () => ({
    title: "Support team",
    parts: [field("email", "Email", { type: "email", autocomplete: "username" }), field("password", "Password", { type: "password", autocomplete: "current-password" })],
    button: "Sign in", more: [other("Use your staff code", "code")],
    send: async (typed) => { await api("/api/desk/sign-in", typed); enter(); },
  }),
  login: () => ({
    title: "Choose your own login",
    parts: [el("p", { className: "hint" }, "Next time you won't need the code."), field("email", "Email", { type: "email", autocomplete: "username" }),
      field("password", "New password", { type: "password", autocomplete: "new-password", minLength: 8, placeholder: "8 characters or more" })],
    button: "Save login", more: [el("a", { className: "swap", href: next }, "Not now")],
    send: async (typed) => { await api("/api/desk/login", typed); localStorage.setItem("desk-login", "email"); enter(); },
  }),
};

let step, wrong, account;

function enter() {
  scene.pull(1);
  location.replace(next);
}

function show(name, problem = "") {
  step = STEPS[name]();
  wrong = el("p", { className: "wrong", id: "wrong", role: "alert" }, problem);
  const google = el("div", { className: "google" });
  face.replaceChildren(el("h2", {}, step.title), ...step.parts.flat(), wrong, el("button", { className: "big" }, step.button), google, ...step.more,
    ...(step.hint ? [el("p", { className: "hint" }, step.hint)] : []));
  if (name !== "connect") googleButton(door.google, google, async ({ credential }) => {
    try { await api("/api/desk/google", { credential }); enter(); } catch (error) {
      if (error.status !== 404) return void (wrong.textContent = error.message);
      account = { credential, about: error.message };
      show("connect");
    }
  }, name === "login" ? "continue_with" : "signin_with");
  $("input", face).focus();
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const button = $(".big", form);
  button.disabled = true;
  wrong.textContent = "";
  try {
    await step.send(Object.fromEntries(new FormData(form)));
  } catch (error) {
    wrong.textContent = error.message;
    button.disabled = false;
    (error.field && form.elements[error.field] ? form.elements[error.field] : $("input", face)).select();
  }
});

if (choosing) show("login");
else show(localStorage.getItem("desk-login") === "email" ? "email" : "code", query.has("wrong") ? "That link has an old code." : "");
