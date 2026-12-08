import React, { useState } from 'react';
import type { AppRoute, UserProfile, WorkspaceInfo } from '../types';
import { MsIcon } from './BrandMark';

interface AppShellProps {
  currentRoute: AppRoute;
  onNavigate: (route: AppRoute) => void;
  user: UserProfile;
  workspace: WorkspaceInfo;
  workspaces: WorkspaceInfo[];
  onSwitchWorkspace: (workspaceId: string) => void;
  onCreateWorkspace: (name: string) => Promise<void>;
  onSignOut: () => void;
  dailyTokensUsed: number;
  dailyTokenBudget: number;
  onOpenPalette: () => void;
  headerLeft?: React.ReactNode;
  headerCenter?: React.ReactNode;
  headerRight?: React.ReactNode;
  children: React.ReactNode;
}

interface NavGroup {
  label: string;
  items: Array<{ route: AppRoute; label: string; icon: string }>;
}

const NAV_GROUPS: NavGroup[] = [
  {
    label: 'Core',
    items: [
      { route: '/overview', label: 'Overview', icon: 'grid_view' },
      { route: '/studio', label: 'Task Studio', icon: 'terminal' },
      { route: '/playbooks', label: 'Playbooks', icon: 'account_tree' },
    ],
  },
  {
    label: 'Connect',
    items: [
      { route: '/integrations', label: 'Integrations', icon: 'hub' },
      { route: '/knowledge', label: 'Knowledge Base', icon: 'menu_book' },
    ],
  },
  {
    label: 'System',
    items: [
      { route: '/lab', label: 'Sandbox Lab', icon: 'science' },
      { route: '/audit-evals', label: 'Audit & Evals', icon: 'verified_user' },
    ],
  },
];

export const AppShell: React.FC<AppShellProps> = ({
  currentRoute,
  onNavigate,
  user,
  workspace,
  workspaces,
  onSwitchWorkspace,
  onCreateWorkspace,
  onSignOut,
  dailyTokensUsed,
  dailyTokenBudget,
  onOpenPalette,
  headerLeft,
  headerCenter,
  headerRight,
  children,
}) => {
  const [collapsed, setCollapsed] = useState(false);
  const [wsMenuOpen, setWsMenuOpen] = useState(false);
  const [newWsName, setNewWsName] = useState('');
  const [creatingWs, setCreatingWs] = useState(false);

  const pct = Math.min(100, Math.round((dailyTokensUsed / Math.max(1, dailyTokenBudget)) * 100));
  const usedK = `${(dailyTokensUsed / 1000).toFixed(1)}k`;
  const capK = `${Math.round(dailyTokenBudget / 1000)}k`;

  const handleCreateWs = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newWsName.trim()) return;
    setCreatingWs(true);
    try {
      await onCreateWorkspace(newWsName.trim());
      setNewWsName('');
      setWsMenuOpen(false);
    } finally {
      setCreatingWs(false);
    }
  };

  return (
    <div className="min-h-screen w-full flex bg-canvas text-text-primary">
      {/* Collapsible 220px Left Sidebar */}
      <aside
        aria-label="Workspace sidebar"
        className={`${
          collapsed ? 'w-[60px]' : 'w-[220px]'
        } shrink-0 min-h-screen bg-canvas border-r border-border flex flex-col justify-between transition-all duration-state-change`}
      >
        <div className="flex flex-col relative">
          {/* Workspace Dropdown Header (48px) */}
          <div className="h-12 px-3 border-b border-border flex items-center justify-between gap-2">
            {!collapsed && (
              <button
                type="button"
                aria-label="Switch workspace"
                onClick={() => setWsMenuOpen((prev) => !prev)}
                className="flex items-center gap-2 px-2 py-1 rounded-sm hover:bg-surface-subtle transition-colors duration-state-change text-left min-w-0 flex-1"
              >
                <span className="w-5 h-5 rounded-sm bg-surface-subtle border border-border-strong flex items-center justify-center shrink-0">
                  <span className="font-label text-label-sm text-text-primary">
                    {(workspace.name || 'A').charAt(0).toUpperCase()}
                  </span>
                </span>
                <span className="font-title text-card-title text-text-primary truncate">
                  {workspace.name}
                </span>
                <MsIcon name="expand_more" className="text-[16px] text-text-secondary ml-auto" />
              </button>
            )}
            <button
              type="button"
              aria-label="Toggle sidebar"
              onClick={() => {
                setCollapsed((prev) => !prev);
                setWsMenuOpen(false);
              }}
              className="w-7 h-7 rounded-sm flex items-center justify-center text-text-secondary hover:text-text-primary hover:bg-surface-subtle transition-colors duration-state-change shrink-0"
            >
              <MsIcon name="dock_to_right" className="text-[16px]" />
            </button>
          </div>

          {wsMenuOpen && !collapsed && (
            <div className="absolute top-12 left-2 right-2 z-40 rounded-md border border-border-strong bg-surface p-2 flex flex-col gap-1.5">
              <div className="max-h-40 overflow-y-auto flex flex-col gap-0.5">
                {workspaces.map((w) => (
                  <button
                    key={w.id}
                    type="button"
                    onClick={() => {
                      onSwitchWorkspace(w.id);
                      setWsMenuOpen(false);
                    }}
                    className={`w-full flex items-center justify-between px-2.5 py-1.5 rounded-sm text-left font-label text-label-sm ${
                      w.id === workspace.id
                        ? 'bg-accent-tint text-text-primary'
                        : 'text-text-secondary hover:bg-surface-subtle hover:text-text-primary'
                    }`}
                  >
                    <span className="truncate">{w.name}</span>
                    {w.id === workspace.id && <MsIcon name="check" className="text-[14px] text-accent" />}
                  </button>
                ))}
              </div>
              <form onSubmit={(e) => void handleCreateWs(e)} className="pt-1.5 border-t border-border flex gap-1">
                <input
                  type="text"
                  value={newWsName}
                  onChange={(e) => setNewWsName(e.target.value)}
                  placeholder="New workspace..."
                  className="flex-1 min-w-0 rounded-sm bg-canvas border border-border px-2 py-1 text-label-sm text-text-primary placeholder:text-text-muted focus:border-border-strong focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={creatingWs || !newWsName.trim()}
                  className="rounded-sm bg-accent px-2 py-1 text-label-sm text-on-accent disabled:opacity-40"
                >
                  +
                </button>
              </form>
            </div>
          )}

          {/* Grouped 7 Navigation Links */}
          <nav aria-label="Primary navigation" className="px-3 py-4 flex flex-col gap-5">
            {NAV_GROUPS.map((group) => (
              <div key={group.label} className="flex flex-col gap-1">
                {!collapsed && (
                  <span className="px-2 pb-1 font-label text-label-sm text-text-secondary">
                    {group.label}
                  </span>
                )}
                {group.items.map((item) => {
                  const active = currentRoute === item.route;
                  return (
                    <button
                      key={item.route}
                      type="button"
                      onClick={() => onNavigate(item.route)}
                      aria-current={active ? 'page' : undefined}
                      title={collapsed ? item.label : undefined}
                      className={`w-full flex items-center gap-2.5 px-2.5 py-1.5 rounded-sm transition-colors duration-state-change text-left ${
                        active
                          ? 'bg-accent-tint text-text-primary'
                          : 'text-text-secondary hover:text-text-primary hover:bg-surface-subtle'
                      }`}
                    >
                      <MsIcon
                        name={item.icon}
                        className={`text-[17px] ${active ? 'text-accent' : ''}`}
                      />
                      {!collapsed && <span className="font-body text-body truncate">{item.label}</span>}
                    </button>
                  );
                })}
              </div>
            ))}
          </nav>
        </div>

        {/* Bottom User Pill + Token Meter */}
        <div className="p-3 border-t border-border flex flex-col gap-3">
          {!collapsed && (
            <div className="px-2 flex flex-col gap-1.5">
              <div className="flex items-center justify-between">
                <span className="font-label text-label-sm text-text-secondary">Tokens today</span>
                <span className="font-mono text-mono tabular-nums text-text-secondary">
                  {usedK} / {capK}
                </span>
              </div>
              <div className="w-full h-1 rounded-full bg-surface-subtle overflow-hidden">
                <div className="h-full rounded-full bg-accent" style={{ width: `${pct}%` }} />
              </div>
            </div>
          )}

          <div className="flex items-center justify-between gap-2 px-1.5 py-1 rounded-sm hover:bg-surface-subtle transition-colors duration-state-change">
            <button
              type="button"
              onClick={() => onNavigate('/')}
              title="View Public Homepage"
              className="flex items-center gap-2.5 min-w-0 text-left flex-1"
            >
              <span className="w-6 h-6 rounded-full bg-surface-subtle border border-border-strong flex items-center justify-center shrink-0">
                <span className="font-mono text-mono text-text-primary">
                  {(user.name || 'A')
                    .split(' ')
                    .map((s) => s[0])
                    .join('')
                    .slice(0, 2)
                    .toUpperCase()}
                </span>
              </span>
              {!collapsed && (
                <span className="font-label text-label-sm text-text-primary truncate">{user.name}</span>
              )}
            </button>
            {!collapsed && (
              <button
                type="button"
                onClick={onSignOut}
                title="Sign out"
                aria-label="Sign out"
                className="text-text-secondary hover:text-text-primary p-1 rounded-sm"
              >
                <MsIcon name="logout" className="text-[15px]" />
              </button>
            )}
          </div>
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex-1 min-w-0 flex flex-col">
        {/* Single 48px Sticky Top Utility Bar */}
        <header className="sticky top-0 z-20 h-12 w-full bg-canvas border-b border-border px-6 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3 min-w-0">{headerLeft}</div>

          {headerCenter ?? (
            <button
              type="button"
              onClick={onOpenPalette}
              aria-label="Open command palette"
              className="hidden sm:flex items-center justify-between w-full max-w-[320px] rounded-sm bg-surface border border-border hover:border-border-strong px-3 py-1 transition-colors duration-state-change text-left"
            >
              <span className="flex items-center gap-2 min-w-0">
                <MsIcon name="search" className="text-[15px] text-text-secondary" />
                <span className="font-body text-body text-text-secondary truncate">Search or jump...</span>
              </span>
              <kbd className="font-mono text-mono text-text-secondary bg-canvas border border-border rounded-sm px-1.5 py-0.5 shrink-0">
                Cmd+K
              </kbd>
            </button>
          )}

          <div className="flex items-center gap-2 shrink-0">{headerRight}</div>
        </header>

        <main className="flex-1 w-full min-h-0 flex flex-col">{children}</main>
      </div>
    </div>
  );
};
