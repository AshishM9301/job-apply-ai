// Minimal ESM resolver for running the real-Redis staging integration script
// with Node 22 type stripping inside the isolated Docker client container.
import { existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const webSrc = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");

function resolveTs(file) {
  if (existsSync(file)) return file;
  if (existsSync(`${file}.ts`)) return `${file}.ts`;
  return file;
}

export async function resolve(specifier, context, nextResolve) {
  if (specifier.startsWith("@/")) {
    return nextResolve(pathToFileURL(resolveTs(path.join(webSrc, specifier.slice(2)))).href, context);
  }
  if (
    (specifier.startsWith("./") || specifier.startsWith("../")) &&
    context.parentURL !== undefined &&
    context.parentURL.startsWith("file:")
  ) {
    const parentPath = fileURLToPath(context.parentURL);
    const target = resolveTs(path.resolve(path.dirname(parentPath), specifier));
    return nextResolve(pathToFileURL(target).href, context);
  }
  return nextResolve(specifier, context);
}
