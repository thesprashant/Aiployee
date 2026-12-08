import React, { useState } from 'react';
import { authDemo, authLogin, authRegister } from '../api';
import type { AuthSession } from '../types';
import { BrandMark, MsIcon } from './BrandMark';

interface AuthViewProps {
  onAuthenticated: (session: AuthSession) => void;
  onBackHome: () => void;
}

export const AuthView: React.FC<AuthViewProps> = ({ onAuthenticated, onBackHome }) => {
  const [isRegister, setIsRegister] = useState(false);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [name, setName] = useState('');
  const [workspaceName, setWorkspaceName] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const session = isRegister
        ? await authRegister({
            email,
            password,
            name: name || 'Operator',
            workspace_name: workspaceName || 'My Operations',
          })
        : await authLogin(email, password);
      onAuthenticated(session);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed.');
    } finally {
      setLoading(false);
    }
  };

  const handleDemo = async () => {
    setError(null);
    setLoading(true);
    try {
      const session = await authDemo();
      onAuthenticated(session);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to boot demo workspace.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="min-h-screen w-full bg-canvas flex flex-col items-center justify-center p-page-pad relative">
      <button
        type="button"
        onClick={onBackHome}
        className="absolute top-6 left-6 inline-flex items-center gap-1.5 font-label text-label-sm text-text-secondary hover:text-text-primary transition-colors duration-state-change"
      >
        <MsIcon name="arrow_back" className="text-[15px]" />
        <span>Back to homepage</span>
      </button>

      {/* Single Centered 380px Vertical Card */}
      <section
        aria-label="Sign in"
        className="w-full max-w-[380px] bg-surface border border-border rounded-md p-6 flex flex-col gap-6"
      >
        <header className="flex flex-col items-center text-center gap-3">
          <div className="flex items-center gap-2.5">
            <span className="w-7 h-7 rounded-sm bg-surface-subtle border border-border-strong flex items-center justify-center shrink-0">
              <BrandMark size={14} />
            </span>
            <h1 className="font-title text-page-title text-text-primary">Aiployee</h1>
          </div>
          <p className="font-body text-body text-text-secondary">
            {isRegister
              ? 'Create an isolated operational workspace'
              : 'Sign in to your autonomous workspace'}
          </p>
        </header>

        <form onSubmit={(e) => void handleSubmit(e)} className="flex flex-col gap-4">
          {isRegister && (
            <>
              <label className="flex flex-col gap-1.5 w-full">
                <span className="font-label text-label-sm text-text-secondary">Full name</span>
                <input
                  type="text"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Alex Rivera"
                  className="w-full rounded-sm bg-canvas border border-border focus:border-border-strong focus:outline-none font-body text-body text-text-primary placeholder:text-text-muted px-3 py-2 transition-colors duration-state-change"
                />
              </label>
              <label className="flex flex-col gap-1.5 w-full">
                <span className="font-label text-label-sm text-text-secondary">Workspace name</span>
                <input
                  type="text"
                  required
                  value={workspaceName}
                  onChange={(e) => setWorkspaceName(e.target.value)}
                  placeholder="Northstar Finance"
                  className="w-full rounded-sm bg-canvas border border-border focus:border-border-strong focus:outline-none font-body text-body text-text-primary placeholder:text-text-muted px-3 py-2 transition-colors duration-state-change"
                />
              </label>
            </>
          )}

          <label className="flex flex-col gap-1.5 w-full">
            <span className="font-label text-label-sm text-text-secondary">Email</span>
            <input
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="alex@acmeops.ai"
              className="w-full rounded-sm bg-canvas border border-border focus:border-border-strong focus:outline-none font-body text-body text-text-primary placeholder:text-text-muted px-3 py-2 transition-colors duration-state-change"
            />
          </label>

          <label className="flex flex-col gap-1.5 w-full">
            <span className="font-label text-label-sm text-text-secondary">Password</span>
            <input
              type="password"
              required
              autoComplete={isRegister ? 'new-password' : 'current-password'}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••••••"
              className="w-full rounded-sm bg-canvas border border-border focus:border-border-strong focus:outline-none font-body text-body text-text-primary placeholder:text-text-muted px-3 py-2 transition-colors duration-state-change"
            />
          </label>

          {error && (
            <p role="alert" className="font-label text-label-sm text-danger">
              {error}
            </p>
          )}

          <div className="pt-1 flex flex-col gap-2">
            <button
              type="submit"
              disabled={loading}
              className="w-full inline-flex items-center justify-center rounded-sm bg-accent hover:bg-accent-hover text-on-accent px-4 py-2 transition-colors duration-state-change disabled:opacity-50"
            >
              <span className="font-label text-label-sm text-on-accent">
                {loading ? 'Please wait...' : isRegister ? 'Create Workspace' : 'Continue'}
              </span>
            </button>

            <button
              type="button"
              onClick={() => {
                setIsRegister((v) => !v);
                setError(null);
              }}
              className="text-center font-label text-label-sm text-text-secondary hover:text-text-primary py-1 transition-colors duration-state-change"
            >
              {isRegister ? 'Already have a workspace? Sign in' : 'Create new workspace account'}
            </button>
          </div>
        </form>

        <div className="relative flex items-center justify-center">
          <div className="w-full border-t border-border" aria-hidden="true" />
          <span className="font-label text-label-sm text-text-secondary bg-surface px-3 absolute">
            or
          </span>
        </div>

        <div className="flex flex-col items-center gap-3">
          <button
            type="button"
            disabled={loading}
            onClick={() => void handleDemo()}
            className="w-full inline-flex items-center justify-center gap-2 rounded-sm bg-transparent hover:bg-surface-subtle border border-border hover:border-border-strong text-text-primary px-4 py-2 transition-colors duration-state-change"
          >
            <span className="font-label text-label-sm text-text-primary">Enter Demo Workspace</span>
            <MsIcon name="arrow_forward" className="text-[16px] text-text-secondary" />
          </button>

          <p className="font-mono text-mono text-text-secondary text-center">
            Includes live Sandbox Lab &amp; HITL policy
          </p>
        </div>
      </section>
    </main>
  );
};
