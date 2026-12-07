import { auditAnswer, quoted } from "./grounding";
const eq = (a: any, b: any, what: string) => { if (JSON.stringify(a) !== JSON.stringify(b)) { console.log("FAIL", what, JSON.stringify(a), "!=", JSON.stringify(b)); process.exitCode = 1; } else console.log("ok", what); };
(async () => {
  const table = "| id | h |\n|---|---|\n| SI-FSC-053 | 24 |\n| SI-MS-001 | 40 |\n| SI-DC-037 | 12 |";
  // summary of an existing estimate read from the server: no hours alarm
  eq((await auditAnswer(table, { requirementIds: [], checkedThisTurn: false, readFromServerThisTurn: true })).warnings, [], "server-read summary: no false alarm");
  // unaided table: alarm
  eq((await auditAnswer(table, { requirementIds: [], checkedThisTurn: false, readFromServerThisTurn: false })).warnings.length, 1, "unaided hours flagged");
  // later-turn edit that does not cite the material: no coverage alarm
  eq((await auditAnswer(table, { requirementIds: ["R1", "R2"], newRequirementIds: undefined, checkedThisTurn: true })).warnings, [], "later edit: no coverage false alarm");
  // turn the material arrived: coverage owed even if no R id is cited
  eq((await auditAnswer(table, { requirementIds: ["R1", "R2"], newRequirementIds: ["R1", "R2"], checkedThisTurn: true })).warnings.length, 1, "new material: coverage owed");
  // later answer citing some R ids: coverage owed for the rest
  eq((await auditAnswer(table + "\nCovers R1.", { requirementIds: ["R1", "R2"], checkedThisTurn: true })).warnings.length, 1, "partial coverage flagged");
  // id forms: lower case, trailing punctuation, inside backticks, and a lookalike that is not an id
  const a = await auditAnswer("See si-fsc-053, `SI-MS-001`. and (SI-DC-037); the ISI-9 form and SI-units are not ids.", { requirementIds: [], checkedThisTurn: false });
  eq([a.warnings.length, a.good.length], [0, 1], "id forms recognised, lookalikes ignored");
  eq((await auditAnswer("SI-FSC-0530 is wrong", { requirementIds: [], checkedThisTurn: false })).warnings.length, 1, "near-miss id caught");
  // quotes
  const part = "The bank re-\nquires   integration with the “core banking” system for 450 users, and a migra-\ntion of 2 million records.";
  eq(quoted("requires integration with the core banking system", part), true, "hyphenated line break tolerated");
  eq(quoted("integration with the core banking system ... migration of 2 million records", part), true, "ellipsis: both pieces present");
  eq(quoted("integration with the core banking system ... migration of 9 million records", part), false, "ellipsis: one piece invented");
  eq(quoted("integration with the payments system for 450 users", part), false, "altered quote rejected");
  eq(quoted("450 users", part), false, "too short to prove anything");
  eq(quoted("", part), false, "empty quote");
})();
