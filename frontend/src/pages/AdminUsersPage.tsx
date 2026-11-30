import { useCallback, useEffect, useState } from 'react';
import { Shield, Users } from 'lucide-react';
import { useAppAuth } from '../contexts/AuthContext';
import {
  Card,
  EmptyState,
  ErrorBanner,
  LoadingState,
  PageHeader,
  PaginationControls,
} from '../components/ui/States';
import { Badge } from '../components/ui/Badge';
import { formatDate } from '../lib/format';
import type { UserProfile, UserRole } from '../types/api';

export function AdminUsersPage() {
  const { api, isAdmin } = useAppAuth();
  const [page, setPage] = useState(1);
  const [users, setUsers] = useState<UserProfile[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [hasNext, setHasNext] = useState(false);
  const [hasPrev, setHasPrev] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const loadUsers = useCallback(async () => {
    if (!isAdmin) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.listAdminUsers({ page });
      setUsers(res.results);
      setTotalCount(res.count);
      setHasNext(Boolean(res.next));
      setHasPrev(Boolean(res.previous));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load users.');
    } finally {
      setLoading(false);
    }
  }, [api, isAdmin, page]);

  useEffect(() => {
    void loadUsers();
  }, [loadUsers]);

  if (!isAdmin) {
    return <ErrorBanner message="You do not have permission to view User Management." />;
  }

  const handleRoleChange = async (userId: string, role: UserRole) => {
    setBusyId(userId);
    setError(null);
    try {
      await api.updateUserRole(userId, role);
      await loadUsers();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to update user role.');
    } finally {
      setBusyId(null);
    }
  };

  const handleActiveToggle = async (userId: string, isActive: boolean) => {
    setBusyId(userId);
    setError(null);
    try {
      await api.updateUserActive(userId, isActive);
      await loadUsers();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to update account status.');
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="User Management"
        description="Manage citizen and verification officer roles and account status."
      />

      {error && <ErrorBanner message={error} onRetry={loadUsers} />}

      {loading ? (
        <LoadingState message="Loading registered users..." />
      ) : users.length === 0 ? (
        <EmptyState
          icon={Users}
          title="No users found"
          description="Registered Clerk users appear here after their first authenticated API request."
        />
      ) : (
        <Card padding="p-0">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-[#E5EAE5] bg-[#F7F8F5] text-xs font-medium text-[#758078]">
                <tr>
                  <th className="px-5 py-3">User</th>
                  <th className="px-4 py-3">Role</th>
                  <th className="px-4 py-3">Account Status</th>
                  <th className="px-4 py-3">Joined</th>
                  <th className="px-5 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E5EAE5]">
                {users.map((u) => (
                  <tr key={u.id} className="transition hover:bg-[#F7F8F5]/60">
                    <td className="px-5 py-3.5">
                      <div className="font-medium text-[#202923]">
                        {u.full_name || u.email}
                      </div>
                      <div className="text-xs text-[#758078]">{u.email}</div>
                    </td>
                    <td className="px-4 py-3.5">
                      <Badge tone={u.role === 'ADMIN' ? 'primary' : 'neutral'}>
                        <Shield className="h-3 w-3" />
                        {u.role}
                      </Badge>
                    </td>
                    <td className="px-4 py-3.5">
                      <Badge tone={u.is_active ? 'success' : 'error'}>
                        {u.is_active ? 'Active' : 'Deactivated'}
                      </Badge>
                    </td>
                    <td className="px-4 py-3.5 text-xs text-[#758078]">
                      {formatDate(u.created_at)}
                    </td>
                    <td className="px-5 py-3.5">
                      <div className="flex items-center justify-end gap-2">
                        <select
                          disabled={busyId === u.id}
                          value={u.role}
                          onChange={(e) => void handleRoleChange(u.id, e.target.value as UserRole)}
                          aria-label={`Role for ${u.email}`}
                          className="rounded-md border border-[#E5EAE5] bg-white px-2.5 py-1 text-xs font-medium text-[#202923]"
                        >
                          <option value="USER">USER</option>
                          <option value="ADMIN">ADMIN</option>
                        </select>
                        <button
                          type="button"
                          disabled={busyId === u.id}
                          onClick={() => void handleActiveToggle(u.id, !u.is_active)}
                          className={`rounded-md border px-2.5 py-1 text-xs font-medium ${
                            u.is_active
                              ? 'border-[#F1C9C9] bg-[#FBECEC] text-[#A93939]'
                              : 'border-[#C5E4D4] bg-[#E9F5EF] text-[#1D6D49]'
                          }`}
                        >
                          {u.is_active ? 'Deactivate' : 'Activate'}
                        </button>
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
