/** In-page replacements for window.confirm and window.prompt, which a page
 * framed by the Claude app may not open. Same questions, same answers. */
function open(message: string, withInput: boolean, yes: string): Promise<string | boolean | null> {
  return new Promise((resolve) => {
    const veil = document.createElement("div");
    veil.className = "cx-veil";
    const box = document.createElement("div");
    box.className = "cx-dialog";
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-modal", "true");
    const text = document.createElement("p");
    text.textContent = message;
    box.append(text);
    let input: HTMLInputElement | null = null;
    if (withInput) {
      input = document.createElement("input");
      input.id = "cx-dialog-input";
      input.setAttribute("aria-label", message);
      box.append(input);
    }
    const row = document.createElement("div");
    row.className = "cx-row";
    const ok = document.createElement("button");
    ok.className = "primary-btn";
    ok.textContent = yes;
    const no = document.createElement("button");
    no.className = "secondary";
    no.textContent = "Cancel";
    row.append(ok, no);
    box.append(row);
    veil.append(box);
    const done = (value: string | boolean | null) => { veil.remove(); resolve(value); };
    ok.onclick = () => done(input ? input.value : true);
    no.onclick = () => done(input ? null : false);
    veil.onkeydown = (e) => {
      if (e.key === "Escape") no.click();
      if (e.key === "Enter" && input) ok.click();
    };
    document.body.append(veil);
    (input ?? ok).focus();
  });
}

export const confirmInPage = (message: string, yes = "OK") => open(message, false, yes) as Promise<boolean>;
export const promptInPage = (message: string) => open(message, true, "OK") as Promise<string | null>;
