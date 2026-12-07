/** "Ask Claude" opens Claude itself.
 *
 * It is a plain link to a new Claude chat with nothing written in it: the person starts the conversation in their
 * own words. Because the Estimator runs inside Claude, a plain link is followed by Claude itself (the browser tab,
 * or the desktop app's window, goes to the new chat); a link that asks for a NEW window is refused inside the
 * desktop app, so this one does not. Nothing is pre-filled, so Claude shows no caution notice and nothing about
 * the estimate travels in a link.
 *
 * The chat reaches the estimate through the person's Estimator connector, which reads and writes the same
 * database this page shows. A change made there is in the Estimator's screens and in its Excel export on the
 * next read (./api, sync).
 */
export const CLAUDE_CHAT_URL = "https://claude.ai/new";
