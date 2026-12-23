import esbuild from 'esbuild';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const outDir = path.join(__dirname, 'dist');
fs.mkdirSync(outDir, { recursive: true });

const jsResult = await esbuild.build({
  entryPoints: [path.join(__dirname, 'src', 'main.ts')],
  bundle: true,
  minify: true,
  format: 'iife',
  target: ['es2022'],
  write: false,
});

const cssText = fs.readFileSync(path.join(__dirname, 'src', 'styles.css'), 'utf8');
const jsText = jsResult.outputFiles[0].text;

// Escape closing style/script tags safely before inlining into single HTML document
const safeCss = cssText.replaceAll('</style>', '<\\/style>');
const safeJs = jsText.replaceAll('</script>', '<\\/script>');

const html = `<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Fin Studio</title>
  <style>${safeCss}</style>
</head>
<body>
  <div id="app"></div>
  <script>${safeJs}</script>
</body>
</html>
`;

const outFile = path.join(outDir, 'app.html');
fs.writeFileSync(outFile, html, 'utf8');
console.log(`Built ${outFile} (${Buffer.byteLength(html, 'utf8')} bytes)`);
