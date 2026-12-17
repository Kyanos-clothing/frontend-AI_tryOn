import worker from "./index.mjs";

export default {
  fetch(request, env) {
    const accountId = env.CF_ACCOUNT_ID?.trim();
    const token = env.CF_API_TOKEN?.trim();
    const AI = token && /^[a-f0-9]{32}$/i.test(accountId ?? "") ? {
      async run(model, { multipart }) {
        const response = await fetch(`https://api.cloudflare.com/client/v4/accounts/${accountId}/ai/run/${model}`, {
          method: "POST",
          headers: {
            authorization: `Bearer ${token}`,
            "content-type": multipart.contentType,
          },
          body: multipart.body,
          signal: AbortSignal.timeout(90_000),
        });
        if (!response.ok) throw new Error(`Workers AI returned HTTP ${response.status}`);

        const data = await response.json();
        if (data.success !== true || typeof data.result?.image !== "string") {
          throw new Error("Workers AI did not return an image");
        }
        return { image: data.result.image.split(",").at(-1) };
      },
    } : undefined;

    return worker.fetch(request, { AI, IMAGES: env.IMAGES });
  },
};
