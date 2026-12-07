import React, { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import {
  ArrowLeft,
  CheckCircle2,
  Eye,
  EyeOff,
  HeartHandshake,
  Loader2,
  Lock,
  Mail,
  Search,
  ShieldCheck,
} from 'lucide-react';
import { extractApiErrorMessage } from '../api/client';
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

  const [email, setEmail] = useState('');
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
    <div className="min-h-screen bg-[#f8fafc] flex flex-col">
      {/* Compact top bar matching Figma 1:1984 */}
      <header className="bg-white border-b border-slate-200 px-6 h-16 flex items-center justify-between">
        <Link to="/" className="flex items-center gap-2.5">
          <div className="w-9 h-9 rounded-xl bg-[#0f766e] text-white flex items-center justify-center">
            <Search size={18} strokeWidth={2.5} />
          </div>
          <div className="leading-tight">
            <div className="text-base font-extrabold text-[#0d1c2e]">
              Tìm<span className="text-[#0f766e]">Lại</span>
            </div>
            <div className="text-[10px] font-bold tracking-wider text-[#6e7977] uppercase">
              Cộng đồng trao trả
            </div>
          </div>
        </Link>
        <Link
          to="/"
          className="inline-flex items-center gap-1.5 text-sm font-semibold text-[#3e4947] hover:text-[#0f766e]"
        >
          <ArrowLeft size={16} /> Quay lại bảng tin
        </Link>
      </header>

      {/* Main split panel */}
      <div className="flex-1 grid lg:grid-cols-2 max-w-6xl w-full mx-auto px-4 sm:px-6 py-10 gap-10 items-center">
        {/* Left brand showcase */}
        <div className="space-y-6">
          <span className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-[#f0fdfa] border border-[#99f6e4] text-xs font-bold text-[#0f766e]">
            <ShieldCheck size={14} /> Nền tảng gắn kết công dân Việt Nam
          </span>

          <h1 className="text-3xl sm:text-4xl font-extrabold text-[#0d1c2e] leading-tight">
            Mỗi món đồ thất lạc đều có{' '}
            <span className="text-[#0f766e]">đường trở về.</span>
          </h1>

          <p className="text-[#475569] text-sm sm:text-base leading-relaxed max-w-lg">
            Đăng tin nhanh, khoanh vùng lộ trình và nhận gợi ý khớp tự động bằng AI nhận diện vật
            thể, OCR thẻ bảo mật và đối chiếu lộ trình giữa người mất và người nhặt.
          </p>

          {/* Verified handover story card from Figma */}
          <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm max-w-lg">
            <div className="flex items-center justify-between gap-2 mb-3">
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-emerald-50 text-emerald-700 text-[11px] font-extrabold uppercase">
                <CheckCircle2 size={13} /> Đã trả đồ thành công
              </span>
              <span className="text-xs font-semibold text-[#64748b]">#TL-88294 • Hôm nay</span>
            </div>
            <p className="text-sm text-[#0d1c2e] italic leading-relaxed mb-4">
              “Mình rơi ví trên đoạn đường từ Cổng Parabol ra thư viện, đăng lộ trình lên TìmLại
              chỉ 3 tiếng sau đã nhận lại đầy đủ giấy tờ.”
            </p>
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-full bg-[#0f766e] text-white font-bold text-sm flex items-center justify-center">
                H
              </div>
              <div>
                <div className="text-xs font-bold text-[#0d1c2e]">Nguyễn Minh Hoàng</div>
                <div className="text-[11px] text-[#64748b]">
                  Sinh viên ĐH Bách Khoa Hà Nội • Đã xác thực
                </div>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-5 text-xs font-semibold text-[#475569]">
            <span className="inline-flex items-center gap-1.5">
              <ShieldCheck size={15} className="text-[#0f766e]" /> Bảo mật số điện thoại 2 chiều
            </span>
            <span className="inline-flex items-center gap-1.5">
              <HeartHandshake size={15} className="text-[#0f766e]" /> Hoàn toàn phi lợi nhuận
            </span>
          </div>
        </div>

        {/* Right Login Card */}
        <div className="bg-white rounded-3xl border border-slate-200 shadow-xl shadow-slate-200/60 p-7 sm:p-9 max-w-md w-full mx-auto">
          <div className="mb-6">
            <h2 className="text-2xl font-extrabold text-[#0d1c2e]">Đăng nhập</h2>
            <p className="text-sm text-[#64748b] mt-1">
              Chào mừng bạn quay lại hệ thống TìmLại.
            </p>
          </div>

          {redirectNotice && !error && (
            <div className="mb-4 px-4 py-3 rounded-xl bg-[#f0fdfa] border border-[#99f6e4] text-xs font-semibold text-[#0f766e]">
              {redirectNotice}
            </div>
          )}

          {error && (
            <div className="mb-4 px-4 py-3 rounded-xl bg-red-50 border border-red-200 text-xs font-semibold text-[#dc2626]">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="block text-xs font-bold text-[#3e4947] mb-1.5">Email</label>
              <div className="relative">
                <Mail
                  size={16}
                  className="absolute left-3.5 top-1/2 -translate-y-1/2 text-[#64748b]"
                />
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="hoang.nm@email.com"
                  className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-slate-200 text-sm focus:outline-none focus:ring-2 focus:ring-[#0f766e]/25 focus:border-[#0f766e]"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-bold text-[#3e4947] mb-1.5">Mật khẩu</label>
              <div className="relative">
                <Lock
                  size={16}
                  className="absolute left-3.5 top-1/2 -translate-y-1/2 text-[#64748b]"
                />
                <input
                  type={showPassword ? 'text' : 'password'}
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••••••"
                  className="w-full pl-10 pr-10 py-2.5 rounded-xl border border-slate-200 text-sm focus:outline-none focus:ring-2 focus:ring-[#0f766e]/25 focus:border-[#0f766e]"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((p) => !p)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-[#64748b] hover:text-[#0d1c2e] cursor-pointer"
                >
                  {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full py-3 rounded-xl bg-[#0f766e] hover:bg-[#005c55] disabled:opacity-60 text-white font-bold text-sm shadow-sm transition-colors flex items-center justify-center gap-2 cursor-pointer"
            >
              {submitting && <Loader2 size={16} className="animate-spin" />}
              {submitting ? 'Đang đăng nhập...' : 'Đăng nhập'}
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
        </div>
      </div>
    </div>
  );
};

export default LoginPage;
