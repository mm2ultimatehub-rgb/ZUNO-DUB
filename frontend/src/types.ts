export type ProjectStatus =
  | "uploaded"
  | "queued"
  | "processing"
  | "ready"
  | "rendering"
  | "completed"
  | "failed";

export interface Project {
  id: string;
  filename: string;
  source_path: string;
  output_path?: string | null;
  source_language: string;
  target_language: string;
  status: ProjectStatus;
  stage: string;
  progress: number;
  duration_seconds?: number | null;
  error_message?: string | null;
  created_at: string;
  updated_at: string;
}

export interface Segment {
  id: number;
  project_id: string;
  start: number;
  end: number;
  speaker_id: string;
  original_text: string;
  translated_text: string;
  confidence?: number | null;
}

export interface Health {
  ok: boolean;
  service: string;
  redis: boolean;
  ffmpeg: boolean;
  diarization: boolean;
  demucs: boolean;
  xtts_terms_accepted: boolean;
  tts_provider: string;
  chatterbox_ready: boolean;
  ai_models: string;
}
