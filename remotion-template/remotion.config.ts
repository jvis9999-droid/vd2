import { Config } from "@remotion/cli/config";

// ANGLE provides a consistent WebGL backend for MapLibre in headless Chromium.
Config.setChromiumOpenGlRenderer("swiftshader");
