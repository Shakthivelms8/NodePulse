import { put, request, uptime } from "./common.js";

const key = "nodepulse.simulations.v1";
const timeout = 30000;
const button = document.getElementById("simulate");
const confirmation = document.getElementById("confirm-crash");
const availability = document.getElementById("availability");
const timeline = document.getElementById("timeline");
const formatTime = value => new Date(value).toLocaleString();
const seconds = value => `${(value / 1000).toFixed(2)} s`;

let storageAvailable = true;
let records = [];
try {
  records = JSON.parse(localStorage.getItem(key) || "[]");
  if (!Array.isArray(records)) records = [];
} catch {
  storageAvailable = false;
}
let pending = records.find(record => record.result === "pending");
let config;
let lastInstance;
let busy = false;
let timer;

function save() {
  try {
    localStorage.setItem(key, JSON.stringify(records));
  } catch {
    storageAvailable = false;
  }
}

function render() {
  const successes = records.filter(record => record.result === "recovered");
  const failures = records.filter(record => ["failed", "timed out"].includes(record.result));
  const completed = successes.length + failures.length;
  put("requested", records.length);
  put("recovered", successes.length);
  put("failed", failures.length);
  put("rate", completed ? `${(100 * successes.length / completed).toFixed(0)}%` : "—");
  put("duration", successes.length ? seconds(successes[0].duration) : "—");
  const events = records.flatMap(record => record.events).sort((a, b) => b.time - a.time);
  timeline.replaceChildren(...events.map(event => {
    const item = document.createElement("li");
    item.textContent = `${formatTime(event.time)} · ${event.message}`;
    return item;
  }));
  button.disabled = busy || Boolean(pending) || !config?.enabled
    || config.instance_id !== lastInstance || !storageAvailable;
  const message = !storageAvailable ? "Browser storage is unavailable. Simulation requires local history storage."
    : config?.enabled ? "Enabled for controlled testing on localhost."
    : config ? "Simulation is disabled. See the README to enable it locally."
    : "Simulation configuration is unavailable.";
  put("configuration", message);
}

function event(message, time = Date.now()) {
  pending.events.push({ time, message });
  put("progress", message);
  save();
}

function finish(result, message, now = Date.now()) {
  pending.result = result;
  event(message, now);
  pending = undefined;
}

function schedule() {
  timer = setTimeout(probe, pending ? 500 : 5000);
}

async function probe() {
  if (busy || confirmation.open) return;
  busy = true;
  button.disabled = true;
  const probedAt = Date.now();
  put("probe", formatTime(probedAt));
  try {
    if (pending && probedAt - pending.started >= timeout) {
      finish("timed out", "Recovery timed out after 30 seconds.");
    }
    try {
      await request("/health");
      availability.textContent = "HTTP available";
      availability.dataset.state = "up";
    } catch {
      availability.textContent = "Service unavailable";
      availability.dataset.state = "down";
      put("instance", "—");
      put("uptime", "—");
      config = undefined;
      if (pending && pending.firstFailedProbe === undefined) {
        pending.firstFailedProbe = probedAt;
        event("Service unavailable · waiting for recovery.");
      }
      return;
    }

    try {
      const info = await request("/api/info");
      const now = Date.now();
      lastInstance = info.instance_id;
      put("instance", lastInstance);
      put("uptime", uptime(info.uptime_seconds));
      if (pending && now - pending.started >= timeout) {
        finish("timed out", "Recovery timed out after 30 seconds.", now);
      } else if (pending && lastInstance !== pending.instance) {
        pending.duration = now - pending.started;
        const outage = pending.firstFailedProbe === undefined
          ? "No failed health probe was observed."
          : `First failed probe to confirmed recovery ${seconds(now - pending.firstFailedProbe)} (sampled interval).`;
        finish("recovered", `Recovered on instance ${lastInstance} in ${seconds(pending.duration)} from request. ${outage}`, now);
      } else if (pending && pending.firstFailedProbe !== undefined) {
        put("progress", "HTTP is responding · waiting for a new application instance.");
      }
      if (!config || config.instance_id !== lastInstance) {
        config = await request("/api/admin/config");
      }
    } catch {
      config = undefined;
      if (pending) put("progress", "Recovering · waiting to verify the application instance.");
    }
  } finally {
    busy = false;
    render();
    schedule();
  }
}

button.addEventListener("click", () => {
  if (button.disabled) return;
  clearTimeout(timer);
  confirmation.returnValue = "";
  confirmation.showModal();
});

confirmation.addEventListener("close", async () => {
  if (confirmation.returnValue !== "confirm") {
    schedule();
    return;
  }

  // Another tab may already be observing a simulation.
  try {
    records = JSON.parse(localStorage.getItem(key) || "[]");
  } catch {
    storageAvailable = false;
    render();
    schedule();
    return;
  }
  pending = records.find(record => record.result === "pending");
  if (pending) {
    render();
    schedule();
    return;
  }
  clearTimeout(timer);
  busy = true;
  const started = Date.now();
  pending = { started, instance: lastInstance, result: "pending", events: [] };
  records = [pending, ...records].slice(0, 50);
  event(`Crash requested for instance ${lastInstance}.`, started);
  render();
  try {
    if (!storageAvailable) {
      finish("failed", "Crash request canceled because browser storage is unavailable.");
      return;
    }
    await request("/api/admin/crash", {
      method: "POST",
      headers: { "X-CSRF-Token": config.csrf_token },
    });
    event("Crash acknowledged · monitoring for recovery.");
  } catch (error) {
    if (error.status) {
      config = undefined;
      finish("failed", `Crash request rejected (${error.status}).`);
    } else {
      event("Crash acknowledgment unavailable · monitoring for a new instance.");
    }
  } finally {
    busy = false;
    render();
    schedule();
  }
});

if (pending) put("progress", "Resuming observation of a pending simulation.");
render();
probe();
