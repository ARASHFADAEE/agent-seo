import type { Article, Headings } from "./types";

export type ArticleQuality = {
  score: number;
  label: "عالی" | "خوب" | "متوسط" | "ضعیف";
  reasons: string[];
  headingCount: number;
  hasTitle: boolean;
  hasDescription: boolean;
  hasStructure: boolean;
};

function countHeadings(headings: Headings): number {
  return (
    headings.h1.length +
    headings.h2.length +
    headings.h3.length +
    headings.h4.length +
    headings.h5.length +
    headings.h6.length
  );
}

export function assessArticle(article: Article): ArticleQuality {
  const headingCount = countHeadings(article.headings);
  const hasTitle = Boolean(article.title?.trim());
  const hasDescription = Boolean(article.description?.trim()) && article.description.trim().length > 40;
  const hasH1 = article.headings.h1.length > 0;
  const hasH2 = article.headings.h2.length > 0;
  const hasStructure = headingCount >= 3 && (hasH1 || hasH2);

  let score = 0;
  const reasons: string[] = [];

  if (hasTitle) {
    score += 25;
  } else {
    reasons.push("عنوان خالی است");
  }

  if (hasDescription) {
    score += 25;
  } else {
    reasons.push("توضیح کوتاه/خالی است");
  }

  if (hasH1) {
    score += 20;
  } else {
    reasons.push("H1 ندارد");
  }

  if (hasH2) {
    score += 15;
  } else {
    reasons.push("H2 ندارد");
  }

  if (headingCount >= 6) {
    score += 15;
  } else if (headingCount >= 3) {
    score += 8;
    reasons.push("ساختار هدینگ محدود است");
  } else if (headingCount > 0) {
    score += 3;
    reasons.push("تقریباً بدون ساختار هدینگ");
  } else {
    reasons.push("هیچ هدینگی استخراج نشده");
  }

  let label: ArticleQuality["label"] = "ضعیف";
  if (score >= 85) label = "عالی";
  else if (score >= 70) label = "خوب";
  else if (score >= 45) label = "متوسط";

  if (reasons.length === 0) reasons.push("title / description / headings کامل است");

  return {
    score,
    label,
    reasons,
    headingCount,
    hasTitle,
    hasDescription,
    hasStructure,
  };
}

export function summarizeQuality(articles: Article[]) {
  if (!articles.length) {
    return { avg: 0, rich: 0, weak: 0 };
  }
  const qualities = articles.map(assessArticle);
  const avg = Math.round(qualities.reduce((sum, item) => sum + item.score, 0) / qualities.length);
  const rich = qualities.filter((item) => item.score >= 70).length;
  const weak = qualities.filter((item) => item.score < 45).length;
  return { avg, rich, weak };
}
