"""Exercise the actual stop function without touching real processes."""
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[2]


def test_stop_handles_multiple_listeners_without_killing_clients():
    source = (ROOT / "STOP_JOVADO.command").read_text()
    function = source[source.index("stop_port() {"):source.index('\nstop_port "$frontend_port"')]
    script = '''set -euo pipefail
project_dir=/test/jovado
runtime_root=/test/runtime
lsof() {
  if [[ "$*" == *"-d cwd"* ]]; then
    print -r -- n/test/jovado/frontend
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
    result = subprocess.run(["zsh", "-c", script], capture_output=True, text=True)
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
