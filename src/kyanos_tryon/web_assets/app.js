const form = document.querySelector("#studio-form");
const promptInput = document.querySelector("#prompt-input");
const modelInput = document.querySelector("#model-input");
const imageSize = document.querySelector("#image-size");
const characterCount = document.querySelector("#character-count");
const formError = document.querySelector("#form-error");
const runLabel = document.querySelector("#run-label");
const resultStatus = document.querySelector("#result-status");
const responseBody = document.querySelector("#response-body");
const responseEmpty = document.querySelector("#response-empty");
const showResult = document.querySelector("#show-result");
const showOriginal = document.querySelector("#show-original");
const originalImage = document.querySelector("#original-image");
const originalPreview = document.querySelector("#original-preview");
const generatedImages = document.querySelector("#generated-images");
const modelText = document.querySelector("#model-text");
const runSummary = document.querySelector("#run-summary");
const historyList = document.querySelector("#history-list");
const historyEmpty = document.querySelector("#history-empty");
const clearHistory = document.querySelector("#clear-history");

const presets = {
  realistic: "Dress the person in the first image with the garment from the second image. Preserve their identity, pose, and background. Match the original lighting and make the fit and fabric folds look natural.",
  detail: "Put the garment from the second image on the person in the first image. Match the garment’s color, cut, texture, seams, patterns, and logos. Preserve the person’s identity, pose, and the original scene.",
  minimal: "Replace only the corresponding garment on the person with the piece from the second image. Keep the face, body shape, pose, background, accessories, and other clothing unchanged.",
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

let maxImageMB = 10;
let availableModels = [];
let running = false;
let selectedView = "result";

function showMessage(element, message = "") {
  element.textContent = message;
  element.hidden = !message;
}

function selectView(view) {
  selectedView = view;
  const isOriginal = view === "original";
  showOriginal.setAttribute("aria-pressed", String(isOriginal));
  showResult.setAttribute("aria-pressed", String(!isOriginal));
  originalImage.hidden = !isOriginal;
  generatedImages.hidden = isOriginal || !generatedImages.childElementCount;
  responseEmpty.hidden = isOriginal || !generatedImages.hidden;
}

function setResult(state, label, title, description, icon = "frame") {
  resultStatus.dataset.state = state;
  resultStatus.textContent = label;
  document.querySelector("#output-title").textContent = title;
  document.querySelector("#output-description").textContent = description;
  document.querySelector("#state-icon").setAttribute("href", "#icon-" + icon);
  selectView(selectedView);
}

function clearResult() {
  generatedImages.replaceChildren();
  showMessage(modelText);
  runSummary.hidden = true;
  setResult("idle", "A aguardar", "A tua prova virtual aparece aqui", "Adiciona as duas fotografias para validar o teste.");
}

function setImage(slot, file) {
  if (file && !imageExtensions.has(file.type)) {
    showMessage(slot.error, "Escolhe um ficheiro JPG, PNG ou WebP.");
    return;
  }
  if (file && (!file.size || file.size > maxImageMB * 1024 * 1024)) {
    showMessage(slot.error, "Escolhe um ficheiro com conteúdo e até " + maxImageMB + " MB.");
    return;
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

  if (slot.field === "person_image") {
    showOriginal.disabled = !file;
    if (slot.url) {
      originalPreview.src = slot.url;
    } else {
      originalPreview.removeAttribute("src");
      selectView("result");
    }
  }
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
    if (slot.file) showMessage(slot.error, "O navegador não conseguiu abrir esta imagem.");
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

function updatePrompt() {
  characterCount.textContent = promptInput.value.length + " / " + promptInput.maxLength;
  for (const button of presetButtons) {
    button.setAttribute("aria-pressed", String(promptInput.value === presets[button.dataset.preset]));
  }
}

promptInput.addEventListener("input", updatePrompt);
for (const button of presetButtons) {
  button.addEventListener("click", () => {
    promptInput.value = presets[button.dataset.preset];
    updatePrompt();
    promptInput.focus();
  });
}
promptInput.value = presets.realistic;
updatePrompt();

showResult.addEventListener("click", () => selectView("result"));
showOriginal.addEventListener("click", () => selectView("original"));

function setRunning(value) {
  running = value;
  for (const control of form.elements) control.disabled = value;
  responseBody.setAttribute("aria-busy", String(value));
  const hasModels = Boolean(availableModels.length);
  runLabel.textContent = value
    ? (hasModels ? "A gerar…" : "A validar…")
    : (hasModels ? "Gerar prova virtual" : "Validar teste");
}

function renderOutput(data) {
  for (const output of data.output?.images ?? []) {
    const extension = imageExtensions.get(output.mime_type);
    if (!extension || !output.data_url.startsWith("data:" + output.mime_type + ";base64,")) continue;
    const figure = document.createElement("figure");
    const image = new Image();
    image.alt = "Prova virtual gerada";
    image.src = output.data_url;
    const download = document.createElement("a");
    download.className = "download-link";
    download.download = "kyanos-try-on-" + (generatedImages.childElementCount + 1) + "." + extension;
    download.href = output.data_url;
    download.textContent = "Descarregar imagem";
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
    setResult("validated", "Validado", "Entradas validadas", "Liga um modelo para gerar a prova virtual.", "check");
  } else {
    setResult("completed", "Concluído", "Pedido concluído", "O modelo terminou o pedido sem devolver uma imagem.");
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
    reuse.textContent = "Reutilizar configuração";
    reuse.addEventListener("click", () => {
      if (running) return;
      promptInput.value = entry.prompt;
      modelInput.value = entry.model;
      imageSize.value = entry.imageSize;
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

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (running) return;

  showMessage(formError);
  const missing = uploadSlots.find((slot) => !slot.file);
  if (missing) {
    showMessage(missing.error, "Adiciona esta imagem para continuar.");
    missing.input.focus();
    return;
  }
  if (!promptInput.value.trim()) {
    showMessage(formError, "Escreve um prompt para continuar.");
    promptInput.focus();
    return;
  }

  const payload = new FormData(form);
  const validateOnly = !availableModels.length;
  payload.set("validate_only", String(validateOnly));
  for (const slot of uploadSlots) payload.set(slot.field, slot.file);

  clearResult();
  selectView("result");
  setRunning(true);
  setResult("running", "Em curso", validateOnly ? "A validar o teste…" : "A gerar a prova virtual…", "Aguarda enquanto o Studio processa o pedido.", "flask");
  try {
    const response = await fetch("/api/v1/try-ons", { method: "POST", body: payload });
    const data = await response.json().catch(() => null);
    if (!response.ok || !data) {
      throw new Error(data?.error?.message || "O servidor não conseguiu processar o pedido.");
    }
    renderOutput(data);
    history.unshift({
      prompt: String(payload.get("prompt")),
      model: data.model || "",
      modelLabel: data.model || "Sem modelo",
      imageSize: data.image_size,
      time: new Date().toLocaleTimeString("pt-PT", { hour: "2-digit", minute: "2-digit" }),
      status: data.status === "validated" ? "Validado" : "Concluído",
    });
    if (history.length > 10) history.pop();
    renderHistory();
  } catch (error) {
    const message = error instanceof TypeError ? "Não foi possível contactar o servidor local." : error.message;
    setResult("error", "Erro", "Não foi possível concluir o teste", message);
    showMessage(formError, message);
  } finally {
    setRunning(false);
  }
});

async function loadHealth() {
  const status = document.querySelector("#model-status");
  const label = document.querySelector("#model-state-label");
  try {
    const response = await fetch("/api/v1/health");
    if (!response.ok) throw new Error();
    const data = await response.json();
    availableModels = data.models;
    maxImageMB = data.max_image_mb;
    promptInput.maxLength = data.max_prompt_characters;
    updatePrompt();
    const datalist = document.querySelector("#available-models");
    for (const model of availableModels) {
      const option = document.createElement("option");
      option.value = model;
      datalist.append(option);
    }
    if (availableModels.length) {
      status.dataset.state = "ready";
      label.textContent = "Modelo disponível";
      modelInput.placeholder = availableModels[0];
      document.querySelector("#privacy-label").textContent = "O Studio não guarda os ficheiros enviados.";
    } else {
      status.dataset.state = "local";
      label.textContent = "Validação local";
    }
    if (!running) setRunning(false);
  } catch {
    status.dataset.state = "offline";
    label.textContent = "Servidor indisponível";
  }
}

loadHealth();
