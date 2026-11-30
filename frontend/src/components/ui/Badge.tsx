import type { ReactNode } from 'react';
import { formatEnumLabel } from '../../lib/format';

type Tone = 'neutral' | 'success' | 'warning' | 'error' | 'primary';

const TONE_CLASSES: Record<Tone, string> = {
  neutral: 'bg-[#F2F4F2] text-[#4E5A52] border-[#E5EAE5]',
  success: 'bg-[#E9F5EF] text-[#1D6D49] border-[#C5E4D4]',
  warning: 'bg-[#FDF6E9] text-[#A46E17] border-[#F3DFB8]',
  error: 'bg-[#FBECEC] text-[#A93939] border-[#F1C9C9]',
  primary: 'bg-[#E8EFE9] text-[#174C3C] border-[#CBDAD0]',
};

export function Badge({
  children,
  tone = 'neutral',
  className = '',
}: {
  children: ReactNode;
  tone?: Tone;
  className?: string;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-xs font-medium whitespace-nowrap ${TONE_CLASSES[tone]} ${className}`}
    >
      {children}
    </span>
  );
}

export function StatusBadge({ status }: { status?: string | null }) {
  if (!status) return <Badge>—</Badge>;

  let tone: Tone = 'neutral';
  switch (status) {
    case 'APPROVED':
    case 'DONE':
    case 'RESOLVED':
    case 'COMPLETED':
    case 'ACTIVE':
    case 'CONFIRMED':
    case 'OK':
      tone = 'success';
      break;
    case 'PROCESSING':
    case 'SUBMITTED':
    case 'AI_REVIEWED':
    case 'UNDER_REVIEW':
    case 'IN_PROGRESS':
    case 'ACKNOWLEDGED':
    case 'UNDER_TRANSFER':
    case 'OCR':
    case 'CLASSIFY':
    case 'EXTRACT':
    case 'VALIDATE':
    case 'CROSSCHECK':
    case 'RISK':
    case 'DECIDE':
      tone = 'primary';
      break;
    case 'NEEDS_INFO':
    case 'PENDING':
    case 'OPEN':
    case 'EDITED':
    case 'CONFLICT':
    case 'HIGH':
    case 'MEDIUM':
      tone = 'warning';
      break;
    case 'REJECTED':
    case 'FAILED':
    case 'DISPUTED':
    case 'DISMISSED':
    case 'DECLINED':
    case 'MISSING':
    case 'URGENT':
    case 'CRITICAL':
      tone = 'error';
      break;
    default:
      tone = 'neutral';
  }

  return <Badge tone={tone}>{formatEnumLabel(status)}</Badge>;
}

export function RecommendationBadge({
  recommendation,
  score,
}: {
  recommendation?: string | null;
  score?: number | null;
}) {
  if (!recommendation) return <span className="text-xs text-[#758078]">—</span>;

  let tone: Tone = 'neutral';
  if (recommendation === 'RECOMMEND_APPROVE') tone = 'success';
  else if (recommendation === 'NEEDS_REVIEW') tone = 'warning';
  else if (recommendation === 'RECOMMEND_REJECT') tone = 'error';

  return (
    <Badge tone={tone}>
      <span>{formatEnumLabel(recommendation)}</span>
      {score !== null && score !== undefined && (
        <span className="font-semibold">({Math.round(score)}%)</span>
      )}
    </Badge>
  );
}
