import type { Edge, Node } from "@xyflow/react";

export const NODE_LABELS: Record<string, string> = {
  input: "ورودی",
  analyze: "آماده‌سازی",
  search_fa: "جستجوی فارسی",
  search_en: "جستجوی انگلیسی",
  select: "انتخاب Top-5",
  crawl: "کرال صفحات",
  extract: "استخراج JSON",
  store: "ذخیره‌سازی",
  done: "پایان",
};

const POSITIONS: Record<string, { x: number; y: number }> = {
  input: { x: 20, y: 180 },
  analyze: { x: 220, y: 180 },
  search_fa: { x: 460, y: 70 },
  search_en: { x: 460, y: 290 },
  select: { x: 700, y: 180 },
  crawl: { x: 920, y: 180 },
  extract: { x: 1140, y: 180 },
  store: { x: 1360, y: 180 },
  done: { x: 1580, y: 180 },
};

export function buildInitialNodes(): Node[] {
  return Object.keys(NODE_LABELS).map((id) => ({
    id,
    type: "workflow",
    position: POSITIONS[id],
    data: {
      label: NODE_LABELS[id],
      status: "idle",
      detail: "",
    },
  }));
}

export function buildInitialEdges(): Edge[] {
  return [
    { id: "input->analyze", source: "input", target: "analyze", animated: false },
    { id: "analyze->search_fa", source: "analyze", target: "search_fa", animated: false },
    { id: "search_fa->search_en", source: "search_fa", target: "search_en", animated: false },
    { id: "search_en->select", source: "search_en", target: "select", animated: false },
    { id: "select->crawl", source: "select", target: "crawl", animated: false },
    { id: "crawl->extract", source: "crawl", target: "extract", animated: false },
    { id: "extract->store", source: "extract", target: "store", animated: false },
    { id: "store->done", source: "store", target: "done", animated: false },
  ];
}
