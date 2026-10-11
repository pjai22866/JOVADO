#include <stdlib.h>
#include <sys/types.h>
#include <unistd.h>

/*
 * Native Finder entry point for JOVADO.
 *
 * The maintained JOVADO.command script owns all start, health-check and
 * browser-opening logic.  This app simply launches that script independently
 * so Finder never has to treat a shell script as an application executable.
 */
int main(void) {
    const char *command =
        "exec /bin/zsh '/Users/jaimin/Documents/Codex/2026-09-04/jovado/JOVADO.command' "
        ">> '/tmp/jovado-desktop-launch.log' 2>&1";

    pid_t child = fork();
    if (child < 0) {
        return EXIT_FAILURE;
    }
    if (child == 0) {
        setsid();
        execl("/bin/zsh", "zsh", "-lc", command, (char *)NULL);
        _exit(127);
    }
    return EXIT_SUCCESS;
}
