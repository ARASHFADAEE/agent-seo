import { useMemo, useState } from "react";
import { assessArticle, summarizeQuality } from "./quality";
import type { Article, ResearchRun } from "./types";

type ResultsPreviewProps = {
  run: ResearchRun;
  onClose?: () => void;
};

function domainOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}

function HeadingTree({ article }: { article: Article }) {
  const levels: Array<keyof Article["headings"]> = ["h1", "h2", "h3", "h4", "h5", "h6"];
  const items = levels.flatMap((level) =>
    article.headings[level].map((text, index) => ({
      level,
      text,
      key: `${level}-${index}`,
    })),
  );

  if (!items.length) {
    return <div className="preview-empty">هدینگی برای این صفحه استخراج نشده است.</div>;
  }

  return (
    <div className="heading-tree">
      {items.slice(0, 18).map((item) => (
        <div key={item.key} className={`heading-row level-${item.level}`}>
          <span className="heading-tag">{item.level.toUpperCase()}</span>
          <span>{item.text}</span>
        </div>
      ))}
      {items.length > 18 ? <div className="preview-more">+{items.length - 18} هدینگ دیگر</div> : null}
    </div>
  );
}

function ArticleCard({ article }: { article: Article }) {
  const [open, setOpen] = useState(false);
  const quality = assessArticle(article);

  return (
    <article className={`preview-card quality-${quality.label}`}>
      <div className="preview-card-top">
        <div className="preview-rank">#{article.rank}</div>
        <div className={`quality-badge score-${quality.score}`}>
          {quality.label} · {quality.score}
        </div>
      </div>

      <h4 className="preview-title">{article.title || "بدون عنوان"}</h4>
      <p className="preview-desc">{article.description || "بدون توضیحات"}</p>

      <div className="preview-meta">
        <a href={article.url} target="_blank" rel="noreferrer" className="preview-link">
          {domainOf(article.url)}
        </a>
        <span>{quality.headingCount} هدینگ</span>
        <span>{quality.hasStructure ? "ساختار دارد" : "ساختار ضعیف"}</span>
      </div>

      <ul className="quality-reasons">
        {quality.reasons.slice(0, 3).map((reason) => (
          <li key={reason}>{reason}</li>
        ))}
      </ul>

      <button type="button" className="ghost-btn preview-toggle" onClick={() => setOpen((v) => !v)}>
        {open ? "بستن هدینگ‌ها" : "مشاهده ساختار H1–H6"}
      </button>

      {open ? <HeadingTree article={article} /> : null}
    </article>
  );
}

export default function ResultsPreview({ run }: ResultsPreviewProps) {
  const [lang, setLang] = useState<"fa" | "en">("fa");
  const articles = lang === "fa" ? run.articles.fa : run.articles.en;
  const all = [...run.articles.fa, ...run.articles.en];
  const summary = useMemo(() => summarizeQuality(all), [all]);
  const langSummary = useMemo(() => summarizeQuality(articles), [articles]);

  return (
    <section className="results-preview screen-enter">
      <div className="results-head">
        <div>
          <h2>پیش‌نمایش خروجی نهایی</h2>
          <p>
            {run.keyword}
            {run.keyword_en ? ` → ${run.keyword_en}` : ""}
          </p>
        </div>
        <div className="results-kpis">
          <div className="kpi">
            <span>میانگین کیفیت</span>
            <strong>{summary.avg}</strong>
          </div>
          <div className="kpi">
            <span>مقالات قوی</span>
            <strong>{summary.rich}</strong>
          </div>
          <div className="kpi">
            <span>مقالات ضعیف</span>
            <strong>{summary.weak}</strong>
          </div>
          <div className="kpi">
            <span>خطاهای کرال</span>
            <strong>{run.errors?.length || 0}</strong>
          </div>
        </div>
      </div>

      <div className="results-tabs">
        <button
          type="button"
          className={lang === "fa" ? "tab active" : "tab"}
          onClick={() => setLang("fa")}
        >
          فارسی ({run.articles.fa.length})
        </button>
        <button
          type="button"
          className={lang === "en" ? "tab active" : "tab"}
          onClick={() => setLang("en")}
        >
          English ({run.articles.en.length})
        </button>
        <div className="tab-note">
          کیفیت این زبان: {langSummary.avg}/100 · قوی {langSummary.rich} · ضعیف {langSummary.weak}
        </div>
      </div>

      <div className="preview-grid">
        {articles.map((article) => (
          <ArticleCard key={`${article.lang}-${article.rank}-${article.url}`} article={article} />
        ))}
      </div>

      {!all.length ? (
        <div className="preview-empty-run">
          <h3>خروجی خالی است</h3>
          <p>
            ورکفلو تمام شد، ولی موتور جستجو هیچ نتیجه‌ای برنگرداند (FA=
            {run.articles.fa.length} / EN={run.articles.en.length}). معمولاً به‌خاطر بلاک
            جستجو از IP کلود یا تنظیم‌نشدن Google CSE است.
          </p>
        </div>
      ) : null}

      {!articles.length && all.length ? (
        <div className="preview-empty">برای این زبان مقاله‌ای ذخیره نشده است.</div>
      ) : null}

      {run.errors?.length ? (
        <div className="errors-box">
          <h3>هشدارهای اجرا</h3>
          <ul>
            {run.errors.slice(0, 8).map((error, index) => (
              <li key={`${error.url || error.message}-${index}`}>
                <strong>{error.stage}</strong>: {error.message}
                {error.url ? ` — ${error.url}` : ""}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  );
}
