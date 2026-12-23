import { $, $$ } from "./dom.js";
import { download } from "./urls.js";

const status = $("#copy-status");

function copyOnClick(button, copy) {
  function report(icon, message) {
    $("use", button).setAttribute("href", `#i-${icon}`);
    status.textContent = message;
  }

  button.addEventListener("click", async () => {
    try {
      await copy();
      report("check", status.dataset.copied);
    } catch {
      report("warning", status.dataset.failed);
    }
    setTimeout(() => report("copy", ""), 1800);
  });
}

for (const button of $$("[data-copy]")) {
  const code = $("code", button.closest(".code") ?? button.parentElement);
  copyOnClick(button, () => navigator.clipboard.writeText(code.textContent.replace(/ +$/gm, "")));
}

for (const button of $$("[data-copy-page]")) {
  async function markdown() {
    const response = await download(button.dataset.copyPage);
    return new Blob([await response.text()], { type: "text/plain" });
  }
  // Safari requires the write to start during the click, so the content is passed as a promise.
  copyOnClick(button, () => navigator.clipboard.write([new ClipboardItem({ "text/plain": markdown() })]));
}
