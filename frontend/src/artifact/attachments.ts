/** Scoping materials attached to the conversation with Claude.
 *
 * A file the person picks, drops or pastes is read here, in the page, into text Claude can read:
 * a PDF's pages, a Word document's paragraphs, each sheet of a workbook as CSV, the slides of a deck,
 * or plain text as it is. An image is kept as an image and sent to Claude as one. Nothing is uploaded
 * anywhere by this module; the text travels only inside the person's own conversation with Claude.
 */
export type Attachment = { id: string; name: string; kind: "text" | "image"; text?: string; blob?: Blob; chars?: number; truncated?: boolean; error?: string };

/** One attachment is at most this much text; past it the rest is left out and Claude is told so. */
export const MAX_CHARS = 3_000_000;

const id = () => Math.random().toString(36).slice(2, 10);
const ext = (name: string) => (/\.([a-z0-9]+)$/i.exec(name)?.[1] ?? "").toLowerCase();
const entities = (s: string) => s.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&apos;/g, "'").replace(/&#(\d+);/g, (_m, n) => String.fromCodePoint(Number(n))).replace(/&amp;/g, "&");

async function pdfText(data: Uint8Array): Promise<string> {
  const [pdfjs, worker] = await Promise.all([import("pdfjs-dist"), import("pdfjs-dist/build/pdf.worker.min.mjs?raw")]);
  // the worker travels inside the page and is started from a blob: a one-file artifact has no second file to load
  if (!pdfjs.GlobalWorkerOptions.workerSrc) pdfjs.GlobalWorkerOptions.workerSrc = URL.createObjectURL(new Blob([worker.default], { type: "text/javascript" }));
  const doc = await pdfjs.getDocument({ data, useSystemFonts: true }).promise;
  const pages: string[] = [];
  for (let n = 1; n <= doc.numPages; n++) {
    const content = await (await doc.getPage(n)).getTextContent();
    let line = "", text = "";
    for (const item of content.items as any[]) { line += item.str ?? ""; if (item.hasEOL) { text += line + "\n"; line = ""; } else if (item.str && !/\s$/.test(item.str)) line += " "; }
    pages.push(`[page ${n}]\n${(text + line).trim()}`);
    if (pages.join("\n\n").length > MAX_CHARS) break;
  }
  return pages.join("\n\n");
}

async function zipXml(data: Uint8Array, pick: (name: string) => boolean): Promise<[string, string][]> {
  const { unzipSync, strFromU8 } = await import("fflate");
  const files = unzipSync(data, { filter: (f) => pick(f.name) });
  return Object.keys(files).sort((a, b) => a.localeCompare(b, undefined, { numeric: true })).map((name) => [name, strFromU8(files[name])]);
}
const wordText = (xml: string) => entities(xml.replace(/<w:tab\/>/g, "\t").replace(/<w:br\/>/g, "\n").replace(/<\/w:tc>/g, "\t").replace(/<\/w:p>|<\/w:tr>/g, "\n").replace(/<[^>]+>/g, "")).replace(/\n{3,}/g, "\n\n").trim();
const slideText = (xml: string) => entities(xml.replace(/<\/a:p>/g, "\n").replace(/<[^>]+>/g, "")).replace(/\n{2,}/g, "\n").trim();

async function workbookText(data: Uint8Array): Promise<string> {
  const XLSX = await import("xlsx");
  const book = XLSX.read(data, { type: "array" });
  return book.SheetNames.map((name) => `[sheet: ${name}]\n${XLSX.utils.sheet_to_csv(book.Sheets[name], { blankrows: false })}`).join("\n\n");
}

export async function readAttachment(file: File): Promise<Attachment> {
  const base: Attachment = { id: id(), name: file.name || "pasted", kind: "text" };
  try {
    if (file.type.startsWith("image/")) return { ...base, kind: "image", blob: file };
    const kind = ext(file.name), data = () => file.arrayBuffer().then((b) => new Uint8Array(b));
    let text: string;
    if (kind === "pdf" || file.type === "application/pdf") text = await pdfText(await data());
    else if (kind === "docx") text = (await zipXml(await data(), (n) => n === "word/document.xml")).map(([, xml]) => wordText(xml)).join("\n");
    else if (kind === "pptx") text = (await zipXml(await data(), (n) => /^ppt\/slides\/slide\d+\.xml$/.test(n))).map(([, xml], i) => `[slide ${i + 1}]\n${slideText(xml)}`).join("\n\n");
    else if (["xlsx", "xlsm", "xls", "ods"].includes(kind)) text = await workbookText(await data());
    else if (["doc", "ppt"].includes(kind)) return { ...base, error: "Old Word and PowerPoint formats cannot be read here. Save it as .docx, .pptx or PDF and attach that." };
    else text = await file.text();
    text = text.replace(/\u0000/g, "").trim();
    if (!text) return { ...base, error: "No text could be read from this file. If it is a scan, attach the pages as images." };
    const truncated = text.length > MAX_CHARS;
    return { ...base, text: truncated ? text.slice(0, MAX_CHARS) : text, chars: text.length, truncated };
  } catch (e: any) {
    return { ...base, error: `This file could not be read (${String(e?.message ?? e).slice(0, 120)}).` };
  }
}

/** How an attachment's text is put in front of Claude. */
export function asContext(a: Attachment): string {
  return `<attachment name="${a.name.replace(/"/g, "'")}"${a.truncated ? ` note="only the first ${MAX_CHARS} of ${a.chars} characters are included"` : ""}>\n${a.text}\n</attachment>`;
}
