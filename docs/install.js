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

const exampleTabs = document.getElementById("example-tabs");
const tabs = Array.from(exampleTabs.querySelectorAll('[role="tab"]'));
const panels = tabs.map((tab) => document.getElementById(tab.getAttribute("aria-controls")));

function selectExample(index) {
  tabs.forEach((tab, position) => {
    const selected = position === index;
    tab.setAttribute("aria-selected", String(selected));
    tab.tabIndex = selected ? 0 : -1;
    panels[position].hidden = !selected;
  });
}

tabs.forEach((tab, index) => {
  const panel = panels[index];
  panel.setAttribute("role", "tabpanel");
  panel.setAttribute("aria-labelledby", tab.id);
  panel.tabIndex = 0;

  tab.addEventListener("click", () => selectExample(index));
  tab.addEventListener("keydown", (event) => {
    let next;
    switch (event.key) {
      case "ArrowLeft": next = (index + tabs.length - 1) % tabs.length; break;
      case "ArrowRight": next = (index + 1) % tabs.length; break;
      case "Home": next = 0; break;
      case "End": next = tabs.length - 1; break;
      default: return;
    }
    event.preventDefault();
    selectExample(next);
    tabs[next].focus();
  });
});

selectExample(0);
exampleTabs.hidden = false;
