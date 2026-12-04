import React, { useState } from 'react';
import { Link, NavLink, Outlet, useNavigate } from 'react-router-dom';
import {
  ArrowLeft,
  BarChart3,
  FileWarning,
  LogOut,
  Menu,
  Search,
  ShieldAlert,
  Users,
  X,
} from 'lucide-react';
import { useAuth } from '../../context/useAuth';

const sideLinkClass = ({ isActive }) =>
  `flex items-center gap-2.5 px-3.5 py-2.5 rounded-xl text-sm font-bold transition-colors ${
    isActive
      ? 'bg-[#f0fdfa] text-[#0f766e]'
      : 'text-[#475569] hover:bg-slate-100 hover:text-[#0d1c2e]'
  }`;

const AdminLayout = () => {
  const { user, loading, isAdmin, logout } = useAuth();
  const navigate = useNavigate();
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  const handleLogout = () => {
    logout();
    navigate('/', { replace: true });
  };

  if (loading) {
    return (
      <div className="p-12 text-center text-sm text-[#64748b]">Đang kiểm tra quyền Admin...</div>
    );
  }

  if (!isAdmin) {
    return (
      <div className="min-h-screen bg-[#f8fafc] flex items-center justify-center p-4">
        <div className="bg-white rounded-3xl border border-slate-200 p-8 max-w-md w-full text-center space-y-4 shadow-sm">
          <div className="w-12 h-12 rounded-2xl bg-red-50 text-[#dc2626] flex items-center justify-center mx-auto">
            <ShieldAlert size={24} />
          </div>
          <h1 className="text-xl font-extrabold text-[#0d1c2e]">Khu vực Quản trị viên (Admin)</h1>
          <p className="text-sm text-[#64748b]">
            Bạn cần đăng nhập bằng tài khoản có vai trò <strong>admin</strong> để truy cập trang
            điều hành hệ thống TìmLại.
          </p>
          <div className="flex justify-center gap-3 pt-2">
            <Link
              to="/login"
              state={{ from: '/admin' }}
              className="px-5 py-2.5 rounded-xl bg-[#0f766e] text-white text-sm font-bold"
            >
              Đăng nhập Admin
            </Link>
            <Link
              to="/"
              className="px-5 py-2.5 rounded-xl border border-slate-200 text-sm font-bold text-[#3e4947]"
            >
              Về trang chủ
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#f8fafc] flex flex-col lg:flex-row">
      {/* Admin Left Sidebar (compact collapsible header on mobile) */}
      <aside className="lg:w-64 bg-white border-b lg:border-b-0 lg:border-r border-slate-200 p-4 flex flex-col gap-4 shrink-0">
        <div className="flex items-center justify-between">
          <Link to="/admin" className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-[#0d1c2e] text-white flex items-center justify-center">
              <Search size={18} strokeWidth={2.5} />
            </div>
            <div className="leading-tight">
              <div className="text-base font-extrabold text-[#0d1c2e]">
                Tìm<span className="text-[#0f766e]">Lại</span>{' '}
                <span className="text-[10px] px-1.5 py-0.5 rounded bg-[#0f766e] text-white align-middle">
                  ADMIN
                </span>
              </div>
              <div className="text-[10px] font-bold uppercase tracking-wider text-[#64748b]">
                Trung tâm điều hành
              </div>
            </div>
          </Link>

          <button
            type="button"
            onClick={() => setMobileNavOpen((prev) => !prev)}
            aria-label={mobileNavOpen ? 'Đóng menu quản trị' : 'Mở menu quản trị'}
            aria-expanded={mobileNavOpen}
            className="lg:hidden p-2 rounded-xl text-[#3e4947] hover:bg-slate-100 cursor-pointer"
          >
            {mobileNavOpen ? <X size={20} /> : <Menu size={20} />}
          </button>
        </div>

        <div
          className={`${mobileNavOpen ? 'flex' : 'hidden'} lg:flex flex-col gap-4 flex-1`}
        >
          <nav className="space-y-1 flex-1">
            <NavLink
              to="/admin"
              end
              className={sideLinkClass}
              onClick={() => setMobileNavOpen(false)}
            >
              <BarChart3 size={17} /> Tổng quan hệ thống
            </NavLink>
            <NavLink
              to="/admin/posts"
              className={sideLinkClass}
              onClick={() => setMobileNavOpen(false)}
            >
              <FileWarning size={17} /> Bài đăng &amp; Báo cáo
            </NavLink>
            <NavLink
              to="/admin/users"
              className={sideLinkClass}
              onClick={() => setMobileNavOpen(false)}
            >
              <Users size={17} /> Người dùng &amp; Danh mục
            </NavLink>
          </nav>

          <div className="pt-4 border-t border-slate-100 space-y-2">
            <div className="px-3 py-2 rounded-xl bg-slate-50 text-xs">
              <div className="font-bold text-[#0d1c2e] truncate">{user?.full_name}</div>
              <div className="text-[#64748b] truncate">{user?.email}</div>
            </div>
            <Link
              to="/"
              className="w-full flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-bold text-[#3e4947] hover:bg-slate-100"
            >
              <ArrowLeft size={14} /> Về cổng công dân
            </Link>
            <button
              type="button"
              onClick={handleLogout}
              className="w-full flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-bold text-[#dc2626] hover:bg-red-50 cursor-pointer"
            >
              <LogOut size={14} /> Đăng xuất
            </button>
          </div>
        </div>
      </aside>

      {/* Main Admin Content */}
      <main className="flex-1 p-5 sm:p-8 max-w-7xl w-full mx-auto">
        <Outlet />
      </main>
    </div>
  );
};

export default AdminLayout;
