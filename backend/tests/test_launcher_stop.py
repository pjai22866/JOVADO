"""Exercise the actual stop function without touching real processes."""
from pathlib import Path
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("process_cwd", (
    "/test/jovado/frontend",
    "/test/runtime/web-releases/0123456789abcdef0123456789abcdef01234567",
))
def test_stop_handles_multiple_listeners_without_killing_clients(process_cwd):
    source = (ROOT / "STOP_JOVADO.command").read_text()
    function = source[source.index("stop_port() {"):source.index('\nstop_port "$frontend_port"')]
    script = '''set -euo pipefail
project_dir=/test/jovado
runtime_root=/test/runtime
process_cwd_for_test="$1"
lsof() {
  if [[ "$*" == *"-d cwd"* ]]; then
    print -r -- "n$process_cwd_for_test"
  elif [[ "$*" == *"-p"* ]]; then
    return 1
  else
    [[ "$*" == *"-sTCP:LISTEN"* ]] || return 2
    print -l 101 102
  fi
}
kill() { print -r -- "STOP:$*"; }
sleep() { :; }
''' + function + '\nstop_port 3010 "JOVADO web"\n'
    result = subprocess.run(["zsh", "-c", script, "stop", process_cwd], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "STOP:101\nSTOP:102" in result.stdout


def test_stop_refuses_unrelated_cwd():
    source = (ROOT / "STOP_JOVADO.command").read_text()
    function = source[source.index("stop_port() {"):source.index('\nstop_port "$frontend_port"')]
    script = '''set -euo pipefail
project_dir=/test/jovado
runtime_root=/test/runtime
lsof() {
  if [[ "$*" == *"-d cwd"* ]]; then print -r -- n/unrelated; else print 101; fi
}
kill() { print UNEXPECTED_KILL; }
''' + function + '\nstop_port 3010 web\n'
    result = subprocess.run(["zsh", "-c", script], capture_output=True, text=True)
    assert result.returncode != 0
    assert "UNEXPECTED_KILL" not in result.stdout


def test_launcher_scripts_parse():
    for name in ("JOVADO.command", "STOP_JOVADO.command"):
        result = subprocess.run(["zsh", "-n", str(ROOT / name)], capture_output=True, text=True)
        assert result.returncode == 0, result.stderr


def test_frontend_stamp_changes_only_when_inputs_change(tmp_path):
    source = (ROOT / "JOVADO.command").read_text()
    stamp = source[source.index("frontend_source_stamp=$("):
                   source.index("\nprevious_frontend_source_stamp=")]
    script = 'set -euo pipefail\nproject_dir="$1"\n' + stamp + '\nprint -r -- "$frontend_source_stamp"'
    frontend = tmp_path / "frontend"
    frontend.mkdir()
    config = frontend / "next.config.ts"
    config.write_text("original")

    def fingerprint():
        return subprocess.check_output(["zsh", "-c", script, "stamp", str(tmp_path)], text=True)

    original = fingerprint()
    for directory in ("build", ".next", "node_modules"):
        cache = frontend / directory / "cache"
        cache.mkdir(parents=True)
        (cache / "output").write_text(directory)
    (frontend / "tsconfig.tsbuildinfo").write_text("generated")
    (frontend / "next-env.d.ts").write_text("generated")
    assert fingerprint() == original

    config.write_text("changed")
    assert fingerprint() != original
