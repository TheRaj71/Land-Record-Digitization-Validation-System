import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ClipboardCheck, ExternalLink, Hand, Undo2 } from 'lucide-react';
import { useAppAuth } from '../contexts/AuthContext';
import {
  Card,
  EmptyState,
  ErrorBanner,
  LoadingState,
  PageHeader,
  PaginationControls,
} from '../components/ui/States';
import { RecommendationBadge, StatusBadge } from '../components/ui/Badge';
import { formatDate } from '../lib/format';
import type { CaseListItem } from '../types/api';

export function VerificationQueuePage() {
  const { api, isAdmin } = useAppAuth();
  const [sort, setSort] = useState<'score' | 'age'>('score');
  const [page, setPage] = useState(1);
  const [cases, setCases] = useState<CaseListItem[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [hasNext, setHasNext] = useState(false);
  const [hasPrev, setHasPrev] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const loadQueue = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = isAdmin
        ? await api.getAdminQueue({ sort, page })
        : await api.listCases({ page });
      setCases(res.results);
      setTotalCount(res.count);
      setHasNext(Boolean(res.next));
      setHasPrev(Boolean(res.previous));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load verification queue.');
    } finally {
      setLoading(false);
    }
  }, [api, isAdmin, page, sort]);

  useEffect(() => {
    void loadQueue();
  }, [loadQueue]);

  const handleClaim = async (caseId: string) => {
    setBusyId(caseId);
    try {
      await api.claimCase(caseId);
      await loadQueue();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to claim case.');
    } finally {
      setBusyId(null);
    }
  };

  const handleRelease = async (caseId: string) => {
    setBusyId(caseId);
    try {
      await api.releaseCase(caseId);
      await loadQueue();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to release case.');
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title={isAdmin ? 'Verification Queue' : 'Verification Tracker'}
        description={
          isAdmin
            ? 'Prioritized queue of AI-reviewed and under-review land record cases awaiting officer decision.'
            : 'Track the verification status of your submitted land record applications.'
        }
        actions={
          isAdmin ? (
            <select
              value={sort}
              onChange={(e) => {
                setSort(e.target.value as 'score' | 'age');
                setPage(1);
              }}
              aria-label="Sort verification queue"
              className="rounded-lg border border-[#E5EAE5] bg-white px-3 py-2 text-sm text-[#202923] focus:border-[#174C3C] focus:outline-none"
            >
              <option value="score">Sort: Lowest AI Confidence First</option>
              <option value="age">Sort: Oldest Submitted First</option>
            </select>
          ) : undefined
        }
      />

      {error && <ErrorBanner message={error} onRetry={loadQueue} />}

      {loading ? (
        <LoadingState message="Loading verification queue..." />
      ) : cases.length === 0 ? (
        <EmptyState
          icon={ClipboardCheck}
          title="Verification queue is empty"
          description={
            isAdmin
              ? 'All AI-reviewed cases have been decided.'
              : 'You have no submitted cases awaiting verification.'
          }
        />
      ) : (
        <Card padding="p-0">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-[#E5EAE5] bg-[#F7F8F5] text-xs font-medium text-[#758078]">
                <tr>
                  <th className="px-5 py-3">Reference</th>
                  <th className="px-4 py-3">Survey / Location</th>
                  <th className="px-4 py-3">Claimed Owner</th>
                  <th className="px-4 py-3">Docs</th>
                  <th className="px-4 py-3">Status</th>
                  {isAdmin && <th className="px-4 py-3">AI Recommendation</th>}
                  <th className="px-4 py-3">Submitted</th>
                  <th className="px-5 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E5EAE5]">
                {cases.map((c) => (
                  <tr key={c.id} className="transition hover:bg-[#F7F8F5]/60">
                    <td className="px-5 py-3.5 font-medium">
                      <Link
                        to={`/cases/${c.id}`}
                        className="text-[#174C3C] hover:underline"
                      >
                        {c.reference_no}
                      </Link>
                    </td>
                    <td className="px-4 py-3.5">
                      <div className="font-medium text-[#202923]">
                        Survey {c.claimed_survey_number}
                      </div>
                      <div className="text-xs text-[#758078]">
                        {c.claimed_village}, {c.claimed_district}
                      </div>
                    </td>
                    <td className="px-4 py-3.5 text-[#202923]">{c.claimed_owner_name}</td>
                    <td className="px-4 py-3.5 text-xs text-[#758078]">
                      {c.document_count}
                    </td>
                    <td className="px-4 py-3.5">
                      <StatusBadge status={c.status} />
                    </td>
                    {isAdmin && (
                      <td className="px-4 py-3.5">
                        <RecommendationBadge
                          recommendation={c.latest_recommendation}
                          score={c.latest_score}
                        />
                      </td>
                    )}
                    <td className="px-4 py-3.5 text-xs text-[#758078]">
                      {formatDate(c.submitted_at || c.created_at)}
                    </td>
                    <td className="px-5 py-3.5">
                      <div className="flex items-center justify-end gap-2">
                        {isAdmin && c.status === 'AI_REVIEWED' && (
                          <button
                            type="button"
                            disabled={busyId === c.id}
                            onClick={() => void handleClaim(c.id)}
                            className="inline-flex items-center gap-1 rounded-md border border-[#CBDAD0] bg-[#E8EFE9] px-2.5 py-1 text-xs font-medium text-[#174C3C] hover:bg-[#DCE7DE] disabled:opacity-50"
                          >
                            <Hand className="h-3 w-3" />
                            Claim
                          </button>
                        )}
                        {isAdmin && c.status === 'UNDER_REVIEW' && (
                          <button
                            type="button"
                            disabled={busyId === c.id}
                            onClick={() => void handleRelease(c.id)}
                            className="inline-flex items-center gap-1 rounded-md border border-[#E5EAE5] bg-white px-2.5 py-1 text-xs font-medium text-[#4E5A52] hover:bg-[#F7F8F5] disabled:opacity-50"
                          >
                            <Undo2 className="h-3 w-3" />
                            Release
                          </button>
                        )}
                        <Link
                          to={`/cases/${c.id}`}
                          className="inline-flex items-center gap-1 rounded-md bg-[#174C3C] px-3 py-1 text-xs font-medium text-white hover:bg-[#103B2E]"
                        >
                          Review <ExternalLink className="h-3 w-3" />
                        </Link>
                      </div>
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
