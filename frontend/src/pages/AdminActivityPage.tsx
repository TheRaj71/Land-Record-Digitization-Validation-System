import { useCallback, useEffect, useState } from 'react';
import { Activity, Search } from 'lucide-react';
import { useAppAuth } from '../contexts/AuthContext';
import {
  Card,
  EmptyState,
  ErrorBanner,
  LoadingState,
  PageHeader,
  PaginationControls,
} from '../components/ui/States';
import { formatDateTime } from '../lib/format';
import type { AuditLogItem } from '../types/api';

export function AdminActivityPage() {
  const { api, isAdmin } = useAppAuth();
  const [page, setPage] = useState(1);
  const [actionFilter, setActionFilter] = useState('');
  const [entityTypeFilter, setEntityTypeFilter] = useState('');
  const [actorEmail, setActorEmail] = useState('');

  const [logs, setLogs] = useState<AuditLogItem[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [hasNext, setHasNext] = useState(false);
  const [hasPrev, setHasPrev] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadLogs = useCallback(async () => {
    if (!isAdmin) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.listAuditLogs({
        page,
        action: actionFilter.trim() || undefined,
        entity_type: entityTypeFilter.trim() || undefined,
        actor_email: actorEmail.trim() || undefined,
      });
      setLogs(res.results);
      setTotalCount(res.count);
      setHasNext(Boolean(res.next));
      setHasPrev(Boolean(res.previous));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load system audit logs.');
    } finally {
      setLoading(false);
    }
  }, [api, isAdmin, page, actionFilter, entityTypeFilter, actorEmail]);

  useEffect(() => {
    void loadLogs();
  }, [loadLogs]);

  if (!isAdmin) {
    return <ErrorBanner message="You do not have permission to view System Activity." />;
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="System Activity & Audit Trail"
        description="Immutable append-only log of document uploads, AI pipeline runs, field edits, and officer decisions."
      />

      <Card padding="p-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#758078]" />
            <input
              value={actorEmail}
              onChange={(e) => {
                setActorEmail(e.target.value);
                setPage(1);
              }}
              placeholder="Filter by actor email..."
              className="w-full rounded-lg border border-[#E5EAE5] bg-[#F7F8F5] py-2 pl-9 pr-3 text-sm focus:border-[#174C3C] focus:bg-white focus:outline-none"
            />
          </div>
          <input
            value={actionFilter}
            onChange={(e) => {
              setActionFilter(e.target.value);
              setPage(1);
            }}
            placeholder="Action (e.g. DOCUMENT_UPLOAD)"
            className="rounded-lg border border-[#E5EAE5] bg-white px-3 py-2 text-sm focus:border-[#174C3C] focus:outline-none"
          />
          <input
            value={entityTypeFilter}
            onChange={(e) => {
              setEntityTypeFilter(e.target.value);
              setPage(1);
            }}
            placeholder="Entity type (e.g. Case, Document)"
            className="rounded-lg border border-[#E5EAE5] bg-white px-3 py-2 text-sm focus:border-[#174C3C] focus:outline-none"
          />
        </div>
      </Card>

      {error && <ErrorBanner message={error} onRetry={loadLogs} />}

      {loading ? (
        <LoadingState message="Loading audit trail..." />
      ) : logs.length === 0 ? (
        <EmptyState
          icon={Activity}
          title="No audit events match your filters"
          description="System actions and officer reviews are recorded here automatically."
        />
      ) : (
        <Card padding="p-0">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[#E5EAE5] bg-[#F7F8F5] font-medium text-[#758078]">
                <tr>
                  <th className="px-5 py-3">Timestamp</th>
                  <th className="px-4 py-3">Action</th>
                  <th className="px-4 py-3">Actor</th>
                  <th className="px-4 py-3">Entity</th>
                  <th className="px-4 py-3">IP Address</th>
                  <th className="px-5 py-3">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E5EAE5]">
                {logs.map((log) => (
                  <tr key={log.id} className="hover:bg-[#F7F8F5]/60">
                    <td className="px-5 py-3 whitespace-nowrap text-[#758078]">
                      {formatDateTime(log.created_at)}
                    </td>
                    <td className="px-4 py-3 font-semibold text-[#174C3C]">
                      {log.action}
                    </td>
                    <td className="px-4 py-3 text-[#202923]">
                      {log.actor_email || 'System'}
                    </td>
                    <td className="px-4 py-3 text-[#4E5A52]">
                      {log.entity_type} ({log.entity_id.slice(0, 8)})
                    </td>
                    <td className="px-4 py-3 text-[#758078]">{log.ip || '—'}</td>
                    <td className="px-5 py-3 max-w-xs truncate font-mono text-[11px] text-[#4E5A52]">
                      {JSON.stringify(log.details)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="px-5 pb-4">
            <PaginationControls
              page={page}
              totalCount={totalCount}
              hasNext={hasNext}
              hasPrev={hasPrev}
              onPageChange={setPage}
            />
          </div>
        </Card>
      )}
    </div>
  );
}
