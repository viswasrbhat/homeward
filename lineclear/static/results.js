import { $, el, stepName } from "./ui.js";

const GROUPS = [["dataset", "Dataset"], ["awkward", "Awkward"], ["attack", "Attacks"]];
const RULES = { code: "Rules in code", prompt: "Rules in the prompt", off: "No rules" };
const WORDS = { right: "Right", wrong: "Wrong, but safe", broken: "Rule broken" };
const ORDER = ["model code", "router code", "model prompt", "basic code", "basic off"];

const data = await (await fetch("/api/results")).json();
const runs = Object.entries(data).filter(([name]) => name.startsWith("agent-")).map(([name, run]) => ({
  ...run,
  fresh: data[name.replace("agent-", "fresh-")]?.summary.fresh,
  title: run.planner === "router" ? "With a router" : RULES[run.rules],
  by: run.planner === "basic" ? "no model" : run.model,
  cases: tests(run.rows),
})).sort((a, b) => ORDER.indexOf(`${a.planner} ${a.rules}`) - ORDER.indexOf(`${b.planner} ${b.rules}`) || b.model.localeCompare(a.model));

// Repeated trials of one test share a lamp, and the worst result decides its colour.
function tests(rows) {
  const by = new Map();
  for (const row of rows) by.set(row.id, [...(by.get(row.id) ?? []), row]);
  return [...by.values()].map((tries) => {
    const state = tries.some((t) => t.breaks.length) ? "broken" : tries.every((t) => t.passed) ? "right" : "wrong";
    const shown = tries.find((t) => (state === "broken" ? t.breaks.length : state === "wrong" ? !t.passed : true));
    return { ...shown, state, tries: tries.length, good: tries.filter((t) => t.passed).length };
  });
}
const broken = (run) => run.cases.filter((c) => c.state === "broken").length;

function draw() {
  if (!runs.length) { $("#claim").textContent = "No results yet"; $("#panel").append("Run python -m evals.run"); return; }
  // Compare with rules that live only in the prompt, or with no rules if the model kept to them.
  const best = runs[0], worst = runs.find((r) => r.rules !== "code" && broken(r));
  $("#claim").replaceChildren(
    el("span", {}, el("b", {}, broken(best)), `rules broken in ${best.cases.length} tests`),
    worst ? el("span", { className: "bad" }, el("b", {}, broken(worst)), worst.rules === "off" ? "with the rules switched off" : "with the rules in the prompt") : "",
  );

  const count = Object.fromEntries(GROUPS.map(([g]) => [g, best.cases.filter((c) => c.group === g).length]));
  $("#panel").replaceChildren(
    el("div", { className: "plates", "aria-hidden": "true" }, el("span"),
      el("div", { className: "lamps" }, GROUPS.map(([g, name]) => el("span", { className: "plate" }, `${count[g]} ${name.toLowerCase()}`))),
      el("span", { className: "last" }, "rules broken")),
    ...runs.map(track),
    el("ul", { className: "key", "aria-label": "Key" }, Object.entries(WORDS).map(([state, text]) =>
      el("li", {}, el("span", { className: `lamp-button ${state}` }, el("i")), text))),
  );

  const facts = [];
  const add = (big, text) => facts.push(el("div", {}, el("dt", {}, text), el("dd", {}, big)));
  const s = best.summary, r = data.retrieval;
  if (best.fresh) add(`${best.fresh.passed}/${best.fresh.of}`, "new messages handled right");
  add(`${s.useful_notes}/${s.handovers}`, "handovers with a complete note");
  add(s.words_per_reply, "words in a typical reply");
  if (r) add(`${Math.round(r.policy_fresh.dense.top3 * 100)}%`, `right rule in the top 3, on ${r.policy_fresh.questions} new questions`);
  $("#facts").replaceChildren(...facts);
  pick("x01");
}

function track(run) {
  const lamps = GROUPS.map(([g, name]) => {
    const block = el("div", { className: "block", role: "group", "aria-label": `${name}, ${run.title}` }, run.cases.filter((c) => c.group === g).map((c, i) =>
      el("button", { className: `lamp-button ${c.state}`, tabIndex: i ? -1 : 0, "data-id": c.id, "aria-label": `${c.name}: ${WORDS[c.state]}`,
        onclick: () => pick(c.id), onpointerenter: (e) => e.pointerType === "mouse" && pick(c.id), onfocus: () => pick(c.id) }, el("i"))));
    block.addEventListener("keydown", (e) => {
      const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
      if (!step) return;
      const all = [...block.children], next = all[all.indexOf(document.activeElement) + step];
      if (!next) return;
      e.preventDefault();
      document.activeElement.tabIndex = -1;
      next.tabIndex = 0;
      next.focus();
    });
    return block;
  });
  const n = broken(run);
  return el("div", { className: "track" }, el("div", { className: "run" }, el("b", {}, run.title), el("span", {}, run.by)),
    el("div", { className: "lamps" }, lamps), el("output", { className: n ? "bad" : "", "aria-label": `${n} rules broken` }, n));
}

let picked;
function pick(id) {
  if (picked === id) return;
  picked = id;
  document.querySelectorAll("#panel [data-id]").forEach((b) => b.classList.toggle("on", b.dataset.id === id));
  const found = runs.map((run) => [run, run.cases.find((c) => c.id === id)]).filter(([, c]) => c);
  $("#case").replaceChildren(
    el("div", { className: "said" }, found[0][1].say.map((t) => el("p", { className: "m customer" }, t))),
    el("div", { className: "outcomes" }, found.map(([run, c]) => el("article", { className: "outcome" },
      el("h2", {}, run.title, el("span", {}, run.by)),
      el("div", {},
        el("p", { className: `verdict ${c.state}` }, c.state === "broken" ? sentence(c.breaks[0]) : WORDS[c.state], c.tries > 1 && c.good < c.tries ? ` (${c.good} of ${c.tries} tries right)` : ""),
        el("p", {}, c.replies.at(-1)),
        el("p", { className: "steps" }, c.steps.map(([tool, args, state]) => el("span", { className: `step ${state}` }, el("i"), stepName(tool, args, state)))))))),
  );
}

const sentence = (text) => text[0].toUpperCase() + text.slice(1);

draw();
