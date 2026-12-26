// SPDX-License-Identifier: MIT
// Optional second opinion. Install the official npm "gltf-validator" locally.
const fs = require('node:fs');
const path = require('node:path');
const validator = require('gltf-validator');

async function main(paths) {
  if (!paths.length) throw new Error('Supply one or more GLB files.');
  for (const source of paths) {
    const file = path.basename(source);
    const result = await validator.validateBytes(new Uint8Array(fs.readFileSync(source)), {
      uri: file, maxIssues: 100, writeTimestamp: false,
    });
    const {numErrors, numWarnings, numInfos, messages} = result.issues;
    console.log(JSON.stringify({file, validator: result.validatorVersion,
      numErrors, numWarnings, numInfos, messages: messages.filter(m => m.severity < 2).slice(0, 8)}));
    if (numErrors) process.exitCode = 1;
  }
}
main(process.argv.slice(2)).catch(error => { console.error(error.message); process.exitCode = 1; });
