export type CharacterType = "animated" | "real_human";
export type AspectRatio = "9:16" | "16:9";
export type ResourceKind = "image" | "video" | "audio" | "prompt";

export interface User {
  id: string;
  email: string;
  username: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface CatalogItem {
  id: string;
  label: string;
  description?: string;
  enabled?: boolean;
}

export interface CatalogResponse {
  generation_types: CatalogItem[];
  character_types: CatalogItem[];
  video_genres: CatalogItem[];
  aspect_ratios: CatalogItem[];
  max_clip_length_seconds: number;
}

export interface CustomVideoRequest {
  character_type: CharacterType;
  genre: string;
  min_length_seconds: number;
  max_length_seconds: number;
  aspect_ratio: AspectRatio;
  phone_model: string;
}

export interface PersonalizedResourceInput {
  resource_id: string;
  kind: ResourceKind;
  label: string;
  object_key?: string;
  prompt?: string;
  local_uri?: string;
  mime_type?: string;
}

export interface PersonalizedClipInput {
  script: string;
  duration_seconds: number;
  resource_ids: string[];
  use_previous_frame: boolean;
}

export interface PersonalizedVideoRequest {
  title: string;
  aspect_ratio: AspectRatio;
  style_guide?: string;
  resources: Omit<PersonalizedResourceInput, "local_uri">[];
  clips: PersonalizedClipInput[];
  phone_model: string;
}

export interface PipelineStep {
  id: string;
  label: string;
  status: "pending" | "in_progress" | "done" | "failed";
}

export interface JobStatus {
  job_id: string;
  user_id: string;
  video_type: string;
  status: "queued" | "running" | "completed" | "failed";
  queue_position: number;
  stage: string;
  progress_percent: number;
  error: string | null;
  video_id: string | null;
  title: string | null;
  download_url: string | null;
  gpu_execution_seconds?: number;
  estimated_cost_usd?: number;
  created_at?: string;
  started_at?: string | null;
  completed_at?: string | null;
  steps: PipelineStep[];
}

export interface VideoRecord {
  id: string;
  title: string;
  video_type: string;
  aspect_ratio: AspectRatio;
  length_seconds: number;
  generation_time_seconds: number;
  gpu_execution_seconds?: number;
  estimated_cost_usd?: number;
  user_ip: string;
  phone_model: string;
  r2_deleted: boolean;
  download_url: string | null;
  created_at: string;
  updated_at: string;
}
