import React, { useEffect, useMemo, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import {
  ArrowRight,
  Check,
  Eye,
  EyeOff,
  Loader2,
  Lock,
  Mail,
  Phone,
  User as UserIcon,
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

const RegisterPage = () => {
  const { isAuthenticated, loading: authLoading, register } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const redirectTo = getSafeRedirect(location.state?.from);

  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [phone, setPhone] = useState('');
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [showConfirmation, setShowConfirmation] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!authLoading && isAuthenticated) {
      navigate(redirectTo, { replace: true });
    }
  }, [authLoading, isAuthenticated, redirectTo, navigate]);

  const passwordChecks = useMemo(
    () => ({
      minLen: password.length >= 6,
      upperAndDigit: /[A-Z]/.test(password) && /[0-9]/.test(password),
      specialOrLong: /[^A-Za-z0-9]/.test(password) || password.length >= 10,
    }),
    [password]
  );

  const passwordStrength = useMemo(() => {
    if (!password) return { label: '', color: 'bg-slate-200', width: '0%' };
    let score = 0;
    if (password.length >= 6) score += 1;
    if (password.length >= 10) score += 1;
    if (/[A-Z]/.test(password) && /[0-9]/.test(password)) score += 1;
    if (/[^A-Za-z0-9]/.test(password)) score += 1;
    if (score <= 1) return { label: 'Yếu', color: 'bg-red-500', width: '33%' };
    if (score <= 2) return { label: 'Trung bình', color: 'bg-amber-500', width: '66%' };
    return { label: 'Mạnh', color: 'bg-[#0f766e]', width: '100%' };
  }, [password]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    if (password !== confirmation) {
      setError('Mật khẩu xác nhận không khớp.');
      return;
    }
    setSubmitting(true);
    try {
      await register({
        full_name: fullName.trim(),
        email: email.trim(),
        phone: phone.trim() || null,
        password,
      });
      navigate(redirectTo, { replace: true });
    } catch (err) {
      setError(
        extractApiErrorMessage(err, 'Không thể đăng ký tài khoản. Vui lòng kiểm tra lại.')
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthShell
      mode="register"
      title="Tạo tài khoản mới"
      subtitle="Hoàn toàn miễn phí, chỉ mất chưa đầy 1 phút."
    >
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
          <label htmlFor="register-fullname" className="block text-xs font-bold text-[#3e4947] mb-1.5">
            Họ và tên
          </label>
          <div className="relative group">
            <UserIcon
              size={16}
              aria-hidden="true"
              className="absolute left-3.5 top-1/2 -translate-y-1/2 text-[#64748b] transition-colors group-focus-within:text-[#0f766e]"
            />
            <input
              id="register-fullname"
              type="text"
              required
              minLength={2}
              maxLength={120}
              autoComplete="name"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Nguyễn Minh Hoàng"
              className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-slate-200 bg-white text-sm transition-all focus:outline-none focus:ring-4 focus:ring-[#0f766e]/15 focus:border-[#0f766e]"
            />
          </div>
        </div>

        <div>
          <label htmlFor="register-email" className="block text-xs font-bold text-[#3e4947] mb-1.5">
            Email
          </label>
          <div className="relative group">
            <Mail
              size={16}
              aria-hidden="true"
              className="absolute left-3.5 top-1/2 -translate-y-1/2 text-[#64748b] transition-colors group-focus-within:text-[#0f766e]"
            />
            <input
              id="register-email"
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

        <div className="group">
          <div className="flex items-center justify-between mb-1.5">
            <label htmlFor="register-phone" className="text-xs font-bold text-[#3e4947]">
              Số điện thoại / Zalo
            </label>
            <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-[#f0fdfa] text-[#0f766e] transition-all group-focus-within:bg-teal-100 group-focus-within:ring-2 group-focus-within:ring-teal-300/60">
              Ẩn danh 2 chiều
            </span>
          </div>
          <div className="relative">
            <Phone
              size={16}
              aria-hidden="true"
              className="absolute left-3.5 top-1/2 -translate-y-1/2 text-[#64748b] transition-colors group-focus-within:text-[#0f766e]"
            />
            <input
              id="register-phone"
              type="tel"
              maxLength={30}
              autoComplete="tel"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="0912 345 678"
              className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-slate-200 bg-white text-sm transition-all focus:outline-none focus:ring-4 focus:ring-[#0f766e]/15 focus:border-[#0f766e]"
            />
          </div>
          <p className="text-[11px] text-[#64748b] mt-1">
            Ẩn mặc định trên bài đăng công khai, chỉ mở khi cả hai bên xác nhận khớp.
          </p>
        </div>

        <div>
          <label htmlFor="register-password" className="block text-xs font-bold text-[#3e4947] mb-1.5">
            Mật khẩu
          </label>
          <div className="relative group">
            <Lock
              size={16}
              aria-hidden="true"
              className="absolute left-3.5 top-1/2 -translate-y-1/2 text-[#64748b] transition-colors group-focus-within:text-[#0f766e]"
            />
            <input
              id="register-password"
              type={showPassword ? 'text' : 'password'}
              required
              minLength={6}
              maxLength={128}
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Tối thiểu 6 ký tự"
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
          {password && (
            <div className="mt-2.5 space-y-2 animate-auth-fade-up motion-reduce:animate-none">
              <div className="flex items-center gap-2">
                <div className="flex-1 h-1.5 bg-slate-100 rounded-full overflow-hidden">
                  <div
                    className={`h-full transition-all duration-300 ${passwordStrength.color}`}
                    style={{ width: passwordStrength.width }}
                  />
                </div>
                <span className="text-[11px] font-bold text-[#475569]">{passwordStrength.label}</span>
              </div>
              <div className="flex flex-wrap gap-2 text-[11px]">
                <span
                  className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md font-semibold transition-colors ${
                    passwordChecks.minLen
                      ? 'bg-emerald-50 text-emerald-700'
                      : 'bg-slate-100 text-[#64748b]'
                  }`}
                >
                  <Check size={11} /> &ge; 6 ký tự
                </span>
                <span
                  className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md font-semibold transition-colors ${
                    passwordChecks.upperAndDigit
                      ? 'bg-emerald-50 text-emerald-700'
                      : 'bg-slate-100 text-[#64748b]'
                  }`}
                >
                  <Check size={11} /> Chữ hoa + Số
                </span>
                <span
                  className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md font-semibold transition-colors ${
                    passwordChecks.specialOrLong
                      ? 'bg-emerald-50 text-emerald-700'
                      : 'bg-slate-100 text-[#64748b]'
                  }`}
                >
                  <Check size={11} /> Ký tự đặc biệt / &ge;10
                </span>
              </div>
            </div>
          )}
        </div>

        <div>
          <label htmlFor="register-confirmation" className="block text-xs font-bold text-[#3e4947] mb-1.5">
            Xác nhận mật khẩu
          </label>
          <div className="relative group">
            <Lock
              size={16}
              aria-hidden="true"
              className="absolute left-3.5 top-1/2 -translate-y-1/2 text-[#64748b] transition-colors group-focus-within:text-[#0f766e]"
            />
            <input
              id="register-confirmation"
              type={showConfirmation ? 'text' : 'password'}
              required
              minLength={6}
              maxLength={128}
              autoComplete="new-password"
              value={confirmation}
              onChange={(e) => setConfirmation(e.target.value)}
              placeholder="Nhập lại mật khẩu"
              className="w-full pl-10 pr-10 py-2.5 rounded-xl border border-slate-200 bg-white text-sm transition-all focus:outline-none focus:ring-4 focus:ring-[#0f766e]/15 focus:border-[#0f766e]"
            />
            <button
              type="button"
              onClick={() => setShowConfirmation((p) => !p)}
              aria-label={showConfirmation ? 'Ẩn mật khẩu xác nhận' : 'Hiện mật khẩu xác nhận'}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-[#64748b] hover:text-[#0d1c2e] cursor-pointer"
            >
              {showConfirmation ? <EyeOff size={16} /> : <Eye size={16} />}
            </button>
          </div>
        </div>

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
          <span>{submitting ? 'Đang tạo tài khoản...' : 'Đăng ký tài khoản'}</span>
          {!submitting && (
            <ArrowRight
              size={16}
              className="transition-transform duration-200 group-hover:translate-x-0.5 motion-reduce:transform-none"
            />
          )}
        </button>
      </form>

      <div className="mt-6 pt-5 border-t border-slate-100 text-center text-sm text-[#475569]">
        Đã có tài khoản?{' '}
        <Link
          to="/login"
          state={{ from: redirectTo }}
          className="font-bold text-[#0f766e] hover:underline"
        >
          Đăng nhập ngay
        </Link>
      </div>
    </AuthShell>
  );
};

export default RegisterPage;
