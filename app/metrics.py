import re
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath


def cgroup_directory():
    """Resolve the process's cgroup relative to the visible cgroup v2 mount."""
    try:
        group = next(
            line.split(":", 2)[2]
            for line in Path("/proc/self/cgroup").read_text().splitlines()
            if line.startswith("0::")
        )
        for line in Path("/proc/self/mountinfo").read_text().splitlines():
            mount, filesystem = line.split(" - ", 1)
            if filesystem.split()[0] != "cgroup2":
                continue
            root, directory = [
                re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), field)
                for field in mount.split()[3:5]
            ]
            # A private cgroup namespace exposes its own root as /.
            relative = "." if group == "/" else PurePosixPath(group).relative_to(root)
            return Path(directory) / relative
    except (OSError, StopIteration, ValueError):
        pass
    return None


class Sampler:
    def __init__(self, directory):
        self.directory = directory
        self.previous_cpu = None

    def read(self, name):
        if self.directory is None:
            return ""
        try:
            return (self.directory / name).read_text().strip()
        except OSError:
            return ""

    def cpu(self):
        cores = quota_cores = None
        try:
            fields = dict(line.split() for line in self.read("cpu.stat").splitlines())
            current = int(fields["usage_usec"])
            now = time.monotonic()
            previous = self.previous_cpu
            self.previous_cpu = (current, now)
            if previous and current >= previous[0] and now > previous[1]:
                cores = (current - previous[0]) / ((now - previous[1]) * 1_000_000)
        except (KeyError, ValueError):
            self.previous_cpu = None

        try:
            quota, period = map(int, self.read("cpu.max").split())
            if quota > 0 and period > 0:
                quota_cores = quota / period
        except ValueError:
            pass
        return {
            "cores_used": cores,
            "quota_cores": quota_cores,
            "percent_of_quota": 100 * cores / quota_cores
            if cores is not None and quota_cores else None,
        }

    def memory(self):
        used = limit = None
        try:
            used = int(self.read("memory.current"))
        except ValueError:
            pass
        try:
            limit = int(self.read("memory.max"))
        except ValueError:
            pass
        return {
            "used_bytes": used,
            "limit_bytes": limit,
            "percent_of_limit": 100 * used / limit if used is not None and limit else None,
        }

    def sample(self):
        cpu = self.cpu()
        memory = self.memory()
        disk = {"used_bytes": None, "total_bytes": None, "percent": None}
        try:
            total, used, _ = shutil.disk_usage("/")
            disk = {
                "used_bytes": used,
                "total_bytes": total,
                "percent": 100 * used / total if total else None,
            }
        except OSError:
            pass
        return {
            "sampled_at": datetime.now(timezone.utc).isoformat(),
            "cpu": cpu,
            "memory": memory,
            "disk": disk,
        }
