ObjC.import("stdlib");

const app = Application.currentApplication();
app.includeStandardAdditions = true;

const launcher = "/Users/jaimin/Documents/Codex/2026-09-04/jovado/JOVADO.command";
app.doShellScript(`/bin/zsh ${JSON.stringify(launcher)} >> /tmp/jovado-desktop-launch.log 2>&1 &`);
