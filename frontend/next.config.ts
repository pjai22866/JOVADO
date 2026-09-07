import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Keep generated output out of iCloud/File Provider's conventional
  // `.next` directory, which can create duplicate watcher artifacts locally.
  distDir: "build",
};

export default nextConfig;
