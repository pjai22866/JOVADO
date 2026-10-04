use scripting additions

-- JOVADO Desktop launcher. The maintained shell launcher owns the complete
-- startup flow and opens the dashboard only after the local services are ready.
on run
  set launcherPath to "/Users/jaimin/Documents/Codex/2026-09-04/jovado/JOVADO.command"
  do shell script ("/bin/zsh " & quoted form of launcherPath & " >> /tmp/jovado-desktop-launch.log 2>&1 &")
end run
