import type { PersonalizedResourceInput, PersonalizedSceneInput } from "../types";

export const MAX_SCENE_SECONDS = 10;

export function validateCustomVideoBounds(
  minLength: number,
  maxLength: number
): string | null {
  if (!Number.isFinite(minLength) || !Number.isFinite(maxLength)) {
    return "Lengths must be valid numbers.";
  }
  if (minLength < 5 || maxLength > 180) {
    return "Video length must be between 5s and 180s.";
  }
  if (minLength > maxLength) {
    return "Minimum length cannot be greater than maximum length.";
  }
  return null;
}

export function validatePersonalizedInput(
  title: string,
  scenes: PersonalizedSceneInput[],
  resources: PersonalizedResourceInput[]
): string | null {
  if (!title.trim()) {
    return "Please enter a video title.";
  }
  if (scenes.length === 0) {
    return "Add at least one scene script.";
  }
  for (let i = 0; i < scenes.length; i++) {
    const s = scenes[i];
    if (s.script.trim().length < 3) {
      return `Scene ${i + 1} needs a script of at least 3 characters.`;
    }
    if (s.duration_seconds <= 0 || s.duration_seconds > MAX_SCENE_SECONDS) {
      return `Scene ${i + 1} duration must be between 1s and ${MAX_SCENE_SECONDS}s.`;
    }
  }
  for (const r of resources) {
    if (r.kind === "prompt" && (!r.prompt || !r.prompt.trim())) {
      return `Resource "${r.label || r.resource_id}" needs an AI prompt.`;
    }
    if (
      (r.kind === "image" || r.kind === "video" || r.kind === "audio") &&
      !r.object_key &&
      !r.local_uri
    ) {
      return `Resource "${r.label || r.resource_id}" is missing its media file.`;
    }
  }
  return null;
}

export function formatDuration(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  const mins = Math.floor(s / 60);
  const rem = s % 60;
  return mins > 0 ? `${mins}m ${rem}s` : `${rem}s`;
}
