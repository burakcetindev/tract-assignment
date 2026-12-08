import { copyFile, mkdir } from "node:fs/promises";
import { build } from "esbuild";

await mkdir("dist", { recursive: true });
await copyFile("index.html", "dist/index.html");
await build({
  entryPoints: ["app.jsx"],
  outdir: "dist",
  bundle: true,
  minify: true,
  jsx: "automatic",
  loader: { ".woff2": "file" },
  assetNames: "assets/[name]-[hash]",
});
