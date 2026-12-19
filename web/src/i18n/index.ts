import i18n from "i18next";
import { initReactI18next } from "react-i18next";

import de from "./locales/de.json";
import en from "./locales/en.json";
import fr from "./locales/fr.json";

export interface EuLocaleDescriptor {
  readonly code: string;
  readonly nativeName: string;
  readonly verifiedP0: boolean;
}

/** Official 24 EU languages indexed by BCP 47 primary subtag. */
export const EU_LOCALES: readonly EuLocaleDescriptor[] = [
  { code: "bg", nativeName: "Български", verifiedP0: false },
  { code: "cs", nativeName: "Čeština", verifiedP0: false },
  { code: "da", nativeName: "Dansk", verifiedP0: false },
  { code: "de", nativeName: "Deutsch", verifiedP0: true },
  { code: "el", nativeName: "Ελληνικά", verifiedP0: false },
  { code: "en", nativeName: "English", verifiedP0: true },
  { code: "es", nativeName: "Español", verifiedP0: false },
  { code: "et", nativeName: "Eesti", verifiedP0: false },
  { code: "fi", nativeName: "Suomi", verifiedP0: false },
  { code: "fr", nativeName: "Français", verifiedP0: true },
  { code: "ga", nativeName: "Gaeilge", verifiedP0: false },
  { code: "hr", nativeName: "Hrvatski", verifiedP0: false },
  { code: "hu", nativeName: "Magyar", verifiedP0: false },
  { code: "it", nativeName: "Italiano", verifiedP0: false },
  { code: "lt", nativeName: "Lietuvių", verifiedP0: false },
  { code: "lv", nativeName: "Latviešu", verifiedP0: false },
  { code: "mt", nativeName: "Malti", verifiedP0: false },
  { code: "nl", nativeName: "Nederlands", verifiedP0: false },
  { code: "pl", nativeName: "Polski", verifiedP0: false },
  { code: "pt", nativeName: "Português", verifiedP0: false },
  { code: "ro", nativeName: "Română", verifiedP0: false },
  { code: "sk", nativeName: "Slovenčina", verifiedP0: false },
  { code: "sl", nativeName: "Slovenščina", verifiedP0: false },
  { code: "sv", nativeName: "Svenska", verifiedP0: false },
];

type TranslationTree = { [key: string]: string | TranslationTree };

function makePseudoLocale(source: TranslationTree): TranslationTree {
  const out: TranslationTree = {};
  for (const [k, v] of Object.entries(source)) {
    if (typeof v === "string") {
      // Preserve {{interpolation}} placeholders intact while expanding string length (~30%)
      out[k] = `[!! ${v.replace(/\{\{([^}]+)\}\}/g, "{{$1}}")} ~~~~~]`;
    } else {
      out[k] = makePseudoLocale(v);
    }
  }
  return out;
}

const enXa = makePseudoLocale(en as TranslationTree);

export function formatIsoDateTime(iso: string | null | undefined, locale: string): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat(locale === "en-XA" ? "en" : locale, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(d);
}

export function formatInteger(value: number, locale: string): string {
  return new Intl.NumberFormat(locale === "en-XA" ? "en" : locale).format(value);
}

export function normalizeEuLocale(raw: string | null | undefined): string {
  if (!raw) return "en";
  if (raw === "en-XA") return "en-XA";
  const base = raw.toLowerCase().split("-")[0] ?? "en";
  return EU_LOCALES.some((item) => item.code === base) ? base : "en";
}

export async function initI18n(): Promise<void> {
  const initialLang = normalizeEuLocale(
    window.localStorage.getItem("contextbridge.locale") ?? navigator.language,
  );
  document.documentElement.lang = initialLang;
  await i18n.use(initReactI18next).init({
    resources: {
      en: { translation: en },
      de: { translation: de },
      fr: { translation: fr },
      "en-XA": { translation: enXa },
    },
    lng: initialLang,
    fallbackLng: "en",
    supportedLngs: [...EU_LOCALES.map((item) => item.code), "en-XA"],
    nonExplicitSupportedLngs: true,
    interpolation: { escapeValue: false },
  });
}

export default i18n;
