import { ShieldAlert } from 'lucide-react';

/** Shown on every page where someone confirms something. It cannot be dismissed. */
export const FIXED_NOTICE = 'Agent 不是许愿机，确认即由本人负责';

export function FixedNotice() {
  return (
    <p className="fixed-notice" role="note">
      <ShieldAlert size={14} strokeWidth={1.7} aria-hidden="true" />
      <strong>{FIXED_NOTICE}</strong>
    </p>
  );
}

interface AiDeclarationProps {
  /** `null` until the person chooses. There is no default. */
  value: boolean | null;
  onChange: (value: boolean) => void;
  question: string;
  name: string;
}

export function AiDeclaration({ value, onChange, question, name }: AiDeclarationProps) {
  return (
    <fieldset className="ai-declaration">
      <legend>{question}</legend>
      {([[false, '没有使用 AI'], [true, '使用了 AI 辅助']] as const).map(([option, label]) => (
        <label key={label} className="checkbox-item">
          <input type="radio" name={name} checked={value === option} onChange={() => onChange(option)} required />
          <span>{label}</span>
        </label>
      ))}
    </fieldset>
  );
}

export function AiMark({ show }: { show: boolean | null | undefined }) {
  return show ? <span className="ai-mark">AI 辅助</span> : null;
}
