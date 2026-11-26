"""Run the actual worker health loops under zsh without external effects."""
from pathlib import Path
import shutil
import subprocess

import pytest


SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
WORKERS = (
    "run_seasonality_plan.sh",
    "run_daily_closing.sh",
    "run_gcd_monthly.sh",
    "run_delivery_radar.sh",
    "run_morning_market_pulse.sh",
    "run_weekly_market_report.sh",
    "run_fno_candle_refresh.sh",
    "run_monthly_seasonality_refresh.sh",
)


@pytest.mark.parametrize("worker", WORKERS)
@pytest.mark.parametrize("health", ("healthy", "unhealthy"))
def test_worker_health_loop_does_not_assign_readonly_zsh_status(worker, health):
    shell = shutil.which("zsh")
    if not shell:
        pytest.skip("zsh is required by the desktop workers")
    source = (SCRIPTS / worker).read_text()
    marker = source.index("jovado_db_health=$(docker inspect")
    start = source.rfind("for attempt", 0, marker)
    end = source.index("\ndone", marker) + len("\ndone")
    loop = source[start:end]
    command = (
        "set -euo pipefail\npostgres_container=test_only\n"
        f"docker() {{ print -r -- {health}; }}\n"
        "sleep() { :; }\n"
        + loop + '\n[[ "$jovado_db_health" == "healthy" ]]\n'
    )
    result = subprocess.run([shell, "-c", command], capture_output=True, text=True, timeout=5)
    assert result.returncode == (0 if health == "healthy" else 1), result.stderr
    assert "read-only variable" not in result.stderr


@pytest.mark.parametrize("worker", WORKERS)
def test_worker_is_valid_zsh(worker):
    shell = shutil.which("zsh")
    if not shell:
        pytest.skip("zsh is required by the desktop workers")
    result = subprocess.run([shell, "-n", str(SCRIPTS / worker)], capture_output=True, text=True, timeout=5)
    assert result.returncode == 0, result.stderr
