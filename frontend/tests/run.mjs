// Use the existing TypeScript compiler and Node's test runner; no new test framework.
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { spawnSync } from "node:child_process";

const output = mkdtempSync(join(tmpdir(), "noesis-frontend-tests-"));
try {
  const compile = spawnSync("tsc", [
    "--ignoreConfig", "--target", "ES2022", "--module", "esnext",
    "--moduleResolution", "bundler", "--skipLibCheck",
    "--outDir", output, "src/lib/storage.ts", "src/lib/api.ts", "src/lib/learning.ts", "src/lib/live-ctfs.ts", "src/lib/formative.ts", "src/lib/format.ts", "src/lib/skill-workspace.ts", "src/lib/router.ts", "src/lib/highlight.ts", "src/lib/codec.ts", "src/lib/http-tools.ts", "src/lib/export-writeup.ts",
  ], { stdio: "inherit" });
  if (compile.status !== 0) {
    process.exitCode = compile.status ?? 1;
  } else {
    writeFileSync(join(output, "package.json"), '{"type":"module"}');
    const tests = spawnSync(process.execPath, ["--test", "tests/session-state.test.mjs"], {
      stdio: "inherit", env: { ...process.env, NOESIS_TEST_BUILD: output },
    });
    process.exitCode = tests.status ?? 1;
  }
} finally {
  rmSync(output, { recursive: true, force: true });
}
