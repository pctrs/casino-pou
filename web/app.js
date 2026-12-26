"use strict";
const tg = window.Telegram?.WebApp;
const screenEl = document.getElementById("screen");
const tabs = document.getElementById("tabs");

let state = null;
let loadedAt = 0;
let tab = "home";
let busy = false;
let rotation = 0;

// Имена игроков вставляются только через textContent, не через innerHTML.
function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter((c) => c !== null && c !== undefined));
  return node;
}
const card = (...children) => el("div", { className: "card center" }, ...children);
const text = (className, value) => el("p", { className, textContent: value });
const title = (value) => el("h1", { textContent: value });
const split = (name) => [name.split(" ")[0], name.split(" ").slice(1).join(" ")];

async function api(path, method = "GET") {
  const response = await fetch(path, { method, headers: { Authorization: `tma ${tg.initData}` } });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw Object.assign(new Error(body.error || "Сервер недоступен"), { status: response.status });
  }
  return body;
}

function toast(message) {
  const node = document.getElementById("toast");
  node.textContent = message;
  node.classList.add("show");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => node.classList.remove("show"), 3000);
}

function setState(next) {
  state = next;
  loadedAt = Date.now();
  document.getElementById("balance").textContent = state.points;
}

const left = (key) => Math.max(0, state[key] - Math.floor((Date.now() - loadedAt) / 1000));
function clock(seconds) {
  const two = (n) => String(n).padStart(2, "0");
  return `${two(Math.floor(seconds / 3600))}:${two(Math.floor(seconds / 60) % 60)}:${two(seconds % 60)}`;
}

function timedButton(key, label, onclick) {
  const button = el("button", { className: "btn", onclick });
  button.dataset.timer = key;
  button.dataset.label = label;
  updateButton(button);
  return button;
}
function updateButton(button) {
  const seconds = left(button.dataset.timer);
  button.disabled = busy || seconds > 0;
  button.textContent = seconds ? `Доступно через ${clock(seconds)}` : button.dataset.label;
}
setInterval(() => state && document.querySelectorAll("[data-timer]").forEach(updateButton), 1000);

async function play(action) {
  if (busy) return;
  busy = true;
  document.querySelectorAll("[data-timer]").forEach(updateButton);
  try {
    await action();
  } catch (error) {
    toast(error.message);
    tg.HapticFeedback?.notificationOccurred("error");
    await refresh();
  } finally {
    busy = false;
    document.querySelectorAll("[data-timer]").forEach(updateButton);
  }
}

const claimDaily = () => play(async () => {
  const result = await api("/api/daily", "POST");
  setState(result.state);
  tg.HapticFeedback?.notificationOccurred("success");
  toast(`Бонус получен: +${result.points_won} ⭐`);
  render();
});

const spin = () => play(async () => {
  const result = await api("/api/wheel", "POST");
  const prizes = state.rules.wheel_prizes;
  const step = 360 / prizes.length;
  const target = 360 - (prizes.indexOf(result.prize) + 0.5) * step;
  rotation += 360 * 5 + ((target - (rotation % 360)) + 360) % 360;
  const wheel = document.querySelector(".wheel");
  wheel.style.transform = `rotate(${rotation}deg)`;
  await new Promise((done) => setTimeout(done, 4100));
  setState(result.state);
  tg.HapticFeedback?.notificationOccurred(result.prize ? "success" : "warning");
  toast(result.gift ? `+${result.prize} ⭐ и подарок ${result.gift}` : result.prize ? `Выпало +${result.prize} ⭐` : "Выпал 0. Повезёт в следующий раз");
});

function wheelSvg(prizes) {
  const ns = "http://www.w3.org/2000/svg";
  const make = (tag, attrs) => {
    const node = document.createElementNS(ns, tag);
    Object.entries(attrs).forEach(([k, v]) => node.setAttribute(k, v));
    return node;
  };
  const svg = make("svg", { viewBox: "-160 -160 320 320", class: "wheel" });
  const step = (2 * Math.PI) / prizes.length;
  const point = (angle, r) => `${r * Math.sin(angle)} ${-r * Math.cos(angle)}`;
  prizes.forEach((prize, i) => {
    const gold = i % 2 === 0;
    svg.append(make("path", {
      d: `M0 0 L${point(i * step, 150)} A150 150 0 0 1 ${point((i + 1) * step, 150)}Z`,
      fill: gold ? "#f6c453" : "#5b2a9e",
    }));
    const label = make("text", {
      "text-anchor": "middle", fill: gold ? "#2a1600" : "#ffe7a3",
      transform: `rotate(${((i + 0.5) * 360) / prizes.length}) translate(0 -105)`,
    });
    label.textContent = `+${prize}`;
    svg.append(label);
  });
  svg.append(
    make("circle", { r: 150, fill: "none", stroke: "#ffe7a3", "stroke-width": 7 }),
    make("circle", { r: 24, fill: "#170a2e", stroke: "#ffe7a3", "stroke-width": 5 }),
  );
  svg.style.transform = `rotate(${rotation}deg)`;
  return svg;
}

const views = {
  home: () => [
    card(el("div", { className: "pou", textContent: "🐸" }), text("muted", `Привет, ${state.name}`),
      text("big", `⭐ ${state.points}`), text("muted", "виртуальных очков")),
    card(el("b", { textContent: `Ежедневный бонус +${state.rules.daily_points}` }),
      timedButton("daily_left", "Забрать бонус", claimDaily)),
    card(el("b", { textContent: "Колесо удачи, раз в час" }),
      el("button", { className: "btn", textContent: "К колесу", onclick: () => open("wheel") })),
    text("muted center", "Очки нельзя купить, поставить или вывести."),
  ],
  wheel: () => [
    title("Колесо удачи"),
    card(el("div", { className: "wheel-box" }, el("div", { className: "pointer" }), wheelSvg(state.rules.wheel_prizes)),
      timedButton("wheel_left", "Крутить", spin)),
    text("muted center", `С вероятностью ${Math.round(state.rules.gift_chance * 100)}% вместе с очками выпадает подарок.`),
  ],
  gifts: () => [
    title("Подарки"),
    card(text("", `Подарки выпадают на колесе удачи. Шанс получить каждый за одно вращение: ${Math.round((state.rules.gift_chance / state.gifts.length) * 100)}%.`)),
    el("div", { className: "grid" }, ...state.gifts.map((g) => {
      const [icon, name] = split(g.name);
      return card(el("div", { className: "gift", textContent: icon }), el("b", { textContent: name }),
        text("muted", g.amount ? `У вас: ${g.amount}` : "Ещё не найден"));
    })),
  ],
  collection: () => {
    const owned = state.gifts.filter((g) => g.amount);
    return [
      title("Коллекция"),
      text("muted center", `Открыто ${owned.length} из ${state.gifts.length}`),
      el("div", { className: "grid" }, ...state.gifts.map((g) => {
        const [icon, name] = split(g.name);
        const node = card(el("div", { className: "gift", textContent: icon }),
          el("b", { textContent: g.amount ? name : "???" }), text("gold", g.amount ? `× ${g.amount}` : "🔒"));
        if (!g.amount) node.classList.add("locked");
        return node;
      })),
    ];
  },
  top: () => {
    const list = el("div", { className: "card" }, text("muted center", "Загрузка…"));
    api("/api/top").then(({ players }) => {
      list.replaceChildren(...players.map((p, i) => el("div", { className: p.me ? "row me" : "row" },
        el("span", { textContent: `${["🥇", "🥈", "🥉"][i] || `${i + 1}.`} ${p.name}` }),
        el("span", { textContent: `⭐ ${p.points}` }))));
    }).catch((error) => list.replaceChildren(text("center", error.message)));
    return [title("ТОП-10"), list];
  },
  profile: () => [
    title("Профиль"),
    card(el("div", { className: "gift", textContent: "👤" }), el("b", { textContent: state.name })),
    el("div", { className: "card" }, ...[
      ["Баланс", `⭐ ${state.points}`],
      ["Место в рейтинге", `${state.rank} из ${state.players}`],
      ["Подарков", state.gifts.reduce((sum, g) => sum + g.amount, 0)],
      ["Видов в коллекции", `${state.gifts.filter((g) => g.amount).length} из ${state.gifts.length}`],
    ].map(([k, v]) => el("div", { className: "row" }, el("span", { textContent: k }), el("span", { textContent: v })))),
  ],
};

function render() {
  screenEl.replaceChildren(...views[tab]());
  tabs.querySelectorAll("button").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
}

async function open(next) {
  if (busy) return;
  tab = next;
  render();
  screenEl.classList.remove("enter");
  void screenEl.offsetWidth;
  screenEl.classList.add("enter");
  window.scrollTo(0, 0);
  tg.HapticFeedback?.selectionChanged();
  await refresh();
}

// Баланс мог измениться в чате с ботом, поэтому перечитываем базу.
async function refresh() {
  try {
    const shown = tab;
    const next = await api("/api/state");
    const changed = !state || next.points !== state.points || JSON.stringify(next.gifts) !== JSON.stringify(state.gifts);
    setState(next);
    if (changed && tab === shown && !(tab === "wheel" && busy)) render();
  } catch (error) {
    toast(error.message);
  }
}

function notice(message) {
  screenEl.replaceChildren(card(el("div", { className: "pou", textContent: "🐸" }), text("", message)));
}

async function start() {
  if (!tg?.initData) return notice("Откройте POU CASINO через кнопку в Telegram-боте.");
  tg.ready();
  tg.expand();
  tg.setHeaderColor?.("#170a2e");
  tg.setBackgroundColor?.("#170a2e");
  tg.disableVerticalSwipes?.();
  try {
    setState(await api("/api/state"));
  } catch (error) {
    notice(error.message);
    screenEl.firstChild.append(el("button", { className: "btn", textContent: "Повторить", onclick: start }));
    return;
  }
  tabs.hidden = false;
  render();
}

tabs.addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (button) open(button.dataset.tab);
});
document.addEventListener("visibilitychange", () => !document.hidden && state && !busy && refresh());
start();
