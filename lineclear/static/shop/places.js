// Addresses: the form, and how one is shown.

import { el } from "../ui.js";
import { field, submits, wrong } from "./parts.js";
import { session, shop } from "./store.js";

const STATES = ["Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat", "Haryana", "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala",
  "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh",
  "Uttarakhand", "West Bengal", "Andaman and Nicobar Islands", "Chandigarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Jammu and Kashmir", "Ladakh", "Lakshadweep", "Puducherry"];
const PRACTICE = { phone: "9876543210", line: "12, 4th Cross", area: "Station Road", city: "Bengaluru", pin: "560001", state: "Karnataka" };

export const shown = (a) => el("address", {}, el("b", {}, a.name), `${a.line}${a.area && `, ${a.area}`}`, el("br"), `${a.city}, ${a.state} ${a.pin}`, el("br"), `Phone ${a.phone}`);

export function addressForm(now, send, cancel, words = "Save address") {
  const a = now ?? { name: session.me.name };
  const form = el("form", { className: "form address-form" },
    field("name", "Full name", { value: a.name ?? "", autocomplete: "name", maxLength: 60 }),
    field("phone", "Mobile number", { type: "tel", value: a.phone ?? "", inputMode: "numeric", autocomplete: "tel-national", maxLength: 10 }, "10 digits"),
    field("line", "House number and street", { value: a.line ?? "", autocomplete: "address-line1", maxLength: 120 }),
    field("area", "Area (optional)", { value: a.area ?? "", autocomplete: "address-line2", required: false, maxLength: 120 }),
    field("pin", "PIN code", { value: a.pin ?? "", inputMode: "numeric", autocomplete: "postal-code", maxLength: 6 }, "6 digits"),
    field("city", "City", { value: a.city ?? "", autocomplete: "address-level2", maxLength: 60 }),
    field("state", "State", { options: STATES, value: a.state, autocomplete: "address-level1" }),
    wrong(),
    el("div", { className: "form-do" }, el("button", { className: "btn" }, words),
      shop.demo && !now && el("button", { type: "button", className: "btn plain", onclick: () => practise(form) }, "Use a practice address"),
      cancel && el("button", { type: "button", className: "text-button", onclick: cancel }, "Cancel")));
  return submits(form, (typed) => send({ ...typed, phone: typed.phone.replace(/\D/g, "").replace(/^(91|0)(?=\d{10}$)/, ""), pin: typed.pin.replace(/\D/g, "") }));
}

function practise(form) {
  for (const [name, value] of Object.entries({ ...PRACTICE, name: form.elements.name.value || session.me.name })) form.elements[name].value = value;
}
