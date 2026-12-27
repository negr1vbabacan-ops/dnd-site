// Vaelthar — hafif JS kontrolü (tarayıcı betikleri + node:test dosyaları).
// Amaç: söz dizimi hatası, tanımsız/kullanılmayan değişken, yinelenen anahtar gibi gerçek hataları yakalamak.
// Biçim kuralı yok (JS için formatter bilerek eklenmedi; bkz. docs/KOD-ENVANTERI.md §9).
import js from "@eslint/js";
import globals from "globals";

// Betikler birbirinin global'ini kullanır (room.html sırasıyla yüklenir).
const shared = Object.fromEntries(
  ["roomVoice", "roomMic", "roomDice", "roomProse", "roomJournal", "roomLobby", "roomCreator", "roomCreatorData",
   "roomData", "roomSurvey", "roomWorlds", "roomReference", "roomDm", "roomFoe", "roomPack", "roomGlossary", "roomTips"].map((n) => [n, "readonly"]),
);

export default [
  { ignores: ["**/node_modules/**", "PROJECT/site/**", "PROJECT/harita/three.min.js", "stitch_d20_ref.js", "PLAYTEST_LOGS/**", ".pytest_tmp_vaelthar/**"] },
  js.configs.recommended,
  {
    files: ["PROJECT/*.js"],
    languageOptions: { ecmaVersion: 2023, sourceType: "script", globals: { ...globals.browser, ...shared, module: "writable" } },
    rules: { "no-redeclare": ["error", { builtinGlobals: false }], "no-unused-vars": ["warn", { args: "none", caughtErrors: "none" }], "no-empty": ["error", { allowEmptyCatch: true }] },
  },
  {
    files: ["PROJECT/harita/*.js"],
    languageOptions: { ecmaVersion: 2023, sourceType: "module", globals: globals.browser },
    rules: { "no-unused-vars": ["warn", { args: "none", caughtErrors: "none" }] },
  },
  {
    files: ["PROJECT/tests/*.cjs"],
    languageOptions: { ecmaVersion: 2023, sourceType: "commonjs", globals: { ...globals.node, ...globals.browser } },
    rules: { "no-redeclare": ["error", { builtinGlobals: false }], "no-unused-vars": ["warn", { args: "none", caughtErrors: "none" }], "no-empty": ["error", { allowEmptyCatch: true }] },
  },
];
