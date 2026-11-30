import { useState, type ReactNode } from 'react';
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom';
import {
  Activity,
  Bell,
  ChevronRight,
  ClipboardCheck,
  FileText,
  FolderOpen,
  Landmark,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquarePlus,
  MessageSquareWarning,
  PanelLeftClose,
  PanelLeftOpen,
  ScanText,
  Search,
  Sparkles,
  UploadCloud,
  Users,
  X,
  type LucideIcon,
} from 'lucide-react';
import { useAppAuth } from '../../contexts/AuthContext';

interface NavItem {
  label: string;
  to: string;
  icon: LucideIcon;
  adminOnly?: boolean;
}

interface NavSection {
  title: string;
  items: NavItem[];
}

const NAV_SECTIONS: NavSection[] = [
  {
    title: 'OVERVIEW',
    items: [{ label: 'Dashboard', to: '/', icon: LayoutDashboard }],
  },
  {
    title: 'LAND RECORDS',
    items: [
      { label: 'All Documents', to: '/documents', icon: FolderOpen },
      { label: 'Upload Document', to: '/upload', icon: UploadCloud },
      { label: 'OCR Processing', to: '/ocr', icon: ScanText },
      { label: 'Verification Queue', to: '/queue', icon: ClipboardCheck },
      { label: 'Verified Parcels', to: '/parcels', icon: Landmark },
    ],
  },
  {
    title: 'CITIZEN SERVICES',
    items: [
      { label: 'Complaints & Requests', to: '/complaints', icon: MessageSquareWarning },
      { label: 'Submit Complaint', to: '/complaints/new', icon: MessageSquarePlus },
    ],
  },
  {
    title: 'INSIGHTS',
    items: [{ label: 'AI Assistant', to: '/ai-assistant', icon: Sparkles }],
  },
  {
    title: 'ADMINISTRATION',
    items: [
      { label: 'User Management', to: '/admin/users', icon: Users, adminOnly: true },
      { label: 'System Activity', to: '/admin/activity', icon: Activity, adminOnly: true },
    ],
  },
];

const ROUTE_TITLES: Array<{ match: (path: string) => boolean; crumbs: string[] }> = [
  { match: (p) => p === '/', crumbs: ['Overview', 'Dashboard'] },
  { match: (p) => p === '/documents', crumbs: ['Land Records', 'All Documents'] },
  { match: (p) => p === '/upload', crumbs: ['Land Records', 'Upload Document'] },
  { match: (p) => p === '/ocr', crumbs: ['Land Records', 'OCR Processing'] },
  { match: (p) => p === '/queue', crumbs: ['Land Records', 'Verification Queue'] },
  { match: (p) => p === '/parcels', crumbs: ['Land Records', 'Verified Parcels'] },
  { match: (p) => p.startsWith('/cases/'), crumbs: ['Land Records', 'Document Review'] },
  { match: (p) => p === '/complaints', crumbs: ['Citizen Services', 'Complaints & Requests'] },
  { match: (p) => p === '/complaints/new', crumbs: ['Citizen Services', 'Submit Complaint'] },
  { match: (p) => p === '/ai-assistant', crumbs: ['Insights', 'AI Assistant'] },
  { match: (p) => p === '/admin/users', crumbs: ['Administration', 'User Management'] },
  { match: (p) => p === '/admin/activity', crumbs: ['Administration', 'System Activity'] },
];

export function AppShell({ children }: { children: ReactNode }) {
  const { profile, isAdmin, signOut } = useAppAuth();
  const location = useLocation();
  const navigate = useNavigate();

  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [quickSearch, setQuickSearch] = useState('');

  const visibleSections = NAV_SECTIONS.map((section) => ({
    ...section,
    items: section.items.filter((item) => !item.adminOnly || isAdmin),
  })).filter((section) => section.items.length > 0);

  const matchedRoute =
    ROUTE_TITLES.find((r) => r.match(location.pathname)) ?? {
      crumbs: ['Platform', 'Workspace'],
    };

  const handleQuickSearch = (e: React.FormEvent) => {
    e.preventDefault();
    const q = quickSearch.trim();
    if (!q) return;
    navigate(`/documents?search=${encodeURIComponent(q)}`);
    setQuickSearch('');
  };

  const displayName = profile?.full_name || profile?.email?.split('@')[0] || 'Account';
  const initials = displayName
    .split(/\s+/)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() ?? '')
    .join('');

  const sidebarContent = (isMobile = false) => (
    <div className="flex h-full flex-col bg-white border-r border-[#E5EAE5]">
      {/* Brand header */}
      <div className="flex h-16 items-center justify-between border-b border-[#E5EAE5] px-4">
        <Link
          to="/"
          onClick={() => isMobile && setMobileOpen(false)}
          className="flex items-center gap-2.5 overflow-hidden"
        >
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-[#174C3C] text-white">
            <FileText className="h-4.5 w-4.5" />
          </div>
          {(!collapsed || isMobile) && (
            <div className="min-w-0">
              <div className="truncate text-sm font-semibold tracking-tight text-[#202923]">
                BhumiSetu
              </div>
              <div className="truncate text-[11px] font-medium text-[#758078]">
                Land Records Portal
              </div>
            </div>
          )}
        </Link>

        {isMobile ? (
          <button
            type="button"
            onClick={() => setMobileOpen(false)}
            className="rounded-md p-1.5 text-[#758078] hover:bg-[#F7F8F5] hover:text-[#202923]"
            aria-label="Close navigation"
          >
            <X className="h-5 w-5" />
          </button>
        ) : (
          <button
            type="button"
            onClick={() => setCollapsed((prev) => !prev)}
            className="hidden rounded-md p-1.5 text-[#758078] transition hover:bg-[#F7F8F5] hover:text-[#202923] lg:inline-flex"
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            {collapsed ? (
              <PanelLeftOpen className="h-4 w-4" />
            ) : (
              <PanelLeftClose className="h-4 w-4" />
            )}
          </button>
        )}
      </div>

      {/* Navigation sections */}
      <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-5" aria-label="Main navigation">
        {visibleSections.map((section) => (
          <div key={section.title}>
            {(!collapsed || isMobile) && (
              <div className="mb-1.5 px-2.5 text-[11px] font-semibold tracking-wider text-[#758078]">
                {section.title}
              </div>
            )}
            <ul className="space-y-0.5">
              {section.items.map((item) => {
                const Icon = item.icon;
                return (
                  <li key={item.to}>
                    <NavLink
                      to={item.to}
                      end={item.to === '/' || item.to === '/complaints'}
                      onClick={() => isMobile && setMobileOpen(false)}
                      title={collapsed && !isMobile ? item.label : undefined}
                      className={({ isActive }) =>
                        `flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm font-medium transition ${
                          isActive
                            ? 'bg-[#E8EFE9] text-[#174C3C]'
                            : 'text-[#4E5A52] hover:bg-[#F7F8F5] hover:text-[#202923]'
                        } ${collapsed && !isMobile ? 'justify-center px-2' : ''}`
                      }
                    >
                      <Icon className="h-4 w-4 shrink-0" />
                      {(!collapsed || isMobile) && (
                        <span className="truncate">{item.label}</span>
                      )}
                    </NavLink>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>

      {/* Bottom user profile */}
      <div className="border-t border-[#E5EAE5] p-3">
        <div
          className={`flex items-center gap-2.5 rounded-lg bg-[#F7F8F5] p-2.5 ${
            collapsed && !isMobile ? 'justify-center' : ''
          }`}
        >
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-[#174C3C] text-xs font-semibold text-white">
            {initials || 'U'}
          </div>
          {(!collapsed || isMobile) && (
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-1.5">
                <span className="truncate text-xs font-semibold text-[#202923]">
                  {displayName}
                </span>
                <span className="rounded bg-[#E8EFE9] px-1.5 py-0.5 text-[10px] font-semibold text-[#174C3C]">
                  {profile?.role ?? 'USER'}
                </span>
              </div>
              <div className="truncate text-[11px] text-[#758078]">
                {profile?.email ?? ''}
              </div>
            </div>
          )}
          {(!collapsed || isMobile) && (
            <button
              type="button"
              onClick={() => void signOut()}
              className="rounded-md p-1.5 text-[#758078] transition hover:bg-white hover:text-[#C94C4C]"
              title="Sign out"
              aria-label="Sign out"
            >
              <LogOut className="h-4 w-4" />
            </button>
          )}
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-[#F7F8F5] text-[#202923]">
      {/* Desktop fixed sidebar */}
      <aside
        className={`hidden shrink-0 transition-[width] duration-200 lg:block ${
          collapsed ? 'w-[72px]' : 'w-[250px]'
        }`}
      >
        <div className="sticky top-0 h-screen">{sidebarContent(false)}</div>
      </aside>

      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/30"
            onClick={() => setMobileOpen(false)}
          />
          <div className="relative z-10 h-full w-[260px]">{sidebarContent(true)}</div>
        </div>
      )}

      {/* Main area */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top header */}
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between gap-4 border-b border-[#E5EAE5] bg-white px-4 sm:px-6">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className="rounded-md border border-[#E5EAE5] p-1.5 text-[#4E5A52] hover:bg-[#F7F8F5] lg:hidden"
              aria-label="Open navigation"
            >
              <Menu className="h-5 w-5" />
            </button>

            <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 text-sm min-w-0">
              <span className="hidden text-[#758078] sm:inline">{matchedRoute.crumbs[0]}</span>
              <ChevronRight className="hidden h-3.5 w-3.5 text-[#758078] sm:inline" />
              <span className="truncate font-semibold text-[#202923]">
                {matchedRoute.crumbs[1]}
              </span>
            </nav>
          </div>

          <div className="flex items-center gap-3">
            <form onSubmit={handleQuickSearch} className="hidden md:block">
              <div className="relative">
                <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#758078]" />
                <input
                  type="search"
                  value={quickSearch}
                  onChange={(e) => setQuickSearch(e.target.value)}
                  placeholder="Search survey no., ref, owner..."
                  className="w-64 rounded-lg border border-[#E5EAE5] bg-[#F7F8F5] py-1.5 pl-8 pr-3 text-xs text-[#202923] placeholder:text-[#758078] focus:border-[#174C3C] focus:bg-white focus:outline-none"
                />
              </div>
            </form>

            <Link
              to={isAdmin ? '/queue' : '/complaints'}
              className="relative rounded-lg border border-[#E5EAE5] bg-white p-2 text-[#4E5A52] transition hover:bg-[#F7F8F5] hover:text-[#202923]"
              title={isAdmin ? 'Verification Queue' : 'Complaints & Updates'}
              aria-label="Notifications and Queue"
            >
              <Bell className="h-4 w-4" />
            </Link>

            <div className="hidden items-center gap-2 border-l border-[#E5EAE5] pl-3 sm:flex">
              <div className="text-right">
                <div className="text-xs font-medium text-[#202923]">{displayName}</div>
                <div className="text-[11px] text-[#758078]">
                  {isAdmin ? 'Verification Officer' : 'Citizen Portal'}
                </div>
              </div>
            </div>
          </div>
        </header>

        {/* Page content */}
        <main className="flex-1 p-4 sm:p-6 lg:p-8">
          <div className="mx-auto max-w-[1440px]">{children}</div>
        </main>
      </div>
    </div>
  );
}
