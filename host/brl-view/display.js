// Copyright 2026 Adrian Ferguson
// SPDX-License-Identifier: Apache-2.0
"use strict";

const cells = document.querySelector("#cells");
const rowText = document.querySelector("#row-text");
const connection = document.querySelector("#connection");
const keyStatus = document.querySelector("#key-status");
const displayKeys = [...document.querySelectorAll("[data-display]")];
const routeKeys = [];

// The six dot forms from computer_ascii and english_marks in src/core/tables.c.
const letters = [0x01, 0x03, 0x09, 0x19, 0x11, 0x0b, 0x1b, 0x13, 0x0a,
                 0x1a, 0x05, 0x07, 0x0d, 0x1d, 0x15, 0x0f, 0x1f, 0x17,
                 0x0e, 0x1e, 0x25, 0x27, 0x3a, 0x2d, 0x3d, 0x35];
const alphabet = Object.fromEntries(letters.map((dots, index) =>
  [dots, String.fromCharCode(97 + index)]));
const computerMarks = {
  0x2e: "!", 0x10: '"', 0x3c: "#", 0x2b: "$", 0x29: "%", 0x2f: "&", 0x04: "'",
  0x37: "(", 0x3e: ")", 0x21: "*", 0x2c: "+", 0x20: ",", 0x24: "-", 0x28: ".",
  0x0c: "/", 0x34: "0", 0x02: "1", 0x06: "2", 0x12: "3", 0x32: "4", 0x22: "5",
  0x16: "6", 0x36: "7", 0x26: "8", 0x14: "9", 0x31: ":", 0x30: ";", 0x23: "<",
  0x3f: "=", 0x1c: ">", 0x39: "?", 0x08: "@", 0x2a: "{", 0x33: "|",
  0x3b: "}", 0x18: "~", 0x38: "_",
};
const englishMarks = {
  0x16: "!", 0x04: "'", 0x02: ",", 0x24: "-", 0x32: ".", 0x12: ":", 0x06: ";",
  0x26: "?",
};
const englishPairs = {
  0x08: {0x0e: "$", 0x2f: "&", 0x23: "<", 0x1c: ">", 0x01: "@", 0x22: "^", 0x14: "~"},
  0x10: {0x23: "(", 0x1c: ")", 0x14: "*", 0x16: "+", 0x36: "="},
  0x20: {0x36: '"'},
  0x28: {0x34: "%", 0x23: "[", 0x1c: "]", 0x24: "_", 0x21: "`"},
  0x38: {0x39: "#", 0x0c: "/", 0x21: "\\", 0x23: "{", 0x33: "|", 0x1c: "}"},
};

function decodeRow(dots, english) {
  const masks = dots.map(value => value & 0x3f);
  if (!english) return masks.map(mask => alphabet[mask] ?? computerMarks[mask] ?? "");

  let numeric = false;
  let capital = false;
  let capitalRun = false;
  let nextCharacter;
  return masks.map((mask, index) => {
    const next = masks[index + 1];
    if (nextCharacter !== undefined) {
      const character = nextCharacter;
      nextCharacter = undefined;
      return character;
    }
    if (mask === 0x20 && next === 0x04 && capitalRun) {
      capitalRun = false;
      nextCharacter = "";
      return "";
    }
    const pair = englishPairs[mask]?.[next];
    if (pair) {
      capital = capitalRun = numeric = false;
      nextCharacter = pair;
      return "";
    }
    if (mask === 0x20) {
      numeric = false;
      capitalRun = capital;
      capital = !capitalRun;
      return "";
    }
    if (mask === 0x3c || (mask === 0x30 && numeric)) {
      numeric = mask === 0x3c;
      return "";
    }
    const letter = alphabet[mask];
    if (letter) {
      const digits = "1234567890";
      const character = numeric && letter <= "j" ? digits[letter.charCodeAt(0) - 97] :
        capital || capitalRun ? letter.toUpperCase() : letter;
      numeric = numeric && letter <= "j";
      capital = false;
      return character;
    }
    capital = capitalRun = false;
    const character = englishMarks[mask] ?? "";
    numeric = numeric && (character === "." || character === ",");
    return character;
  });
}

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
  const character = document.createElement("span");
  character.className = "character";
  button.append(pattern, character, number);
  button.addEventListener("click", () => queueKey("route", index + 1, `Routing key ${index + 1}`));
  return button;
}

let keyQueue = Promise.resolve();

function draw(dots) {
  const characters = decodeRow(dots, location.hash === "#english");
  const text = characters.map((character, index) =>
    (dots[index] & 0x3f) === 0 ? " " : character).join("").trimEnd();
  if (rowText.textContent !== text) rowText.textContent = text;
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
    const character = button.querySelector(".character");
    if (character.textContent !== characters[index]) character.textContent = characters[index];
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
