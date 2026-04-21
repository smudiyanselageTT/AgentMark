// N1b — fresh-process jiti import.
// Forces the jiti createJiti() + normalizeAliases() path that F04/h14b
// identified as 98.8% of the residual gateway-client bootstrap.
import { createJiti } from "file:///opt/homebrew/lib/node_modules/openclaw/node_modules/jiti/lib/jiti.mjs";
const jiti = createJiti(import.meta.url, {});
// Touch the jiti instance so the JIT doesn't dead-code it.
globalThis.__jiti_probe = jiti;
