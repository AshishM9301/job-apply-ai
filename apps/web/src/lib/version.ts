import pkg from "../../package.json";

// Single source of truth for the public version: apps/web/package.json.
// Server-only module; never import it from a client component.
export const APP_VERSION: string = pkg.version;
