type CoverPageProps = {
  keyword: string;
  keywordEn: string;
  title: string;
  busy?: boolean;
  onKeywordChange: (value: string) => void;
  onKeywordEnChange: (value: string) => void;
  onTitleChange: (value: string) => void;
  onSubmit: () => void;
};

export default function CoverPage({
  keyword,
  keywordEn,
  title,
  busy = false,
  onKeywordChange,
  onKeywordEnChange,
  onTitleChange,
  onSubmit,
}: CoverPageProps) {
  const canSubmit = Boolean(keyword.trim() && keywordEn.trim());

  return (
    <div className="cover-shell">
      <div className="cover-stage" aria-hidden>
        <div className="cover-orb cover-orb-a" />
        <div className="cover-orb cover-orb-b" />
        <div className="cover-grid" />
        <div className="cover-scan" />
      </div>

      <div className="cover-frame">
        <div className="cover-content">
          <div className="cover-brand-block">
            <div className="cover-mark" aria-hidden>
              <span />
              <span />
              <span />
            </div>
            <h1 className="cover-brand">Agent SEO</h1>
          </div>

          <p className="cover-lead">
            تحقیق کلمه کلیدی را مثل یک ورکفلو زنده ببین؛ از جستجوی گوگل تا کرال و استخراج ساختار محتوا.
          </p>

          <form
            className="cover-form"
            onSubmit={(event) => {
              event.preventDefault();
              onSubmit();
            }}
          >
            <label className="cover-field">
              <span>کلمه کلیدی فارسی</span>
              <input
                value={keyword}
                onChange={(e) => onKeywordChange(e.target.value)}
                placeholder="مثلاً هزینه بازسازی خانه"
                autoFocus
                required
              />
            </label>
            <label className="cover-field">
              <span>کلمه کلیدی انگلیسی</span>
              <input
                className="ltr"
                dir="ltr"
                value={keywordEn}
                onChange={(e) => onKeywordEnChange(e.target.value)}
                placeholder="e.g. house renovation cost"
                required
              />
            </label>
            <label className="cover-field">
              <span>عنوان (اختیاری)</span>
              <input
                value={title}
                onChange={(e) => onTitleChange(e.target.value)}
                placeholder="مثلاً راهنمای کامل برآورد هزینه بازسازی خانه"
              />
            </label>
            <button type="submit" className="cover-cta" disabled={busy || !canSubmit}>
              <span className="cover-cta-glow" aria-hidden />
              <span>{busy ? "در حال آماده‌سازی..." : "شروع ورکفلو"}</span>
              <span className="cover-cta-arrow" aria-hidden>
                ←
              </span>
            </button>
          </form>

          <div className="cover-hint">هر دو کلمه کلیدی فارسی و انگلیسی را خودت وارد کن؛ ترجمه خودکار نداریم.</div>
        </div>
      </div>
    </div>
  );
}
