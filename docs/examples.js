"use strict";

const questions = [
  {
    prompt: "Where would you like your project to run?",
    choices: ["Mac", "Windows", "Linux", "iPhone/iPad", "Android", "Web", "Multiple platforms", "Not sure"]
  },
  {
    prompt: "How much coding experience do you have?",
    choices: ["I've never coded before", "Beginner", "Intermediate", "Experienced"]
  },
  {
    prompt: "Do you have a programming language in mind?",
    choices: ["Choose a language", "Help me choose", "Not sure"]
  }
];

const card = document.getElementById("choice-card");
const count = document.getElementById("question-count");
const question = document.getElementById("choice-question");
const grid = document.getElementById("choice-grid");
const stepControl = document.getElementById("step-control");
const picks = [];
let step = 0;

function showStep() {
  const finished = step === questions.length;
  count.textContent = finished ? "Example complete" : `Question ${step + 1} of ${questions.length}`;
  question.textContent = finished ? "Your starting choices" : questions[step].prompt;
  grid.replaceChildren();
  stepControl.hidden = step === 0;
  stepControl.textContent = finished ? "Try again" : "Back";

  if (finished) {
    for (const pick of picks) {
      const chip = document.createElement("span");
      chip.className = "choice-receipt";
      chip.textContent = pick;
      grid.append(chip);
    }
  } else {
    for (const choice of questions[step].choices) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = choice;
      button.addEventListener("click", () => {
        picks[step] = choice;
        step += 1;
        showStep();
      });
      grid.append(button);
    }
  }

  if (card.open) {
    question.focus();
    if (!window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      grid.animate([{ opacity: 0.45 }, { opacity: 1 }], { duration: 150 });
    }
  }
}

stepControl.addEventListener("click", () => {
  if (step === questions.length) {
    step = 0;
    picks.length = 0;
  } else {
    step -= 1;
  }
  showStep();
});

showStep();
card.open = true;
