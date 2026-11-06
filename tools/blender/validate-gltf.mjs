// Validate a GLB with the Khronos validator. Exit 1 when it reports errors.
import { readFileSync } from "node:fs";
import validator from "gltf-validator";

const file = process.argv[2];
const report = await validator.validateBytes(new Uint8Array(readFileSync(file)), { maxIssues: 20 });
const { numErrors, numWarnings } = report.issues;
console.log(JSON.stringify({ errors: numErrors, warnings: numWarnings, first: report.issues.messages.slice(0, 3).map((m) => m.code) }));
process.exit(numErrors ? 1 : 0);
