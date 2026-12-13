import { GlobalWorkerOptions } from "pdfjs-dist";

/**
 * PDF.js worker, served from our own origin.
 *
 * The bundler emits the worker file referenced by `new URL(..., import.meta.url)`
 * as a same-origin asset. Never point this at a CDN.
 *
 * Imported only from the client component, on demand, so the worker module is
 * never evaluated during server rendering.
 */
GlobalWorkerOptions.workerSrc = new URL(
  "pdfjs-dist/build/pdf.worker.min.mjs",
  import.meta.url,
).toString();
