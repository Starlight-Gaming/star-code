"use strict";

const promptField = document.getElementById("install-prompt");
const copyButton = document.getElementById("copy-prompt");
const dragHandle = document.getElementById("drag-prompt");
const status = document.getElementById("prompt-status");

copyButton.hidden = false;
dragHandle.hidden = false;

copyButton.addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(promptField.value);
    status.textContent = "Copied. Paste the prompt into your project chat and send it.";
  } catch {
    promptField.focus();
    promptField.select();
    status.textContent = "The prompt is selected. Use your device’s Copy action, then paste it into your project chat.";
  }
});

dragHandle.addEventListener("dragstart", (event) => {
  event.dataTransfer.clearData();
  event.dataTransfer.setData("text/plain", promptField.value);
  event.dataTransfer.effectAllowed = "copy";
});
