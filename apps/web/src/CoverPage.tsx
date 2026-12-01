type CoverPageProps = {
  keyword: string;
  title: string;
  busy?: boolean;
  onKeywordChange: (value: string) => void;
  onTitleChange: (value: string) => void;
  onSubmit: () => void;
};

export default function CoverPage({
  keyword,
  title,
  busy = false,
  onKeywordChange,
  onTitleChange,
  onSubmit,
}: CoverPageProps) {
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
            تحقیق کلمه کلیدی را مثل یک ورکفلو زنده ببین؛ از ترجمه تا کرال و استخراج ساختار محتوا.
          </p>

          <form
            className="cover-form"
            onSubmit={(event) => {
              event.preventDefault();
              onSubmit();
            }}
          >
            <label className="cover-field">
              <span>کلمه کلیدی</span>
              <input
                value={keyword}
                onChange={(e) => onKeywordChange(e.target.value)}
                placeholder="مثلاً هزینه باز سازی خانه"
                autoFocus
                required
              />
            </label>
            <label className="cover-field">
              <span>عنوان</span>
              <input
                value={title}
                onChange={(e) => onTitleChange(e.target.value)}
                placeholder="مثلاً راهنمای کامل برآورد هزینه بازسازی خانه"
              />
            </label>
            <button type="submit" className="cover-cta" disabled={busy || !keyword.trim()}>
              <span className="cover-cta-glow" aria-hidden />
              <span>{busy ? "در حال آماده‌سازی..." : "شروع ورکفلو"}</span>
              <span className="cover-cta-arrow" aria-hidden>
                ←
              </span>
            </button>
          </form>

          <div className="cover-hint">
            انگلیسی به‌صورت خودکار با سرویس ترجمه ساخته می‌شود
          </div>
        </div>
      </div>
    </div>
  );
}
