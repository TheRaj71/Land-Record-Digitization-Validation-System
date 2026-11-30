import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ExternalLink, RefreshCw, RotateCcw, ScanText } from 'lucide-react';
import { useAppAuth } from '../contexts/AuthContext';
import {
  Card,
  EmptyState,
  ErrorBanner,
  LoadingState,
  PageHeader,
  PaginationControls,
} from '../components/ui/States';
import { StatusBadge } from '../components/ui/Badge';
import { formatDateTime, formatDocType, formatEnumLabel } from '../lib/format';
import type { CaseDetail } from '../types/api';

export function OcrProcessingPage() {
  const { api, isAdmin } = useAppAuth();
  const [page, setPage] = useState(1);
  const [statusFilter, setStatusFilter] = useState('');
  const [cases, setCases] = useState<CaseDetail[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [hasNext, setHasNext] = useState(false);
  const [hasPrev, setHasPrev] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [rerunningId, setRerunningId] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.listCases({
        page,
        status: statusFilter || undefined,
      });
      setTotalCount(res.count);
      setHasNext(Boolean(res.next));
      setHasPrev(Boolean(res.previous));

      const details = await Promise.all(res.results.map((c) => api.getCase(c.id)));
      setCases(details);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load OCR processing status.');
    } finally {
      setLoading(false);
    }
  }, [api, page, statusFilter]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleRerunOcr = async (caseId: string) => {
    setRerunningId(caseId);
    try {
      await api.rerunCasePipeline(caseId, 'OCR');
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to re-run OCR pipeline.');
    } finally {
      setRerunningId(null);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="OCR & Document Processing"
        description="Monitor Sarvam Document AI OCR extraction, page counts, detected languages, and pipeline stages."
        actions={
          <div className="flex items-center gap-2">
            <select
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(1);
              }}
              aria-label="Filter by case status"
              className="rounded-lg border border-[#E5EAE5] bg-white px-3 py-2 text-sm text-[#202923] focus:border-[#174C3C] focus:outline-none"
            >
              <option value="">All Cases</option>
              <option value="PROCESSING">Processing</option>
              <option value="SUBMITTED">Submitted</option>
              <option value="AI_REVIEWED">AI Reviewed</option>
              <option value="FAILED">Failed</option>
            </select>
            <button
              type="button"
              onClick={() => void loadData()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[#E5EAE5] bg-white px-3 py-2 text-sm font-medium text-[#202923] hover:bg-[#F7F8F5]"
            >
              <RefreshCw className="h-4 w-4 text-[#174C3C]" />
              Refresh
            </button>
          </div>
        }
      />

      {error && <ErrorBanner message={error} onRetry={loadData} />}

      {loading ? (
        <LoadingState message="Loading OCR pipeline status..." />
      ) : cases.length === 0 ? (
        <EmptyState
          icon={ScanText}
          title="No cases in OCR processing"
          description="Submitted documents will appear here with live OCR page counts, language detection, and extraction status."
        />
      ) : (
        <div className="space-y-4">
          {cases.map((c) => (
            <Card key={c.id} padding="p-0">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#E5EAE5] bg-[#F7F8F5]/70 px-5 py-3.5">
                <div className="flex flex-wrap items-center gap-3">
                  <Link
                    to={`/cases/${c.id}`}
                    className="text-sm font-semibold text-[#174C3C] hover:underline"
                  >
                    {c.reference_no}
                  </Link>
                  <StatusBadge status={c.status} />
                  <span className="rounded border border-[#E5EAE5] bg-white px-2 py-0.5 text-xs font-medium text-[#4E5A52]">
                    Stage: {formatEnumLabel(c.pipeline_status)}
                  </span>
                </div>

                <div className="flex items-center gap-2">
                  <span className="text-xs text-[#758078]">
                    Survey {c.claimed_survey_number} · {c.claimed_owner_name}
                  </span>
                  {isAdmin && (
                    <button
                      type="button"
                      disabled={rerunningId === c.id}
                      onClick={() => void handleRerunOcr(c.id)}
                      className="inline-flex items-center gap-1 rounded-md border border-[#E5EAE5] bg-white px-2.5 py-1 text-xs font-medium text-[#202923] hover:bg-[#F7F8F5] disabled:opacity-50"
                    >
                      <RotateCcw className="h-3 w-3" />
                      Re-run OCR
                    </button>
                  )}
                  <Link
                    to={`/cases/${c.id}`}
                    className="inline-flex items-center gap-1 rounded-md bg-[#174C3C] px-2.5 py-1 text-xs font-medium text-white hover:bg-[#103B2E]"
                  >
                    Review <ExternalLink className="h-3 w-3" />
                  </Link>
                </div>
              </div>

              {c.documents.length === 0 ? (
                <div className="px-5 py-4 text-xs text-[#758078]">
                  No documents attached to this case yet.
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-[#E5EAE5] text-[#758078]">
                      <tr>
                        <th className="px-5 py-2.5 font-medium">File Name</th>
                        <th className="px-4 py-2.5 font-medium">User Type</th>
                        <th className="px-4 py-2.5 font-medium">AI Classified Type</th>
                        <th className="px-4 py-2.5 font-medium">Pages</th>
                        <th className="px-4 py-2.5 font-medium">Language</th>
                        <th className="px-4 py-2.5 font-medium">OCR Status</th>
                        <th className="px-5 py-2.5 text-right font-medium">Uploaded</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#E5EAE5]">
                      {c.documents.map((doc) => (
                        <tr key={doc.id}>
                          <td className="px-5 py-2.5 font-medium text-[#202923]">
                            {doc.file_name}
                          </td>
                          <td className="px-4 py-2.5 text-[#4E5A52]">
                            {formatDocType(doc.doc_type_user)}
                          </td>
                          <td className="px-4 py-2.5 text-[#202923]">
                            {formatDocType(doc.doc_type_ai)}
                          </td>
                          <td className="px-4 py-2.5 text-[#4E5A52]">
                            {doc.page_count || '—'}
                          </td>
                          <td className="px-4 py-2.5 uppercase text-[#4E5A52]">
                            {doc.language || '—'}
                          </td>
                          <td className="px-4 py-2.5">
                            <StatusBadge status={doc.ocr_status} />
                          </td>
                          <td className="px-5 py-2.5 text-right text-[#758078]">
                            {formatDateTime(doc.created_at)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          ))}

          <PaginationControls
            page={page}
            totalCount={totalCount}
            hasNext={hasNext}
            hasPrev={hasPrev}
            onPageChange={setPage}
          />
        </div>
      )}
    </div>
  );
}
