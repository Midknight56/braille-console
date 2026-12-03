// Copyright 2026 Adrian Ferguson
// SPDX-License-Identifier: Apache-2.0
"use strict";

const cells = document.querySelector("#cells");
const connection = document.querySelector("#connection");
const keyStatus = document.querySelector("#key-status");
const displayKeys = [...document.querySelectorAll("[data-display]")];
const routeKeys = [];

function routeButton(index) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "cell";
  button.dataset.route = index + 1;
  button.disabled = true;
  const pattern = document.createElement("span");
  pattern.className = "pattern";
  pattern.setAttribute("aria-hidden", "true");
  for (let bit = 0; bit < 8; bit += 1) {
    const dot = document.createElement("span");
    dot.className = "dot";
    pattern.append(dot);
  }
  const number = document.createElement("span");
  number.className = "number";
  number.textContent = index + 1;
  button.append(pattern, number);
  button.addEventListener("click", () => queueKey("route", index + 1, `Routing key ${index + 1}`));
  return button;
}

let keyQueue = Promise.resolve();

function draw(dots) {
  if (routeKeys.length !== dots.length) {
    while (routeKeys.length > dots.length) routeKeys.pop().remove();
    while (routeKeys.length < dots.length) {
      const button = routeButton(routeKeys.length);
      routeKeys.push(button);
      cells.append(button);
    }
    cells.setAttribute("aria-label", `${dots.length} routing keys`);
  }
  routeKeys.forEach((button, index) => {
    const value = String(dots[index]);
    if (button.dataset.dots === value) return;
    button.dataset.dots = value;
    const raised = [];
    [...button.querySelectorAll(".dot")].forEach((dot, bit) => {
      const on = Boolean(dots[index] & (1 << bit));
      dot.classList.toggle("on", on);
      if (on) raised.push(bit + 1);
    });
    const description = raised.length ? `dots ${raised.join(", ")}` : "blank";
    button.setAttribute("aria-label", `Route to cell ${index + 1}, ${description}`);
  });
}

function showConnection(online, message) {
  if (connection.textContent !== message) connection.textContent = message;
  connection.classList.toggle("connected", online);
  [...routeKeys, ...displayKeys].forEach(button => {
    button.disabled = !online;
  });
}

async function refresh() {
  try {
    const response = await fetch("/state", {cache: "no-store"});
    if (!response.ok) throw new Error("Display state unavailable");
    const state = await response.json();
    draw(state.cells);
    showConnection(state.connected, state.connected ? "Serial port connected" : "Waiting for the serial port");
  } catch {
    draw(Array(routeKeys.length).fill(0));
    showConnection(false, "Display bridge unavailable");
  } finally {
    setTimeout(refresh, 150);
  }
}

function queueKey(kind, value, label) {
  keyQueue = keyQueue.then(() => sendKey(kind, value, label));
}

async function sendKey(kind, value, label) {
  try {
    const response = await fetch("/key", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({kind, value}),
    });
    if (!response.ok) throw new Error("Key unavailable");
    keyStatus.textContent = `${label} sent.`;
  } catch {
    keyStatus.textContent = `Could not send ${label.toLowerCase()}.`;
  }
}

displayKeys.forEach(button => {
  button.addEventListener("click", () => queueKey("display", Number(button.dataset.display), button.textContent));
});

refresh();
