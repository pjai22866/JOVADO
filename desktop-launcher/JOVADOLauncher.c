#include <stdlib.h>
#include <unistd.h>

/*
 * Native Finder entry point for JOVADO.
 *
 * The maintained JOVADO.command script owns all start, health-check and
 * browser-opening logic. Show its progress and failures in Terminal instead
 * of silently detaching it from an AppleScript app that immediately exits.
 */
int main(void) {
    execl("/usr/bin/open", "open", "-a", "Terminal",
          "/Users/jaimin/Documents/Codex/2026-09-04/jovado/JOVADO.command",
          (char *)NULL);
    return EXIT_FAILURE;
}
