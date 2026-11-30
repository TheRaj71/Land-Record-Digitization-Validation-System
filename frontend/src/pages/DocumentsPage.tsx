import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  Download,
  ExternalLink,
  Eye,
  FileText,
  FolderOpen,
  Play,
  Search,
  UploadCloud,
} from 'lucide-react';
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
import { formatBytes, formatDate, formatDocType } from '../lib/format';
import type { CaseDetail, DocType, DocumentItem } from '../types/api';

interface EnrichedDocument {
  doc: DocumentItem;
  caseDetail: CaseDetail;
}

const DOC_TYPES: Array<{ value: DocType; label: string }> = [
  { value: 'SALE_DEED', label: 'Sale Deed' },
  { value: 'RECORD_OF_RIGHTS', label: 'Record of Rights' },
  { value: 'ID_PROOF', label: 'ID Proof' },
  { value: 'ENCUMBRANCE_CERT', label: 'Encumbrance Certificate' },
  { value: 'SITE_MAP', label: 'Site Map' },
  { value: 'OTHER', label: 'Other' },
];

export function DocumentsPage() {
  const { api } = useAppAuth();
  const [searchParams, setSearchParams] = useSearchParams();

  const [page, setPage] = useState(1);
  const [search, setSearch] = useState(searchParams.get('search') || '');
  const [docTypeFilter, setDocTypeFilter] = useState('');
  const [ocrFilter, setOcrFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [sortBy, setSortBy] = useState<'newest' | 'oldest' | 'name' | 'size'>('newest');

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [items, setItems] = useState<EnrichedDocument[]>([]);
  const [totalCases, setTotalCases] = useState(0);
  const [hasNext, setHasNext] = useState(false);
  const [hasPrev, setHasPrev] = useState(false);
  const [submittingCaseId, setSubmittingCaseId] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);

  const loadDocuments = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const casesRes = await api.listCases({
        page,
        status: statusFilter || undefined,
        search: search.trim() || undefined,
      });
      setTotalCases(casesRes.count);
      setHasNext(Boolean(casesRes.next));
      setHasPrev(Boolean(casesRes.previous));

      const details = await Promise.all(
        casesRes.results.map((c) => api.getCase(c.id)),
      );

      const flattened: EnrichedDocument[] = [];
      for (const detail of details) {
        for (const doc of detail.documents) {
          flattened.push({ doc, caseDetail: detail });
        }
      }
      setItems(flattened);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load documents.');
    } finally {
      setLoading(false);
    }
  }, [api, page, search, statusFilter]);

  useEffect(() => {
    void loadDocuments();
  }, [loadDocuments]);

  const filteredItems = useMemo(() => {
    const list = items.filter(({ doc }) => {
      const effectiveType = doc.doc_type_final || doc.doc_type_ai || doc.doc_type_user || '';
      if (docTypeFilter && effectiveType !== docTypeFilter) return false;
      if (ocrFilter && doc.ocr_status !== ocrFilter) return false;
      return true;
    });

    return [...list].sort((a, b) => {
      if (sortBy === 'newest') {
        return new Date(b.doc.created_at).getTime() - new Date(a.doc.created_at).getTime();
      }
      if (sortBy === 'oldest') {
        return new Date(a.doc.created_at).getTime() - new Date(b.doc.created_at).getTime();
      }
      if (sortBy === 'name') {
        return a.doc.file_name.localeCompare(b.doc.file_name);
      }
      return b.doc.size_bytes - a.doc.size_bytes;
    });
  }, [items, docTypeFilter, ocrFilter, sortBy]);

  const handleOpenSignedUrl = async (docId: string, download = false) => {
    try {
      const { url } = await api.getDocumentSignedUrl(docId);
      if (download) {
        const a = document.createElement('a');
        a.href = url;
        a.target = '_blank';
        a.rel = 'noopener noreferrer';
        a.download = '';
        a.click();
      } else {
        window.open(url, '_blank', 'noopener,noreferrer');
      }
    } catch (err) {
      setActionMsg(err instanceof Error ? err.message : 'Unable to generate document URL.');
    }
  };

  const handleStartVerification = async (caseId: string) => {
    setSubmittingCaseId(caseId);
    setActionMsg(null);
    try {
      await api.submitCase(caseId);
      setActionMsg('Verification pipeline started for the selected case.');
      await loadDocuments();
    } catch (err) {
      setActionMsg(err instanceof Error ? err.message : 'Unable to start verification.');
    } finally {
      setSubmittingCaseId(null);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="All Documents"
        description="Search, filter, preview, and manage uploaded land-record documents across your cases."
        actions={
          <Link
            to="/upload"
            className="inline-flex items-center gap-2 rounded-lg bg-[#174C3C] px-4 py-2 text-sm font-medium text-white transition hover:bg-[#103B2E]"
          >
            <UploadCloud className="h-4 w-4" />
            Upload Document
          </Link>
        }
      />

      {actionMsg && (
        <div className="rounded-[10px] border border-[#CBDAD0] bg-[#E8EFE9] px-4 py-3 text-sm text-[#174C3C]">
          {actionMsg}
        </div>
      )}

      {/* Filters bar */}
      <Card padding="p-4">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-5">
          <div className="relative md:col-span-2">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#758078]" />
            <input
              type="search"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
                if (e.target.value) {
                  setSearchParams({ search: e.target.value });
                } else {
                  setSearchParams({});
                }
              }}
              placeholder="Search reference no., survey no., owner..."
              className="w-full rounded-lg border border-[#E5EAE5] bg-[#F7F8F5] py-2 pl-9 pr-3 text-sm text-[#202923] placeholder:text-[#758078] focus:border-[#174C3C] focus:bg-white focus:outline-none"
            />
          </div>

          <select
            value={docTypeFilter}
            onChange={(e) => setDocTypeFilter(e.target.value)}
            aria-label="Filter by document type"
            className="rounded-lg border border-[#E5EAE5] bg-white px-3 py-2 text-sm text-[#202923] focus:border-[#174C3C] focus:outline-none"
          >
            <option value="">All Document Types</option>
            {DOC_TYPES.map((dt) => (
              <option key={dt.value} value={dt.value}>
                {dt.label}
              </option>
            ))}
          </select>

          <select
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setPage(1);
            }}
            aria-label="Filter by verification status"
            className="rounded-lg border border-[#E5EAE5] bg-white px-3 py-2 text-sm text-[#202923] focus:border-[#174C3C] focus:outline-none"
          >
            <option value="">All Verification Statuses</option>
            <option value="DRAFT">Draft</option>
            <option value="SUBMITTED">Submitted</option>
            <option value="PROCESSING">Processing</option>
            <option value="AI_REVIEWED">AI Reviewed</option>
            <option value="UNDER_REVIEW">Under Review</option>
            <option value="NEEDS_INFO">Needs Info</option>
            <option value="APPROVED">Approved</option>
            <option value="REJECTED">Rejected</option>
          </select>

          <div className="flex gap-2">
            <select
              value={ocrFilter}
              onChange={(e) => setOcrFilter(e.target.value)}
              aria-label="Filter by OCR status"
              className="w-1/2 rounded-lg border border-[#E5EAE5] bg-white px-2.5 py-2 text-sm text-[#202923] focus:border-[#174C3C] focus:outline-none"
            >
              <option value="">OCR: All</option>
              <option value="PENDING">Pending</option>
              <option value="DONE">Done</option>
              <option value="FAILED">Failed</option>
            </select>
            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as typeof sortBy)}
              aria-label="Sort documents"
              className="w-1/2 rounded-lg border border-[#E5EAE5] bg-white px-2.5 py-2 text-sm text-[#202923] focus:border-[#174C3C] focus:outline-none"
            >
              <option value="newest">Newest</option>
              <option value="oldest">Oldest</option>
              <option value="name">Name</option>
              <option value="size">Size</option>
            </select>
          </div>
        </div>
      </Card>

      {error && <ErrorBanner message={error} onRetry={loadDocuments} />}

      {loading ? (
        <LoadingState message="Loading land documents..." />
      ) : filteredItems.length === 0 ? (
        <EmptyState
          icon={FolderOpen}
          title="No documents match your filters"
          description="Try clearing your search filters or upload a new land-record document."
          action={
            <Link
              to="/upload"
              className="inline-flex items-center gap-2 rounded-lg bg-[#174C3C] px-4 py-2 text-xs font-medium text-white hover:bg-[#103B2E]"
            >
              <UploadCloud className="h-3.5 w-3.5" />
              Upload Document
            </Link>
          }
        />
      ) : (
        <Card padding="p-0">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-[#E5EAE5] bg-[#F7F8F5] text-xs font-medium text-[#758078]">
                <tr>
                  <th className="px-5 py-3">Document</th>
                  <th className="px-4 py-3">Case / Survey</th>
                  <th className="px-4 py-3">Type</th>
                  <th className="px-4 py-3">Owner / Applicant</th>
                  <th className="px-4 py-3">Upload Date</th>
                  <th className="px-4 py-3">OCR</th>
                  <th className="px-4 py-3">Verification</th>
                  <th className="px-5 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E5EAE5]">
                {filteredItems.map(({ doc, caseDetail }) => {
                  const effectiveType =
                    doc.doc_type_final || doc.doc_type_ai || doc.doc_type_user;
                  const canStartVerification =
                    caseDetail.status === 'DRAFT' || caseDetail.status === 'NEEDS_INFO';
                  return (
                    <tr key={doc.id} className="transition hover:bg-[#F7F8F5]/60">
                      <td className="px-5 py-3.5">
                        <div className="flex items-center gap-2.5">
                          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-[#E5EAE5] bg-[#F7F8F5] text-[#174C3C]">
                            <FileText className="h-4 w-4" />
                          </div>
                          <div className="min-w-0">
                            <div className="max-w-[200px] truncate font-medium text-[#202923]">
                              {doc.file_name}
                            </div>
                            <div className="text-xs text-[#758078]">
                              {formatBytes(doc.size_bytes)} · {doc.id.slice(0, 8)}
                            </div>
                          </div>
                        </div>
                      </td>
                      <td className="px-4 py-3.5">
                        <Link
                          to={`/cases/${caseDetail.id}`}
                          className="font-medium text-[#174C3C] hover:underline"
                        >
                          {caseDetail.reference_no}
                        </Link>
                        <div className="text-xs text-[#758078]">
                          Survey {caseDetail.claimed_survey_number}
                        </div>
                      </td>
                      <td className="px-4 py-3.5 text-xs font-medium text-[#202923]">
                        {formatDocType(effectiveType)}
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="text-xs font-medium text-[#202923]">
                          {caseDetail.claimed_owner_name}
                        </div>
                        <div className="text-xs text-[#758078]">
                          {caseDetail.claimed_village}, {caseDetail.claimed_district}
                        </div>
                      </td>
                      <td className="px-4 py-3.5 text-xs text-[#758078]">
                        {formatDate(doc.created_at)}
                      </td>
                      <td className="px-4 py-3.5">
                        <StatusBadge status={doc.ocr_status} />
                      </td>
                      <td className="px-4 py-3.5">
                        <StatusBadge status={caseDetail.status} />
                      </td>
                      <td className="px-5 py-3.5">
                        <div className="flex items-center justify-end gap-1.5">
                          <button
                            type="button"
                            onClick={() => void handleOpenSignedUrl(doc.id, false)}
                            title="Preview document"
                            className="rounded-md border border-[#E5EAE5] bg-white p-1.5 text-[#4E5A52] transition hover:bg-[#F7F8F5] hover:text-[#174C3C]"
                          >
                            <Eye className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() => void handleOpenSignedUrl(doc.id, true)}
                            title="Download document"
                            className="rounded-md border border-[#E5EAE5] bg-white p-1.5 text-[#4E5A52] transition hover:bg-[#F7F8F5] hover:text-[#174C3C]"
                          >
                            <Download className="h-3.5 w-3.5" />
                          </button>
                          <Link
                            to={`/cases/${caseDetail.id}`}
                            title="Open verification details"
                            className="rounded-md border border-[#E5EAE5] bg-white p-1.5 text-[#4E5A52] transition hover:bg-[#F7F8F5] hover:text-[#174C3C]"
                          >
                            <ExternalLink className="h-3.5 w-3.5" />
                          </Link>
                          {canStartVerification && (
                            <button
                              type="button"
                              disabled={submittingCaseId === caseDetail.id}
                              onClick={() => void handleStartVerification(caseDetail.id)}
                              title="Start AI Verification"
                              className="inline-flex items-center gap-1 rounded-md bg-[#174C3C] px-2 py-1 text-xs font-medium text-white transition hover:bg-[#103B2E] disabled:opacity-50"
                            >
                              <Play className="h-3 w-3" />
                              Verify
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="px-5 pb-4">
            <PaginationControls
              page={page}
              totalCount={totalCases}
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
