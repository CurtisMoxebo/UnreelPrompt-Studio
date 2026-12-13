import AsyncStorage from "@react-native-async-storage/async-storage";
import type {
  AspectRatio,
  CharacterType,
  PersonalizedClipInput,
  PersonalizedResourceInput,
} from "../types";

const CUSTOM_DRAFT_KEY = "unreelprompt_draft_custom_video";
const PERSONALIZED_DRAFT_KEY = "unreelprompt_draft_personalized_video";

export interface CustomVideoDraft {
  characterType: CharacterType;
  genre: string;
  minLength: number;
  maxLength: number;
  aspectRatio: AspectRatio;
}

export interface PersonalizedVideoDraft {
  title: string;
  aspectRatio: AspectRatio;
  styleGuide?: string;
  resources: PersonalizedResourceInput[];
  clips: PersonalizedClipInput[];
}

export async function loadCustomDraft(): Promise<CustomVideoDraft | null> {
  try {
    const raw = await AsyncStorage.getItem(CUSTOM_DRAFT_KEY);
    return raw ? (JSON.parse(raw) as CustomVideoDraft) : null;
  } catch {
    return null;
  }
}

export async function saveCustomDraft(draft: CustomVideoDraft): Promise<void> {
  try {
    await AsyncStorage.setItem(CUSTOM_DRAFT_KEY, JSON.stringify(draft));
  } catch {
    // Ignore storage write errors
  }
}

export async function clearCustomDraft(): Promise<void> {
  await AsyncStorage.removeItem(CUSTOM_DRAFT_KEY);
}

export async function loadPersonalizedDraft(): Promise<PersonalizedVideoDraft | null> {
  try {
    const raw = await AsyncStorage.getItem(PERSONALIZED_DRAFT_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as PersonalizedVideoDraft & { scenes?: PersonalizedClipInput[] };
    const clips = Array.isArray(parsed.clips)
      ? parsed.clips
      : Array.isArray(parsed.scenes)
        ? parsed.scenes
        : [];
    return {
      title: parsed.title ?? "",
      aspectRatio: parsed.aspectRatio ?? "9:16",
      styleGuide: typeof parsed.styleGuide === "string" ? parsed.styleGuide : "",
      resources: Array.isArray(parsed.resources) ? parsed.resources : [],
      clips,
    };
  } catch {
    return null;
  }
}

export async function savePersonalizedDraft(
  draft: PersonalizedVideoDraft
): Promise<void> {
  try {
    await AsyncStorage.setItem(PERSONALIZED_DRAFT_KEY, JSON.stringify(draft));
  } catch {
    // Ignore storage write errors
  }
}

export async function clearPersonalizedDraft(): Promise<void> {
  await AsyncStorage.removeItem(PERSONALIZED_DRAFT_KEY);
}

export async function clearDraftByType(videoType: string): Promise<void> {
  if (videoType === "custom_video") {
    await clearCustomDraft();
  } else if (videoType === "personalized_video") {
    await clearPersonalizedDraft();
  }
}
