ObjC.import("stdlib");

const app = Application.currentApplication();
app.includeStandardAdditions = true;

const launcher = "/Users/jaimin/Documents/Codex/2026-09-04/jovado/JOVADO.command";
app.doShellScript(`/usr/bin/open -a Terminal '${launcher}'`);
