export type NodeState = "idle" | "running" | "succeeded" | "failed" | "skipped";

export type WorkflowEvent = {
  type: string;
  run_id: string;
  ts: string;
  node_id?: string | null;
  edge_id?: string | null;
  message?: string | null;
  progress?: number | null;
  data?: Record<string, unknown>;
};

export type LogItem = {
  id: string;
  ts: string;
  message: string;
  nodeId?: string | null;
  level: "info" | "success" | "error";
};

export type Headings = {
  h1: string[];
  h2: string[];
  h3: string[];
  h4: string[];
  h5: string[];
  h6: string[];
};

export type Article = {
  url: string;
  lang: "fa" | "en";
  rank: number;
  title: string;
  description: string;
  headings: Headings;
  crawled_at: string;
  source_title?: string;
  source_snippet?: string;
};

export type RunError = {
  stage: string;
  message: string;
  url?: string | null;
};

export type ResearchRun = {
  run_id: string;
  keyword: string;
  title?: string | null;
  keyword_en?: string | null;
  status: string;
  articles: {
    fa: Article[];
    en: Article[];
  };
  errors: RunError[];
  meta?: Record<string, unknown>;
};
