import { useState } from 'react';

/** The specification's pre-submission checklist. Ticks are personal notes kept in this browser, per version. */
export function SelfCheckList({ versionId, items }: { versionId: string; items: string[] }) {
  const storageKey = `paper_self_check:${versionId}`;
  const [checked, setChecked] = useState<string[]>(() => {
    try {
      const saved: unknown = JSON.parse(localStorage.getItem(storageKey) ?? '[]');
      return Array.isArray(saved) ? saved.filter((item): item is string => typeof item === 'string') : [];
    } catch {
      return [];
    }
  });

  function toggle(item: string) {
    const next = checked.includes(item) ? checked.filter((other) => other !== item) : [...checked, item];
    setChecked(next);
    try {
      localStorage.setItem(storageKey, JSON.stringify(next));
    } catch {
      // Storage may be full or disabled. The ticks then last until the page closes.
    }
  }

  return (
    <details className="self-check">
      <summary>
        提交前清单 <span className="mono">{items.filter((item) => checked.includes(item)).length} / {items.length}</span>
      </summary>
      <ul className="manual-check-list">
        {items.map((item) => (
          <li key={item}>
            <label className="manual-check-item">
              <input type="checkbox" checked={checked.includes(item)} onChange={() => toggle(item)} />
              <span data-checked={checked.includes(item) ? 'true' : undefined}>{item}</span>
            </label>
          </li>
        ))}
      </ul>
    </details>
  );
}
