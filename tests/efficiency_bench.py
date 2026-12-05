"""Deterministic offline local efficiency measurements for Star Code v0.4 Experimental.

Reports only directly measured local metrics and explicitly labels unmeasured live LLM trials.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adapters import antigravity, chatgpt, claude, manual, opencode
from shared import efficiency, privacy


def run_benchmark() -> dict:
    # 1. Measure actual adapter startup rule byte footprints.
    adapters_out = {}
    for name, mod in (
        ("antigravity", antigravity),
        ("chatgpt", chatgpt),
        ("claude", claude),
        ("opencode", opencode),
        ("manual", manual),
    ):
        rendered = mod.render(ROOT)
        startup_files = {
            k: len(v)
            for k, v in rendered.items()
            if k.endswith(("AGENTS.md", "star-code.md", "PROJECT-INSTRUCTIONS.txt", "START.md"))
        }
        adapters_out[name] = {
            "total_files": len(rendered),
            "startup_bytes": startup_files,
        }

    # 2. Measure full vs incremental local privacy scan on 80 synthetic Python files.
    with tempfile.TemporaryDirectory(prefix="star-code-eff-bench-") as tmp:
        proj = Path(tmp)
        for i in range(80):
            f = proj / "pkg" / f"mod_{i:02d}.py"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(
                f"\"\"\"Synthetic module {i}.\"\"\"\n"
                + "\n".join(f"def compute_{i}_{j}(x): return x + {j}" for j in range(25))
                + "\n",
                encoding="utf-8",
            )
        (proj / "API_MAP.md").write_text(
            "# API Map\n- Core entry: `pkg/mod_00.py`\n- Helper: `pkg/mod_42.py`\n",
            encoding="utf-8",
        )

        t0 = time.perf_counter()
        full = privacy.scan_files(proj, incremental=False, bundle=ROOT)
        full_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        t1 = time.perf_counter()
        inc_cold = privacy.scan_files(proj, incremental=True, bundle=ROOT)
        inc_cold_ms = round((time.perf_counter() - t1) * 1000.0, 2)

        t2 = time.perf_counter()
        inc_warm = privacy.scan_files(proj, incremental=True, bundle=ROOT)
        inc_warm_ms = round((time.perf_counter() - t2) * 1000.0, 2)

        # 3. Map-index targeted lookup vs full tree walk.
        idx = efficiency.map_index(proj, proj, query="Helper", verify_paths=True)

        # 4. Local reversible output condensation on synthetic 120-line test log.
        log_lines = [f"test_item_{i:03d} (suite.Synthetic) ... ok" for i in range(118)]
        log_lines.insert(60, "FAIL: synthetic assertion failed (exit code 1)")
        log_lines.append("Ran 119 tests in 1.2s - FAILED (failures=1)")
        cond = efficiency.condense_output("\n".join(log_lines) + "\n", max_lines=25)

    return {
        "version": json.loads((ROOT / "plugin.json").read_text(encoding="utf-8"))["version"],
        "mode": "deterministic-local-only",
        "formal_audit_status": "NOT RUN (Experimental channel)",
        "adapter_footprints": adapters_out,
        "privacy_scan_80_files": {
            "full_ms": full_ms,
            "incremental_cold_ms": inc_cold_ms,
            "incremental_warm_ms": inc_warm_ms,
            "full_scanned": len(full["coverage"]["scanned"]),
            "incremental_warm_cache_hits": inc_warm["cache"]["hits"],
            "incremental_warm_cache_misses": inc_warm["cache"]["misses"],
        },
        "map_index_lookup": {
            "query": "Helper",
            "matched_entries": idx["entry_count"],
            "verified_paths": idx["verified_path_count"],
            "stale_paths": idx["stale_paths"],
        },
        "output_condenser": {
            "original_lines": cond["original_lines"],
            "condensed_lines": cond["condensed_lines"],
            "original_bytes": cond["original_bytes"],
            "condensed_bytes": cond["condensed_bytes"],
            "preserved_critical_lines": cond["preserved_critical_lines"],
            "failure_line_preserved": "FAIL: synthetic assertion failed (exit code 1)" in cond["condensed"],
        },
        "unmeasured_live_comparisons": [
            "Live LLM input/output token counts across multi-trial runs: NOT MEASURED (requires controlled host sessions).",
            "Head-to-head live comparisons against no-plugin control and external workflows: NOT MEASURED.",
        ],
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark(), indent=2, sort_keys=True))
