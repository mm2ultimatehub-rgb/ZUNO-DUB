import type { Health, Project, Segment } from "./types";

const API_BASE = (import.meta.env.VITE_API_BASE || "/api").replace(/\/$/, "");

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(API_BASE + path, init);
  if (!response.ok) {
    let detail = "Request failed (" + response.status + ")";
    try {
      const body = await response.json();
      detail = body.detail || detail;
    } catch {
      // Keep the HTTP status message when the response is not JSON.
    }
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
}

export const api = {
  health: () => request<Health>("/health"),
  projects: () => request<Project[]>("/projects"),
  project: (id: string) => request<Project>("/projects/" + id),
  segments: (id: string) => request<Segment[]>("/projects/" + id + "/segments"),

  upload: (file: File, consent: boolean, sourceLanguage: string) => {
    const form = new FormData();
    form.append("file", file);
    form.append("consent_confirmed", String(consent));
    form.append("source_language", sourceLanguage);
    form.append("target_language", "tr");
    return request<Project>("/projects", { method: "POST", body: form });
  },

  analyze: (id: string) =>
    request<Project>("/projects/" + id + "/analyze", { method: "POST" }),

  dub: (id: string) =>
    request<Project>("/projects/" + id + "/dub", { method: "POST" }),

  updateSegment: (projectId: string, segmentId: number, patch: Partial<Segment>) =>
    request<Segment>("/projects/" + projectId + "/segments/" + segmentId, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch)
    }),

  downloadUrl: (id: string) => API_BASE + "/projects/" + id + "/download"
};
