import React, { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import {
  ArrowRight,
  Eye,
  EyeOff,
  Loader2,
  Lock,
  Mail,
} from 'lucide-react';
import { extractApiErrorMessage } from '../api/client';
import AuthShell from '../components/AuthShell';
import { useAuth } from '../context/useAuth';

const getSafeRedirect = (raw) => {
  if (typeof raw !== 'string') return '/';
  const trimmed = raw.trim();
  if (!trimmed.startsWith('/') || trimmed.startsWith('//')) return '/';
  return trimmed;
};

const LoginPage = () => {
  const { user: currentUser, isAuthenticated, loading: authLoading, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const redirectTo = getSafeRedirect(location.state?.from);
  const redirectNotice = typeof location.state?.notice === 'string' ? location.state.notice : '';

  const [email, setEmail] = useState(() => localStorage.getItem('timlai-login-email') || '');
  const [rememberEmail, setRememberEmail] = useState(() => Boolean(localStorage.getItem('timlai-login-email')));
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!authLoading && isAuthenticated) {
      if (currentUser?.role === 'admin' && redirectTo === '/') {
        navigate('/admin', { replace: true });
      } else {
        navigate(redirectTo, { replace: true });
      }
    }
  }, [authLoading, isAuthenticated, currentUser, redirectTo, navigate]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      const user = await login(email.trim(), password);
      if (rememberEmail) {
        localStorage.setItem('timlai-login-email', email.trim());
      } else {
        localStorage.removeItem('timlai-login-email');
      }
      if (user?.role === 'admin' && redirectTo === '/') {
        navigate('/admin');
      } else {
        navigate(redirectTo);
      }
    } catch (err) {
      setError(extractApiErrorMessage(err, 'Email hoặc mật khẩu không chính xác.'));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthShell
      mode="login"
      title="Đăng nhập"
      subtitle="Chào mừng bạn quay lại hệ thống TìmLại."
    >
      {redirectNotice && !error && (
        <div className="mb-4 px-4 py-3 rounded-xl bg-[#f0fdfa] border border-[#99f6e4] text-xs font-semibold text-[#0f766e] animate-auth-fade-up motion-reduce:animate-none">
          {redirectNotice}
        </div>
      )}

      {error && (
        <div
          key={error}
          role="alert"
          className="mb-4 px-4 py-3 rounded-xl bg-red-50 border border-red-200 text-xs font-semibold text-[#dc2626] animate-auth-shake motion-reduce:animate-none"
        >
          {error}
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label htmlFor="login-email" className="block text-xs font-bold text-[#3e4947] mb-1.5">
            Email
          </label>
          <div className="relative group">
            <Mail
              size={16}
              aria-hidden="true"
              className="absolute left-3.5 top-1/2 -translate-y-1/2 text-[#64748b] transition-colors group-focus-within:text-[#0f766e]"
            />
            <input
              id="login-email"
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="hoang.nm@email.com"
              className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-slate-200 bg-white text-sm transition-all focus:outline-none focus:ring-4 focus:ring-[#0f766e]/15 focus:border-[#0f766e]"
            />
          </div>
        </div>

        <div>
          <label htmlFor="login-password" className="block text-xs font-bold text-[#3e4947] mb-1.5">
            Mật khẩu
          </label>
          <div className="relative group">
            <Lock
              size={16}
              aria-hidden="true"
              className="absolute left-3.5 top-1/2 -translate-y-1/2 text-[#64748b] transition-colors group-focus-within:text-[#0f766e]"
            />
            <input
              id="login-password"
              type={showPassword ? 'text' : 'password'}
              required
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••••••"
              className="w-full pl-10 pr-10 py-2.5 rounded-xl border border-slate-200 bg-white text-sm transition-all focus:outline-none focus:ring-4 focus:ring-[#0f766e]/15 focus:border-[#0f766e]"
            />
            <button
              type="button"
              onClick={() => setShowPassword((p) => !p)}
              aria-label={showPassword ? 'Ẩn mật khẩu' : 'Hiện mật khẩu'}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-[#64748b] hover:text-[#0d1c2e] cursor-pointer"
            >
              {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
            </button>
          </div>
        </div>

        <label className="auth-remember">
          <input
            type="checkbox"
            checked={rememberEmail}
            onChange={(e) => setRememberEmail(e.target.checked)}
          />
          Ghi nhớ email
        </label>

        <button
          type="submit"
          disabled={submitting}
          className="group relative overflow-hidden w-full py-3 rounded-xl bg-gradient-to-r from-[#0f766e] to-[#0d625b] hover:from-[#0d625b] hover:to-[#0a524c] disabled:opacity-60 text-white font-bold text-sm shadow-md shadow-teal-900/15 active:scale-[0.99] transition-all flex items-center justify-center gap-2 cursor-pointer"
        >
          <span
            className="absolute inset-0 -translate-x-full group-hover:translate-x-full transition-transform duration-700 bg-gradient-to-r from-transparent via-white/20 to-transparent pointer-events-none motion-reduce:hidden"
            aria-hidden="true"
          />
          {submitting && <Loader2 size={16} className="animate-spin" />}
          <span>{submitting ? 'Đang đăng nhập...' : 'Đăng nhập'}</span>
          {!submitting && (
            <ArrowRight
              size={16}
              className="transition-transform duration-200 group-hover:translate-x-0.5 motion-reduce:transform-none"
            />
          )}
        </button>
      </form>

      <div className="mt-6 pt-5 border-t border-slate-100 text-center text-sm text-[#475569]">
        Chưa có tài khoản?{' '}
        <Link
          to="/register"
          state={{ from: redirectTo }}
          className="font-bold text-[#0f766e] hover:underline"
        >
          Đăng ký tài khoản mới
        </Link>
      </div>
    </AuthShell>
  );
};

export default LoginPage;
