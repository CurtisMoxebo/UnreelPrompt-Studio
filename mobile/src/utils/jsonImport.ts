import type {
  AspectRatio,
  PersonalizedResourceInput,
  PersonalizedSceneInput,
} from "../types";
import { MAX_SCENE_SECONDS } from "./validation";

export const PERSONALIZED_JSON_TEMPLATE = JSON.stringify(
  {
    title: "My Awesome Short",
    aspect_ratio: "9:16",
    prompt_resources: [
      {
        label: "Main Character",
        prompt: "A cinematic close-up portrait of the main character in dramatic lighting",
      },
    ],
    scenes: [
      {
        script: "Opening shot with camera slowly pushing in and ambient city sound.",
        duration_seconds: 6,
        resources: [1],
        use_previous_frame: false,
      },
      {
        script: "Continuation shot with dialogue and upbeat sound effects.",
        duration_seconds: 8,
        resources: [1],
        use_previous_frame: true,
      },
    ],
  },
  null,
  2
);

export interface ParsedPersonalizedImport {
  title: string;
  aspectRatio: AspectRatio;
  resources: PersonalizedResourceInput[];
  scenes: PersonalizedSceneInput[];
}

export type JsonImportResult =
  | { ok: true; data: ParsedPersonalizedImport }
  | { ok: false; error: string };

export function parsePersonalizedJson(
  rawJson: string,
  existingResources: PersonalizedResourceInput[]
): JsonImportResult {
  let parsed: unknown;
  try {
    parsed = JSON.parse(rawJson);
  } catch (err) {
    return { ok: false, error: `Invalid JSON: ${(err as Error).message}` };
  }

  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    return { ok: false, error: "JSON root must be an object." };
  }

  const obj = parsed as Record<string, unknown>;
  const title = typeof obj.title === "string" ? obj.title.trim() : "";
  if (!title) {
    return { ok: false, error: 'Missing or empty "title" string.' };
  }

  const aspectRaw = obj.aspect_ratio ?? "9:16";
  if (aspectRaw !== "9:16" && aspectRaw !== "16:9") {
    return { ok: false, error: '"aspect_ratio" must be "9:16" or "16:9".' };
  }

  // Keep existing uploaded/added resources first (#1..#N), then append any prompt_resources from JSON
  const combinedResources: PersonalizedResourceInput[] = [...existingResources];
  if (obj.prompt_resources !== undefined) {
    if (!Array.isArray(obj.prompt_resources)) {
      return { ok: false, error: '"prompt_resources" must be an array.' };
    }
    const now = Date.now();
    for (let i = 0; i < obj.prompt_resources.length; i++) {
      const pr = obj.prompt_resources[i] as Record<string, unknown>;
      if (!pr || typeof pr !== "object" || typeof pr.prompt !== "string" || !pr.prompt.trim()) {
        return {
          ok: false,
          error: `prompt_resources[${i}] must have a non-empty "prompt" string.`,
        };
      }
      combinedResources.push({
        resource_id: `res_${now}_json_${i + 1}`,
        kind: "prompt",
        label:
          typeof pr.label === "string" && pr.label.trim()
            ? pr.label.trim()
            : `AI Image ${combinedResources.length + 1}`,
        prompt: pr.prompt.trim(),
      });
    }
  }

  if (!Array.isArray(obj.scenes) || obj.scenes.length === 0) {
    return { ok: false, error: '"scenes" must be a non-empty array.' };
  }

  const scenes: PersonalizedSceneInput[] = [];
  for (let i = 0; i < obj.scenes.length; i++) {
    const s = obj.scenes[i] as Record<string, unknown>;
    if (!s || typeof s !== "object") {
      return { ok: false, error: `scenes[${i}] must be an object.` };
    }
    const script = typeof s.script === "string" ? s.script.trim() : "";
    if (script.length < 3) {
      return { ok: false, error: `Scene ${i + 1} needs a "script" of at least 3 characters.` };
    }
    const duration = Number(s.duration_seconds ?? 5);
    if (!Number.isFinite(duration) || duration <= 0 || duration > MAX_SCENE_SECONDS) {
      return {
        ok: false,
        error: `Scene ${i + 1} "duration_seconds" must be between 1 and ${MAX_SCENE_SECONDS}.`,
      };
    }

    const resourceIds: string[] = [];
    if (s.resources !== undefined) {
      if (!Array.isArray(s.resources)) {
        return { ok: false, error: `Scene ${i + 1} "resources" must be an array of numbers (e.g. [1, 2]).` };
      }
      for (const ref of s.resources) {
        if (typeof ref !== "number" || !Number.isInteger(ref) || ref < 1) {
          return {
            ok: false,
            error: `Scene ${i + 1} resource reference ${JSON.stringify(ref)} must be a positive integer (1 = first resource).`,
          };
        }
        if (ref > combinedResources.length) {
          return {
            ok: false,
            error: `Scene ${i + 1} references resource #${ref}, but only ${combinedResources.length} resource(s) exist.`,
          };
        }
        const matchedId = combinedResources[ref - 1].resource_id;
        if (!resourceIds.includes(matchedId)) {
          resourceIds.push(matchedId);
        }
      }
    }

    scenes.push({
      script,
      duration_seconds: Math.round(duration),
      resource_ids: resourceIds,
      use_previous_frame: Boolean(s.use_previous_frame ?? i > 0),
    });
  }

  return {
    ok: true,
    data: {
      title,
      aspectRatio: aspectRaw,
      resources: combinedResources,
      scenes,
    },
  };
}
