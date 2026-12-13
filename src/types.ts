export type Topic = "active" | "openworld" | "noise" | "federated" | "foundation" | "uncertainty";
export type Venue = {
  name:string; rank:"CCF A"; year?:number; status:"accepted"|"published";
  evidence:"arxiv-comment"|"arxiv-journal"|"publisher"|"dblp";
  url:string; rankUrl:string;
};
export type Paper = {
  id: string; title: string; titleZh: string; authors: string[]; hasMoreAuthors?: boolean;
  date: string; dateType: string; paperUrl: string; pdfUrl: string | null; codeUrl: string | null;
  topic: Topic; tags: string[]; priority: "focus" | "explore" | "background" | "candidate";
  readBasis: "abstract" | "fulltext"; summary: string; relevance: string; readingHint: string;
  publicationNote: string; sources: string[];
  analysisStatus?: "ai-enriched" | "metadata-only" | "human-reviewed";
  analysisModel?: string;
  analysisUpdatedAt?: string | null;
  score?: number;
  updatedAt?: string;
  abstract?: string;
  venue?: Venue;
};
export type Edition = {date: string; generatedAt: string; headline: string; summary: string; searchWindow: string; papers: Paper[]; selection?: {windowDays:number;candidates:number;limit:number}};
export type Schedule = {enabled: boolean; timezone: string; hour: number; taskId?: string;};
export type Feed = {edition: Edition; archive: {date: string; headline: string; paper_count: number}[]; schedule: Schedule; persisted: boolean;};
export type Library = {schemaVersion: number; generatedAt: string; papers: Paper[];};
export type UpdateStatus = {
  schemaVersion: number;
  generatedAt: string;
  status: "ok" | "error";
  mode: "metadata-only" | "ai-enriched" | "degraded";
  editionDate: string | null;
  fetched: number;
  selected: number;
  librarySize: number;
  ccfACount?: number;
  error: string | null;
};
