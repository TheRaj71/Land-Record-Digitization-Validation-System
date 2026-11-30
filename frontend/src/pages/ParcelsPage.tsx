import { useCallback, useEffect, useState } from 'react';
import { Landmark, Search } from 'lucide-react';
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
import { formatDate, formatEnumLabel } from '../lib/format';
import type { LandParcelItem, OwnershipItem } from '../types/api';

export function ParcelsPage() {
  const { api } = useAppAuth();
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [parcels, setParcels] = useState<LandParcelItem[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [hasNext, setHasNext] = useState(false);
  const [hasPrev, setHasPrev] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [expandedParcelId, setExpandedParcelId] = useState<string | null>(null);
  const [timeline, setTimeline] = useState<OwnershipItem[]>([]);

  const loadParcels = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.listParcels({
        page,
        status: statusFilter || undefined,
        search: search.trim() || undefined,
      });
      setParcels(res.results);
      setTotalCount(res.count);
      setHasNext(Boolean(res.next));
      setHasPrev(Boolean(res.previous));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load verified parcels.');
    } finally {
      setLoading(false);
    }
  }, [api, page, search, statusFilter]);

  useEffect(() => {
    void loadParcels();
  }, [loadParcels]);

  const toggleTimeline = async (parcelId: string) => {
    if (expandedParcelId === parcelId) {
      setExpandedParcelId(null);
      return;
    }
    setExpandedParcelId(parcelId);
    try {
      const rows = await api.getParcelOwnership(parcelId);
      setTimeline(rows);
    } catch {
      setTimeline([]);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Verified Land Parcels"
        description="Official registry of approved land parcels and immutable ownership history."
      />

      <Card padding="p-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div className="relative sm:col-span-2">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#758078]" />
            <input
              type="search"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
              placeholder="Search survey number, village, district, owner..."
              className="w-full rounded-lg border border-[#E5EAE5] bg-[#F7F8F5] py-2 pl-9 pr-3 text-sm focus:border-[#174C3C] focus:bg-white focus:outline-none"
            />
          </div>
          <select
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border border-[#E5EAE5] bg-white px-3 py-2 text-sm"
          >
            <option value="">All Statuses</option>
            <option value="ACTIVE">Active</option>
            <option value="DISPUTED">Disputed</option>
            <option value="UNDER_TRANSFER">Under Transfer</option>
          </select>
        </div>
      </Card>

      {error && <ErrorBanner message={error} onRetry={loadParcels} />}

      {loading ? (
        <LoadingState message="Loading verified parcels..." />
      ) : parcels.length === 0 ? (
        <EmptyState
          icon={Landmark}
          title="No verified land parcels found"
          description="Approved land-record verification cases automatically create verified parcel entries here."
        />
      ) : (
        <div className="space-y-4">
          {parcels.map((p) => (
            <Card key={p.id}>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <h3 className="text-sm font-semibold text-[#202923]">
                      Survey {p.survey_number}
                      {p.sub_division ? `/${p.sub_division}` : ''}
                    </h3>
                    <StatusBadge status={p.status} />
                    <span className="rounded bg-[#F7F8F5] px-2 py-0.5 text-xs text-[#4E5A52]">
                      {formatEnumLabel(p.land_use)}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-[#758078]">
                    {p.village}, {p.tehsil}, {p.district}, {p.state}
                  </p>
                  <p className="mt-1 text-xs text-[#202923]">
                    <strong>Current Owner(s):</strong>{' '}
                    {p.current_owners.map((o) => `${o.owner_name} (${o.share_percent}%)`).join(', ') || '—'}
                  </p>
                </div>

                <div className="text-right text-xs">
                  <div className="font-medium text-[#202923]">
                    {p.area_original_text || (p.area_sqm ? `${p.area_sqm} sq.m` : '—')}
                  </div>
                  <button
                    type="button"
                    onClick={() => void toggleTimeline(p.id)}
                    className="mt-2 font-medium text-[#174C3C] hover:underline"
                  >
                    {expandedParcelId === p.id ? 'Hide Ownership History' : 'Ownership Timeline'}
                  </button>
                </div>
              </div>

              {expandedParcelId === p.id && (
                <div className="mt-4 border-t border-[#E5EAE5] pt-3">
                  <h4 className="mb-2 text-xs font-semibold text-[#758078]">
                    Immutable Ownership Timeline
                  </h4>
                  {timeline.length === 0 ? (
                    <p className="text-xs text-[#758078]">No ownership records found.</p>
                  ) : (
                    <ul className="space-y-2">
                      {timeline.map((row) => (
                        <li
                          key={row.id}
                          className="flex flex-wrap items-center justify-between rounded-lg border border-[#E5EAE5] bg-[#F7F8F5] px-3 py-2 text-xs"
                        >
                          <div>
                            <span className="font-semibold text-[#202923]">{row.owner_name}</span>{' '}
                            <span className="text-[#758078]">
                              ({row.share_percent}% · Case {row.source_case_reference})
                            </span>
                          </div>
                          <div className="flex items-center gap-2">
                            <span className="text-[#758078]">
                              {formatDate(row.start_date)} — {row.is_current ? 'Present' : formatDate(row.end_date)}
                            </span>
                            {row.is_current && <StatusBadge status="ACTIVE" />}
                          </div>
                        </li>
                      ))}
                    </ul>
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
    </div>
  );
}
