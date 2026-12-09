/** The conversations with Claude, kept.
 *
 * Each person's conversations are stored in the artifact's own database (the `db` capability), under
 * the path only they can read: data/users/<their id>/chat_<id>. So a conversation is there on any
 * device and in the desktop app, and nobody else, the artifact's owner included, can read it. Where
 * the database cannot be used (a person with view-only access, a preview outside Claude) the same
 * conversations are kept in this browser instead, and `where()` says which.
 *
 * One document per conversation, at most 256 KiB: when a long conversation outgrows that, the text of
 * its oldest attachments is dropped from the saved copy (the messages stay).
 */
export type Step = { label: string; state: "running" | "done" | "failed" };
export type Msg = { role: "user" | "assistant" | "error"; content: string; pending?: boolean; context?: string; files?: string[]; steps?: Step[]; tookMs?: number;
  /** requirement ids read from this turn's material; what the page found when it checked an answer; the model tier that answered */
  reqIds?: string[]; checks?: string[]; confirmed?: string[]; tier?: string };
export type Chat = { id: string; title: string; updatedAt: string; estimateId: string | null; msgs: Msg[] };

const LOCAL = "estimator-claude-chats";
const LIMIT = 200_000;
let col: any = null;
let place: "database" | "browser" = "browser";
const queue = new Map<string, Promise<void>>();

export const where = () => place;
export const newChatId = () => `c${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;

function fit(chat: Chat): Chat {
  const msgs = chat.msgs.filter((m) => !m.pending).slice(-400).map((m) => ({ ...m }));
  for (let i = 0; i < msgs.length && JSON.stringify(msgs).length > LIMIT; i++) if (msgs[i].context) msgs[i].context = undefined;
  return { ...chat, msgs: JSON.parse(JSON.stringify(msgs)) };
}
const local = {
  all: (): Chat[] => { try { const v = JSON.parse(window.localStorage.getItem(LOCAL) ?? "[]"); return Array.isArray(v) ? v : []; } catch { return []; } },
  put: (list: Chat[]) => { try { window.localStorage.setItem(LOCAL, JSON.stringify(list.slice(0, 20))); } catch { /* not kept */ } },
};

/** Find where conversations can be kept, and return the ones already there, newest first. */
export async function openChats(): Promise<Chat[]> {
  try {
    const claude = (window as any).claude;
    const [db, user] = await Promise.all([claude?.use?.("db"), claude?.use?.("user")]);
    const uid = user ? await user.id() : null;
    if (db && uid) {
      const mine = db.collection(`data/users/${uid}`);
      const snap = await mine.where("kind", "==", "chat").limit(40).get();
      col = mine; place = "database";
      return snap.docs.map((d: any) => d.data() as Chat).filter((c: any) => c && Array.isArray(c.msgs))
        .sort((a: Chat, b: Chat) => String(b.updatedAt).localeCompare(String(a.updatedAt)));
    }
  } catch { /* the database is not usable in this view: the browser keeps them */ }
  col = null; place = "browser";
  return local.all();
}

/** Save one conversation. Writes to the same conversation never overlap: each waits for the one before. */
export function saveChat(chat: Chat): Promise<void> {
  const body = fit(chat);
  if (!col) { local.put([body, ...local.all().filter((c) => c.id !== body.id)]); return Promise.resolve(); }
  const run = (queue.get(body.id) ?? Promise.resolve()).catch(() => {}).then(async () => {
    try { await col.doc(`chat_${body.id}`).set({ kind: "chat", ...body }); }
    catch { col = null; place = "browser"; local.put([body, ...local.all().filter((c) => c.id !== body.id)]); }   // refused (view-only access): keep it here instead
  });
  queue.set(body.id, run);
  return run;
}

export async function deleteChat(id: string): Promise<void> {
  if (!col) { local.put(local.all().filter((c) => c.id !== id)); return; }
  try { await col.doc(`chat_${id}`).delete(); } catch { /* already gone, or not ours to remove */ }
}
