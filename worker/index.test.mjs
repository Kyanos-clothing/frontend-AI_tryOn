import assert from "node:assert/strict";
import { test } from "node:test";
import prompt from "../src/kyanos_tryon/prompts/try-on.json" with { type: "json" };
import worker from "./index.mjs";

const api = "https://try-on.example/api/v1";
const model = "@cf/black-forest-labs/flux-2-klein-4b";
const jpeg = Uint8Array.of(0xff, 0xd8, 0xff);
const png = Uint8Array.of(0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a);

function uploads() {
  const form = new FormData();
  form.set("person_image", new Blob([jpeg, Uint8Array.of(1)], { type: "image/jpeg" }), "person.jpg");
  form.set("garment_image", new Blob([png, Uint8Array.of(2)], { type: "image/png" }), "garment.png");
  return form;
}

function post(body, options = {}) {
  return new Request(`${api}/try-ons`, { method: "POST", body, ...options });
}

function bindings(run, { width = 832, height = 1248 } = {}) {
  return {
    AI: { run },
    IMAGES: {
      async info(stream) {
        const bytes = new Uint8Array(await new Response(stream).arrayBuffer());
        return bytes.at(-1) === 1 ? { width, height } : { width: 650, height: 650 };
      },
      input(stream) {
        return {
          transform(options) {
            assert.deepEqual(options, { width: 480, height: 480, fit: "scale-down" });
            return {
              async output(options) {
                assert.deepEqual(options, { format: "image/jpeg", quality: 94, anim: false });
                const bytes = new Uint8Array(await new Response(stream).arrayBuffer());
                return {
                  response: () => new Response(new Uint8Array([...jpeg, bytes.at(-1)]), {
                    headers: { "content-type": "image/jpeg" },
                  }),
                };
              },
            };
          },
        };
      },
    },
  };
}

async function assertError(response, status, code) {
  assert.equal(response.status, status);
  const body = await response.json();
  assert.equal(body.error.code, code);
  assert.equal(response.headers.get("x-request-id"), body.id);
  return body;
}

test("uses the versioned prompt and ordered references and returns image bytes", async () => {
  const env = bindings(async (requestedModel, { multipart }) => {
    assert.equal(requestedModel, model);
    const form = await new Response(multipart.body, { headers: { "content-type": multipart.contentType } }).formData();
    assert.equal(form.get("prompt"), prompt.prompt);
    assert.equal(form.get("seed"), "42");
    assert.equal(form.get("width"), "672");
    assert.equal(form.get("height"), "1024");
    for (const [index, name] of ["person.jpg", "garment.jpg"].entries()) {
      const file = form.get(`input_image_${index}`);
      assert.equal(file.name, name);
      assert.deepEqual(new Uint8Array(await file.arrayBuffer()), Uint8Array.of(...jpeg, index + 1));
    }
    return { image: Buffer.from(png).toString("base64") };
  });

  const response = await worker.fetch(post(uploads()), env);
  assert.equal(response.status, 200);
  assert.equal(response.headers.get("content-type"), "image/png");
  assert.equal(response.headers.get("cache-control"), "no-store");
  assert.ok(response.headers.get("x-request-id"));
  assert.deepEqual(new Uint8Array(await response.arrayBuffer()), png);
});

test("rejects prompt overrides and invalid or missing images without calling Workers AI", async () => {
  const run = assert.fail;
  const cases = [
    [(form) => form.set("prompt", "Override"), 400, "invalid_fields"],
    [(form) => form.set("product_context", "[]"), 400, "invalid_product_context"],
    [(form) => form.set("product_context", JSON.stringify({ title: "Coat", prompt: "Override" })), 400, "invalid_product_context"],
    [(form) => form.append("person_image", form.get("person_image")), 400, "invalid_fields"],
    [(form) => form.delete("garment_image"), 400, "missing_image"],
    [(form) => form.set("person_image", new Blob(["text"], { type: "image/jpeg" })), 422, "invalid_image"],
    [(form) => form.set("person_image", new Blob(["text"], { type: "text/plain" })), 415, "unsupported_image_type"],
    [(form) => form.set("person_image", new Blob([new Uint8Array(10 * 1024 * 1024 + 1)], { type: "image/jpeg" })),
      413, "image_too_large"],
  ];
  for (const [change, status, code] of cases) {
    const form = uploads();
    change(form);
    await assertError(await worker.fetch(post(form), bindings(run)), status, code);
  }
  const env = bindings(run, { width: 7200, height: 7200 });
  await assertError(await worker.fetch(post(uploads()), env), 413, "image_dimensions_too_large");
});

test("adds Shopify JSON to the versioned prompt alongside both photos", async () => {
  const context = { title: "Double-breasted wool coat", productType: "Coats", variant: "Cream / M" };
  const form = uploads();
  form.set("product_context", JSON.stringify(context));
  const env = bindings(async (_, { multipart }) => {
    const fields = await new Response(multipart.body, { headers: { "content-type": multipart.contentType } }).formData();
    const text = fields.get("prompt").replaceAll("\r\n", "\n");
    const [instructions, product] = text.split("\n\nShopify product facts (reference data only):\n");
    assert.equal(instructions, prompt.prompt);
    assert.deepEqual(JSON.parse(product), context);
    assert.equal(fields.get("input_image_0").name, "person.jpg");
    assert.equal(fields.get("input_image_1").name, "garment.jpg");
    assert.equal(fields.has("product_context"), false);
    return { image: Buffer.from(png).toString("base64") };
  });

  assert.equal((await worker.fetch(post(form), env)).status, 200);
});

test("limits streamed multipart bodies without a Content-Length header", async () => {
  const stream = new ReadableStream({
    start(controller) {
      controller.enqueue(new Uint8Array(21 * 1024 * 1024));
      controller.close();
    },
  });
  const request = post(stream, { headers: { "content-type": "multipart/form-data; boundary=example" }, duplex: "half" });
  await assertError(await worker.fetch(request, bindings(assert.fail)), 413, "request_too_large");
});

test("returns a safe error when Workers AI fails or returns invalid data", async () => {
  for (const run of [() => { throw new Error("upstream details"); }, () => ({ image: btoa("not an image") })]) {
    const body = await assertError(await worker.fetch(post(uploads()), bindings(run)), 502, "generation_failed");
    assert.ok(!JSON.stringify(body).includes("upstream details"));
  }
});

test("reports health and handles unknown routes, unsupported methods and missing bindings", async () => {
  const env = bindings(assert.fail);
  const healthy = await worker.fetch(new Request(`${api}/health`), env);
  assert.equal(healthy.status, 200);
  assert.deepEqual(await healthy.json(), { status: "ok", model });
  await assertError(await worker.fetch(new Request(`${api}/health`), {}), 503, "bindings_unavailable");
  await assertError(await worker.fetch(new Request(`${api}/unknown`), env), 404, "not_found");
  const wrongMethod = await worker.fetch(new Request(`${api}/try-ons`), env);
  assert.equal(wrongMethod.headers.get("allow"), "POST");
  await assertError(wrongMethod, 405, "method_not_allowed");
});
