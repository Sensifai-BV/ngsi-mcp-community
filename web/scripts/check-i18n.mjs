import fs from "node:fs";
import path from "node:path";

const localesDir = path.resolve("src/i18n/locales");
const en = JSON.parse(fs.readFileSync(path.join(localesDir, "en.json"), "utf8"));

function flattenKeys(obj, prefix = "") {
  const out = {};
  for (const [k, v] of Object.entries(obj)) {
    const key = prefix ? `${prefix}.${k}` : k;
    if (v && typeof v === "object" && !Array.isArray(v)) {
      Object.assign(out, flattenKeys(v, key));
    } else {
      out[key] = String(v);
    }
  }
  return out;
}

const enFlat = flattenKeys(en);
let failed = false;

for (const lang of ["de", "fr"]) {
  const data = JSON.parse(fs.readFileSync(path.join(localesDir, `${lang}.json`), "utf8"));
  const flat = flattenKeys(data);
  const missing = Object.keys(enFlat).filter((k) => !(k in flat));
  const extra = Object.keys(flat).filter((k) => !(k in enFlat));
  if (missing.length > 0 || extra.length > 0) {
    console.error(`[i18n] ${lang}.json parity failure:`, { missing, extra });
    failed = true;
  } else {
    console.log(`[i18n] ${lang}.json matches all ${Object.keys(enFlat).length} reference keys.`);
  }
}

if (failed) {
  process.exit(1);
}
