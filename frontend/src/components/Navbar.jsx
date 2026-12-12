import React, { useState } from 'react';
import { Link, NavLink, useNavigate } from 'react-router-dom';
import {
  Compass,
  FolderHeart,
  House,
  LayoutGrid,
  LogOut,
  Menu,
  Plus,
  Search,
  ShieldCheck,
  User as UserIcon,
  X,
} from 'lucide-react';
import { useAuth } from '../context/useAuth';
import NotificationBell from './NotificationBell';

const navLinkClass = ({ isActive }) =>
  `flex items-center gap-2 whitespace-nowrap px-3.5 py-2 rounded-xl text-sm font-semibold transition-colors ${
    isActive
      ? 'bg-[#f0fdfa] text-[#0f766e]'
      : 'text-[#3e4947] hover:text-[#0d1c2e] hover:bg-slate-100'
  }`;

const Navbar = () => {
  const { user, isAuthenticated, isAdmin, logout } = useAuth();
  const [mobileOpen, setMobileOpen] = useState(false);
  const navigate = useNavigate();

  const handleLogout = () => {
    logout();
    setMobileOpen(false);
    navigate('/');
  };

  return (
    <header className="sticky top-0 z-40 bg-white/95 backdrop-blur-md border-b border-slate-200/80">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 h-17 flex items-center justify-between gap-4">
        {/* Brand Logo */}
        <Link to="/" className="flex items-center gap-2.5 shrink-0 group">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-[#0f766e] to-[#005c55] text-white flex items-center justify-center shadow-sm group-hover:shadow-md transition-shadow">
            <Search size={20} strokeWidth={2.5} />
          </div>
          <div className="leading-tight">
            <div className="text-lg font-extrabold tracking-tight text-[#0d1c2e]">
              Tìm<span className="text-[#0f766e]">Lại</span>
            </div>
            <div className="text-[10px] font-bold tracking-wider uppercase text-[#6e7977]">
              Cổng trao trả công dân
            </div>
          </div>
        </Link>

        {/* Desktop Nav */}
        <nav className="hidden xl:flex items-center gap-1">
          <NavLink to="/" end className={navLinkClass}>
            <House size={16} />
            Trang chủ
          </NavLink>
          <NavLink to="/feed" className={navLinkClass}>
            <LayoutGrid size={16} />
            Bảng tin
          </NavLink>
          <NavLink to="/map" className={navLinkClass}>
            <Compass size={16} />
            Bản đồ lộ trình
          </NavLink>
          <NavLink to="/my-posts" className={navLinkClass}>
            <FolderHeart size={16} />
            Tin của tôi
          </NavLink>
        </nav>

        {/* Right Actions */}
        <div className="hidden xl:flex items-center gap-2.5">
          <Link
            to="/posts/new"
            className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap px-4 py-2.5 rounded-xl bg-[#0f766e] hover:bg-[#005c55] text-white text-sm font-bold shadow-sm transition-colors"
          >
            <Plus size={16} strokeWidth={2.5} />
            Đăng tin mới
          </Link>

          {isAuthenticated ? (
            <div className="flex items-center gap-2 pl-2 border-l border-slate-200">
              <NotificationBell />
              <Link
                to="/my-posts"
                className="flex items-center gap-2 px-2.5 py-1.5 rounded-xl hover:bg-slate-100 transition-colors"
              >
                <div className="w-8 h-8 rounded-full bg-[#f0fdfa] border border-[#99f6e4] text-[#0f766e] font-bold text-xs flex items-center justify-center">
                  {(user?.full_name || user?.email || 'U').slice(0, 1).toUpperCase()}
                </div>
                <div className="text-left leading-tight max-w-[140px]">
                  <div className="text-xs font-bold text-[#0d1c2e] truncate">
                    {user?.full_name || 'Thành viên'}
                  </div>
                  <div className="text-[11px] text-[#64748b] truncate">
                    {isAdmin ? 'Quản trị viên' : 'Thành viên'}
                  </div>
                </div>
              </Link>
              {isAdmin && (
                <Link
                  to="/admin"
                  aria-label="Mở trang quản trị"
                  title="Quản trị"
                  className="inline-flex shrink-0 rounded-xl p-2 text-[#0f766e] hover:bg-[#f0fdfa]"
                >
                  <ShieldCheck size={19} aria-hidden="true" />
                </Link>
              )}
              <button
                type="button"
                onClick={handleLogout}
                title="Đăng xuất"
                className="p-2 rounded-xl text-[#64748b] hover:text-[#dc2626] hover:bg-red-50 transition-colors cursor-pointer"
              >
                <LogOut size={17} />
              </button>
            </div>
          ) : (
            <div className="flex items-center gap-2 pl-2 border-l border-slate-200">
              <Link
                to="/login"
                className="px-3.5 py-2 rounded-xl text-sm font-semibold text-[#3e4947] hover:bg-slate-100 transition-colors"
              >
                Đăng nhập
              </Link>
              <Link
                to="/register"
                className="px-3.5 py-2 rounded-xl text-sm font-bold text-[#0f766e] bg-[#f0fdfa] border border-[#99f6e4] hover:bg-[#ccfbf1] transition-colors"
              >
                Đăng ký
              </Link>
            </div>
          )}
        </div>

        {/* Mobile actions: notification bell + menu button */}
        <div className="xl:hidden flex items-center gap-1">
          {isAuthenticated && <NotificationBell />}
          <button
            type="button"
            onClick={() => setMobileOpen((prev) => !prev)}
            className="p-2 rounded-xl text-[#3e4947] hover:bg-slate-100"
            aria-label="Mở menu"
          >
            {mobileOpen ? <X size={22} /> : <Menu size={22} />}
          </button>
        </div>
      </div>

      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="xl:hidden border-t border-slate-200 bg-white px-4 py-3 space-y-1.5">
          <NavLink to="/" end className={navLinkClass} onClick={() => setMobileOpen(false)}>
            <House size={16} /> Trang chủ
          </NavLink>
          <NavLink to="/feed" className={navLinkClass} onClick={() => setMobileOpen(false)}>
            <LayoutGrid size={16} /> Bảng tin
          </NavLink>
          <NavLink to="/map" className={navLinkClass} onClick={() => setMobileOpen(false)}>
            <Compass size={16} /> Bản đồ lộ trình
          </NavLink>
          <NavLink to="/my-posts" className={navLinkClass} onClick={() => setMobileOpen(false)}>
            <FolderHeart size={16} /> Tin của tôi
          </NavLink>
          <div className="pt-2 border-t border-slate-100 flex flex-col gap-2">
            <Link
              to="/posts/new"
              onClick={() => setMobileOpen(false)}
              className="w-full py-2.5 rounded-xl bg-[#0f766e] text-white text-sm font-bold text-center"
            >
              + Đăng tin mới
            </Link>
            {isAuthenticated && isAdmin && (
              <Link
                to="/admin"
                onClick={() => setMobileOpen(false)}
                className="flex items-center justify-center gap-2 rounded-xl border border-teal-100 bg-teal-50 py-2 text-sm font-semibold text-teal-800"
              >
                <ShieldCheck size={16} aria-hidden="true" /> Quản trị
              </Link>
            )}
            {isAuthenticated ? (
              <button
                type="button"
                onClick={handleLogout}
                className="w-full py-2 rounded-xl border border-slate-200 text-sm font-semibold text-[#dc2626] flex items-center justify-center gap-2"
              >
                <LogOut size={15} /> Đăng xuất ({user?.full_name || user?.email})
              </button>
            ) : (
              <div className="grid grid-cols-2 gap-2">
                <Link
                  to="/login"
                  onClick={() => setMobileOpen(false)}
                  className="py-2 rounded-xl border border-slate-200 text-center text-sm font-semibold text-[#3e4947]"
                >
                  <UserIcon size={14} className="inline mr-1" /> Đăng nhập
                </Link>
                <Link
                  to="/register"
                  onClick={() => setMobileOpen(false)}
                  className="py-2 rounded-xl bg-[#f0fdfa] border border-[#99f6e4] text-center text-sm font-bold text-[#0f766e]"
                >
                  Đăng ký
                </Link>
              </div>
            )}
          </div>
        </div>
      )}
    </header>
  );
};

export default Navbar;
