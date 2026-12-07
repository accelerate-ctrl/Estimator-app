import { checkProposal, auditAnswer, parts, readWhole } from "./grounding";
const eq = (a: any, b: any, what: string) => { if (JSON.stringify(a) !== JSON.stringify(b)) { console.log("FAIL", what, JSON.stringify(a), "!=", JSON.stringify(b)); process.exitCode = 1; } else console.log("ok", what); };
(async () => {
  const c: any = await checkProposal([{ si_id: "si-fsc-053", level: 3, hours: 30 }, { si_id: "SI-MS-001", level: 2, quantity: 3 }, { si_id: "SI-XX-999" }, { si_id: "SI-FSC-053", quantity: 2 }, { si_id: "SI-MS-001" }]);
  eq(c.lines[0].hours, 32, "level 3 hours"); eq(c.lines[0].problems.length, 1, "stated hours mismatch flagged");
  eq(c.lines[1].hours, 120, "qty x level"); eq(c.lines[1].problems, undefined, "clean line");
  eq(c.lines[2].in_library, false, "unknown id"); eq(c.lines[3].problems.length, 1, "fixed with qty"); eq(c.lines[4].problems.length, 1, "factor without qty");
  eq(c.library_hours_total, 32 + 120 + 48 + 40, "total");
  const table = "| id | h |\n|---|---|\n| SI-FSC-053 | 24 |\n| SI-MS-001 | 40 |\n| SI-DC-037 | 12 |\nCovers R1, R3-R5.";
  const a1 = await auditAnswer(table, { requirementIds: ["R1", "R2", "R3", "R4", "R5"], checkedThisTurn: true });
  eq(a1.warnings.length, 1, "one warning (R2 missing)"); eq(/R2\b/.test(a1.warnings[0]) && !/R3/.test(a1.warnings[0]), true, "names R2 only"); eq(a1.good.length, 2, "ids ok + hours checked");
  const a2 = await auditAnswer(table.replace("SI-DC-037", "SI-DC-999"), { requirementIds: [], checkedThisTurn: false });
  eq(a2.warnings.length, 2, "unknown id + unchecked hours");
  const a3 = await auditAnswer("Hello, nothing here.", { requirementIds: ["R1"], checkedThisTurn: false });
  eq([a3.warnings.length, a3.good.length], [0, 0], "plain answer: silent");
  const doc = Array.from({ length: 30 }, (_, k) => `[page ${k + 1}]\n` + `The bank requires integration number ${k + 1} with the core system for 450 users.\n`.repeat(60)).join("\n");
  const ps = parts(doc); eq(ps.join("\n").length, doc.length, "parts lose nothing"); eq(ps.every((p) => p.length <= 36000), true, "parts within size"); console.log("parts:", ps.length);
  const long = "[sheet: A]\n" + "x".repeat(100) + ("\nrow of text that is fairly long, number 12345").repeat(3000);
  eq(parts(long).every((p) => p.length <= 36050), true, "long segment split");
  const sample = { json: async (prompt: string) => /part 2 of/.test(prompt) ? Promise.reject({ code: "upstream_error" }) : [
      { text: "Integrate with core", kind: "integration", platform: "MuleSoft", quantities: "450 users", where: "[page 1]", quote: "requires integration number 1 with the core system" },
      { text: "Invented thing", kind: "requirement", quote: "this phrase is not anywhere in the document at all" }] };
  const steps: string[] = [];
  const r = await readWhole(sample, "doc.pdf", doc, 7, new AbortController().signal, (l) => (s) => { steps.push(`${l}:${s}`); });
  eq(r.ids[0], "R7", "ids continue"); eq(r.failed, 1, "one part unread"); eq(r.unverified > 0, true, "invented quote flagged"); eq(/NOT READ: part 2/.test(r.context), true, "unread part named"); eq(/UNCONFIRMED/.test(r.context), true, "unconfirmed marked");
  console.log(r.context.split("\n").slice(0, 3).join("\n").slice(0, 600));
})();
