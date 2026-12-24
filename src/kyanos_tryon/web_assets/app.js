const form = document.querySelector("#studio-form");
const promptInput = document.querySelector("#prompt-input");
const modelInput = document.querySelector("#model-input");
const modelSelect = document.querySelector("#model-select");
const imageSize = document.querySelector("#image-size");
const testSettings = document.querySelector("#test-settings");
const characterCount = document.querySelector("#character-count");
const formError = document.querySelector("#form-error");
const runLabel = document.querySelector("#run-label");
const resultStatus = document.querySelector("#result-status");
const responseBody = document.querySelector("#response-body");
const responseEmpty = document.querySelector("#response-empty");
const showResult = document.querySelector("#show-result");
const showOriginal = document.querySelector("#show-original");
const viewControls = document.querySelector("#view-controls");
const photoView = document.querySelector("#photo-view");
const resultView = document.querySelector("#result-view");
const generatedImages = document.querySelector("#generated-images");
const modelText = document.querySelector("#model-text");
const runSummary = document.querySelector("#run-summary");
const historyList = document.querySelector("#history-list");
const historyEmpty = document.querySelector("#history-empty");
const clearHistory = document.querySelector("#clear-history");
const modelStatus = document.querySelector("#model-status");
const modelStateLabel = document.querySelector("#model-state-label");
const privacyLabel = document.querySelector("#privacy-label");
const deployPrompt = document.querySelector("#deploy-prompt");
const deployHint = document.querySelector("#deploy-hint");
const deployStatus = document.querySelector("#deploy-status");
const deployLink = document.querySelector("#deploy-link");
const productDialog = document.querySelector("#product-import-dialog");
const productForm = document.querySelector("#product-import-form");
const productReference = document.querySelector("#product-reference");
const productStatus = document.querySelector("#product-import-status");
const productResult = document.querySelector("#product-import-result");
const productJson = document.querySelector("#product-json");
const productContextPanel = document.querySelector("#product-context");
const productContextJson = document.querySelector("#product-context-json");
const runReferenceSheet = document.querySelector("#run-reference-sheet");
const runReferenceImage = document.querySelector("#run-reference-image");
const downloadReferenceSheet = document.querySelector("#download-reference-sheet");
const referenceSettings = document.querySelector("#reference-settings");
const referenceCount = document.querySelector("#reference-count");
const referenceOrder = document.querySelector("#reference-order");
const combineGarmentViews = document.querySelector("#combine-garment-views");
const referenceFiles = document.querySelector("#reference-files");
const referenceError = document.querySelector("#reference-error");
const referenceGallery = document.querySelector("#reference-gallery");

const targetPhoto = "Edit image 0, the uploaded person photo. Keep the exact person, face, hair, body shape, pose, camera framing, lighting, and background from image 0.";
const referenceRole = "Use image 1 only as the reference for the garment. Any additional images are only detail references for that same garment.";
const presets = {
  default: "",
  product: "Edit image 0 in place. Preserve the person’s face, hair, body shape, pose, skin tone, camera framing, lighting, and background. Dress that person in the exact garment shown in image 1. In a collage, the large panel is the primary view. Smaller panels and any separate references show details of the same garment. Use any supplied Shopify JSON to identify the piece, and match the photos for color, silhouette, fabric, print, trim, and construction. Replace only the clothing the garment covers. Keep the original shoes, accessories, and scene. Return a single photograph of the edited image 0.",
  detail: `${targetPhoto} Put the garment from image 1 on that person. Match its color, cut, texture, seams, patterns, and logos. ${referenceRole}`,
  minimal: `${targetPhoto} Dress that person in the garment shown in image 1. Preserve their accessories, shoes, and clothing outside the garment being replaced. ${referenceRole}`,
};
const presetButtons = [...document.querySelectorAll("[data-preset]")];
const imageExtensions = new Map([
  ["image/jpeg", "jpg"], ["image/png", "png"], ["image/webp", "webp"],
]);
const history = [];
const uploadSlots = [...document.querySelectorAll("[data-upload]")].map((element) => ({
  element,
  field: element.dataset.upload,
  input: element.querySelector("input"),
  dropzone: element.querySelector(".dropzone"),
  empty: element.querySelector(".dropzone-empty"),
  preview: element.querySelector(".preview"),
  replaceHint: element.querySelector(".replace-hint"),
  remove: element.querySelector(".remove-image"),
  hint: element.querySelector(".slot-hint"),
  error: element.querySelector(".upload-error"),
  instruction: element.querySelector(".slot-hint").textContent,
  file: null,
  url: null,
}));
const garmentSlot = uploadSlots.find((slot) => slot.field === "garment_image");

let maxImageMB = 10;
let maxExtraReferences = 2;
let garmentReferences = [];
let productContext = null;
let modelImageSizes = {};
let modelLabels = {};
let remoteModels = [];
let running = false;
let publishing = false;
let canPublish = false;
let productImport = null;

function showMessage(element, message = "") {
  element.textContent = message;
  element.hidden = !message;
}

function selectView(view) {
  const isOriginal = view === "original";
  showOriginal.setAttribute("aria-pressed", String(isOriginal));
  showResult.setAttribute("aria-pressed", String(!isOriginal));
  photoView.hidden = !isOriginal;
  resultView.hidden = isOriginal;
}

function setResult(state, label, title, description, icon = "shirt") {
  resultStatus.dataset.state = state;
  resultStatus.textContent = label;
  document.querySelector("#output-title").textContent = title;
  document.querySelector("#output-description").textContent = description;
  document.querySelector("#state-icon").setAttribute("href", "#icon-" + icon);
  generatedImages.hidden = !generatedImages.childElementCount;
  responseEmpty.hidden = !generatedImages.hidden;
}

function clearResult() {
  generatedImages.replaceChildren();
  showMessage(modelText);
  runSummary.hidden = true;
  runReferenceSheet.hidden = true;
  runReferenceSheet.open = false;
  runReferenceImage.removeAttribute("src");
  downloadReferenceSheet.removeAttribute("href");
  viewControls.hidden = true;
  selectView("original");
}

function imageError(image) {
  if (!imageExtensions.has(image.type)) {
    return "Choose a JPG, PNG, or WebP file.";
  }
  if (!image.size || image.size > maxImageMB * 1024 * 1024) {
    return "Choose a non-empty image file up to " + maxImageMB + " MB.";
  }
  return "";
}

function setImage(slot, file, context = null) {
  const error = file && imageError(file);
  if (error) {
    showMessage(slot.error, error);
    return;
  }

  if (slot === garmentSlot) {
    if (productContext && !context) {
      garmentReferences = garmentReferences.filter((entry) => entry.file);
      renderReferences();
    }
    productContext = context;
    productContextJson.textContent = context ? JSON.stringify(context, null, 2) : "";
    productContextPanel.hidden = !context;
  }

  if (slot.url) URL.revokeObjectURL(slot.url);
  slot.file = file;
  slot.url = file ? URL.createObjectURL(file) : null;
  if (slot.url) {
    slot.preview.src = slot.url;
  } else {
    slot.preview.removeAttribute("src");
  }
  slot.preview.hidden = !file;
  slot.replaceHint.hidden = !file;
  slot.remove.hidden = !file;
  slot.empty.hidden = Boolean(file);
  slot.dropzone.classList.toggle("has-image", Boolean(file));
  slot.hint.textContent = file ? file.name : slot.instruction;
  slot.hint.title = file ? file.name : "";
  showMessage(slot.error);
  showMessage(formError);

  clearResult();
}

for (const slot of uploadSlots) {
  slot.input.addEventListener("change", () => {
    const file = slot.input.files[0];
    if (file) setImage(slot, file);
    slot.input.value = "";
  });
  slot.remove.addEventListener("click", () => {
    setImage(slot, null);
    slot.input.focus();
  });
  slot.preview.addEventListener("error", () => {
    if (slot.file) showMessage(slot.error, "Your browser could not open this image.");
  });

  for (const eventName of ["dragenter", "dragover", "dragleave", "drop"]) {
    slot.dropzone.addEventListener(eventName, (event) => {
      event.preventDefault();
      const entering = eventName === "dragenter" || eventName === "dragover";
      slot.dropzone.classList.toggle("dragging", entering && !running);
      if (eventName === "drop" && !running && event.dataTransfer.files[0]) {
        setImage(slot, event.dataTransfer.files[0]);
      }
    });
  }
}

function updateReferenceSelection() {
  const selected = garmentReferences.filter((entry) => entry.selected).length;
  const limit = combineGarmentViews.checked ? garmentReferences.length : maxExtraReferences;
  referenceCount.textContent = `(${selected}/${limit} selected)`;
  referenceOrder.textContent = combineGarmentViews.checked
    ? "Image 0 is the photo to edit. Image 1 contains the main garment and any selected angles."
    : "Image 0 is the photo to edit. Image 1 is the main garment. Extra photos are images 2 and 3 in the order shown.";
  const label = combineGarmentViews.checked ? "Angle" : "Image";
  let number = 2;
  for (const entry of garmentReferences) {
    entry.checkbox.disabled = running || (!entry.selected && selected >= limit);
    entry.caption.textContent = entry.selected ? `${label} ${number++}` : "Use photo";
  }
}

combineGarmentViews.addEventListener("change", () => {
  if (!combineGarmentViews.checked) {
    const selected = garmentReferences.filter((entry) => entry.selected);
    for (const entry of selected.slice(maxExtraReferences)) {
      entry.selected = false;
      entry.checkbox.checked = false;
    }
  }
  updateReferenceSelection();
});

function renderReferences() {
  referenceGallery.replaceChildren();
  garmentReferences.forEach((entry, index) => {
    const card = document.createElement("label");
    card.className = "reference-card";
    const image = new Image();
    image.alt = entry.label;
    image.src = entry.url;
    image.loading = "lazy";
    const choice = document.createElement("span");
    choice.className = "reference-choice";
    entry.checkbox = document.createElement("input");
    entry.checkbox.type = "checkbox";
    entry.checkbox.checked = entry.selected;
    entry.checkbox.setAttribute("aria-label", `Use reference photo ${index + 1}: ${entry.label}`);
    entry.caption = document.createElement("span");
    entry.checkbox.addEventListener("change", () => {
      entry.selected = entry.checkbox.checked;
      updateReferenceSelection();
    });
    choice.append(entry.checkbox, entry.caption);
    card.append(image, choice);
    referenceGallery.append(card);
  });
  updateReferenceSelection();
}

referenceFiles.addEventListener("change", () => {
  let selected = garmentReferences.filter((entry) => entry.selected).length;
  let message = "";
  for (const file of referenceFiles.files) {
    const error = imageError(file);
    if (error) {
      message = error;
      continue;
    }
    const usePhoto = combineGarmentViews.checked || selected < maxExtraReferences;
    if (usePhoto) selected++;
    garmentReferences.push({ url: URL.createObjectURL(file), label: file.name, file, selected: usePhoto });
  }
  referenceFiles.value = "";
  showMessage(referenceError, message);
  renderReferences();
});

function updatePrompt() {
  characterCount.textContent = promptInput.value.length + " characters";
  for (const button of presetButtons) {
    button.setAttribute("aria-pressed", String(promptInput.value === presets[button.dataset.preset]));
  }
  updateDeployButton();
}

function updateDeployButton() {
  deployPrompt.disabled = !canPublish || running || publishing || !promptInput.value.trim();
}

function updateModel() {
  const model = modelSelect.value;
  const supported = Object.hasOwn(modelImageSizes, model) ? modelImageSizes[model] : null;
  for (const option of imageSize.options) {
    option.disabled = supported ? !supported.includes(option.value) : false;
  }
  if (supported && imageSize.selectedOptions[0]?.disabled) {
    imageSize.value = supported[0];
  }
  const remote = remoteModels.includes(model);
  modelStatus.dataset.state = model ? "ready" : "local";
  modelStateLabel.textContent = remote ? "Cloudflare Workers AI" : (model ? "Local GPU" : "Local validation");
  privacyLabel.textContent = remote
    ? "Cloudflare Workers AI processes your photos and prompt."
    : "The Studio does not retain uploads.";
}

promptInput.addEventListener("input", updatePrompt);
modelSelect.addEventListener("change", updateModel);
for (const button of presetButtons) {
  button.addEventListener("click", () => {
    promptInput.value = presets[button.dataset.preset];
    updatePrompt();
    promptInput.focus();
  });
}
updatePrompt();

showResult.addEventListener("click", () => selectView("result"));
showOriginal.addEventListener("click", () => selectView("original"));

function setRunning(value) {
  running = value;
  for (const control of form.elements) control.disabled = value;
  updateReferenceSelection();
  responseBody.setAttribute("aria-busy", String(value));
  const hasModels = Boolean(modelSelect.value);
  runLabel.textContent = value
    ? (hasModels ? "Generating…" : "Validating…")
    : (hasModels ? "Generate try-on" : "Validate test");
  updateDeployButton();
}

function renderOutput(data) {
  if (data.garment_sheet?.startsWith("data:image/png;base64,")) {
    runReferenceImage.src = data.garment_sheet;
    downloadReferenceSheet.href = data.garment_sheet;
    runReferenceSheet.hidden = false;
  }
  for (const output of data.output?.images ?? []) {
    const extension = imageExtensions.get(output.mime_type);
    if (!extension || !output.data_url.startsWith("data:" + output.mime_type + ";base64,")) continue;
    const figure = document.createElement("figure");
    const image = new Image();
    image.alt = "Generated virtual try-on";
    image.src = output.data_url;
    const download = document.createElement("a");
    download.className = "download-link";
    download.download = "kyanos-try-on-" + (generatedImages.childElementCount + 1) + "." + extension;
    download.href = output.data_url;
    download.textContent = "Download image";
    figure.append(image, download);
    generatedImages.append(figure);
  }
  showMessage(modelText, data.output?.text);
  const dimensions = (image) => image.width + " × " + image.height + " px";
  document.querySelector("#person-dimensions").textContent = dimensions(data.inputs.person);
  document.querySelector("#garment-dimensions").textContent = dimensions(data.inputs.garment);
  document.querySelector("#elapsed-time").textContent = data.elapsed_ms + " ms";
  runSummary.hidden = false;

  if (data.status === "validated") {
    setResult("validated", "Validated", "Inputs validated", "Connect a model to generate a try-on.", "check");
  } else {
    setResult("completed", "Completed", "Request complete", "The model completed the request without returning an image.");
  }
}

function renderHistory() {
  historyList.replaceChildren();
  for (const entry of history) {
    const item = document.createElement("li");
    item.className = "history-item";
    const info = document.createElement("div");
    const prompt = document.createElement("strong");
    prompt.textContent = entry.prompt;
    const meta = document.createElement("p");
    meta.textContent = entry.time + " · " + entry.status + " · " + entry.imageSize + " · " + entry.modelLabel;
    const reuse = document.createElement("button");
    reuse.type = "button";
    reuse.className = "text-button";
    reuse.textContent = "Reuse settings";
    reuse.addEventListener("click", () => {
      if (running) return;
      promptInput.value = entry.prompt;
      if (modelSelect.options.length) {
        modelSelect.value = entry.model;
      } else {
        modelInput.value = entry.model;
      }
      imageSize.value = entry.imageSize;
      updateModel();
      updatePrompt();
      promptInput.focus();
    });
    info.append(prompt, meta);
    item.append(info, reuse);
    historyList.append(item);
  }
  historyList.hidden = clearHistory.hidden = !history.length;
  historyEmpty.hidden = Boolean(history.length);
}

clearHistory.addEventListener("click", () => {
  history.length = 0;
  renderHistory();
});

document.querySelector("#open-product-import").addEventListener("click", () => productDialog.showModal());
document.querySelector("#close-product-import").addEventListener("click", () => productDialog.close());
productDialog.addEventListener("close", () => productImport?.abort());

function productVariant(product, reference) {
  const variantId = new URL(reference, location.origin).searchParams.get("variant");
  return product.variants?.nodes?.find((entry) => entry.id === `gid://shopify/ProductVariant/${variantId}`);
}

function selectProductImage(product, variant) {
  const variants = product.variants?.nodes ?? [];
  return variant?.image ?? product.featuredImage ?? product.images?.nodes?.[0]
    ?? variants.find((entry) => entry.image)?.image;
}

async function downloadProductImage(imageUrl, filename, signal, thumbnail = false) {
  const url = new URL(imageUrl);
  if (url.origin !== "https://cdn.shopify.com") throw new Error("The product image is not hosted on the Shopify CDN.");
  if (thumbnail) url.searchParams.set("width", "480");
  const response = await fetch(url, { signal, redirect: "error" }).catch((error) => {
    if (signal?.aborted) throw error;
    throw new Error("Could not reach Shopify for the garment photo.");
  });
  if (!response.ok) throw new Error("Could not download the garment photo from Shopify.");
  const blob = await response.blob();
  const error = imageError(blob);
  if (error) throw new Error(error);

  return new File([blob], `${filename}.${imageExtensions.get(blob.type)}`, { type: blob.type });
}

function loadProductGallery(product, mainImage) {
  for (const entry of garmentReferences) {
    if (entry.file) URL.revokeObjectURL(entry.url);
  }
  const photos = [
    ...(product.images?.nodes ?? []),
    product.featuredImage,
    ...(product.variants?.nodes ?? []).map((variant) => variant.image),
  ];
  const used = new Set([new URL(mainImage.url).pathname]);
  garmentReferences = [];
  for (const photo of photos) {
    if (!photo?.url) continue;
    const url = URL.parse(photo.url);
    if (url?.origin !== "https://cdn.shopify.com" || used.has(url.pathname)) continue;
    used.add(url.pathname);
    garmentReferences.push({
      url: url.href,
      label: photo.altText || `Garment photo ${garmentReferences.length + 1}`,
      selected: combineGarmentViews.checked || garmentReferences.length < maxExtraReferences,
    });
  }
  showMessage(referenceError);
  renderReferences();
  referenceSettings.open = Boolean(garmentReferences.length);
}

productForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const reference = productReference.value.trim();
  if (!reference || productImport) return;

  const controller = new AbortController();
  productImport = controller;
  for (const control of productForm.elements) control.disabled = true;
  productForm.setAttribute("aria-busy", "true");
  productResult.hidden = true;
  productJson.value = "";
  showMessage(productStatus, "Importing product…");
  try {
    const query = new URLSearchParams({ reference });
    const response = await fetch("/api/v1/products?" + query, { signal: controller.signal });
    const data = await response.json().catch(() => null);
    if (!response.ok || !data) {
      throw new Error(data?.error?.message || "Could not import the product.");
    }
    if (controller.signal.aborted || !productDialog.open) return;
    productJson.value = JSON.stringify(data, null, 2);
    productResult.hidden = false;
    showMessage(productStatus, "Downloading the garment photo…");
    try {
      const variant = productVariant(data, reference);
      const image = selectProductImage(data, variant);
      if (!image?.url) throw new Error("This product has no garment photo.");
      const file = await downloadProductImage(image.url, data.handle, controller.signal);
      if (controller.signal.aborted || !productDialog.open) return;
      const context = {
        title: data.title,
        productType: data.productType || undefined,
        description: data.description || undefined,
        composition: data.composition?.value || undefined,
        variant: variant?.selectedOptions,
      };
      setImage(garmentSlot, file, context);
      loadProductGallery(data, image);
      if (!promptInput.value.trim() || Object.values(presets).includes(promptInput.value)) {
        promptInput.value = presets.product;
        updatePrompt();
      }
      showMessage(productStatus, `Garment photo loaded with ${garmentReferences.length} additional photos in the reference gallery.`);
    } catch (error) {
      if (controller.signal.aborted) return;
      const message = error instanceof TypeError ? "Could not reach Shopify for the garment photo." : error.message;
      showMessage(productStatus, "Product JSON imported. Garment photo unchanged. " + message);
    }
  } catch (error) {
    if (controller.signal.aborted) return;
    showMessage(productStatus, error instanceof TypeError ? "Could not reach the local server." : error.message);
  } finally {
    productImport = null;
    for (const control of productForm.elements) control.disabled = false;
    productForm.setAttribute("aria-busy", "false");
  }
});

document.querySelector("#copy-product-json").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(productJson.value);
    showMessage(productStatus, "JSON copied.");
  } catch {
    productJson.select();
    showMessage(productStatus, "JSON selected. Use your browser’s copy command.");
  }
});

deployPrompt.addEventListener("click", async () => {
  if (deployPrompt.disabled) return;
  publishing = true;
  updateDeployButton();
  deployLink.hidden = true;
  showMessage(deployStatus, "Opening the prompt pull request…");
  try {
    const response = await fetch("/api/v1/prompt/pull-requests", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prompt: promptInput.value }),
    });
    const data = await response.json().catch(() => null);
    if (!response.ok || !data) {
      throw new Error(data?.error?.message || "Could not open the prompt pull request.");
    }
    deployLink.href = data.url;
    deployLink.textContent = "View pull request #" + data.number;
    deployLink.hidden = false;
    showMessage(deployStatus, "Pull request ready for review.");
  } catch (error) {
    const message = error instanceof TypeError ? "Could not reach the local server." : error.message;
    showMessage(deployStatus, message);
  } finally {
    publishing = false;
    updateDeployButton();
  }
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (running) return;

  showMessage(formError);
  const missing = uploadSlots.find((slot) => !slot.file);
  if (missing) {
    selectView("original");
    showMessage(missing.error, "Upload this image to continue.");
    missing.input.focus();
    return;
  }
  if (!promptInput.value.trim()) {
    testSettings.open = true;
    showMessage(formError, "Enter a prompt to continue.");
    promptInput.focus();
    return;
  }

  const payload = new FormData(form);
  const selectedReferences = garmentReferences.filter((image) => image.selected);
  payload.set("combine_garment_views", String(combineGarmentViews.checked));
  if (productContext) payload.set("product_context", JSON.stringify(productContext));
  const validateOnly = !modelSelect.value;
  if (!validateOnly) payload.set("model", modelSelect.value);
  payload.set("validate_only", String(validateOnly));
  for (const slot of uploadSlots) payload.set(slot.field, slot.file);

  const waitingMessage = remoteModels.includes(modelSelect.value)
    ? "Waiting for Cloudflare Workers AI."
    : "The first generation may take longer while the model loads.";

  clearResult();
  viewControls.hidden = false;
  selectView("result");
  setRunning(true);
  setResult(
    "running",
    "In progress",
    validateOnly ? "Validating the test…" : "Generating the try-on…",
    validateOnly ? "The Studio is checking your inputs." : waitingMessage,
    "flask",
  );
  try {
    const files = await Promise.all(selectedReferences.map((image, index) => (
      image.file ?? downloadProductImage(image.url, `garment-reference-${index + 1}`, undefined, combineGarmentViews.checked)
    )));
    for (const file of files) payload.append("garment_references", file);
    const response = await fetch("/api/v1/try-ons", { method: "POST", body: payload });
    const data = await response.json().catch(() => null);
    if (!response.ok || !data) {
      throw new Error(data?.error?.message || "The server could not process the request.");
    }
    renderOutput(data);
    history.unshift({
      prompt: String(payload.get("prompt")),
      model: data.model || "",
      modelLabel: Object.hasOwn(modelLabels, data.model) ? modelLabels[data.model] : (data.model || "No model"),
      imageSize: data.image_size,
      time: new Date().toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }),
      status: data.status === "validated" ? "Validated" : "Completed",
    });
    if (history.length > 10) history.pop();
    renderHistory();
  } catch (error) {
    const message = error instanceof TypeError ? "Could not reach the local server." : error.message;
    setResult("error", "Error", "Could not complete the test", message);
    showMessage(formError, message);
  } finally {
    setRunning(false);
  }
});

async function loadHealth() {
  try {
    const response = await fetch("/api/v1/health");
    if (!response.ok) throw new Error();
    const data = await response.json();
    modelImageSizes = data.model_image_sizes ?? {};
    modelLabels = data.model_labels ?? {};
    remoteModels = data.remote_models ?? [];
    maxImageMB = data.max_image_mb;
    maxExtraReferences = (data.max_reference_images ?? 4) - 2;
    presets.default = data.default_prompt;
    if (!promptInput.value) promptInput.value = presets.default;
    canPublish = data.prompt_pr_enabled;
    if (!canPublish) deployHint.textContent = "Start the Studio on localhost with GitHub CLI installed to open a PR.";
    updatePrompt();
    for (const model of data.models) {
      const label = Object.hasOwn(modelLabels, model) ? modelLabels[model] : model;
      modelSelect.add(new Option(label, model));
    }
    const unavailable = Object.entries(data.unavailable_models ?? {});
    if (!data.models.length && unavailable.length) {
      modelSelect.add(new Option("Validation only", ""));
    }
    for (const [model, { label }] of unavailable) {
      const option = new Option(label + " (unavailable)", model);
      option.disabled = true;
      modelSelect.add(option);
    }
    showMessage(document.querySelector("#model-availability"), unavailable.map(([, { reason }]) => reason).join(" "));
    document.querySelector("#model-label-field").hidden = Boolean(modelSelect.options.length);
    document.querySelector("#model-select-field").hidden = !modelSelect.options.length;
    updateModel();
  } catch {
    modelStatus.dataset.state = "offline";
    modelStateLabel.textContent = "Server unavailable";
  } finally {
    if (!running) setRunning(false);
  }
}

loadHealth();
