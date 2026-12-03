import { put, request, uptime } from "./common.js";

const status = document.getElementById("status");
const percent = value => value === null ? "Unavailable" : `${value.toFixed(1)}%`;
const mib = value => `${(value / 2 ** 20).toFixed(1)} MiB`;
const gib = value => `${(value / 2 ** 30).toFixed(1)} GiB`;

async function refresh() {
  try {
    await request("/health");
    const [info, metrics] = await Promise.all([request("/api/info"), request("/api/metrics")]);
    const { cpu, memory, disk } = metrics;
    put("cpu", cpu.percent_of_quota === null && cpu.cores_used !== null
      ? `${cpu.cores_used.toFixed(3)} cores` : percent(cpu.percent_of_quota));
    put("cpu-detail", cpu.quota_cores === null ? "No visible CPU quota"
      : `Relative to a ${cpu.quota_cores}-core quota`);
    put("memory", memory.percent_of_limit === null && memory.used_bytes !== null
      ? mib(memory.used_bytes) : percent(memory.percent_of_limit));
    put("memory-detail", memory.limit_bytes === null ? "No visible memory limit"
      : `${memory.used_bytes === null ? "Unavailable" : mib(memory.used_bytes)} / ${mib(memory.limit_bytes)}`);
    put("disk", percent(disk.percent));
    put("disk-detail", disk.total_bytes === null ? "Filesystem backing the container root"
      : `${gib(disk.used_bytes)} / ${gib(disk.total_bytes)} on the backing filesystem`);
    put("uptime", uptime(info.uptime_seconds));
    put("hostname", info.hostname);
    put("version", info.version);
    put("sampled-at", new Date(metrics.sampled_at).toLocaleString());
    status.textContent = "Available";
    status.dataset.state = "up";
  } catch {
    status.textContent = "Temporarily unavailable · readings may be stale";
    status.dataset.state = "down";
  } finally {
    setTimeout(refresh, 5000);
  }
}

refresh();
