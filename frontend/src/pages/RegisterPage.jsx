import React, { useEffect, useMemo, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import {
  ArrowLeft,
  BellRing,
  Eye,
  EyeOff,
  Loader2,
  Lock,
  Mail,
  Phone,
  Search,
  ShieldCheck,
  Sparkles,
  User as UserIcon,
} from 'lucide-react';
import { extractApiErrorMessage } from '../api/client';
import { useAuth } from '../context/useAuth';

const RegisterPage = () => {
  const { register, isAuthenticated, loading: authLoading } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const rawRedirect = location.state?.from;
  const redirectTo =
    typeof rawRedirect === 'string' && rawRedirect.startsWith('/') && !rawRedirect.startsWith('//')
      ? rawRedirect
      : '/';

  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [phone, setPhone] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!authLoading && isAuthenticated) {
      navigate(redirectTo, { replace: true });
    }
  }, [authLoading, isAuthenticated, redirectTo, navigate]);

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
    const cleanName = fullName.trim();
    if (cleanName.length < 2) {
      setError('Họ và tên phải có ít nhất 2 ký tự.');
      return;
    }
    setError('');
    setSubmitting(true);
    try {
      await register({
        full_name: cleanName,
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
    <div className="min-h-screen bg-[#f8fafc] flex flex-col">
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

      <div className="flex-1 grid lg:grid-cols-2 max-w-6xl w-full mx-auto px-4 sm:px-6 py-10 gap-10 items-center">
        {/* Left value props matching Figma 1:2122 */}
        <div className="space-y-6">
          <span className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-[#f0fdfa] border border-[#99f6e4] text-xs font-bold text-[#0f766e]">
            <ShieldCheck size={14} /> Nền tảng kết nối trao trả tin cậy
          </span>

          <h1 className="text-3xl sm:text-4xl font-extrabold text-[#0d1c2e] leading-tight">
            Tìm đồ nhanh chóng,{' '}
            <span className="text-[#0f766e]">trao trả an toàn.</span>
          </h1>

          <div className="space-y-4 max-w-lg">
            <div className="flex gap-3.5 bg-white p-4 rounded-2xl border border-slate-200/80">
              <div className="w-10 h-10 rounded-xl bg-[#f0fdfa] text-[#0f766e] flex items-center justify-center shrink-0">
                <Sparkles size={19} />
              </div>
              <div>
                <h3 className="text-sm font-bold text-[#0d1c2e]">Tự động gợi ý bài khớp</h3>
                <p className="text-xs text-[#64748b] mt-0.5 leading-relaxed">
                  Đối chiếu hình ảnh AI, danh mục, lộ trình di chuyển và nhận diện OCR thẻ ngay khi
                  có tin đăng mới tương đồng.
                </p>
              </div>
            </div>

            <div className="flex gap-3.5 bg-white p-4 rounded-2xl border border-slate-200/80">
              <div className="w-10 h-10 rounded-xl bg-[#eff4ff] text-blue-700 flex items-center justify-center shrink-0">
                <BellRing size={19} />
              </div>
              <div>
                <h3 className="text-sm font-bold text-[#0d1c2e]">Quản lý yêu cầu xác minh</h3>
                <p className="text-xs text-[#64748b] mt-0.5 leading-relaxed">
                  Theo dõi tin đăng của bạn và gửi/duyệt yêu cầu đối soát đặc điểm bí mật minh bạch.
                </p>
              </div>
            </div>

            <div className="flex gap-3.5 bg-white p-4 rounded-2xl border border-slate-200/80">
              <div className="w-10 h-10 rounded-xl bg-emerald-50 text-emerald-700 flex items-center justify-center shrink-0">
                <ShieldCheck size={19} />
              </div>
              <div>
                <h3 className="text-sm font-bold text-[#0d1c2e]">Bảo mật số điện thoại 2 chiều</h3>
                <p className="text-xs text-[#64748b] mt-0.5 leading-relaxed">
                  SĐT/Zalo được ẩn mặc định, chỉ mở khóa hai chiều khi cả bạn và đối phương cùng
                  xác nhận khớp.
                </p>
              </div>
            </div>
          </div>
        </div>

        {/* Right Register Form */}
        <div className="bg-white rounded-3xl border border-slate-200 shadow-xl shadow-slate-200/60 p-7 sm:p-9 max-w-md w-full mx-auto">
          <div className="mb-6">
            <h2 className="text-2xl font-extrabold text-[#0d1c2e]">Tạo tài khoản mới</h2>
            <p className="text-sm text-[#64748b] mt-1">
              Hoàn toàn miễn phí, chỉ mất chưa đầy 1 phút.
            </p>
          </div>

          {error && (
            <div className="mb-4 px-4 py-3 rounded-xl bg-red-50 border border-red-200 text-xs font-semibold text-[#dc2626]">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label htmlFor="reg-fullname" className="block text-xs font-bold text-[#3e4947] mb-1.5">
                Họ và tên
              </label>
              <div className="relative">
                <UserIcon
                  size={16}
                  className="absolute left-3.5 top-1/2 -translate-y-1/2 text-[#64748b]"
                />
                <input
                  id="reg-fullname"
                  type="text"
                  required
                  minLength={2}
                  maxLength={120}
                  autoComplete="name"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Nguyễn Minh Hoàng"
                  className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-slate-200 text-sm focus:outline-none focus:ring-2 focus:ring-[#0f766e]/25 focus:border-[#0f766e]"
                />
              </div>
            </div>

            <div>
              <label htmlFor="reg-email" className="block text-xs font-bold text-[#3e4947] mb-1.5">
                Email
              </label>
              <div className="relative">
                <Mail
                  size={16}
                  className="absolute left-3.5 top-1/2 -translate-y-1/2 text-[#64748b]"
                />
                <input
                  id="reg-email"
                  type="email"
                  required
                  autoComplete="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="hoang.nm@email.com"
                  className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-slate-200 text-sm focus:outline-none focus:ring-2 focus:ring-[#0f766e]/25 focus:border-[#0f766e]"
                />
              </div>
            </div>

            <div>
              <div className="flex items-center justify-between mb-1.5">
                <label htmlFor="reg-phone" className="text-xs font-bold text-[#3e4947]">
                  Số điện thoại / Zalo
                </label>
                <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-[#f0fdfa] text-[#0f766e]">
                  Ẩn danh 2 chiều
                </span>
              </div>
              <div className="relative">
                <Phone
                  size={16}
                  className="absolute left-3.5 top-1/2 -translate-y-1/2 text-[#64748b]"
                />
                <input
                  id="reg-phone"
                  type="tel"
                  maxLength={30}
                  autoComplete="tel"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder="0912 345 678"
                  className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-slate-200 text-sm focus:outline-none focus:ring-2 focus:ring-[#0f766e]/25 focus:border-[#0f766e]"
                />
              </div>
              <p className="text-[11px] text-[#64748b] mt-1">
                Ẩn mặc định trên bài đăng công khai, chỉ mở khi cả hai bên xác nhận khớp.
              </p>
            </div>

            <div>
              <label htmlFor="reg-password" className="block text-xs font-bold text-[#3e4947] mb-1.5">
                Mật khẩu
              </label>
              <div className="relative">
                <Lock
                  size={16}
                  className="absolute left-3.5 top-1/2 -translate-y-1/2 text-[#64748b]"
                />
                <input
                  id="reg-password"
                  type={showPassword ? 'text' : 'password'}
                  required
                  minLength={6}
                  maxLength={128}
                  autoComplete="new-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Tối thiểu 6 ký tự"
                  className="w-full pl-10 pr-10 py-2.5 rounded-xl border border-slate-200 text-sm focus:outline-none focus:ring-2 focus:ring-[#0f766e]/25 focus:border-[#0f766e]"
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
                <div className="mt-2 flex items-center gap-2">
                  <div className="flex-1 h-1.5 bg-slate-100 rounded-full overflow-hidden">
                    <div
                      className={`h-full transition-all ${passwordStrength.color}`}
                      style={{ width: passwordStrength.width }}
                    />
                  </div>
                  <span className="text-[11px] font-bold text-[#475569]">
                    {passwordStrength.label}
                  </span>
                </div>
              )}
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full py-3 rounded-xl bg-[#0f766e] hover:bg-[#005c55] disabled:opacity-60 text-white font-bold text-sm shadow-sm transition-colors flex items-center justify-center gap-2 cursor-pointer"
            >
              {submitting && <Loader2 size={16} className="animate-spin" />}
              {submitting ? 'Đang tạo tài khoản...' : 'Đăng ký tài khoản'}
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
        </div>
      </div>
    </div>
  );
};

export default RegisterPage;
