import type { ReactNode } from 'react';
import { AlertCircle, Loader2, type LucideIcon } from 'lucide-react';

export function Card({
  children,
  className = '',
  padding = 'p-5',
}: {
  children: ReactNode;
  className?: string;
  padding?: string;
}) {
  return (
    <div
      className={`rounded-[10px] border border-[#E5EAE5] bg-white ${padding} ${className}`}
    >
      {children}
    </div>
  );
}

export function PageHeader({
  title,
  description,
  actions,
}: {
  title: string;
  description?: string;
  actions?: ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-[#202923] sm:text-2xl">
          {title}
        </h1>
        {description && (
          <p className="mt-1 text-sm text-[#758078]">{description}</p>
        )}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2.5">{actions}</div>}
    </div>
  );
}

export function LoadingState({ message = 'Loading records...' }: { message?: string }) {
  return (
    <div className="flex min-h-[240px] flex-col items-center justify-center gap-3 rounded-[10px] border border-[#E5EAE5] bg-white p-8 text-center">
      <Loader2 className="h-6 w-6 animate-spin text-[#174C3C]" />
      <p className="text-sm font-medium text-[#758078]">{message}</p>
    </div>
  );
}

export function ErrorBanner({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div
      role="alert"
      className="flex flex-col gap-3 rounded-[10px] border border-[#F1C9C9] bg-[#FBECEC] px-4 py-3 text-sm text-[#8F2F2F] sm:flex-row sm:items-center sm:justify-between"
    >
      <div className="flex items-start gap-2.5">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#C94C4C]" />
        <span>{message}</span>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="shrink-0 rounded-md border border-[#E6B3B3] bg-white px-3 py-1.5 text-xs font-medium text-[#8F2F2F] transition hover:bg-[#FDF5F5]"
        >
          Retry
        </button>
      )}
    </div>
  );
}

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
}: {
  icon: LucideIcon;
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-[10px] border border-[#E5EAE5] bg-white px-6 py-12 text-center">
      <div className="mb-3 flex h-11 w-11 items-center justify-center rounded-lg border border-[#E5EAE5] bg-[#F7F8F5] text-[#174C3C]">
        <Icon className="h-5 w-5" />
      </div>
      <h3 className="text-sm font-semibold text-[#202923]">{title}</h3>
      <p className="mt-1 max-w-md text-sm text-[#758078]">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function PaginationControls({
  page,
  totalCount,
  pageSize = 20,
  hasNext,
  hasPrev,
  onPageChange,
}: {
  page: number;
  totalCount: number;
  pageSize?: number;
  hasNext: boolean;
  hasPrev: boolean;
  onPageChange: (nextPage: number) => void;
}) {
  const totalPages = Math.max(1, Math.ceil(totalCount / pageSize));
  if (totalCount === 0) return null;

  return (
    <div className="mt-4 flex flex-col items-center justify-between gap-3 border-t border-[#E5EAE5] pt-4 text-xs text-[#758078] sm:flex-row">
      <span>
        Showing page <strong className="text-[#202923]">{page}</strong> of{' '}
        <strong className="text-[#202923]">{totalPages}</strong> ({totalCount} total)
      </span>
      <div className="flex items-center gap-2">
        <button
          type="button"
          disabled={!hasPrev}
          onClick={() => onPageChange(page - 1)}
          className="rounded-md border border-[#E5EAE5] bg-white px-3 py-1.5 font-medium text-[#202923] transition hover:bg-[#F7F8F5] disabled:cursor-not-allowed disabled:opacity-45"
        >
          Previous
        </button>
        <button
          type="button"
          disabled={!hasNext}
          onClick={() => onPageChange(page + 1)}
          className="rounded-md border border-[#E5EAE5] bg-white px-3 py-1.5 font-medium text-[#202923] transition hover:bg-[#F7F8F5] disabled:cursor-not-allowed disabled:opacity-45"
        >
          Next
        </button>
      </div>
    </div>
  );
}
