#!/usr/bin/env node
// Self-hosts MediaPipe's pretrained FaceLandmarker model + WASM runtime
// under public/models/ so the browser never hotlinks Google's CDN at
// runtime (see frontend/pages-src/lib/vision/visionConstants.js). These are
// binary build assets (~22MB total), not source, so they're gitignored and
// fetched here instead — run automatically via `npm install` (postinstall)
// or manually with `node scripts/fetch-vision-model.js`.

const fs = require('fs');
const path = require('path');
const https = require('https');

const MODEL_URL = 'https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task';
const WASM_SOURCE_DIR = path.join(__dirname, '..', 'node_modules', '@mediapipe', 'tasks-vision', 'wasm');
const OUT_DIR = path.join(__dirname, '..', 'public', 'models');

const download = (url, destPath) =>
  new Promise((resolve, reject) => {
    https
      .get(url, (response) => {
        if (response.statusCode >= 300 && response.statusCode < 400 && response.headers.location) {
          download(response.headers.location, destPath).then(resolve, reject);
          return;
        }
        if (response.statusCode !== 200) {
          reject(new Error(`Failed to download ${url}: HTTP ${response.statusCode}`));
          return;
        }
        const file = fs.createWriteStream(destPath);
        response.pipe(file);
        file.on('finish', () => file.close(resolve));
      })
      .on('error', reject);
  });

async function main() {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  fs.mkdirSync(path.join(OUT_DIR, 'wasm'), { recursive: true });

  const modelPath = path.join(OUT_DIR, 'face_landmarker.task');
  if (!fs.existsSync(modelPath)) {
    console.log('Fetching FaceLandmarker model...');
    await download(MODEL_URL, modelPath);
  }

  if (!fs.existsSync(WASM_SOURCE_DIR)) {
    console.warn(`@mediapipe/tasks-vision WASM assets not found at ${WASM_SOURCE_DIR} — run npm install first.`);
    return;
  }
  for (const file of fs.readdirSync(WASM_SOURCE_DIR)) {
    const dest = path.join(OUT_DIR, 'wasm', file);
    if (!fs.existsSync(dest)) {
      fs.copyFileSync(path.join(WASM_SOURCE_DIR, file), dest);
    }
  }
  console.log('Vision model assets ready in public/models/.');
}

main().catch((error) => {
  console.error(error.message);
  process.exitCode = 1;
});
