const form = document.querySelector("#try-on-form");
const promptInput = document.querySelector("#prompt");
const characterCount = document.querySelector("#character-count");
const generateButton = form.querySelector(".generate-button");
const buttonLabel = generateButton.querySelector(".button-label");
const emptyState = document.querySelector("#empty-state");
const loadingState = document.querySelector("#loading-state");
const errorState = document.querySelector("#error-state");
const errorMessage = document.querySelector("#error-message");
const results = document.querySelector("#results");
const modelText = document.querySelector("#model-text");
const resultMeta = document.querySelector("#result-meta");

window.lucide?.createIcons();

promptInput.addEventListener("input", () => {
  characterCount.textContent = `${promptInput.value.length} / 4000`;
});

document.querySelectorAll('.upload-zone input[type="file"]').forEach((input) => {
  input.addEventListener("change", () => {
    const zone = input.closest(".upload-zone");
    const preview = zone.querySelector(".upload-preview");
    const file = input.files[0];
    if (!file) return;

    if (preview.dataset.objectUrl) URL.revokeObjectURL(preview.dataset.objectUrl);
    const objectUrl = URL.createObjectURL(file);
    preview.src = objectUrl;
    preview.dataset.objectUrl = objectUrl;
    preview.hidden = false;
    zone.classList.add("has-image");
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
    const requestBody = new FormData(form);
    requestBody.set("image_size", imageSize);

    const response = await fetch("/api/v1/try-ons", {
      method: "POST",
      body: requestBody,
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
      image.alt = `Virtual try-on result ${index + 1}`;

      const download = document.createElement("a");
      download.className = "download-button";
      download.href = generatedImage.data_url;
      download.download = `kyanos-try-on-${Date.now()}-${index + 1}.png`;
      download.innerHTML = '<i data-lucide="download" aria-hidden="true"></i>';
      download.title = "Download image";
      download.setAttribute("aria-label", `Download generated image ${index + 1}`);

      figure.append(image, download);
      results.append(figure);
      window.lucide?.createIcons({ nodes: [download] });
    });

    if (output.text) {
      modelText.textContent = output.text;
      modelText.hidden = false;
    }

    if (!output.images.length && !output.text) {
      throw new Error("The model returned no image or text.");
    }

    const elapsed = ((performance.now() - startedAt) / 1000).toFixed(1);
    resultMeta.textContent = `${elapsed}s · ${data.id.slice(0, 8)}`;
    showState("results");
  } catch (error) {
    errorMessage.textContent = error.message;
    resultMeta.textContent = "Error";
    showState("error");
  } finally {
    generateButton.disabled = false;
    buttonLabel.textContent = "Run virtual try-on";
  }
});