const form = document.querySelector("#explainForm");
const codeInput = document.querySelector("#codeInput");
const languageSelect = document.querySelector("#languageSelect");
const sampleSelect = document.querySelector("#sampleSelect");
const eliToggle = document.querySelector("#eliToggle");
const explainButton = document.querySelector("#explainButton");
const clearButton = document.querySelector("#clearButton");
const copyButton = document.querySelector("#copyButton");
const speakButton = document.querySelector("#speakButton");
const outputBox = document.querySelector("#outputBox");
const notesBox = document.querySelector("#notesBox");
const sourceBadge = document.querySelector("#sourceBadge");
const languageBadge = document.querySelector("#languageBadge");

const samples = {
  pythonBug: `name = "Aman"
age = 15

if age = 15:
    print "Hello " + name`,
  javascript: `const marks = [78, 86, 91];

function average(numbers) {
  let total = 0;
  for (const number of numbers) {
    total += number;
  }
  return total / numbers.length;
}

console.log(average(marks));`,
  html: `<!doctype html>
<html>
  <body>
    <button onclick="sayHi()">Click Me</button>
    <script>
      function sayHi() {
        alert("Hi dost!");
      }
    </script>
  </body>
</html>`,
};

sampleSelect.addEventListener("change", () => {
  if (!sampleSelect.value) return;
  codeInput.value = samples[sampleSelect.value];
  outputBox.textContent = "Ready to explain this sample.";
  notesBox.textContent = "";
  sourceBadge.textContent = "Ready";
});

clearButton.addEventListener("click", () => {
  codeInput.value = "";
  sampleSelect.value = "";
  outputBox.textContent = "Your explanation will appear here.";
  notesBox.textContent = "";
  sourceBadge.textContent = "Ready";
  languageBadge.textContent = "Language: Auto";
});

copyButton.addEventListener("click", async () => {
  const text = outputBox.textContent.trim();
  if (!text || text === "Your explanation will appear here.") return;

  await navigator.clipboard.writeText(text);
  copyButton.textContent = "Copied";
  setTimeout(() => {
    copyButton.textContent = "Copy";
  }, 1200);
});

speakButton.addEventListener("click", () => {
  const text = outputBox.textContent.trim();
  if (!("speechSynthesis" in window) || !text) return;

  if (speechSynthesis.speaking) {
    speechSynthesis.cancel();
    speakButton.textContent = "Voice";
    return;
  }

  const utterance = new SpeechSynthesisUtterance(text);
  utterance.rate = 0.95;
  utterance.pitch = 1;
  utterance.onend = () => {
    speakButton.textContent = "Voice";
  };
  speakButton.textContent = "Stop";
  speechSynthesis.speak(utterance);
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const code = codeInput.value.trim();
  if (!code) {
    outputBox.textContent = "Please paste some code first.";
    return;
  }

  const mode = document.querySelector("input[name='mode']:checked").value;
  setLoading(true);

  try {
    const response = await fetch("/api/explain", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        code,
        language: languageSelect.value,
        mode,
        eli10: eliToggle.checked,
      }),
    });

    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.detail || "Something went wrong.");
    }

    outputBox.textContent = data.explanation;
    languageBadge.textContent = `Language: ${data.language}`;
    sourceBadge.textContent = data.source === "openai" ? "AI mode" : "Local mode";
    notesBox.textContent = Array.isArray(data.notes) ? data.notes.join(" ") : "";
  } catch (error) {
    outputBox.textContent = `Error: ${error.message}`;
    sourceBadge.textContent = "Error";
  } finally {
    setLoading(false);
  }
});

function setLoading(isLoading) {
  explainButton.disabled = isLoading;
  explainButton.classList.toggle("is-loading", isLoading);
  explainButton.querySelector(".button-text").textContent = isLoading
    ? "Explaining"
    : "Explain Code";
}
