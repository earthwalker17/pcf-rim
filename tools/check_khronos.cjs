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
      // Unused UV notices can precede accessor errors. Limit the
      // printed examples below, after the entire GLB has been read.
      uri: file, maxIssues: 0, writeTimestamp: false,
    });
    const {numErrors, numWarnings, numInfos, messages, truncated} = result.issues;
    const counts = Object.create(null);
    const examples = [];
    for (const item of messages) {
      counts[item.code] = (counts[item.code] || 0) + 1;
      if (item.severity < 2 && examples.length < 8) examples.push(item);
    }
    console.log(JSON.stringify({file, validator: result.validatorVersion,
      numErrors, numWarnings, numInfos, truncated, counts, messages: examples}));
    if (numErrors || truncated !== false) process.exitCode = 1;
  }
}
main(process.argv.slice(2)).catch(error => { console.error(error.message); process.exitCode = 1; });
