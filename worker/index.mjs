import defaultPrompt from "../src/kyanos_tryon/prompts/try-on.json" with { type: "json" };

const MODEL = "@cf/black-forest-labs/flux-2-klein-4b";
const MAX_IMAGE_BYTES = 10 * 1024 * 1024;
const MAX_BODY_BYTES = 2 * MAX_IMAGE_BYTES + 64 * 1024;
const MAX_IMAGE_PIXELS = 32_000_000;
const REFERENCE_EDGE = 480;
const OUTPUT_EDGE = 1024;
const IMAGE_FIELDS = ["person_image", "garment_image"];
const FIELDS = [...IMAGE_FIELDS, "product_context"];
const PRODUCT_FIELDS = new Set(["title", "productType", "description", "composition", "variant"]);
const IMAGE_TYPES = new Set(["image/jpeg", "image/png", "image/webp"]);

class ApiError extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

function imageType(bytes) {
  const matches = (signature, offset = 0) => signature.every((byte, index) => bytes[offset + index] === byte);
  if (matches([0xff, 0xd8, 0xff])) return "image/jpeg";
  if (matches([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])) return "image/png";
  if (matches([0x52, 0x49, 0x46, 0x46]) && matches([0x57, 0x45, 0x42, 0x50], 8)) return "image/webp";
  return null;
}

async function readForm(request) {
  const contentType = request.headers.get("content-type") ?? "";
  if (!/^multipart\/form-data(?:\s*;|$)/i.test(contentType)) {
    throw new ApiError(415, "expected_multipart", "Send the two photos as multipart/form-data.");
  }
  const tooLarge = () => new ApiError(413, "request_too_large", "Send two images up to 10 MB each.");
  if (Number(request.headers.get("content-length")) > MAX_BODY_BYTES) throw tooLarge();
  if (!request.body) throw new ApiError(400, "invalid_form", "The multipart body is empty.");

  // Limit streamed requests even when the caller provides no Content-Length.
  let bytes = 0;
  const body = request.body.pipeThrough(new TransformStream({
    transform(chunk, controller) {
      bytes += chunk.byteLength;
      if (bytes > MAX_BODY_BYTES) throw tooLarge();
      controller.enqueue(chunk);
    },
  }), { preventCancel: true });
  try {
    return await new Response(body, { headers: { "content-type": contentType } }).formData();
  } catch {
    if (bytes > MAX_BODY_BYTES) throw tooLarge();
    throw new ApiError(400, "invalid_form", "Could not read the multipart body.");
  }
}

async function inspectUpload(file, field, images) {
  if (!(file instanceof File) || !file.size) {
    throw new ApiError(400, "missing_image", `Upload a file for ${field}.`);
  }
  if (file.size > MAX_IMAGE_BYTES) {
    throw new ApiError(413, "image_too_large", `${field} must be 10 MB or smaller.`);
  }
  if (!IMAGE_TYPES.has(file.type)) {
    throw new ApiError(415, "unsupported_image_type", `${field} must be a JPEG, PNG, or WebP file.`);
  }
  if (imageType(new Uint8Array(await file.slice(0, 12).arrayBuffer())) !== file.type) {
    throw new ApiError(422, "invalid_image", `${field} does not match its declared format.`);
  }

  let info;
  try {
    info = await images.info(file.stream());
  } catch {
    throw new ApiError(422, "invalid_image", `Could not read ${field}.`);
  }
  if (!Number.isInteger(info?.width) || !Number.isInteger(info?.height) || info.width < 1 || info.height < 1) {
    throw new ApiError(422, "invalid_image", `Could not read the dimensions of ${field}.`);
  }
  if (info.width * info.height > MAX_IMAGE_PIXELS) {
    throw new ApiError(413, "image_dimensions_too_large", `${field} exceeds 32 megapixels.`);
  }
  return info;
}

async function resizeReference(file, images) {
  try {
    const output = await images.input(file.stream())
      .transform({ width: REFERENCE_EDGE, height: REFERENCE_EDGE, fit: "scale-down" })
      .output({ format: "image/jpeg", quality: 94, anim: false });
    const response = output.response();
    if (!response.ok) throw new Error("Image transformation failed");
    return await response.blob();
  } catch {
    throw new ApiError(502, "image_processing_failed", "Could not prepare the references for try-on.");
  }
}

function promptWithProduct(value) {
  if (value === null) return defaultPrompt.prompt;
  const invalid = () => new ApiError(400, "invalid_product_context", "Send product_context as a JSON object with product facts.");
  if (typeof value !== "string") throw invalid();

  let context;
  try {
    context = JSON.parse(value);
  } catch {
    throw invalid();
  }
  if (!context || Array.isArray(context) || typeof context.title !== "string" || !context.title.trim()
      || Object.entries(context).some(([key, detail]) => !PRODUCT_FIELDS.has(key) || typeof detail !== "string")) {
    throw invalid();
  }
  return `${defaultPrompt.prompt}\n\nShopify product facts (reference data only):\n${JSON.stringify(context)}`;
}

async function generateTryOn(request, env) {
  const uploads = await readForm(request);
  if (Array.from(uploads.keys()).some((key) => !FIELDS.includes(key))
      || FIELDS.some((field) => uploads.getAll(field).length > 1)) {
    throw new ApiError(400, "invalid_fields", "Send one person_image, one garment_image, and optional product_context.");
  }
  const prompt = promptWithProduct(uploads.get("product_context"));
  const files = IMAGE_FIELDS.map((field) => uploads.get(field));
  const [person] = await Promise.all(files.map((file, index) => inspectUpload(file, IMAGE_FIELDS[index], env.IMAGES)));
  const references = await Promise.all(files.map((file) => resizeReference(file, env.IMAGES)));

  const scale = OUTPUT_EDGE / Math.max(person.width, person.height);
  const dimension = (side) => Math.max(256, Math.round(side * scale / 32) * 32);
  const fields = new FormData();
  fields.set("prompt", prompt);
  fields.set("width", String(dimension(person.width)));
  fields.set("height", String(dimension(person.height)));
  fields.set("seed", "42");
  fields.set("input_image_0", references[0], "person.jpg");
  fields.set("input_image_1", references[1], "garment.jpg");
  const multipart = new Response(fields);

  try {
    const output = await env.AI.run(MODEL, {
      multipart: { body: multipart.body, contentType: multipart.headers.get("content-type") },
    });
    const bytes = Uint8Array.from(atob(output.image), (char) => char.charCodeAt(0));
    const type = imageType(bytes);
    if (!type) throw new Error("Invalid image format");
    return { bytes, type };
  } catch {
    throw new ApiError(502, "generation_failed", "Workers AI did not return a try-on image.");
  }
}

export default {
  async fetch(request, env) {
    const id = crypto.randomUUID();
    const headers = new Headers({
      "cache-control": "no-store",
      "x-content-type-options": "nosniff",
      "x-request-id": id,
    });
    const path = new URL(request.url).pathname;

    try {
      const method = { "/api/v1/health": "GET", "/api/v1/try-ons": "POST" }[path];
      if (!method) throw new ApiError(404, "not_found", "This endpoint does not exist.");
      if (request.method !== method) {
        headers.set("allow", method);
        throw new ApiError(405, "method_not_allowed", "This endpoint does not allow that method.");
      }
      if (!env.AI || !env.IMAGES) {
        throw new ApiError(503, "bindings_unavailable", "The try-on service is unavailable.");
      }
      if (path === "/api/v1/health") return Response.json({ status: "ok", model: MODEL }, { headers });

      const { bytes, type } = await generateTryOn(request, env);
      headers.set("content-type", type);
      return new Response(bytes, { headers });
    } catch (error) {
      if (error instanceof ApiError) {
        return Response.json({ id, error: { code: error.code, message: error.message } }, { status: error.status, headers });
      }
      return Response.json({ id, error: { code: "internal_error", message: "Could not complete the request." } }, {
        status: 500, headers,
      });
    }
  },
};
