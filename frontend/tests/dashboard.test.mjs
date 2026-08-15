import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import path from "node:path";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

test("dashboard exposes every administration section", async () => {
  const html = await readFile(path.join(root, "src/index.html"), "utf8");
  for (const section of [
    "dashboard",
    "live",
    "gestures",
    "actions",
    "mapping",
    "macros",
    "profiles",
    "calibration",
    "logs",
  ]) {
    assert.match(html, new RegExp(`data-view="${section}"`));
    assert.match(html, new RegExp(`id="view-${section}"`));
  }
});

test("client never sends a raw dangerous action to the test endpoint", async () => {
  const javascript = await readFile(path.join(root, "src/assets/app.js"), "utf8");
  assert.match(javascript, /APPROVE DANGEROUS ACTION/);
  assert.match(javascript, /\/api\/test\/action/);
  assert.match(javascript, /shell.*applescript.*macro/s);
  assert.doesNotMatch(javascript, /0\.0\.0\.0/);
});

test("visual builders expose every executable action family", async () => {
  const html = await readFile(path.join(root, "src/index.html"), "utf8");
  const javascript = await readFile(path.join(root, "src/assets/app.js"), "utf8");
  for (const type of [
    "keypress", "text", "mouse_click", "mouse_down", "mouse_up", "scroll",
    "system", "media", "window", "open_app", "shortcut", "http", "shell",
    "applescript",
  ]) assert.match(html, new RegExp(`value="${type}"`));
  for (const type of ["shell", "applescript", "http", "macro"]) {
    assert.match(javascript, new RegExp(`value="${type}"`));
  }
  assert.match(html, /left:fist\+right:open_palm/);
});
