import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { CheckCircle2, Loader2, Send } from 'lucide-react';
import { useAppAuth } from '../contexts/AuthContext';
import { Card, ErrorBanner, PageHeader } from '../components/ui/States';
import { StatusBadge } from '../components/ui/Badge';
import { formatEnumLabel } from '../lib/format';
import type {
  CaseListItem,
  ComplaintCategoriesResponse,
  ComplaintItem,
} from '../types/api';

export function SubmitComplaintPage() {
  const { api } = useAppAuth();
  const [categories, setCategories] = useState<ComplaintCategoriesResponse | null>(null);
  const [cases, setCases] = useState<CaseListItem[]>([]);

  const [subject, setSubject] = useState('');
  const [description, setDescription] = useState('');
  const [userCategory, setUserCategory] = useState('');
  const [linkedCaseId, setLinkedCaseId] = useState('');

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<ComplaintItem | null>(null);

  useEffect(() => {
    Promise.all([api.getComplaintCategories(), api.listCases({ page: 1 })])
      .then(([cats, casesRes]) => {
        setCategories(cats);
        setCases(casesRes.results);
      })
      .catch(() => {});
  }, [api]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const res = await api.createComplaint({
        subject: subject.trim(),
        description: description.trim(),
        user_selected_category: userCategory || null,
        case: linkedCaseId || null,
      });
      setCreated(res);
      setSubject('');
      setDescription('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to submit complaint.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Submit Complaint or Service Request"
        description="File a grievance regarding verification delays, OCR extraction errors, or boundary discrepancies. Tickets are automatically triaged."
      />

      {error && <ErrorBanner message={error} />}

      {created ? (
        <Card>
          <div className="flex items-start gap-3">
            <CheckCircle2 className="mt-0.5 h-5 w-5 text-[#24845A]" />
            <div className="space-y-2">
              <h2 className="text-base font-semibold text-[#202923]">
                Ticket {created.ticket_no} Submitted
              </h2>
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge status={created.status} />
                <StatusBadge status={created.ai_priority} />
                <span className="rounded bg-[#E8EFE9] px-2 py-0.5 text-xs font-medium text-[#174C3C]">
                  Triaged: {formatEnumLabel(created.final_category)}
                </span>
              </div>
              {created.ai_reason && (
                <p className="text-xs text-[#4E5A52]">
                  <strong>Triage Note ({Math.round(created.ai_confidence * 100)}%):</strong>{' '}
                  {created.ai_reason}
                </p>
              )}
              <div className="pt-2 flex gap-3">
                <Link
                  to="/complaints"
                  className="rounded-lg bg-[#174C3C] px-4 py-2 text-xs font-medium text-white hover:bg-[#103B2E]"
                >
                  View All Complaints
                </Link>
                <button
                  type="button"
                  onClick={() => setCreated(null)}
                  className="rounded-lg border border-[#E5EAE5] px-4 py-2 text-xs font-medium text-[#202923]"
                >
                  Submit Another
                </button>
              </div>
            </div>
          </div>
        </Card>
      ) : (
        <Card className="max-w-2xl">
          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="mb-1 block text-xs font-medium text-[#202923]">
                Subject *
              </label>
              <input
                required
                maxLength={200}
                value={subject}
                onChange={(e) => setSubject(e.target.value)}
                placeholder="Brief summary of the issue"
                className="w-full rounded-lg border border-[#E5EAE5] px-3 py-2 text-sm focus:border-[#174C3C] focus:outline-none"
              />
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-medium text-[#202923]">
                  Category (optional — AI auto-tags)
                </label>
                <select
                  value={userCategory}
                  onChange={(e) => setUserCategory(e.target.value)}
                  className="w-full rounded-lg border border-[#E5EAE5] bg-white px-3 py-2 text-sm focus:border-[#174C3C] focus:outline-none"
                >
                  <option value="">Auto-detect via AI Triage</option>
                  {categories?.complaint_categories.map((c) => (
                    <option key={c.value} value={c.value}>
                      {c.label}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-[#202923]">
                  Related Land Record Case (optional)
                </label>
                <select
                  value={linkedCaseId}
                  onChange={(e) => setLinkedCaseId(e.target.value)}
                  className="w-full rounded-lg border border-[#E5EAE5] bg-white px-3 py-2 text-sm focus:border-[#174C3C] focus:outline-none"
                >
                  <option value="">None</option>
                  {cases.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.reference_no} — Survey {c.claimed_survey_number}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-[#202923]">
                Description *
              </label>
              <textarea
                required
                rows={5}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Describe the discrepancy, delay, or technical issue in detail..."
                className="w-full rounded-lg border border-[#E5EAE5] px-3 py-2 text-sm focus:border-[#174C3C] focus:outline-none"
              />
            </div>

            <div className="flex justify-end">
              <button
                type="submit"
                disabled={submitting}
                className="inline-flex items-center gap-2 rounded-lg bg-[#174C3C] px-5 py-2.5 text-sm font-medium text-white transition hover:bg-[#103B2E] disabled:opacity-50"
              >
                {submitting ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Send className="h-4 w-4" />
                )}
                {submitting ? 'Submitting...' : 'Submit Complaint'}
              </button>
            </div>
          </form>
        </Card>
      )}
    </div>
  );
}
