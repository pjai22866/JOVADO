# TradON desktop launcher

The existing Desktop `JOVADO.app` symlink points to `JOVADO-Ready.app` here. Both application bundles use the native `JOVADOLauncher.c` entry point. The historical `applet` executable filename in the Ready bundle now contains that native entry point; it no longer runs an invisible JavaScript background launch.

Opening either app opens the maintained `JOVADO.command` in Terminal. Startup progress and errors remain visible. The shell launcher checks the application services, prints `TradON is ready`, then asks macOS to open an installed browser. It uses the registered browser application rather than directly starting the Chrome executable and assuming success.

Logs: `/tmp/jovado-launch.log`, `/tmp/jovado-backend.log`, `/tmp/jovado-frontend.log`. During startup leave Terminal open until the ready message appears. No additional Desktop shortcut needs to be created.

Verified on 30 October 2026 by opening the actual selected Desktop shortcut through Finder: a new startup sequence appeared, Chrome opened `http://localhost:3010/`, the dashboard rendered, and the normal API served the updated Financials schema and official INFY statements. Shell launcher checks passed (3 tests). Native entry points compiled with warnings treated as errors and both bundle signatures verified.

Build native binaries from `JOVADOLauncher.c` for each bundle's declared executable. When signing in an iCloud/File Provider directory, stage the complete bundle in a temporary directory without copying Finder metadata, sign and verify that stage, then copy the signed executable and signature resource file back unchanged. Preserve provenance/quarantine attributes; do not use a blanket attribute-clearing command.
