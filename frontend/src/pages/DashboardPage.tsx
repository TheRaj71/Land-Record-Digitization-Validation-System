import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  FileText,
  Landmark,
  MessageSquareWarning,
  Sparkles,
  UploadCloud,
} from 'lucide-react';
import { useAppAuth } from '../contexts/AuthContext';
import { Card, EmptyState, ErrorBanner, LoadingState, PageHeader } from '../components/ui/States';
import { RecommendationBadge, StatusBadge } from '../components/ui/Badge';
import { formatDate, formatDuration, formatEnumLabel } from '../lib/format';
import type {
  AdminStatsPayload,
  CaseListItem,
  ComplaintItem,
  LandParcelItem,
} from '../types/api';

export function DashboardPage() {
  const { api, profile, isAdmin } = useAppAuth();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [stats, setStats] = useState<AdminStatsPayload | null>(null);
  const [cases, setCases] = useState<CaseListItem[]>([]);
  const [totalCases, setTotalCases] = useState(0);
  const [complaints, setComplaints] = useState<ComplaintItem[]>([]);
  const [parcels, setParcels] = useState<LandParcelItem[]>([]);
  const [queueCases, setQueueCases] = useState<CaseListItem[]>([]);

  const loadDashboard = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [casesRes, complaintsRes, parcelsRes] = await Promise.all([
        api.listCases({ page: 1 }),
        api.listComplaints({ page: 1 }),
        api.listParcels({ page: 1 }),
      ]);
      setCases(casesRes.results);
      setTotalCases(casesRes.count);
      setComplaints(complaintsRes.results);
      setParcels(parcelsRes.results);

      if (isAdmin) {
        const [statsRes, queueRes] = await Promise.all([
          api.getAdminStats(),
          api.getAdminQueue({ sort: 'score', page: 1 }),
        ]);
        setStats(statsRes);
        setQueueCases(queueRes.results);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load dashboard data.');
    } finally {
      setLoading(false);
    }
  }, [api, isAdmin]);

  useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  if (loading) {
    return <LoadingState message="Loading institutional dashboard..." />;
  }

  if (error) {
    return <ErrorBanner message={error} onRetry={loadDashboard} />;
  }

  // Real metrics derived strictly from backend responses
  const awaitingVerification = isAdmin && stats
    ? (stats.counts_by_status.AI_REVIEWED || 0) +
      (stats.counts_by_status.UNDER_REVIEW || 0) +
      (stats.counts_by_status.SUBMITTED || 0) +
      (stats.counts_by_status.PROCESSING || 0)
    : cases.filter((c) =>
        ['SUBMITTED', 'PROCESSING', 'AI_REVIEWED', 'UNDER_REVIEW'].includes(c.status),
      ).length;

  const approvedCount = isAdmin && stats
    ? stats.counts_by_status.APPROVED || 0
    : cases.filter((c) => c.status === 'APPROVED').length;

  const attentionCount = isAdmin && stats
    ? (stats.counts_by_status.NEEDS_INFO || 0) +
      (stats.counts_by_status.FAILED || 0) +
      (stats.complaints?.open || 0)
    : cases.filter((c) => ['NEEDS_INFO', 'FAILED'].includes(c.status)).length;

  const totalDocsInLoadedCases = cases.reduce((sum, c) => sum + (c.document_count || 0), 0);

  const statusEntries = isAdmin && stats
    ? Object.entries(stats.counts_by_status).filter(([, count]) => count > 0)
    : [];

  const complaintCategoryEntries = isAdmin && stats
    ? Object.entries(stats.complaints.by_category).filter(([, count]) => count > 0)
    : [];

  const displayName = profile?.full_name || profile?.email?.split('@')[0] || 'User';

  return (
    <div className="space-y-6">
      <PageHeader
        title={`Welcome back, ${displayName}`}
        description={
          isAdmin
            ? 'Verification officer overview of land-record applications, AI pipeline metrics, and citizen grievances.'
            : 'Track your land-record verification applications, uploaded documents, and service requests.'
        }
        actions={
          <>
            <Link
              to="/upload"
              className="inline-flex items-center gap-2 rounded-lg bg-[#174C3C] px-4 py-2 text-sm font-medium text-white transition hover:bg-[#103B2E]"
            >
              <UploadCloud className="h-4 w-4" />
              Upload Document
            </Link>
            {isAdmin ? (
              <Link
                to="/queue"
                className="inline-flex items-center gap-2 rounded-lg border border-[#E5EAE5] bg-white px-4 py-2 text-sm font-medium text-[#202923] transition hover:bg-[#F7F8F5]"
              >
                <ClipboardCheck className="h-4 w-4 text-[#174C3C]" />
                Verification Queue
              </Link>
            ) : (
              <Link
                to="/complaints/new"
                className="inline-flex items-center gap-2 rounded-lg border border-[#E5EAE5] bg-white px-4 py-2 text-sm font-medium text-[#202923] transition hover:bg-[#F7F8F5]"
              >
                <MessageSquareWarning className="h-4 w-4 text-[#174C3C]" />
                Submit Complaint
              </Link>
            )}
          </>
        }
      />

      {/* Restrained 4-card summary row */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card>
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium uppercase tracking-wider text-[#758078]">
              {isAdmin ? 'Total Cases' : 'My Applications'}
            </span>
            <FileText className="h-4 w-4 text-[#174C3C]" />
          </div>
          <div className="mt-2 text-2xl font-semibold text-[#202923]">
            {isAdmin && stats ? stats.total_cases : totalCases}
          </div>
          <p className="mt-1 text-xs text-[#758078]">
            {totalDocsInLoadedCases} document{totalDocsInLoadedCases === 1 ? '' : 's'} across recent cases
          </p>
        </Card>

        <Card>
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium uppercase tracking-wider text-[#758078]">
              Awaiting Verification
            </span>
            <Clock className="h-4 w-4 text-[#D99A36]" />
          </div>
          <div className="mt-2 text-2xl font-semibold text-[#202923]">
            {awaitingVerification}
          </div>
          <p className="mt-1 text-xs text-[#758078]">
            {isAdmin ? `${queueCases.length} currently in review queue` : 'In AI or officer review'}
          </p>
        </Card>

        <Card>
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium uppercase tracking-wider text-[#758078]">
              Verified &amp; Approved
            </span>
            <CheckCircle2 className="h-4 w-4 text-[#24845A]" />
          </div>
          <div className="mt-2 text-2xl font-semibold text-[#202923]">
            {approvedCount}
          </div>
          <p className="mt-1 text-xs text-[#758078]">
            {isAdmin && stats
              ? `${stats.verified_parcels_count} verified land parcels`
              : `${parcels.length} verified parcel${parcels.length === 1 ? '' : 's'} linked`}
          </p>
        </Card>

        <Card>
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium uppercase tracking-wider text-[#758078]">
              Requires Attention
            </span>
            <AlertTriangle className="h-4 w-4 text-[#C94C4C]" />
          </div>
          <div className="mt-2 text-2xl font-semibold text-[#202923]">
            {attentionCount}
          </div>
          <p className="mt-1 text-xs text-[#758078]">
            {isAdmin && stats
              ? `${stats.complaints.open} open complaints · ${stats.admin_requests_open} admin requests`
              : 'Needs info or failed processing'}
          </p>
        </Card>
      </div>

      {/* Admin analytics distributions from real backend /api/admin/stats/ */}
      {isAdmin && stats && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <Card className="lg:col-span-2">
            <div className="mb-4 flex items-center justify-between">
              <div>
                <h2 className="text-sm font-semibold text-[#202923]">
                  Case Verification Distribution
                </h2>
                <p className="text-xs text-[#758078]">
                  Live status breakdown across all {stats.total_cases} cases
                </p>
              </div>
              {stats.average_ai_score !== null && (
                <div className="text-right">
                  <div className="text-xs text-[#758078]">Avg AI Confidence</div>
                  <div className="text-sm font-semibold text-[#174C3C]">
                    {stats.average_ai_score}%
                  </div>
                </div>
              )}
            </div>

            {statusEntries.length === 0 ? (
              <p className="py-6 text-center text-sm text-[#758078]">
                No case status data recorded yet.
              </p>
            ) : (
              <div className="space-y-3">
                {statusEntries.map(([statusKey, count]) => {
                  const pct =
                    stats.total_cases > 0 ? Math.round((count / stats.total_cases) * 100) : 0;
                  return (
                    <div key={statusKey} className="space-y-1">
                      <div className="flex items-center justify-between text-xs">
                        <span className="font-medium text-[#202923]">
                          {formatEnumLabel(statusKey)}
                        </span>
                        <span className="text-[#758078]">
                          {count} ({pct}%)
                        </span>
                      </div>
                      <div className="h-2 w-full overflow-hidden rounded-full bg-[#F2F4F2]">
                        <div
                          className="h-full rounded-full bg-[#174C3C] transition-all"
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            <div className="mt-5 grid grid-cols-3 gap-3 border-t border-[#E5EAE5] pt-4 text-xs">
              <div>
                <div className="text-[#758078]">Officer–AI Agreement</div>
                <div className="mt-0.5 font-semibold text-[#202923]">
                  {stats.admin_ai_agreement_percent !== null
                    ? `${stats.admin_ai_agreement_percent}%`
                    : '—'}
                </div>
              </div>
              <div>
                <div className="text-[#758078]">Avg AI Latency</div>
                <div className="mt-0.5 font-semibold text-[#202923]">
                  {stats.average_ai_latency_ms !== null
                    ? `${Math.round(stats.average_ai_latency_ms)} ms`
                    : '—'}
                </div>
              </div>
              <div>
                <div className="text-[#758078]">Avg Turnaround</div>
                <div className="mt-0.5 font-semibold text-[#202923]">
                  {formatDuration(stats.average_turnaround_seconds)}
                </div>
              </div>
            </div>
          </Card>

          <Card>
            <h2 className="text-sm font-semibold text-[#202923]">
              Complaint Categories
            </h2>
            <p className="mb-4 text-xs text-[#758078]">
              {stats.complaints.total} total · {stats.complaints.open} open
            </p>

            {complaintCategoryEntries.length === 0 ? (
              <div className="py-8 text-center text-xs text-[#758078]">
                No complaints have been filed yet.
              </div>
            ) : (
              <div className="space-y-2.5">
                {complaintCategoryEntries.map(([cat, count]) => (
                  <div
                    key={cat}
                    className="flex items-center justify-between rounded-lg border border-[#E5EAE5] bg-[#F7F8F5] px-3 py-2 text-xs"
                  >
                    <span className="truncate font-medium text-[#202923]">
                      {formatEnumLabel(cat)}
                    </span>
                    <span className="ml-2 rounded bg-white px-2 py-0.5 font-semibold text-[#174C3C]">
                      {count}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      )}

      {/* Recent Cases & Recent Complaints */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2" padding="p-0">
          <div className="flex items-center justify-between border-b border-[#E5EAE5] px-5 py-4">
            <div>
              <h2 className="text-sm font-semibold text-[#202923]">
                Recent Land Record Cases
              </h2>
              <p className="text-xs text-[#758078]">
                Latest submissions and verification progress
              </p>
            </div>
            <Link
              to="/documents"
              className="inline-flex items-center gap-1 text-xs font-medium text-[#174C3C] hover:underline"
            >
              View all <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>

          {cases.length === 0 ? (
            <div className="p-6">
              <EmptyState
                icon={FileText}
                title="No land record cases yet"
                description="Upload your first land deed, Record of Rights, or encumbrance certificate to begin verification."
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
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-[#E5EAE5] bg-[#F7F8F5] text-xs font-medium text-[#758078]">
                  <tr>
                    <th className="px-5 py-3">Reference</th>
                    <th className="px-4 py-3">Survey / Owner</th>
                    <th className="px-4 py-3">Status</th>
                    {isAdmin && <th className="px-4 py-3">AI Assessment</th>}
                    <th className="px-5 py-3 text-right">Updated</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E5EAE5]">
                  {cases.slice(0, 6).map((c) => (
                    <tr key={c.id} className="transition hover:bg-[#F7F8F5]/60">
                      <td className="px-5 py-3">
                        <Link
                          to={`/cases/${c.id}`}
                          className="font-medium text-[#174C3C] hover:underline"
                        >
                          {c.reference_no}
                        </Link>
                        <div className="text-xs text-[#758078]">
                          {c.document_count} doc{c.document_count === 1 ? '' : 's'}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <div className="font-medium text-[#202923]">
                          Survey {c.claimed_survey_number}
                        </div>
                        <div className="text-xs text-[#758078]">
                          {c.claimed_owner_name} · {c.claimed_village}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge status={c.status} />
                      </td>
                      {isAdmin && (
                        <td className="px-4 py-3">
                          <RecommendationBadge
                            recommendation={c.latest_recommendation}
                            score={c.latest_score}
                          />
                        </td>
                      )}
                      <td className="px-5 py-3 text-right text-xs text-[#758078]">
                        {formatDate(c.submitted_at || c.created_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        {/* Recent Complaints + Quick Links */}
        <div className="space-y-6">
          <Card padding="p-0">
            <div className="flex items-center justify-between border-b border-[#E5EAE5] px-5 py-4">
              <h2 className="text-sm font-semibold text-[#202923]">
                Recent Complaints
              </h2>
              <Link
                to="/complaints"
                className="text-xs font-medium text-[#174C3C] hover:underline"
              >
                View all
              </Link>
            </div>
            {complaints.length === 0 ? (
              <div className="px-5 py-8 text-center text-xs text-[#758078]">
                No complaints or service requests recorded.
              </div>
            ) : (
              <ul className="divide-y divide-[#E5EAE5]">
                {complaints.slice(0, 4).map((cmp) => (
                  <li key={cmp.id} className="px-5 py-3.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-[#202923]">
                        {cmp.ticket_no}
                      </span>
                      <StatusBadge status={cmp.status} />
                    </div>
                    <p className="mt-1 truncate text-xs font-medium text-[#202923]">
                      {cmp.subject}
                    </p>
                    <p className="mt-0.5 text-[11px] text-[#758078]">
                      {formatEnumLabel(cmp.final_category)} · {formatDate(cmp.created_at)}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card>
            <h2 className="mb-3 text-sm font-semibold text-[#202923]">
              Quick Actions
            </h2>
            <div className="space-y-2">
              <Link
                to="/upload"
                className="flex items-center justify-between rounded-lg border border-[#E5EAE5] px-3.5 py-2.5 text-xs font-medium text-[#202923] transition hover:border-[#174C3C] hover:bg-[#E8EFE9]/40"
              >
                <span className="flex items-center gap-2">
                  <UploadCloud className="h-4 w-4 text-[#174C3C]" />
                  New Land Record Upload
                </span>
                <ArrowRight className="h-3.5 w-3.5 text-[#758078]" />
              </Link>
              <Link
                to="/ai-assistant"
                className="flex items-center justify-between rounded-lg border border-[#E5EAE5] px-3.5 py-2.5 text-xs font-medium text-[#202923] transition hover:border-[#174C3C] hover:bg-[#E8EFE9]/40"
              >
                <span className="flex items-center gap-2">
                  <Sparkles className="h-4 w-4 text-[#174C3C]" />
                  Review AI Explanations
                </span>
                <ArrowRight className="h-3.5 w-3.5 text-[#758078]" />
              </Link>
              <Link
                to="/parcels"
                className="flex items-center justify-between rounded-lg border border-[#E5EAE5] px-3.5 py-2.5 text-xs font-medium text-[#202923] transition hover:border-[#174C3C] hover:bg-[#E8EFE9]/40"
              >
                <span className="flex items-center gap-2">
                  <Landmark className="h-4 w-4 text-[#174C3C]" />
                  Verified Land Parcels
                </span>
                <ArrowRight className="h-3.5 w-3.5 text-[#758078]" />
              </Link>
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}
