const form = document.querySelector("#generation-form");
const promptInput = document.querySelector("#prompt");
const characterCount = document.querySelector("#character-count");
const temperature = document.querySelector("#temperature");
const temperatureValue = document.querySelector("#temperature-value");
const generateButton = form.querySelector(".generate-button");
const buttonLabel = generateButton.querySelector(".button-label");
const emptyState = document.querySelector("#empty-state");
const loadingState = document.querySelector("#loading-state");
const errorState = document.querySelector("#error-state");
const errorMessage = document.querySelector("#error-message");
const results = document.querySelector("#results");
const modelText = document.querySelector("#model-text");
const resultMeta = document.querySelector("#result-meta");

promptInput.addEventListener("input", () => {
  characterCount.textContent = `${promptInput.value.length} / 4000`;
});

temperature.addEventListener("input", () => {
  temperatureValue.value = Number(temperature.value).toFixed(1);
});

document.querySelectorAll("[data-prompt]").forEach((button) => {
  button.addEventListener("click", () => {
    promptInput.value = button.dataset.prompt;
    promptInput.dispatchEvent(new Event("input"));
    promptInput.focus();
  });
});

function showState(state) {
  emptyState.hidden = state !== "empty";
  loadingState.hidden = state !== "loading";
  errorState.hidden = state !== "error";
  results.hidden = state !== "results";
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const startedAt = performance.now();
  const imageSize = form.querySelector('[name="image-size"]:checked').value;

  generateButton.disabled = true;
  buttonLabel.textContent = "Generating...";
  resultMeta.textContent = "Working";
  modelText.hidden = true;
  results.replaceChildren();
  showState("loading");

  try {
    const response = await fetch("/api/v1/generations", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        prompt: promptInput.value,
        temperature: Number(temperature.value),
        image_size: imageSize,
      }),
    });
    const data = await response.json();

    if (!response.ok) {
      throw new Error(data.error?.message || `Request failed with status ${response.status}`);
    }

    const output = data.output;
    output.images.forEach((generatedImage, index) => {
      const figure = document.createElement("figure");
      figure.className = "result-item";

      const image = new Image();
      image.src = generatedImage.data_url;
      image.alt = `Gemini result ${index + 1} for: ${promptInput.value}`;

      const download = document.createElement("a");
      download.className = "download-button";
      download.href = generatedImage.data_url;
      download.download = `gemini-image-${Date.now()}-${index + 1}.png`;
      download.textContent = "↓";
      download.title = "Download image";
      download.setAttribute("aria-label", `Download generated image ${index + 1}`);

      figure.append(image, download);
      results.append(figure);
    });

    if (output.text) {
      modelText.textContent = output.text;
      modelText.hidden = false;
    }

    if (!output.images.length && !output.text) {
      throw new Error("The model returned no image or text.");
    }

    const elapsed = ((performance.now() - startedAt) / 1000).toFixed(1);
    resultMeta.textContent = `${output.images.length} image${output.images.length === 1 ? "" : "s"} · ${elapsed}s`;
    showState("results");
  } catch (error) {
    errorMessage.textContent = error.message;
    resultMeta.textContent = "Error";
    showState("error");
  } finally {
    generateButton.disabled = false;
    buttonLabel.textContent = "Generate image";
  }
});