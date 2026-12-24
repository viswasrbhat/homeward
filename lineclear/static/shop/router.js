// Moves between the shop's addresses without loading a new page.

import { $, calm, fill } from "../ui.js";
import { session, tell } from "./store.js";

const main = $("#page"), places = new Map(); // entry in the history -> how far it was scrolled
let routes = [], leave, here = "first", drawn = false;

export function start(list) {
  routes = list;
  history.scrollRestoration = "manual";
  addEventListener("popstate", () => draw(true));
  addEventListener("scroll", () => places.set(here, scrollY), { passive: true });
  document.addEventListener("click", (e) => {
    const a = e.target.closest?.("a[href]");
    if (!a || e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || a.target || a.hasAttribute("download")) return;
    if (a.origin !== location.origin || !routes.some(([path]) => path.test(a.pathname))) return;
    if (a.hash && a.pathname === location.pathname && a.search === location.search) return; // somewhere on this same page
    e.preventDefault();
    const tile = a.closest(".card")?.querySelector(".tile"); // the picture grows into the item's own page
    if (tile && !calm.matches) {
      $(".view", main)?.style.setProperty("view-transition-name", "none");
      tile.style.viewTransitionName = "item";
    }
    go(a.href);
  });
  draw();
}

export function go(href, { replace = false } = {}) {
  history[replace ? "replaceState" : "pushState"]({ id: `${Date.now()}-${Math.random()}` }, "", new URL(href, location));
  draw();
}

function draw(back = false) {
  const path = location.pathname, before = main.dataset.item;
  const [found, page] = routes.map(([test, page]) => [path.match(test), page]).find(([found]) => found) ?? [];
  if (!page) return location.reload();
  if (page.mine && !session.me) return go(`/sign-in?next=${encodeURIComponent(path + location.search)}`, { replace: true });
  const made = page({ id: found[1], query: new URLSearchParams(location.search) });
  if (made.go) return go(made.go, { replace: true });

  let tile;
  const swap = () => {
    leave?.();
    leave = made.leave;
    here = history.state?.id ?? "first";
    fill(main, made.node);
    main.dataset.item = made.item ?? "";
    document.title = made.title ? `${made.title}, Homeward` : "Homeward: everything, trained to your door";
    scrollTo(0, back ? places.get(here) ?? 0 : 0);
    if (drawn) main.focus({ preventScroll: true });
    drawn = true;
    tile = back && before && $(`.card .tile[href="/p/${before}"]`, main);
    if (tile) tile.style.viewTransitionName = "item";
    tell("page");
    made.shown?.();
  };
  if (!drawn || calm.matches || !document.startViewTransition) swap();
  else document.startViewTransition(swap).finished.catch(() => {}).then(() => tile && (tile.style.viewTransitionName = ""));
}
