import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { MessageSquarePlus, MessageSquareWarning, Plus, Search } from 'lucide-react';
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
import { formatDateTime, formatEnumLabel } from '../lib/format';
import type {
  AdminRequestItem,
  ComplaintCategoriesResponse,
  ComplaintItem,
  ComplaintStatus,
} from '../types/api';

export function ComplaintsPage() {
  const { api, isAdmin } = useAppAuth();
  const [tab, setTab] = useState<'complaints' | 'admin-requests'>('complaints');

  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [categoryFilter, setCategoryFilter] = useState('');

  const [categories, setCategories] = useState<ComplaintCategoriesResponse | null>(null);
  const [complaints, setComplaints] = useState<ComplaintItem[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [hasNext, setHasNext] = useState(false);
  const [hasPrev, setHasPrev] = useState(false);

  const [adminRequests, setAdminRequests] = useState<AdminRequestItem[]>([]);
  const [reqTitle, setReqTitle] = useState('');
  const [reqMessage, setReqMessage] = useState('');
  const [reqType, setReqType] = useState('SECOND_OPINION');
  const [showNewReq, setShowNewReq] = useState(false);

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editStatus, setEditStatus] = useState<ComplaintStatus>('IN_PROGRESS');
  const [editResponse, setEditResponse] = useState('');

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [catsRes, cmpRes] = await Promise.all([
        api.getComplaintCategories(),
        api.listComplaints({
          page,
          status: statusFilter || undefined,
          category: categoryFilter || undefined,
          search: search.trim() || undefined,
        }),
      ]);
      setCategories(catsRes);
      setComplaints(cmpRes.results);
      setTotalCount(cmpRes.count);
      setHasNext(Boolean(cmpRes.next));
      setHasPrev(Boolean(cmpRes.previous));

      if (isAdmin) {
        const reqRes = await api.listAdminRequests({ page: 1 });
        setAdminRequests(reqRes.results);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load complaints.');
    } finally {
      setLoading(false);
    }
  }, [api, isAdmin, page, statusFilter, categoryFilter, search]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleUpdateComplaint = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingId) return;
    try {
      await api.updateAdminComplaint(editingId, {
        status: editStatus,
        admin_response: editResponse,
      });
      setEditingId(null);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update complaint.');
    }
  };

  const handleCreateAdminRequest = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.createAdminRequest({
        title: reqTitle.trim(),
        message: reqMessage.trim(),
        request_type: reqType,
      });
      setReqTitle('');
      setReqMessage('');
      setShowNewReq(false);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create admin request.');
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Complaints & Service Requests"
        description="Track citizen grievances, AI triage classifications, and official officer responses."
        actions={
          <div className="flex items-center gap-2">
            {isAdmin && tab === 'admin-requests' && (
              <button
                type="button"
                onClick={() => setShowNewReq((v) => !v)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-[#CBDAD0] bg-[#E8EFE9] px-3.5 py-2 text-sm font-medium text-[#174C3C]"
              >
                <Plus className="h-4 w-4" />
                New Officer Request
              </button>
            )}
            <Link
              to="/complaints/new"
              className="inline-flex items-center gap-2 rounded-lg bg-[#174C3C] px-4 py-2 text-sm font-medium text-white transition hover:bg-[#103B2E]"
            >
              <MessageSquarePlus className="h-4 w-4" />
              Submit Complaint
            </Link>
          </div>
        }
      />

      {isAdmin && (
        <div className="flex gap-2 border-b border-[#E5EAE5]">
          <button
            type="button"
            onClick={() => setTab('complaints')}
            className={`border-b-2 px-4 py-2 text-sm font-medium ${
              tab === 'complaints'
                ? 'border-[#174C3C] text-[#174C3C]'
                : 'border-transparent text-[#758078]'
            }`}
          >
            Citizen Complaints ({totalCount})
          </button>
          <button
            type="button"
            onClick={() => setTab('admin-requests')}
            className={`border-b-2 px-4 py-2 text-sm font-medium ${
              tab === 'admin-requests'
                ? 'border-[#174C3C] text-[#174C3C]'
                : 'border-transparent text-[#758078]'
            }`}
          >
            Inter-Officer Requests ({adminRequests.length})
          </button>
        </div>
      )}

      {error && <ErrorBanner message={error} onRetry={loadData} />}

      {tab === 'complaints' ? (
        <>
          <Card padding="p-4">
            <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
              <div className="relative">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#758078]" />
                <input
                  type="search"
                  value={search}
                  onChange={(e) => {
                    setSearch(e.target.value);
                    setPage(1);
                  }}
                  placeholder="Search ticket no. or subject..."
                  className="w-full rounded-lg border border-[#E5EAE5] bg-[#F7F8F5] py-2 pl-9 pr-3 text-sm focus:border-[#174C3C] focus:bg-white focus:outline-none"
                />
              </div>

              <select
                value={categoryFilter}
                onChange={(e) => {
                  setCategoryFilter(e.target.value);
                  setPage(1);
                }}
                className="rounded-lg border border-[#E5EAE5] bg-white px-3 py-2 text-sm"
              >
                <option value="">All Categories</option>
                {categories?.complaint_categories.map((c) => (
                  <option key={c.value} value={c.value}>
                    {c.label}
                  </option>
                ))}
              </select>

              <select
                value={statusFilter}
                onChange={(e) => {
                  setStatusFilter(e.target.value);
                  setPage(1);
                }}
                className="rounded-lg border border-[#E5EAE5] bg-white px-3 py-2 text-sm"
              >
                <option value="">All Statuses</option>
                <option value="OPEN">Open</option>
                <option value="IN_PROGRESS">In Progress</option>
                <option value="RESOLVED">Resolved</option>
                <option value="DISMISSED">Dismissed</option>
              </select>
            </div>
          </Card>

          {loading ? (
            <LoadingState message="Loading complaints..." />
          ) : complaints.length === 0 ? (
            <EmptyState
              icon={MessageSquareWarning}
              title="No complaints found"
              description="Submitted citizen grievances and service requests appear here."
              action={
                <Link
                  to="/complaints/new"
                  className="inline-flex items-center gap-2 rounded-lg bg-[#174C3C] px-4 py-2 text-xs font-medium text-white"
                >
                  Submit Complaint
                </Link>
              }
            />
          ) : (
            <div className="space-y-4">
              {complaints.map((cmp) => (
                <Card key={cmp.id}>
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-xs font-semibold text-[#174C3C]">
                          {cmp.ticket_no}
                        </span>
                        <StatusBadge status={cmp.status} />
                        <StatusBadge status={cmp.ai_priority} />
                        <span className="rounded bg-[#F7F8F5] px-2 py-0.5 text-xs font-medium text-[#4E5A52]">
                          {formatEnumLabel(cmp.final_category)}
                        </span>
                      </div>
                      <h3 className="mt-1.5 text-sm font-semibold text-[#202923]">
                        {cmp.subject}
                      </h3>
                      <p className="mt-1 text-xs leading-relaxed text-[#4E5A52]">
                        {cmp.description}
                      </p>
                    </div>
                    <div className="text-right text-xs text-[#758078]">
                      <div>{formatDateTime(cmp.created_at)}</div>
                      {isAdmin && <div className="mt-0.5">{cmp.user_email}</div>}
                    </div>
                  </div>

                  {cmp.ai_reason && (
                    <div className="mt-3 rounded-lg border border-[#E5EAE5] bg-[#F7F8F5] px-3 py-2 text-xs text-[#4E5A52]">
                      <strong>AI Triage ({Math.round(cmp.ai_confidence * 100)}%):</strong>{' '}
                      {cmp.ai_reason}
                    </div>
                  )}

                  {cmp.admin_response && (
                    <div className="mt-2.5 rounded-lg border border-[#C5E4D4] bg-[#E9F5EF] px-3 py-2 text-xs text-[#1D6D49]">
                      <strong>Officer Response:</strong> {cmp.admin_response}
                    </div>
                  )}

                  {isAdmin && (
                    <div className="mt-3 border-t border-[#E5EAE5] pt-3">
                      {editingId === cmp.id ? (
                        <form onSubmit={handleUpdateComplaint} className="space-y-2.5">
                          <div className="flex gap-2">
                            <select
                              value={editStatus}
                              onChange={(e) => setEditStatus(e.target.value as ComplaintStatus)}
                              className="rounded border border-[#E5EAE5] px-2.5 py-1.5 text-xs"
                            >
                              <option value="OPEN">Open</option>
                              <option value="IN_PROGRESS">In Progress</option>
                              <option value="RESOLVED">Resolved</option>
                              <option value="DISMISSED">Dismissed</option>
                            </select>
                            <input
                              value={editResponse}
                              onChange={(e) => setEditResponse(e.target.value)}
                              placeholder="Official officer response..."
                              className="flex-1 rounded border border-[#E5EAE5] px-2.5 py-1.5 text-xs"
                            />
                          </div>
                          <div className="flex justify-end gap-2">
                            <button
                              type="button"
                              onClick={() => setEditingId(null)}
                              className="rounded border border-[#E5EAE5] px-2.5 py-1 text-xs"
                            >
                              Cancel
                            </button>
                            <button
                              type="submit"
                              className="rounded bg-[#174C3C] px-3 py-1 text-xs font-medium text-white"
                            >
                              Save Response
                            </button>
                          </div>
                        </form>
                      ) : (
                        <button
                          type="button"
                          onClick={() => {
                            setEditingId(cmp.id);
                            setEditStatus(cmp.status);
                            setEditResponse(cmp.admin_response || '');
                          }}
                          className="text-xs font-medium text-[#174C3C] hover:underline"
                        >
                          Update Status / Add Response
                        </button>
                      )}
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
        </>
      ) : (
        <div className="space-y-4">
          {showNewReq && (
            <Card>
              <form onSubmit={handleCreateAdminRequest} className="space-y-3">
                <h3 className="text-sm font-semibold text-[#202923]">
                  New Inter-Officer Request
                </h3>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <input
                    required
                    value={reqTitle}
                    onChange={(e) => setReqTitle(e.target.value)}
                    placeholder="Request title"
                    className="rounded-lg border border-[#E5EAE5] px-3 py-2 text-sm"
                  />
                  <select
                    value={reqType}
                    onChange={(e) => setReqType(e.target.value)}
                    className="rounded-lg border border-[#E5EAE5] bg-white px-3 py-2 text-sm"
                  >
                    {categories?.admin_request_types.map((rt) => (
                      <option key={rt.value} value={rt.value}>
                        {rt.label}
                      </option>
                    ))}
                  </select>
                </div>
                <textarea
                  required
                  rows={2}
                  value={reqMessage}
                  onChange={(e) => setReqMessage(e.target.value)}
                  placeholder="Details for fellow verification officer..."
                  className="w-full rounded-lg border border-[#E5EAE5] px-3 py-2 text-sm"
                />
                <div className="flex justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => setShowNewReq(false)}
                    className="rounded-lg border border-[#E5EAE5] px-3 py-1.5 text-xs"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    className="rounded-lg bg-[#174C3C] px-4 py-1.5 text-xs font-medium text-white"
                  >
                    Send Request
                  </button>
                </div>
              </form>
            </Card>
          )}

          {adminRequests.length === 0 ? (
            <EmptyState
              icon={MessageSquareWarning}
              title="No inter-officer requests"
              description="Internal escalations and second-opinion requests appear here."
            />
          ) : (
            adminRequests.map((req) => (
              <Card key={req.id}>
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-semibold text-[#174C3C]">{req.request_no}</span>
                      <StatusBadge status={req.status} />
                      <StatusBadge status={req.priority} />
                    </div>
                    <h3 className="mt-1 text-sm font-semibold text-[#202923]">{req.title}</h3>
                    <p className="mt-1 text-xs text-[#4E5A52]">{req.message}</p>
                  </div>
                  <span className="text-xs text-[#758078]">{formatDateTime(req.created_at)}</span>
                </div>
              </Card>
            ))
          )}
        </div>
      )}
    </div>
  );
}
